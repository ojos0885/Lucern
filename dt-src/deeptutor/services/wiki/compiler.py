"""Headless Two-Track Karpathy Personal Wiki Compiler (Track A deterministic + Track B async LLM refine)."""

from __future__ import annotations

import asyncio
import base64
from collections.abc import Iterable, Sequence
from concurrent.futures import Future, ThreadPoolExecutor
from contextvars import copy_context
from datetime import datetime, timezone
from functools import lru_cache
import hashlib
import json
import logging
from pathlib import Path
import re
import sqlite3
import time
from typing import Any
import uuid

import yaml

from deeptutor.services.cognition.identity import scope_keys
from deeptutor.services.cognition.store import retention_and_mastery
from deeptutor.services.file_io import atomic_write_text
from deeptutor.services.practice.taxonomy import STEM_SUBJECT_IDS
from deeptutor.services.wiki.anchors import (
    clamp_fallback_quote,
    compute_quote_hash,
    normalize_workspace_wire_id,
)
from deeptutor.services.wiki.ingest import ingest_external_clip
from deeptutor.services.wiki.paths import (
    ALLOWED_SUBJECT_IDS,
    INTL_COURSE_IDS,
    book_folder_slug,
    resolve_wiki_file,
    section_slug,
    validate_page_key,
)
from deeptutor.services.wiki.sanitizer import (
    check_latex_delimiters_balanced,
    scan_wiki_prompt_injection,
)
from deeptutor.services.wiki.schema import default_wiki_db_path, ensure_wiki_schema, open_wiki_db

logger = logging.getLogger(__name__)

COMPILED_START_RE = re.compile(
    r"<!--\s*lucern:compiled:start(?:\s+sha256=\"([0-9a-fA-F]*)\")?\s*-->\r?\n?"
)
COMPILED_END_RE = re.compile(r"\r?\n?<!--\s*lucern:compiled:end\s*-->")
USER_START_MARKER = "<!-- lucern:user:start -->"
USER_END_MARKER = "<!-- lucern:user:end -->"
DEFAULT_USER_PLACEHOLDER = (
    "## 我的费曼讲通笔记与自检边界\n\n"
    "（用户完全拥有区：站内编辑与 Obsidian 手写均在此区域字节级保留，自动编译绝不覆写。）"
)

MAX_LOG_BYTES = 256 * 1024
MAX_REVISIONS_PER_PAGE = 20
MAX_LLM_REFINE_BATCH = 2
MAX_LLM_REFINE_TOKENS = 1200

_REFINE_POOL = ThreadPoolExecutor(max_workers=1, thread_name_prefix="wiki-refine")
_PAGE_CITE_RE = re.compile(r"\[p\.(\d+)\]")


class WikiHashConflictError(ValueError):
    """Raised when ``edit_user_section`` sees a stale ``expected_user_hash`` (HTTP 409)."""

    def __init__(self, page_key: str, expected_hash: str, actual_hash: str) -> None:
        self.page_key = page_key
        self.expected_hash = expected_hash
        self.actual_hash = actual_hash
        super().__init__(
            f"User section hash conflict for {page_key!r}: "
            f"expected={expected_hash!r}, actual={actual_hash!r}"
        )


def _sha256_hex(text: str) -> str:
    return hashlib.sha256(str(text or "").encode("utf-8")).hexdigest()


def _resolve_wiki_root(wiki_root: Path | None) -> Path:
    if wiki_root is not None:
        return Path(wiki_root)
    from deeptutor.services.path_service import get_path_service

    return get_path_service().get_wiki_dir()


def _table_exists(conn: sqlite3.Connection, table_name: str) -> bool:
    row = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?",
        (table_name,),
    ).fetchone()
    return row is not None


def _iso_now(ts: float | None = None) -> str:
    dt = datetime.fromtimestamp(ts if ts is not None else time.time(), tz=timezone.utc)
    return dt.isoformat(timespec="seconds")


def extract_dual_fences(markdown_text: str) -> tuple[str | None, str | None]:
    """Extract ``(compiled_inner, user_inner)`` without altering bytes inside user fence."""
    text = str(markdown_text or "")
    compiled_inner: str | None = None
    m_cs = COMPILED_START_RE.search(text)
    if m_cs:
        after_cs = text[m_cs.end() :]
        m_ce = COMPILED_END_RE.search(after_cs)
        if m_ce:
            compiled_inner = after_cs[: m_ce.start()]

    user_inner: str | None = None
    u_start_idx = text.find(USER_START_MARKER)
    if u_start_idx != -1:
        after_marker = u_start_idx + len(USER_START_MARKER)
        if text[after_marker : after_marker + 2] == "\r\n":
            after_marker += 2
        elif text[after_marker : after_marker + 1] == "\n":
            after_marker += 1
        u_end_idx = text.find(USER_END_MARKER, after_marker)
        if u_end_idx != -1:
            end_content = u_end_idx
            if end_content >= after_marker + 2 and text[end_content - 2 : end_content] == "\r\n":
                end_content -= 2
            elif end_content >= after_marker + 1 and text[end_content - 1 : end_content] == "\n":
                end_content -= 1
            user_inner = text[after_marker:end_content]
    return compiled_inner, user_inner


def _render_frontmatter(fields: dict[str, Any]) -> str:
    dumped = yaml.safe_dump(
        fields,
        allow_unicode=True,
        sort_keys=False,
        default_flow_style=False,
        width=1000,
    ).strip()
    return f"---\n{dumped}\n---"


def render_wiki_markdown(
    *,
    frontmatter: dict[str, Any],
    compiled_md: str,
    compiled_hash: str,
    user_section_md: str,
) -> str:
    fm_block = _render_frontmatter(frontmatter)
    compiled_body = compiled_md.strip("\r\n")
    return (
        f"{fm_block}\n"
        f'<!-- lucern:compiled:start sha256="{compiled_hash}" -->\n'
        f"{compiled_body}\n"
        f"<!-- lucern:compiled:end -->\n\n"
        f"{USER_START_MARKER}\n"
        f"{user_section_md}\n"
        f"{USER_END_MARKER}\n"
    )


def _encode_dt_anchor_link(
    *,
    page_1based: int,
    material_id: str,
    workspace_id: str,
    reading_collection_id: str = "",
    pdf_sha256: str = "",
    bbox_norm: Sequence[float] | None = None,
    fallback_quote: str = "",
    anchor_id: str = "",
    source_kind: str = "mineru_middle",
) -> str:
    clamped_quote = clamp_fallback_quote(fallback_quote)
    payload: dict[str, Any] = {
        "schema_version": 1,
        "content_workspace_id": normalize_workspace_wire_id(workspace_id),
        "reading_collection_id": str(reading_collection_id or ""),
        "material_id": str(material_id or ""),
        "sha256": str(pdf_sha256 or ""),
        "page_1based": max(1, int(page_1based)),
        "bbox_norm": list(bbox_norm) if bbox_norm and len(bbox_norm) == 4 else None,
        "quote_hash": compute_quote_hash(clamped_quote),
        "fallback_quote": clamped_quote,
        "source_kind": source_kind if bbox_norm else "locator_only",
    }
    if anchor_id:
        payload["anchor_id"] = anchor_id
    raw_json = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    b64 = base64.urlsafe_b64encode(raw_json).decode("ascii").rstrip("=")
    return f"[p.{max(1, int(page_1based))}](#dt-anchor={b64})"


def append_wiki_audit_log(wiki_root: Path, entry_markdown: str) -> None:
    """Append one audit entry to ``log.md``, rotating to ``log-YYYY-MM.md`` when > 256 KB."""
    wiki_root = Path(wiki_root)
    wiki_root.mkdir(parents=True, exist_ok=True)
    log_path = resolve_wiki_file(wiki_root, "log")
    now_dt = datetime.now(tz=timezone.utc)
    stamp = now_dt.isoformat(timespec="seconds")
    line = f"- `{stamp}` {entry_markdown.strip()}\n"

    if log_path.is_file():
        size = log_path.stat().st_size
        if size > MAX_LOG_BYTES:
            existing = log_path.read_text(encoding="utf-8")
            archive_name = f"log-{now_dt.strftime('%Y-%m')}.md"
            archive_path = (wiki_root / archive_name).resolve()
            if archive_path.is_relative_to(wiki_root.resolve()):
                prior = archive_path.read_text(encoding="utf-8") if archive_path.is_file() else ""
                atomic_write_text(archive_path, prior + existing)
            atomic_write_text(log_path, "# Lucern Personal Wiki Audit Log\n\n" + line)
            return
        with log_path.open("a", encoding="utf-8", newline="\n") as fh:
            fh.write(line)
        return

    atomic_write_text(log_path, "# Lucern Personal Wiki Audit Log\n\n" + line)


def _prune_old_revisions(
    conn: sqlite3.Connection,
    *,
    user_id: str,
    workspace_id: str,
    page_key: str,
    keep: int = MAX_REVISIONS_PER_PAGE,
) -> None:
    rows = conn.execute(
        """SELECT revision_id FROM wiki_page_revisions
           WHERE user_id = ? AND workspace_id = ? AND page_key = ?
             AND status != 'pending_review'
           ORDER BY created_at DESC""",
        (user_id, workspace_id, page_key),
    ).fetchall()
    if len(rows) <= keep:
        return
    to_delete = [str(r[0]) for r in rows[keep:]]
    placeholders = ",".join("?" for _ in to_delete)
    conn.execute(
        f"DELETE FROM wiki_page_revisions WHERE revision_id IN ({placeholders})",  # nosec B608
        tuple(to_delete),
    )


def _split_4_blocks(compiled_md: str) -> list[dict[str, str]]:
    """Split compiled markdown by ``## `` section headings into structured UI blocks."""
    lines = str(compiled_md or "").splitlines()
    blocks: list[dict[str, str]] = []
    cur_title = ""
    cur_lines: list[str] = []

    def _flush() -> None:
        if cur_title or cur_lines:
            idx = len(blocks) + 1
            blocks.append(
                {
                    "id": f"block_{idx}",
                    "title": cur_title or f"Section {idx}",
                    "markdown": "\n".join(cur_lines).strip(),
                }
            )

    for line in lines:
        if line.startswith("## "):
            _flush()
            cur_title = line[3:].strip()
            cur_lines = [line]
        else:
            cur_lines.append(line)
    _flush()
    return blocks


_UNIT_ZH_LABELS: dict[str, str] = {
    "page": "页",
    "segment": "片段",
    "chapter": "章",
    "slide": "页",
    "section": "节",
}
_LEGACY_INDEX_SID_RE = re.compile(r"\(\s*`(?:[jhu]_[a-z]+|intl_[a-z0-9_]+)`\s*\)")


@lru_cache(maxsize=1)
def _stem_atlas_kc_totals() -> dict[str, int]:
    """Read STEM subject KC counts from ``stem_atlas_index.json`` without eager unit loading."""
    totals: dict[str, int] = {}
    index_path = Path(__file__).resolve().parents[2] / "learning" / "atlas" / "stem_atlas_index.json"
    if not index_path.is_file():
        return totals
    try:
        payload = json.loads(index_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return totals
    subjects = payload.get("subjects") if isinstance(payload, dict) else None
    if not isinstance(subjects, dict):
        return totals
    for sid, meta in subjects.items():
        if isinstance(meta, dict):
            totals[str(sid)] = int(meta.get("sub_kc_count") or 0)
    return totals


def _is_legacy_index_page(title: str, compiled_md: str) -> bool:
    if str(title or "").strip() == "Lucern Personal Wiki":
        return True
    if "](books/" in compiled_md:
        return True
    if "[[errors/index]]" in compiled_md or "反向记忆 Lint" in compiled_md:
        return True
    return bool(_LEGACY_INDEX_SID_RE.search(compiled_md))


def _subject_catalog_meta() -> list[dict[str, Any]]:
    from deeptutor.learning.atlas.loader import _SUBJECT_META_DEFAULTS
    from deeptutor.learning.atlas.offline_tutor_store import list_international_courses

    stem_totals = _stem_atlas_kc_totals()
    out: list[dict[str, Any]] = []
    for sid in STEM_SUBJECT_IDS:
        meta = _SUBJECT_META_DEFAULTS.get(sid, {})
        out.append(
            {
                "subject_id": sid,
                "name_zh": meta.get("name_zh", sid),
                "name_en": meta.get("name_en", sid),
                "grade_band": meta.get("grade_band", "university"),
                "is_intl": False,
                "atlas_kc_total": int(stem_totals.get(sid, 0) or 0),
            }
        )
    intl_by_id = {c["course_id"]: c for c in list_international_courses()}
    for cid in INTL_COURSE_IDS:
        meta = intl_by_id.get(cid, {})
        out.append(
            {
                "subject_id": cid,
                "name_zh": meta.get("course_zh") or meta.get("course_en") or cid,
                "name_en": meta.get("course_en") or cid,
                "grade_band": "international",
                "is_intl": True,
                "atlas_kc_total": int(meta.get("total_kcs") or meta.get("kc_count") or 0),
            }
        )
    return out


_DEGENERATE_TOC_WORDS = frozenset({
    "and", "or", "of", "the", "a", "an", "in", "on", "to", "for", "with", "by", "at", "from", "is", "are", "be",
})


def _clean_outline_section_title(raw_title: str, idx: int, loc_from: int) -> str:
    cleaned = " ".join(str(raw_title or "").split()).strip()
    if not cleaned:
        return f"Section {idx} (p.{loc_from})"
    # Pure-math PDF bookmarks (e.g. "$\mathbb{F}^n$ and $\mathbb{C}^n$") can lose formulas
    # during PDF text extraction and degrade into a lone connector like "and" or punctuation.
    alnum = re.sub(r"[^0-9A-Za-z\u4e00-\u9fff]+", "", cleaned)
    if not alnum or cleaned.lower() in _DEGENERATE_TOC_WORDS:
        return f"Section {idx} (p.{loc_from})"
    return cleaned


def _book_sections_for_material(
    rstore: Any,
    material_id: str,
    title: str,
    unit_count: int,
) -> list[dict[str, Any]]:
    folder = book_folder_slug(title, material_id)
    try:
        outline = rstore.outline(material_id)
    except Exception:
        outline = []
    sections: list[dict[str, Any]] = []
    if outline:
        for idx, entry in enumerate(outline, start=1):
            loc_from = max(1, int(getattr(entry, "locator", 1) or 1))
            sec_title = _clean_outline_section_title(
                str(getattr(entry, "title", "") or ""), idx, loc_from
            )
            sec_level = max(1, int(getattr(entry, "level", 1) or 1))
            next_loc = (
                max(loc_from, int(getattr(outline[idx], "locator", loc_from) or loc_from) - 1)
                if idx < len(outline)
                else max(loc_from, int(unit_count or loc_from))
            )
            sec_part = section_slug(sec_title, idx)
            sections.append(
                {
                    "page_key": f"books/{folder}/{sec_part}",
                    "section_key": sec_part,
                    "title": sec_title,
                    "level": sec_level,
                    "locator_from": loc_from,
                    "locator_to": next_loc,
                }
            )
        return sections

    # Un-outlined PDFs chunked deterministically every 10 pages
    total = max(1, int(unit_count or 1))
    order = 1
    for start in range(1, total + 1, 10):
        end = min(total, start + 9)
        sec_part = section_slug("", order, page_range=(start, end))
        sections.append(
            {
                "page_key": f"books/{folder}/{sec_part}",
                "section_key": sec_part,
                "title": f"Pages {start}-{end}",
                "level": 1,
                "locator_from": start,
                "locator_to": end,
            }
        )
        order += 1
    return sections


def _find_material_by_mid8(
    mid8: str,
    allowed_material_ids: set[str] | frozenset[str] | None,
) -> tuple[Any, Any] | tuple[None, None]:
    try:
        from deeptutor.reading.store import ReadingStore

        rstore = ReadingStore()
        for manifest in rstore.list_materials():
            if allowed_material_ids is not None and manifest.material_id not in allowed_material_ids:
                continue
            folder = book_folder_slug(manifest.title or manifest.filename or manifest.material_id, manifest.material_id)
            if folder.endswith(f"_{mid8}"):
                return rstore, manifest
    except Exception:
        pass
    return None, None


def _kc_display_info(kc_id: str) -> dict[str, Any]:
    try:
        from deeptutor.learning.atlas.loader import get_atlas_registry

        reg = get_atlas_registry()
        kc = reg.get_kc_or_none(kc_id)
        if kc is not None:
            return {
                "title": kc.name_zh or kc_id,
                "subject_id": kc.subject_id,
                "prerequisites": list(kc.prerequisite_ids or ()),
                "successors": [],
            }
    except Exception:
        pass
    try:
        from deeptutor.learning.atlas.offline_tutor_store import get_international_whiteboard

        intl = get_international_whiteboard(kc_id)
        if intl is not None:
            return {
                "title": str(intl.get("kc_zh") or intl.get("kc_en") or kc_id),
                "subject_id": str(intl.get("course_id") or kc_id.split(".", 1)[0]),
                "prerequisites": [],
                "successors": [],
            }
    except Exception:
        pass
    sid = kc_id.split(".", 1)[0] if "." in kc_id else ""
    return {"title": kc_id, "subject_id": sid, "prerequisites": [], "successors": []}


def _read_kc_honest_state(
    conn: sqlite3.Connection,
    *,
    user_id: str,
    workspace_id: str,
    kc_id: str,
) -> dict[str, Any]:
    default_state = {
        "kc_id": kc_id,
        "epistemic_tier": "unseen",
        "m_live": 0.0,
        "retrievability": 1.0,
        "verified_attempts": 0,
        "total_attempts": 0,
        "fsrs_consecutive_lapses": 0,
    }
    if not kc_id or not _table_exists(conn, "learner_kc_state"):
        return default_state
    row = conn.execute(
        """SELECT * FROM learner_kc_state
           WHERE user_id = ? AND workspace_id = ? AND kc_id = ?
           LIMIT 1""",
        (user_id, workspace_id, kc_id),
    ).fetchone()
    if row is None and _table_exists(conn, "kc_aliases"):
        alias = conn.execute(
            """SELECT kc_id FROM kc_aliases
               WHERE user_id = ? AND workspace_id = ? AND alias_norm = ?
               LIMIT 1""",
            (user_id, workspace_id, kc_id.lower()),
        ).fetchone()
        if alias:
            row = conn.execute(
                """SELECT * FROM learner_kc_state
                   WHERE user_id = ? AND workspace_id = ? AND kc_id = ?
                   LIMIT 1""",
                (user_id, workspace_id, str(alias[0])),
            ).fetchone()
    if row is None:
        return default_state
    d = dict(row)
    try:
        ret, m_live = retention_and_mastery(d, time.time())
    except Exception:
        ret, m_live = 1.0, float(d.get("bkt_p_known") or 0.0)
    return {
        "kc_id": str(d.get("kc_id") or kc_id),
        "epistemic_tier": str(d.get("epistemic_tier") or "unseen"),
        "m_live": round(float(m_live), 4),
        "retrievability": round(float(ret), 4),
        "verified_attempts": int(d.get("verified_attempts") or 0),
        "total_attempts": int(d.get("total_attempts") or 0),
        "fsrs_consecutive_lapses": int(d.get("fsrs_consecutive_lapses") or 0),
    }


@lru_cache(maxsize=1)
def _bridges_by_kc_index() -> dict[str, tuple[dict[str, Any], ...]]:
    from deeptutor.learning.atlas.offline_tutor_store import _load_bridges

    index: dict[str, list[dict[str, Any]]] = {}
    for br in _load_bridges().values():
        local_kc = str(br.get("local_sub_kc_id") or "")
        if local_kc:
            index.setdefault(local_kc, []).append(br)
        for t in br.get("target_sub_kc_ids") or ():
            t_str = str(t or "")
            if t_str and t_str != local_kc:
                index.setdefault(t_str, []).append(br)
    return {k: tuple(v) for k, v in index.items()}


def _collect_subject_kc_layer1_facts(
    conn: sqlite3.Connection,
    *,
    user_id: str,
    workspace_id: str,
    subject_id: str,
    kc_id: str,
    allowed_material_ids: set[str] | frozenset[str] | None,
) -> dict[str, Any]:
    from deeptutor.learning.atlas.offline_tutor_store import (
        get_feynman_card,
        get_kaoyan_enrichment,
        get_source_slice_refs,
    )
    from deeptutor.services.path_service import get_path_service

    kc_info = _kc_display_info(kc_id)
    honest = _read_kc_honest_state(conn, user_id=user_id, workspace_id=workspace_id, kc_id=kc_id)
    feynman = get_feynman_card(kc_id) or {}
    slices = get_source_slice_refs(kc_id)
    kaoyan = get_kaoyan_enrichment(kc_id)

    # Reading kc-links & annotations + outcomes (strictly read-only; skip if reading dir absent)
    textbook_links: list[dict[str, Any]] = []
    outcomes_list: list[dict[str, Any]] = []
    allowed_pages: set[int] = set()
    try:
        reading_root = get_path_service().get_workspace_feature_dir("reading")
        if reading_root.is_dir():
            from deeptutor.reading.store import ReadingStore

            rstore = ReadingStore()
            for manifest in rstore.list_materials():
                if allowed_material_ids is not None and manifest.material_id not in allowed_material_ids:
                    continue
                links_path = rstore._state_path(manifest.material_id, "kc_links")
                if links_path.is_file():
                    raw_links = json.loads(links_path.read_text(encoding="utf-8"))
                    if isinstance(raw_links, list):
                        for lk in raw_links:
                            if isinstance(lk, dict) and str(lk.get("atlas_kc_id") or "") == kc_id:
                                p_from = int(lk.get("locator_from") or 1)
                                p_to = int(lk.get("locator_to") or p_from)
                                allowed_pages.update(range(p_from, p_to + 1))
                                textbook_links.append(
                                    {
                                        "material_id": manifest.material_id,
                                        "material_title": manifest.title or manifest.filename,
                                        "pdf_sha256": manifest.source_hash,
                                        "page_1based": p_from,
                                        "label": str(lk.get("label") or f"p.{p_from}"),
                                        "anchor_id": str(lk.get("anchor_id") or ""),
                                        "bbox_norm": lk.get("bbox_norm"),
                                        "fallback_quote": str(lk.get("fallback_quote") or ""),
                                    }
                                )
            if (reading_root / "_catalog.sqlite3").is_file():
                from deeptutor.reading.outcomes import OutcomeStore

                ostore = OutcomeStore(rstore)
                for item in ostore.list()[:50]:
                    if kc_id in json.dumps(item, ensure_ascii=False):
                        outcomes_list.append(item)
    except Exception:
        pass

    # Notebook entries & optional mistake_triage_tags (W3 guard via sqlite_master!)
    mistakes: list[dict[str, Any]] = []
    has_triage = _table_exists(conn, "mistake_triage_tags")
    if _table_exists(conn, "notebook_entries"):
        if has_triage:
            rows = conn.execute(
                """SELECT n.id, n.question, n.correct_answer, n.explanation, n.confidence,
                          n.is_correct, n.material_id, n.updated_at,
                          t.reason_dim, t.derail_step_k, t.note_short, t.anchor_id
                   FROM notebook_entries n
                   LEFT JOIN mistake_triage_tags t
                     ON t.entry_id = n.id AND t.user_id = ? AND t.workspace_id = ?
                   WHERE n.knowledge_point_id = ? AND n.is_correct = 0
                   ORDER BY n.updated_at DESC LIMIT 20""",
                (user_id, workspace_id, kc_id),
            ).fetchall()
        else:
            rows = conn.execute(
                """SELECT id, question, correct_answer, explanation, confidence,
                          is_correct, material_id, updated_at,
                          '' AS reason_dim, NULL AS derail_step_k, '' AS note_short, '' AS anchor_id
                   FROM notebook_entries
                   WHERE knowledge_point_id = ? AND is_correct = 0
                   ORDER BY updated_at DESC LIMIT 20""",
                (kc_id,),
            ).fetchall()
        for r in rows:
            d = dict(r)
            mid = str(d.get("material_id") or "")
            if allowed_material_ids is not None and mid and mid not in allowed_material_ids:
                continue
            mistakes.append(d)

    # External ingests (notes, OCR, ASR, Web-AI relay, legacy notebook/co-writer clips)
    ingests: list[dict[str, Any]] = []
    if _table_exists(conn, "wiki_external_ingest_items"):
        rows = conn.execute(
            """SELECT ingest_id, source_kind, title, excerpt_markdown, material_id,
                      anchor_id, audio_timestamp_sec, metadata_json, created_at
               FROM wiki_external_ingest_items
               WHERE user_id = ? AND workspace_id = ? AND target_kc_id = ?
               ORDER BY created_at DESC LIMIT 30""",
            (user_id, workspace_id, kc_id),
        ).fetchall()
        for r in rows:
            d = dict(r)
            mid = str(d.get("material_id") or "")
            if allowed_material_ids is not None and mid and mid not in allowed_material_ids:
                continue
            try:
                meta = json.loads(d.get("metadata_json") or "{}")
            except (TypeError, ValueError):
                meta = {}
            if isinstance(meta, dict) and isinstance(meta.get("page_1based"), int):
                allowed_pages.add(int(meta["page_1based"]))
            d["metadata"] = meta
            ingests.append(d)

    # Stored anchors for this KC's linked materials
    anchors: list[dict[str, Any]] = []
    if _table_exists(conn, "pdf_precise_anchors") and textbook_links:
        mids = sorted({lk["material_id"] for lk in textbook_links if lk.get("material_id")})
        if mids:
            ph = ",".join("?" for _ in mids)
            for ar in conn.execute(
                f"SELECT * FROM pdf_precise_anchors WHERE user_id = ? AND material_id IN ({ph}) LIMIT 40",  # nosec B608
                (user_id, *mids),
            ).fetchall():
                ad = dict(ar)
                allowed_pages.add(int(ad["page_1based"]))
                anchors.append(ad)

    # Bridges (177 cross-subject, cached O(1) lookup)
    bridges: list[dict[str, Any]] = []
    try:
        bridges = list(_bridges_by_kc_index().get(kc_id, ()))
    except Exception:
        pass

    return {
        "kc_info": kc_info,
        "subject_id": subject_id,
        "honest": honest,
        "feynman": feynman,
        "slices": slices,
        "kaoyan": kaoyan,
        "textbook_links": textbook_links,
        "outcomes": outcomes_list,
        "mistakes": mistakes,
        "ingests": ingests,
        "anchors": anchors,
        "bridges": bridges,
        "allowed_pages": allowed_pages,
    }


_EPISTEMIC_TIER_ZH: dict[str, str] = {
    "unseen": "尚未练习",
    "learning": "学习中",
    "provisional_mastered": "初步掌握（待闭卷复测）",
    "mastered_fresh": "已掌握",
    "mastered_decaying": "已掌握（临近遗忘）",
    "misconception_active": "存在易错盲区",
    "self_claimed": "自评已懂（待核验）",
}

_LIMIT_CONTEXT_TOKENS = ("洛必达", "极限", "未定式", "不定式", "无穷小", "泰勒", "中值", "连续")


def _format_kc_wikilink(target_kc_id: str) -> str:
    clean_id = str(target_kc_id or "").strip()
    if not clean_id:
        return ""
    label = str(_kc_display_info(clean_id).get("title") or "").strip()
    if label and label != clean_id:
        safe_label = label.replace("|", "｜").replace("[", "（").replace("]", "）")
        return f"[[{clean_id}|{safe_label}]]"
    return f"[[{clean_id}]]"


def _filter_relevant_kaoyan_traps(
    kc_title: str, traps: list[dict[str, Any]]
) -> list[dict[str, Any]]:
    title_str = str(kc_title or "")
    is_limit_kc = any(tok in title_str for tok in _LIMIT_CONTEXT_TOKENS)
    filtered: list[dict[str, Any]] = []
    for tr in traps:
        tip_zh = str(tr.get("trap_takeaway_zh") or tr.get("title_zh") or "").strip()
        if not tip_zh:
            continue
        # Guard against mis-tagged L'Hopital traps leaked onto non-limit KCs (e.g. 函数四性 / 平面束 / 累次积分限).
        if "洛必达" in tip_zh and not is_limit_kc:
            continue
        filtered.append(tr)
    return filtered


def _render_subject_kc_body(
    *,
    workspace_id: str,
    kc_id: str,
    facts: dict[str, Any],
) -> tuple[str, list[dict[str, Any]]]:
    honest = facts["honest"]
    feynman = facts["feynman"]
    slices = facts["slices"]
    kaoyan = facts["kaoyan"]
    textbook_links = facts["textbook_links"]
    outcomes = facts["outcomes"]
    mistakes = facts["mistakes"]
    ingests = facts["ingests"]
    bridges = facts["bridges"]
    kc_info = facts["kc_info"]

    lines: list[str] = []

    # Block 1: 教材原页精要
    lines.append("## ① 教材原页精要")
    if textbook_links:
        for lk in textbook_links[:8]:
            anchor_link = _encode_dt_anchor_link(
                page_1based=int(lk["page_1based"]),
                material_id=lk["material_id"],
                workspace_id=workspace_id,
                pdf_sha256=lk.get("pdf_sha256", ""),
                bbox_norm=lk.get("bbox_norm"),
                fallback_quote=lk.get("fallback_quote") or lk.get("label") or "",
                anchor_id=lk.get("anchor_id", ""),
            )
            lines.append(
                f"- **{lk['material_title']}** · {lk['label']} {anchor_link}"
            )
    if slices:
        for sl in slices[:4]:
            book_title = str(sl.get("book_title") or sl.get("source_title") or "参考切片")
            excerpt = str(sl.get("excerpt_zh") or sl.get("summary_zh") or sl.get("title") or "").strip()
            if excerpt:
                lines.append(f"- *{book_title}*：{excerpt}")
    for out in outcomes[:4]:
        otitle = str(out.get("title") or "课堂重点")
        obody = str(out.get("body") or "").strip().replace("\n", " ")[:180]
        if obody:
            lines.append(f"- **[课堂重点]** {otitle}：{obody}")
    for ing in ingests[:10]:
        kind_tag = ing["source_kind"]
        title = ing["title"] or kind_tag
        excerpt = ing["excerpt_markdown"].strip()
        ts_suffix = (
            f" (`{ing['audio_timestamp_sec']:.1f}s`)"
            if ing.get("audio_timestamp_sec") is not None
            else ""
        )
        lines.append(f"- **[{kind_tag}]** {title}{ts_suffix}：{excerpt}")
    if len(lines) == 1:
        lines.append("- 暂无绑定教材切片或外部摘录，可在阅读器中绑定知识点或剪藏笔记。")
    lines.append("")

    # Block 2: 我的真踩坑档案 & CBM 高把握盲区
    lines.append("## ② 我的真踩坑档案 & CBM 高把握盲区")
    if mistakes:
        for m in mistakes[:10]:
            dim = str(m.get("reason_dim") or "").strip()
            step_k = m.get("derail_step_k")
            dim_label = {
                "formula_theorem_gap": "公式定理漏洞",
                "reasoning_derail_step_k": f"第 {step_k or '?'} 步思路想偏",
                "calculation_slip": "纯粹计算失误",
            }.get(dim, "错题复盘")
            conf = m.get("confidence")
            cbm_note = " · CBM 高把握误答" if (conf is not None and float(conf) >= 0.75) else ""
            q_preview = " ".join(str(m.get("question") or "").split())[:120]
            note_short = str(m.get("note_short") or "").strip()
            extra = f"（{note_short}）" if note_short else ""
            lines.append(f"- `[{dim_label}{cbm_note}]` {q_preview}{extra}")
    else:
        lines.append("- 当前暂无已记录的真踩坑错题。")
    traps = _filter_relevant_kaoyan_traps(
        str(kc_info.get("title") or ""), list(kaoyan.get("traps") or [])
    )
    if traps:
        lines.append("")
        lines.append("> [!tip] 离线考研高频陷阱对照（只读）")
        for tr in traps[:3]:
            tip_zh = str(tr.get("trap_takeaway_zh") or tr.get("title_zh") or "").strip()
            if tip_zh:
                lines.append(f"> - {tip_zh}")
    lines.append("")

    # Block 3: 费曼直觉与失效边界（对照参考）
    lines.append("## ③ 费曼直觉与失效边界（对照参考）")
    intuition = str(feynman.get("intuition_30s_zh") or "").strip()
    boundary = str(feynman.get("boundary_counterexample_zh") or "").strip()
    why_invent = str(feynman.get("why_invent_zh") or "").strip()
    if intuition or boundary or why_invent:
        lines.append("> [!note] 离线 30 秒直觉 & 失效反例（只读底盘）")
        if intuition:
            lines.append(f"> - **30 秒直觉**：{intuition}")
        if why_invent:
            lines.append(f"> - **核心动机**：{why_invent}")
        if boundary:
            lines.append(f"> - **失效边界**：{boundary}")
    else:
        lines.append("- 暂无离线费曼直觉卡片，欢迎在下方个人区撰写你的费曼复述。")
    lines.append("")

    # Block 4: 诚实掌握态（只读）& 知识双链
    lines.append("## ④ 诚实掌握态（只读）& 知识双链")
    ret_pct = round(float(honest["retrievability"]) * 100)
    raw_tier = str(honest.get("epistemic_tier") or "unseen").strip()
    tier_label = _EPISTEMIC_TIER_ZH.get(raw_tier, raw_tier)
    lines.append(
        f"- 当前掌握态：**{tier_label}** · 记忆保持率 `R = {ret_pct}%` · "
        f"核验次数 `{honest['verified_attempts']}`"
        "（*仅由独立练习与闭卷复测更新，浏览/编辑维基不改变账本*）"
    )
    prereqs = kc_info.get("prerequisites") or []
    if prereqs:
        links_md = " · ".join(_format_kc_wikilink(pid) for pid in prereqs[:6] if pid)
        lines.append(f"- 先修前置：{links_md}")
    if bridges:
        bridge_parts: list[str] = []
        for br in bridges[:4]:
            hook = str(br.get("bridge_hook_zh") or "").strip()
            local_kc = str(br.get("local_sub_kc_id") or "")
            targets = [str(t) for t in (br.get("target_sub_kc_ids") or ()) if t]
            peer = (
                ", ".join(_format_kc_wikilink(t) for t in targets[:2])
                if local_kc == kc_id
                else _format_kc_wikilink(local_kc)
            )
            bridge_parts.append(f"{peer}（{hook}）" if hook else peer)
        lines.append(f"- 跨科升维桥：{' · '.join(bridge_parts)}")

    return "\n".join(lines).strip(), facts["anchors"]


def _render_index_body(
    conn: sqlite3.Connection,
    *,
    user_id: str,
    workspace_id: str,
    allowed_material_ids: set[str] | frozenset[str] | None,
) -> str:
    subjects = _subject_catalog_meta()
    lines: list[str] = ["## ① 学科知识图谱总览（10 科 + 4 国际课）"]
    for sub in subjects:
        sid = sub["subject_id"]
        cnt_row = conn.execute(
            """SELECT COUNT(*), SUM(CASE WHEN lint_status != 'clean' THEN 1 ELSE 0 END)
               FROM wiki_pages
               WHERE user_id = ? AND workspace_id = ? AND page_kind = 'subject_kc' AND subject_id = ?""",
            (user_id, workspace_id, sid),
        ).fetchone()
        p_cnt = int(cnt_row[0] or 0) if cnt_row else 0
        l_cnt = int(cnt_row[1] or 0) if cnt_row else 0
        badge = f" · 待复核 {l_cnt}" if l_cnt else ""
        lines.append(f"- **{sub['name_zh']}** · 已编译 {p_cnt} 页{badge}")

    lines.extend(["", "## ② 教材目录树（只读授权范围）"])
    try:
        from deeptutor.reading.store import ReadingStore

        rstore = ReadingStore()
        mats = [
            m
            for m in rstore.list_materials()
            if allowed_material_ids is None or m.material_id in allowed_material_ids
        ]
        if mats:
            for m in mats[:50]:
                m_title = m.title or m.filename or m.material_id
                b_key = f"books/{book_folder_slug(m_title, m.material_id)}/_book"
                safe_title = m_title.replace("|", "·").replace("[[", "(").replace("]]", ")")
                raw_unit = str(getattr(m, "unit", "") or "page").strip().lower()
                unit_zh = _UNIT_ZH_LABELS.get(raw_unit, raw_unit)
                lines.append(f"- [[{b_key}|{safe_title}]] (`{m.unit_count} {unit_zh}`)")
        else:
            lines.append("- 暂无已授权阅读教材。")
    except Exception:
        lines.append("- 暂无已授权阅读教材。")

    open_lint = 0
    if _table_exists(conn, "wiki_lint_findings"):
        r = conn.execute(
            "SELECT COUNT(*) FROM wiki_lint_findings WHERE user_id = ? AND workspace_id = ? AND status = 'open'",
            (user_id, workspace_id),
        ).fetchone()
        open_lint = int(r[0] or 0) if r else 0

    lines.extend(
        [
            "",
            "## ③ 记忆体检与错题目录",
            f"- 当前待处理提醒：{open_lint} 条",
            "- 错题索引目录：[[errors/index|错题索引目录]]",
            "",
            "## ④ 学习数据说明",
            "- 知识维基仅用于整理与复盘；浏览、编辑或同步外部笔记不会修改已核验掌握度或复习排期。",
        ]
    )
    return "\n".join(lines)


_SAMPLE_TOKEN_ZH: dict[str, str] = {
    "calculus": "微积分",
    "calc": "微积分",
    "limit": "极限",
    "limits": "极限",
    "derivative": "导数",
    "derivatives": "导数",
    "integral": "积分",
    "integrals": "积分",
    "series": "级数",
    "linalg": "线性代数",
    "linear": "线性代数",
    "matrix": "矩阵",
    "eigen": "特征值",
    "prob": "概率统计",
    "probability": "概率论",
    "bayes": "贝叶斯",
    "physics": "物理",
    "phys": "物理",
    "mechanics": "力学",
    "electro": "电磁学",
    "chem": "化学",
    "chemistry": "化学",
    "bio": "生物",
    "biology": "生物",
    "math": "数学",
    "algebra": "代数",
    "geometry": "几何",
    "trig": "三角函数",
    "function": "函数",
    "functions": "函数",
    "equation": "方程",
    "demo": "示例",
}


def _is_unescaped_at(text: str, idx: int) -> bool:
    backslashes = 0
    j = idx - 1
    while j >= 0 and text[j] == "\\":
        backslashes += 1
        j -= 1
    return backslashes % 2 == 0


def _find_math_spans(text: str) -> list[tuple[int, int]]:
    spans: list[tuple[int, int]] = []
    n = len(text)
    i = 0
    while i < n:
        if text[i : i + 2] == "$$" and _is_unescaped_at(text, i):
            j = i + 2
            found = -1
            while j < n - 1:
                if text[j : j + 2] == "$$" and _is_unescaped_at(text, j):
                    found = j
                    break
                j += 1
            if found != -1:
                spans.append((i, found + 2))
                i = found + 2
            else:
                spans.append((i, n))
                break
        elif text[i] == "$" and _is_unescaped_at(text, i):
            j = i + 1
            found = -1
            while j < n:
                if text[j] == "$" and _is_unescaped_at(text, j):
                    if j + 1 < n and text[j + 1] == "$":
                        break
                    found = j
                    break
                j += 1
            if found != -1:
                spans.append((i, found + 1))
                i = found + 1
            else:
                spans.append((i, n))
                break
        elif text[i : i + 2] in (r"\(", r"\[") and _is_unescaped_at(text, i):
            close_tok = r"\)" if text[i + 1] == "(" else r"\]"
            j = i + 2
            found = -1
            while j < n - 1:
                if text[j : j + 2] == close_tok and _is_unescaped_at(text, j):
                    found = j
                    break
                j += 1
            if found != -1:
                spans.append((i, found + 2))
                i = found + 2
            else:
                spans.append((i, n))
                break
        else:
            i += 1
    return spans


def _heal_unbalanced_latex(text: str) -> str:
    out = str(text or "").rstrip()
    ok, _ = check_latex_delimiters_balanced(out)
    while not ok and out:
        last_delim = max(
            out.rfind("$$"),
            out.rfind("$"),
            out.rfind(r"\("),
            out.rfind(r"\)"),
            out.rfind(r"\["),
            out.rfind(r"\]"),
        )
        if last_delim > 0:
            out = out[:last_delim].rstrip()
        else:
            out = (
                out.replace("$$", "")
                .replace("$", "")
                .replace(r"\(", "")
                .replace(r"\)", "")
                .replace(r"\[", "")
                .replace(r"\]", "")
                .strip()
            )
            break
        ok, _ = check_latex_delimiters_balanced(out)
    return out


def _truncate_latex_safe(text: str, max_len: int = 90) -> str:
    s = " ".join(str(text or "").split())
    if not s:
        return ""
    if len(s) <= max_len:
        return _heal_unbalanced_latex(s)
    spans = _find_math_spans(s)
    cut = max_len
    for m_start, m_end in spans:
        if m_start < cut < m_end:
            if m_end <= max_len + 32:
                cut = m_end
            elif m_start > 0:
                cut = m_start
            elif m_end <= max_len * 2:
                cut = m_end
            else:
                cut = 0
            break
    out = _heal_unbalanced_latex(s[:cut])
    if cut < len(s):
        return f"{out}…" if out else "…"
    return out


def _safe_wikilink_label(raw: str) -> str:
    return str(raw or "").replace("|", "·").replace("[[", "(").replace("]]", ")").strip()


def _readable_non_atlas_kc_label(
    kc: str,
    *,
    cog_name: str = "",
    section_title: str = "",
    material_title: str = "",
) -> str:
    for candidate in (cog_name, section_title):
        clean = str(candidate or "").strip()
        if clean and clean != kc and not clean.startswith(("sample.", "kc_")):
            return clean
    if kc.startswith("sample."):
        parts = [p for p in re.split(r"[._-]+", kc.lower()) if p and p != "sample"]
        zh_parts: list[str] = []
        for p in parts:
            zh = _SAMPLE_TOKEN_ZH.get(p)
            if zh and zh not in zh_parts:
                zh_parts.append(zh)
        if zh_parts:
            return f"示例知识点（{' · '.join(zh_parts[:3])}）"
        if material_title:
            return f"示例练习（{_safe_wikilink_label(material_title)}）"
        return "示例练习知识点"
    if kc.startswith("kc_"):
        if material_title:
            return f"教材重点（{_safe_wikilink_label(material_title)}）"
        return "教材核心知识点"
    if not kc:
        return "未绑定知识点"
    return "教材知识点"


def _authorized_book_map(
    allowed_material_ids: set[str] | frozenset[str] | None,
) -> dict[str, tuple[str, str]]:
    book_map: dict[str, tuple[str, str]] = {}
    try:
        from deeptutor.reading.store import ReadingStore

        rstore = ReadingStore()
        for manifest in rstore.list_materials():
            if allowed_material_ids is not None and manifest.material_id not in allowed_material_ids:
                continue
            m_title = manifest.title or manifest.filename or manifest.material_id
            folder = book_folder_slug(m_title, manifest.material_id)
            book_map[manifest.material_id] = (
                f"books/{folder}/_book",
                _safe_wikilink_label(m_title),
            )
    except Exception:
        pass
    return book_map


def _render_errors_index_body(
    conn: sqlite3.Connection,
    *,
    user_id: str,
    workspace_id: str,
    allowed_material_ids: set[str] | frozenset[str] | None,
) -> str:
    lines: list[str] = ["## ① 3 维错因聚合索引"]
    has_triage = _table_exists(conn, "mistake_triage_tags")
    if has_triage and _table_exists(conn, "notebook_entries"):
        rows = conn.execute(
            """SELECT t.reason_dim, COUNT(*) AS cnt
               FROM mistake_triage_tags t
               WHERE t.user_id = ? AND t.workspace_id = ?
               GROUP BY t.reason_dim""",
            (user_id, workspace_id),
        ).fetchall()
        counts = {str(r[0]): int(r[1]) for r in rows}
        lines.append(f"- 公式定理不熟：{counts.get('formula_theorem_gap', 0)} 题")
        lines.append(f"- 第 k 步思路跑偏：{counts.get('reasoning_derail_step_k', 0)} 题")
        lines.append(f"- 计算粗心：{counts.get('calculation_slip', 0)} 题")
    else:
        lines.append("- 暂未开启 3 维错因快标统计。")

    lines.extend(["", "## ② 近期错题按知识点归档"])
    if _table_exists(conn, "notebook_entries"):
        ne_cols = {
            str(r[1]) for r in conn.execute("PRAGMA table_info(notebook_entries)").fetchall()
        }
        sel_sec = "section_title" if "section_title" in ne_cols else "'' AS section_title"
        sel_kp_name = (
            "knowledge_point_name"
            if "knowledge_point_name" in ne_cols
            else "'' AS knowledge_point_name"
        )
        rows = conn.execute(
            f"""SELECT id, question, knowledge_point_id, material_id, material_title, confidence,
                       {sel_sec}, {sel_kp_name}
                FROM notebook_entries
                WHERE is_correct = 0
                ORDER BY updated_at DESC LIMIT 30"""
        ).fetchall()
        cog_names: dict[str, str] = {}
        if _table_exists(conn, "cognitive_kcs"):
            for cr in conn.execute(
                """SELECT kc_id, display_name FROM cognitive_kcs
                   WHERE user_id = ? AND workspace_id = ?""",
                (user_id, workspace_id),
            ).fetchall():
                cid = str(cr[0] or "").strip()
                cname = str(cr[1] or "").strip()
                if cid and cname:
                    cog_names[cid] = cname
        book_map = _authorized_book_map(allowed_material_ids)
        shown = 0
        for r in rows:
            d = dict(r)
            mid = str(d.get("material_id") or "").strip()
            if allowed_material_ids is not None and mid and mid not in allowed_material_ids:
                continue
            kc = str(d.get("knowledge_point_id") or "").strip()
            m_title = str(d.get("material_title") or "").strip()
            sec_title = str(d.get("section_title") or d.get("knowledge_point_name") or "").strip()

            sid = kc.split(".", 1)[0] if "." in kc else ""
            is_allowlisted = False
            if sid in ALLOWED_SUBJECT_IDS:
                try:
                    validate_page_key(f"subjects/{sid}/{kc}")
                    is_allowlisted = True
                except ValueError:
                    is_allowlisted = False

            if is_allowlisted:
                info = _kc_display_info(kc)
                disp = str(info.get("title") or "").strip()
                if not disp or disp == kc:
                    disp = cog_names.get(kc) or sec_title or kc
                kc_ref = f"[[subjects/{sid}/{kc}|{_safe_wikilink_label(disp)}]]"
                if mid and mid in book_map:
                    b_key, b_title = book_map[mid]
                    kc_ref = f"{kc_ref} · [[{b_key}|{b_title}]]"
            else:
                readable = _readable_non_atlas_kc_label(
                    kc,
                    cog_name=cog_names.get(kc, ""),
                    section_title=sec_title,
                    material_title=m_title,
                )
                if mid and mid in book_map:
                    b_key, b_title = book_map[mid]
                    kc_ref = f"**{_safe_wikilink_label(readable)}** · [[{b_key}|{b_title}]]"
                elif m_title:
                    kc_ref = f"**{_safe_wikilink_label(readable)}**（{_safe_wikilink_label(m_title)}）"
                else:
                    kc_ref = f"**{_safe_wikilink_label(readable)}**"

            q_preview = _truncate_latex_safe(str(d.get("question") or ""), max_len=90)
            lines.append(f"- {kc_ref} · {q_preview}")
            shown += 1
        if shown == 0:
            lines.append("- 暂无错题记录。")
    else:
        lines.append("- 暂无错题记录。")

    lines.extend(
        [
            "",
            "## ③ 衰减防坑卡提醒（只读）",
            "- 进入「今日复习」前，系统会按 FSRS 衰减与高频错因自动提取至多 1 张防坑卡。",
            "",
            "## ④ 说明",
            "- 编辑或浏览错题索引不会改变诚实掌握态或 FSRS 排期。",
        ]
    )
    return "\n".join(lines)


def _render_book_page_body(
    conn: sqlite3.Connection,
    *,
    user_id: str,
    workspace_id: str,
    parsed: Any,
    allowed_material_ids: set[str] | frozenset[str] | None,
) -> tuple[str, str, str]:
    rstore, manifest = _find_material_by_mid8(parsed.material_id_8, allowed_material_ids)
    if manifest is None:
        return (
            f"Book ({parsed.material_id_8})",
            "",
            "## ① 教材目录与切片\n- 教材未找到或当前账号无权限访问。\n\n"
            "## ② 笔记与错题\n- 暂无。\n\n"
            "## ③ 参考直觉\n- 暂无。\n\n"
            "## ④ 诚实掌握态（只读）\n- 只读索引页。",
        )

    m_title = manifest.title or manifest.filename or manifest.material_id
    sections = _book_sections_for_material(rstore, manifest.material_id, m_title, manifest.unit_count)
    if parsed.page_kind == "book_root":
        lines = ["## ① 教材章节导航"]
        for sec in sections:
            anchor_link = _encode_dt_anchor_link(
                page_1based=sec["locator_from"],
                material_id=manifest.material_id,
                workspace_id=workspace_id,
                pdf_sha256=manifest.source_hash,
                fallback_quote=sec["title"],
            )
            safe_sec_title = _safe_wikilink_label(sec["title"])
            p_from = int(sec["locator_from"])
            p_to = int(sec["locator_to"])
            page_range_label = f"p.{p_from}" if p_from == p_to else f"p.{p_from}–{p_to}"
            lines.append(
                f"- [[{sec['page_key']}|{safe_sec_title}]] (`{page_range_label}`) {anchor_link}"
            )
        lines.extend(["", "## ② 教材关联知识点与错题"])
        try:
            links_path = rstore._state_path(manifest.material_id, "kc_links")
            if links_path.is_file():
                for lk in json.loads(links_path.read_text(encoding="utf-8"))[:20]:
                    raw_kid = str(lk.get("atlas_kc_id") or "").strip()
                    p_loc = lk.get("locator_from")
                    sid = raw_kid.split(".", 1)[0] if "." in raw_kid else ""
                    if sid in ALLOWED_SUBJECT_IDS:
                        try:
                            validate_page_key(f"subjects/{sid}/{raw_kid}")
                            info = _kc_display_info(raw_kid)
                            safe_name = _safe_wikilink_label(str(info.get("title") or raw_kid))
                            lines.append(f"- [[subjects/{sid}/{raw_kid}|{safe_name}]] · p.{p_loc}")
                            continue
                        except ValueError:
                            pass
                    if raw_kid:
                        lines.append(f"- {_safe_wikilink_label(raw_kid)} · p.{p_loc}")
        except Exception:
            pass
        lines.extend(
            [
                "",
                "## ③ 阅读提示",
                "- 在阅读器内使用「关联知识点」可直接双向同步本目录页。",
                "",
                "## ④ 诚实掌握态（只读）",
                "- 阅读教材目录不修改掌握账本。",
            ]
        )
        return m_title, manifest.material_id, "\n".join(lines)

    # book_section
    sec_meta = next((s for s in sections if s["section_key"] == parsed.section_key), None)
    sec_title = sec_meta["title"] if sec_meta else parsed.section_key
    loc_from = sec_meta["locator_from"] if sec_meta else 1
    loc_to = sec_meta["locator_to"] if sec_meta else loc_from

    lines = [f"## ① 章节原页精要 ({m_title} · p.{loc_from}-{loc_to})"]
    anchor_link = _encode_dt_anchor_link(
        page_1based=loc_from,
        material_id=manifest.material_id,
        workspace_id=workspace_id,
        pdf_sha256=manifest.source_hash,
        fallback_quote=sec_title,
    )
    lines.append(f"- 定位锚点：{anchor_link}")
    try:
        for ann in rstore.annotations(manifest.material_id):
            if loc_from <= ann.locator <= loc_to:
                q = (ann.quote or "").strip()[:180]
                n = (ann.note or "").strip()[:180]
                if q or n:
                    p_link = _encode_dt_anchor_link(
                        page_1based=ann.locator,
                        material_id=manifest.material_id,
                        workspace_id=workspace_id,
                        pdf_sha256=manifest.source_hash,
                        fallback_quote=q or n,
                    )
                    lines.append(f"- {p_link} > {q}" + (f" — {n}" if n else ""))
    except Exception:
        pass

    lines.extend(["", "## ② 本节错题与外部摘录"])
    if _table_exists(conn, "wiki_external_ingest_items"):
        ing_rows = conn.execute(
            """SELECT source_kind, title, excerpt_markdown FROM wiki_external_ingest_items
               WHERE user_id = ? AND workspace_id = ? AND material_id = ?
               ORDER BY created_at DESC LIMIT 10""",
            (user_id, workspace_id, manifest.material_id),
        ).fetchall()
        for ir in ing_rows:
            lines.append(f"- **[{ir[0]}]** {ir[1] or '摘录'}：{str(ir[2])[:200]}")

    lines.extend(
        [
            "",
            "## ③ 关联知识图谱",
            f"- 返回教材总览：[[books/{parsed.book_dir}/_book|返回教材总览]]",
            "",
            "## ④ 诚实掌握态（只读）",
            "- 阅读章节投影不修改掌握账本或 FSRS 排期。",
        ]
    )
    return f"{m_title} · {sec_title}", manifest.material_id, "\n".join(lines)


def _load_subject_catalog_nodes(subject_id: str) -> list[dict[str, str]]:
    """Lazy-load unit/KC catalog entries for a single allowlisted subject without touching other subjects."""
    out: list[dict[str, str]] = []
    if subject_id in INTL_COURSE_IDS:
        try:
            from deeptutor.learning.atlas.offline_tutor_store import get_international_kcs

            for item in get_international_kcs(subject_id):
                kid = str(item.get("kc_id") or "").strip()
                if not kid:
                    continue
                unit_label = str(
                    item.get("unit_zh") or item.get("unit_en") or item.get("unit_id") or ""
                ).strip()
                kc_title = str(item.get("kc_zh") or item.get("kc_en") or kid).strip()
                out.append(
                    {
                        "atlas_kc_id": kid,
                        "title": kc_title,
                        "unit_label": unit_label,
                    }
                )
        except Exception:
            return []
        return out

    try:
        from deeptutor.learning.atlas.loader import get_atlas_registry

        reg = get_atlas_registry()
        subj_spec = reg.get_subject_or_none(subject_id)
        mod_names: dict[str, str] = {}
        if subj_spec is not None:
            for mod in subj_spec.modules:
                mod_names[str(mod.module_id)] = str(mod.name_zh or mod.module_id)
        for kc in reg.iter_subject_kcs(subject_id):
            unit_label = str(
                mod_names.get(kc.module_id)
                or mod_names.get(kc.unit_id)
                or kc.unit_id
                or kc.module_id
                or ""
            ).strip()
            out.append(
                {
                    "atlas_kc_id": kc.atlas_kc_id,
                    "title": str(kc.name_zh or kc.atlas_kc_id).strip(),
                    "unit_label": unit_label,
                }
            )
    except Exception:
        return []
    return out


def get_wiki_tree(
    conn: sqlite3.Connection,
    *,
    user_id: str | None = None,
    workspace_id: str | None = None,
    allowed_material_ids: set[str] | frozenset[str] | None = None,
    filter_kc_id: str | None = None,
    subject_id: str | None = None,
) -> dict[str, Any]:
    """Return the closed-schema Wiki tree scoped by ``(user_id, workspace_id)`` and material ACLs."""
    ensure_wiki_schema(conn)
    uid, ws = scope_keys(user_id, workspace_id)

    clean_subject_id = str(subject_id).strip() if subject_id is not None else None
    if clean_subject_id == "":
        clean_subject_id = None
    if clean_subject_id is not None and clean_subject_id not in ALLOWED_SUBJECT_IDS:
        raise ValueError(
            f"Subject ID {clean_subject_id!r} is not in the closed STEM/Intl allowlist"
        )

    prev_rf = conn.row_factory
    conn.row_factory = sqlite3.Row
    try:
        existing_pages = [
            dict(r)
            for r in conn.execute(
                """SELECT page_key, page_kind, subject_id, atlas_kc_id, material_id, section_key,
                          title, compiled_rev, lint_status, is_dirty, updated_at
                   FROM wiki_pages
                   WHERE user_id = ? AND workspace_id = ?
                   ORDER BY page_key ASC""",
                (uid, ws),
            ).fetchall()
        ]
        pages_by_subject: dict[str, list[dict[str, Any]]] = {}
        pages_by_key = {p["page_key"]: p for p in existing_pages}
        for p in existing_pages:
            if p["page_kind"] == "subject_kc" and p["subject_id"]:
                if clean_subject_id and p["subject_id"] != clean_subject_id:
                    continue
                if filter_kc_id and p["atlas_kc_id"] != filter_kc_id:
                    continue
                pages_by_subject.setdefault(p["subject_id"], []).append(
                    {
                        "page_key": p["page_key"],
                        "atlas_kc_id": p["atlas_kc_id"],
                        "title": p["title"],
                        "section_key": str(p.get("section_key") or ""),
                        "compiled_rev": int(p["compiled_rev"]),
                        "lint_status": p["lint_status"],
                        "is_dirty": bool(p["is_dirty"]),
                    }
                )

        # Ensure a filtered KC appears in its subject bucket even before first compile
        if filter_kc_id and "." in filter_kc_id:
            sid_guess = filter_kc_id.split(".", 1)[0]
            pk_guess = f"subjects/{sid_guess}/{filter_kc_id}"
            try:
                validate_page_key(pk_guess)
                if pk_guess not in pages_by_key and (
                    clean_subject_id is None or sid_guess == clean_subject_id
                ):
                    info = _kc_display_info(filter_kc_id)
                    pages_by_subject.setdefault(sid_guess, []).append(
                        {
                            "page_key": pk_guess,
                            "atlas_kc_id": filter_kc_id,
                            "title": info["title"],
                            "compiled_rev": 0,
                            "lint_status": "clean",
                            "is_dirty": True,
                        }
                    )
            except ValueError:
                pass

        # On-demand single-subject catalog hydration (never loads other subjects)
        if clean_subject_id is not None:
            existing_for_subj = {
                p["page_key"]: p for p in pages_by_subject.get(clean_subject_id, [])
            }
            hydrated_pages: list[dict[str, Any]] = []
            seen_keys: set[str] = set()
            for entry in _load_subject_catalog_nodes(clean_subject_id):
                kid = entry["atlas_kc_id"]
                if filter_kc_id and kid != filter_kc_id:
                    continue
                pk = f"subjects/{clean_subject_id}/{kid}"
                try:
                    validate_page_key(pk)
                except ValueError:
                    continue
                seen_keys.add(pk)
                existing_node = existing_for_subj.get(pk)
                if existing_node is not None:
                    if not existing_node.get("section_key") and entry["unit_label"]:
                        existing_node["section_key"] = entry["unit_label"]
                    hydrated_pages.append(existing_node)
                else:
                    hydrated_pages.append(
                        {
                            "page_key": pk,
                            "atlas_kc_id": kid,
                            "title": entry["title"],
                            "section_key": entry["unit_label"],
                            "compiled_rev": 0,
                            "lint_status": "clean",
                            "is_dirty": False,
                        }
                    )
            for pk, extra_node in existing_for_subj.items():
                if pk not in seen_keys:
                    hydrated_pages.append(extra_node)
            pages_by_subject[clean_subject_id] = hydrated_pages

        subjects_tree: list[dict[str, Any]] = []
        for sub in _subject_catalog_meta():
            sid = sub["subject_id"]
            if clean_subject_id is not None and sid != clean_subject_id:
                continue
            sub_pages = pages_by_subject.get(sid, [])
            if filter_kc_id and not sub_pages:
                continue
            compiled_cnt = sum(1 for p in sub_pages if int(p.get("compiled_rev") or 0) > 0)
            stale_cnt = sum(1 for p in sub_pages if p.get("is_dirty"))
            atlas_total = int(sub.get("atlas_kc_total") or 0)
            kc_total = max(atlas_total, len(sub_pages))
            sub_out = {k: v for k, v in sub.items() if k != "atlas_kc_total"}
            subjects_tree.append(
                {
                    **sub_out,
                    "kc_count": kc_total,
                    "compiled_count": compiled_cnt,
                    "stale_count": stale_cnt,
                    "pages": sub_pages,
                }
            )

        # Books tree (Fail-Closed by allowed_material_ids; skipped when fetching single subject)
        books_tree: list[dict[str, Any]] = []
        if clean_subject_id is None:
            try:
                from deeptutor.reading.store import ReadingStore

                rstore = ReadingStore()
                for manifest in rstore.list_materials():
                    if (
                        allowed_material_ids is not None
                        and manifest.material_id not in allowed_material_ids
                    ):
                        continue
                    m_title = manifest.title or manifest.filename or manifest.material_id
                    folder = book_folder_slug(m_title, manifest.material_id)
                    root_key = f"books/{folder}/_book"
                    sections = _book_sections_for_material(
                        rstore, manifest.material_id, m_title, manifest.unit_count
                    )
                    sec_rows = []
                    for sec in sections:
                        stored = pages_by_key.get(sec["page_key"])
                        sec_rows.append(
                            {
                                **sec,
                                "compiled_rev": int(stored["compiled_rev"]) if stored else 0,
                                "lint_status": stored["lint_status"] if stored else "clean",
                            }
                        )
                    books_tree.append(
                        {
                            "material_id": manifest.material_id,
                            "title": m_title,
                            "book_page_key": root_key,
                            "unit_count": int(manifest.unit_count),
                            "sections": sec_rows,
                        }
                    )
            except Exception:
                pass

        stale_row = conn.execute(
            "SELECT COUNT(*) FROM wiki_pages WHERE user_id = ? AND workspace_id = ? AND is_dirty = 1",
            (uid, ws),
        ).fetchone()
        lint_row = conn.execute(
            "SELECT COUNT(*) FROM wiki_lint_findings WHERE user_id = ? AND workspace_id = ? AND status = 'open'",
            (uid, ws),
        ).fetchone()
        pending_row = conn.execute(
            "SELECT COUNT(*) FROM wiki_page_revisions WHERE user_id = ? AND workspace_id = ? AND status = 'pending_review'",
            (uid, ws),
        ).fetchone()

        return {
            "subjects": subjects_tree,
            "books": books_tree,
            "special_pages": [
                {"page_key": "index", "title": "Wiki 总览"},
                {"page_key": "errors/index", "title": "错题索引目录"},
                {"page_key": "log", "title": "审计日志"},
            ],
            "stale_count": int(stale_row[0] or 0) if stale_row else 0,
            "open_lint_count": int(lint_row[0] or 0) if lint_row else 0,
            "pending_review_count": int(pending_row[0] or 0) if pending_row else 0,
        }
    finally:
        conn.row_factory = prev_rf


def _load_material_anchors(
    conn: sqlite3.Connection,
    user_id: str,
    material_id: str,
) -> list[dict[str, Any]]:
    if not material_id or not _table_exists(conn, "pdf_precise_anchors"):
        return []
    anchors: list[dict[str, Any]] = []
    for ar in conn.execute(
        """SELECT anchor_id, content_workspace_id, reading_collection_id,
                  material_id, pdf_sha256, page_1based,
                  bbox_x0, bbox_y0, bbox_x1, bbox_y1, bboxes_json,
                  quote_hash, fallback_quote, source_kind
           FROM pdf_precise_anchors
           WHERE user_id = ? AND material_id = ?
           ORDER BY page_1based ASC LIMIT 30""",
        (user_id, material_id),
    ).fetchall():
        d = dict(ar)
        bbox_norm = (
            [
                round(float(d["bbox_x0"]), 6),
                round(float(d["bbox_y0"]), 6),
                round(float(d["bbox_x1"]), 6),
                round(float(d["bbox_y1"]), 6),
            ]
            if (
                d.get("bbox_x0") is not None
                and d.get("bbox_y0") is not None
                and d.get("bbox_x1") is not None
                and d.get("bbox_y1") is not None
            )
            else None
        )
        try:
            raw_bboxes = json.loads(d.get("bboxes_json") or "[]")
            bboxes = raw_bboxes if isinstance(raw_bboxes, list) else []
        except (TypeError, ValueError):
            bboxes = []
        sha_val = str(d.get("pdf_sha256") or "")
        anchors.append(
            {
                "anchor_id": str(d["anchor_id"]),
                "content_workspace_id": normalize_workspace_wire_id(
                    d.get("content_workspace_id")
                ),
                "reading_collection_id": str(d.get("reading_collection_id") or ""),
                "material_id": str(d["material_id"]),
                "sha256": sha_val,
                "pdf_sha256": sha_val,
                "page_1based": int(d["page_1based"]),
                "bbox_x0": d.get("bbox_x0"),
                "bbox_y0": d.get("bbox_y0"),
                "bbox_x1": d.get("bbox_x1"),
                "bbox_y1": d.get("bbox_y1"),
                "bbox_norm": bbox_norm,
                "bboxes": bboxes,
                "quote_hash": str(d.get("quote_hash") or ""),
                "fallback_quote": clamp_fallback_quote(d.get("fallback_quote") or ""),
                "source_kind": str(d.get("source_kind") or "locator_only"),
            }
        )
    return anchors


def compile_page_deterministic(
    conn: sqlite3.Connection,
    page_key: str,
    *,
    user_id: str | None = None,
    workspace_id: str | None = None,
    wiki_root: Path | None = None,
    trigger_kind: str = "manual",
    allowed_material_ids: set[str] | frozenset[str] | None = None,
) -> dict[str, Any]:
    """Track A 0-API deterministic compilation (< 30 ms/page) preserving user fence byte-for-byte."""
    ensure_wiki_schema(conn)
    uid, ws = scope_keys(user_id, workspace_id)
    parsed = validate_page_key(page_key)
    root = _resolve_wiki_root(wiki_root)
    file_path = resolve_wiki_file(root, parsed.page_key)

    prev_rf = conn.row_factory
    conn.row_factory = sqlite3.Row
    try:
        existing_row = conn.execute(
            """SELECT * FROM wiki_pages
               WHERE user_id = ? AND workspace_id = ? AND page_key = ?""",
            (uid, ws, parsed.page_key),
        ).fetchone()

        # Byte-for-byte preservation of user fence from disk first, else DB, else default placeholder.
        disk_user_md: str | None = None
        if file_path.is_file():
            try:
                _, disk_user_md = extract_dual_fences(file_path.read_text(encoding="utf-8"))
            except OSError:
                disk_user_md = None
        if disk_user_md is not None:
            user_section_md = disk_user_md
        elif existing_row is not None:
            user_section_md = str(existing_row["user_section_md"] or "")
        else:
            user_section_md = DEFAULT_USER_PLACEHOLDER
        user_hash = _sha256_hex(user_section_md)

        now = time.time()
        old_rev = int(existing_row["compiled_rev"]) if existing_row is not None else 0
        new_rev = old_rev + 1
        lint_status = str(existing_row["lint_status"]) if existing_row is not None else "clean"
        aliases = (
            json.loads(existing_row["aliases_json"] or "[]")
            if existing_row is not None
            else []
        )
        tags = (
            json.loads(existing_row["tags_json"] or "[]")
            if existing_row is not None
            else ([parsed.subject_id] if parsed.subject_id else [])
        )

        title = parsed.page_key
        material_id = ""
        honest = {
            "kc_id": parsed.atlas_kc_id,
            "epistemic_tier": "unseen",
            "m_live": 0.0,
            "retrievability": 1.0,
            "verified_attempts": 0,
            "total_attempts": 0,
            "fsrs_consecutive_lapses": 0,
        }

        if parsed.page_kind == "subject_kc":
            facts = _collect_subject_kc_layer1_facts(
                conn,
                user_id=uid,
                workspace_id=ws,
                subject_id=parsed.subject_id,
                kc_id=parsed.atlas_kc_id,
                allowed_material_ids=allowed_material_ids,
            )
            title = str(facts["kc_info"]["title"] or parsed.atlas_kc_id)
            honest = facts["honest"]
            compiled_md, _ = _render_subject_kc_body(
                workspace_id=ws, kc_id=parsed.atlas_kc_id, facts=facts
            )
        elif parsed.page_kind == "index":
            title = "个人知识维基"
            compiled_md = _render_index_body(
                conn, user_id=uid, workspace_id=ws, allowed_material_ids=allowed_material_ids
            )
        elif parsed.page_kind == "errors_index":
            title = "错题索引目录"
            compiled_md = _render_errors_index_body(
                conn, user_id=uid, workspace_id=ws, allowed_material_ids=allowed_material_ids
            )
        elif parsed.page_kind == "log":
            title = "审计日志"
            compiled_md = (
                file_path.read_text(encoding="utf-8")
                if file_path.is_file()
                else "# Lucern Personal Wiki Audit Log\n"
            )
        else:
            title, material_id, compiled_md = _render_book_page_body(
                conn,
                user_id=uid,
                workspace_id=ws,
                parsed=parsed,
                allowed_material_ids=allowed_material_ids,
            )

        compiled_hash = _sha256_hex(compiled_md)
        frontmatter = {
            "schema_version": 1,
            "page_key": parsed.page_key,
            "title": title,
            "subject_id": parsed.subject_id,
            "atlas_kc_id": parsed.atlas_kc_id,
            "compiled_rev": new_rev,
            "updated_at": _iso_now(now),
            "mastery_tier_readonly": honest["epistemic_tier"],
            "m_live_readonly": honest["m_live"],
            "retrievability_readonly": honest["retrievability"],
            "verified_attempts_readonly": honest["verified_attempts"],
            "lint_status": lint_status,
            "aliases": aliases,
            "tags": tags,
        }

        if parsed.page_kind != "log":
            full_md = render_wiki_markdown(
                frontmatter=frontmatter,
                compiled_md=compiled_md,
                compiled_hash=compiled_hash,
                user_section_md=user_section_md,
            )
            atomic_write_text(file_path, full_md)
        elif not file_path.is_file():
            atomic_write_text(file_path, compiled_md)

        conn.execute(
            """INSERT INTO wiki_pages (
                   page_key, user_id, workspace_id, page_kind, subject_id, atlas_kc_id,
                   material_id, section_key, title, rel_path, compiled_rev, compiled_hash,
                   user_section_md, user_section_hash, aliases_json, tags_json,
                   lint_status, is_dirty, last_compiled_at, created_at, updated_at
               ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, ?, ?, ?)
               ON CONFLICT(user_id, workspace_id, page_key) DO UPDATE SET
                   title = excluded.title,
                   material_id = CASE WHEN excluded.material_id != '' THEN excluded.material_id ELSE wiki_pages.material_id END,
                   compiled_rev = excluded.compiled_rev,
                   compiled_hash = excluded.compiled_hash,
                   user_section_md = excluded.user_section_md,
                   user_section_hash = excluded.user_section_hash,
                   lint_status = excluded.lint_status,
                   is_dirty = 0,
                   last_compiled_at = excluded.last_compiled_at,
                   updated_at = excluded.updated_at""",
            (
                parsed.page_key,
                uid,
                ws,
                parsed.page_kind,
                parsed.subject_id,
                parsed.atlas_kc_id,
                material_id,
                parsed.section_key,
                title,
                parsed.rel_path,
                new_rev,
                compiled_hash,
                user_section_md,
                user_hash,
                json.dumps(aliases, ensure_ascii=False),
                json.dumps(tags, ensure_ascii=False),
                lint_status,
                now,
                float(existing_row["created_at"]) if existing_row is not None else now,
                now,
            ),
        )

        rev_id = f"wrev_{uuid.uuid4().hex[:16]}"
        conn.execute(
            """INSERT INTO wiki_page_revisions (
                   revision_id, user_id, workspace_id, page_key, base_compiled_rev,
                   author_kind, status, compiled_md, user_section_md, diff_summary,
                   model_id, safety_checked, created_at, decided_at
               ) VALUES (?, ?, ?, ?, ?, 'deterministic', 'applied', ?, ?, ?, '', 1, ?, ?)""",
            (
                rev_id,
                uid,
                ws,
                parsed.page_key,
                old_rev,
                compiled_md,
                user_section_md,
                f"Deterministic compile ({trigger_kind})",
                now,
                now,
            ),
        )
        _prune_old_revisions(conn, user_id=uid, workspace_id=ws, page_key=parsed.page_key)
        conn.execute(
            """UPDATE wiki_compile_outbox
               SET status = 'done', updated_at = ?
               WHERE user_id = ? AND workspace_id = ? AND page_key = ?
                 AND mode = 'deterministic' AND status = 'queued'""",
            (now, uid, ws, parsed.page_key),
        )
        if parsed.page_kind != "log":
            append_wiki_audit_log(
                root,
                f"`compile` **{parsed.page_key}** rev={new_rev} trigger={trigger_kind}",
            )

        revs = [
            dict(r)
            for r in conn.execute(
                """SELECT revision_id, base_compiled_rev, author_kind, status,
                          compiled_md, user_section_md, diff_summary, model_id,
                          safety_checked, created_at, decided_at
                   FROM wiki_page_revisions
                   WHERE user_id = ? AND workspace_id = ? AND page_key = ?
                   ORDER BY created_at DESC LIMIT 20""",
                (uid, ws, parsed.page_key),
            ).fetchall()
        ]
        pending_revs = [r for r in revs if r["status"] == "pending_review"]
        lint_query = (
            """SELECT finding_id, page_key, atlas_kc_id, rule_code, severity,
                      status, summary, payload_json, created_at, updated_at
               FROM wiki_lint_findings
               WHERE user_id = ? AND workspace_id = ? AND status IN ('open', 'acknowledged')
               ORDER BY updated_at DESC LIMIT 50"""
            if parsed.page_kind == "index"
            else """SELECT finding_id, page_key, atlas_kc_id, rule_code, severity,
                      status, summary, payload_json, created_at, updated_at
               FROM wiki_lint_findings
               WHERE user_id = ? AND workspace_id = ? AND page_key = ?
               ORDER BY created_at DESC"""
        )
        lint_params = (uid, ws) if parsed.page_kind == "index" else (uid, ws, parsed.page_key)
        lint_findings = [
            {
                **dict(lf),
                "payload": json.loads(lf["payload_json"] or "{}"),
            }
            for lf in conn.execute(lint_query, lint_params).fetchall()
        ]
        anchors = _load_material_anchors(conn, uid, material_id)

        return {
            "page_key": parsed.page_key,
            "page_kind": parsed.page_kind,
            "rel_path": parsed.rel_path,
            "title": title,
            "subject_id": parsed.subject_id,
            "atlas_kc_id": parsed.atlas_kc_id,
            "material_id": material_id,
            "compiled_rev": new_rev,
            "compiled_hash": compiled_hash,
            "user_section_md": user_section_md,
            "user_section_hash": user_hash,
            "lint_status": lint_status,
            "aliases": aliases,
            "tags": tags,
            "compiled_md": compiled_md,
            "blocks": _split_4_blocks(compiled_md),
            "honest_mastery": honest,
            "anchors": anchors,
            "pending_revisions": pending_revs,
            "revisions": revs,
            "lint_findings": lint_findings,
            "updated_at": now,
        }
    finally:
        conn.row_factory = prev_rf


def get_wiki_page_detail(
    conn: sqlite3.Connection,
    page_key: str,
    *,
    user_id: str | None = None,
    workspace_id: str | None = None,
    wiki_root: Path | None = None,
    allowed_material_ids: set[str] | frozenset[str] | None = None,
) -> dict[str, Any]:
    """Return full page detail, auto-compiling via Track A if unmaterialized or dirty."""
    ensure_wiki_schema(conn)
    uid, ws = scope_keys(user_id, workspace_id)
    parsed = validate_page_key(page_key)
    root = _resolve_wiki_root(wiki_root)
    file_path = resolve_wiki_file(root, parsed.page_key)

    prev_rf = conn.row_factory
    conn.row_factory = sqlite3.Row
    try:
        row = conn.execute(
            """SELECT * FROM wiki_pages
               WHERE user_id = ? AND workspace_id = ? AND page_key = ?""",
            (uid, ws, parsed.page_key),
        ).fetchone()
        if row is None or int(row["is_dirty"] or 0) == 1 or not file_path.is_file():
            return compile_page_deterministic(
                conn,
                parsed.page_key,
                user_id=uid,
                workspace_id=ws,
                wiki_root=root,
                trigger_kind="manual",
                allowed_material_ids=allowed_material_ids,
            )

        raw_disk = file_path.read_text(encoding="utf-8")
        compiled_inner, user_inner = extract_dual_fences(raw_disk)
        compiled_md = compiled_inner if compiled_inner is not None else raw_disk
        is_legacy_book_root = parsed.page_kind == "book_root" and "](books/" in compiled_md
        if (
            parsed.page_kind == "index"
            and _is_legacy_index_page(str(row["title"] or ""), compiled_md)
        ) or is_legacy_book_root:
            return compile_page_deterministic(
                conn,
                parsed.page_key,
                user_id=uid,
                workspace_id=ws,
                wiki_root=root,
                trigger_kind="manual",
                allowed_material_ids=allowed_material_ids,
            )
        user_section_md = (
            user_inner if user_inner is not None else str(row["user_section_md"] or "")
        )
        user_hash = _sha256_hex(user_section_md)

        honest = _read_kc_honest_state(
            conn, user_id=uid, workspace_id=ws, kc_id=str(row["atlas_kc_id"] or "")
        )
        revs = [
            dict(r)
            for r in conn.execute(
                """SELECT revision_id, base_compiled_rev, author_kind, status,
                          compiled_md, user_section_md, diff_summary, model_id,
                          safety_checked, created_at, decided_at
                   FROM wiki_page_revisions
                   WHERE user_id = ? AND workspace_id = ? AND page_key = ?
                   ORDER BY created_at DESC LIMIT 20""",
                (uid, ws, parsed.page_key),
            ).fetchall()
        ]
        pending_revs = [r for r in revs if r["status"] == "pending_review"]
        lint_query = (
            """SELECT finding_id, page_key, atlas_kc_id, rule_code, severity,
                      status, summary, payload_json, created_at, updated_at
               FROM wiki_lint_findings
               WHERE user_id = ? AND workspace_id = ? AND status IN ('open', 'acknowledged')
               ORDER BY updated_at DESC LIMIT 50"""
            if parsed.page_kind == "index"
            else """SELECT finding_id, page_key, atlas_kc_id, rule_code, severity,
                      status, summary, payload_json, created_at, updated_at
               FROM wiki_lint_findings
               WHERE user_id = ? AND workspace_id = ? AND page_key = ?
               ORDER BY created_at DESC"""
        )
        lint_params = (uid, ws) if parsed.page_kind == "index" else (uid, ws, parsed.page_key)
        lint_findings = [
            {
                **dict(lf),
                "payload": json.loads(lf["payload_json"] or "{}"),
            }
            for lf in conn.execute(lint_query, lint_params).fetchall()
        ]

        mat_id = str(row["material_id"] or "")
        anchors = _load_material_anchors(conn, uid, mat_id)

        return {
            "page_key": parsed.page_key,
            "page_kind": parsed.page_kind,
            "rel_path": parsed.rel_path,
            "title": str(row["title"]),
            "subject_id": str(row["subject_id"] or ""),
            "atlas_kc_id": str(row["atlas_kc_id"] or ""),
            "material_id": mat_id,
            "compiled_rev": int(row["compiled_rev"]),
            "compiled_hash": str(row["compiled_hash"] or ""),
            "user_section_md": user_section_md,
            "user_section_hash": user_hash,
            "lint_status": str(row["lint_status"] or "clean"),
            "aliases": json.loads(row["aliases_json"] or "[]"),
            "tags": json.loads(row["tags_json"] or "[]"),
            "compiled_md": compiled_md,
            "blocks": _split_4_blocks(compiled_md),
            "honest_mastery": honest,
            "anchors": anchors,
            "pending_revisions": pending_revs,
            "revisions": revs,
            "lint_findings": lint_findings,
            "updated_at": float(row["updated_at"] or 0.0),
        }
    finally:
        conn.row_factory = prev_rf


def edit_user_section(
    conn: sqlite3.Connection,
    page_key: str,
    *,
    markdown: str,
    expected_user_hash: str,
    user_id: str | None = None,
    workspace_id: str | None = None,
    wiki_root: Path | None = None,
    allowed_material_ids: set[str] | frozenset[str] | None = None,
) -> dict[str, Any]:
    """Update only ``<!-- lucern:user -->`` with optimistic hash locking."""
    ensure_wiki_schema(conn)
    uid, ws = scope_keys(user_id, workspace_id)
    parsed = validate_page_key(page_key)
    if parsed.page_kind == "log":
        raise ValueError("Audit log page does not support user-section edits")
    root = _resolve_wiki_root(wiki_root)
    file_path = resolve_wiki_file(root, parsed.page_key)

    detail = get_wiki_page_detail(
        conn,
        parsed.page_key,
        user_id=uid,
        workspace_id=ws,
        wiki_root=root,
        allowed_material_ids=allowed_material_ids,
    )
    actual_hash = detail["user_section_hash"]
    if expected_user_hash != actual_hash:
        raise WikiHashConflictError(parsed.page_key, expected_user_hash, actual_hash)

    san = scan_wiki_prompt_injection(markdown, workspace_id=ws)
    new_user_md = san.clean_text
    new_user_hash = _sha256_hex(new_user_md)
    now = time.time()

    honest = detail["honest_mastery"]
    frontmatter = {
        "schema_version": 1,
        "page_key": parsed.page_key,
        "title": detail["title"],
        "subject_id": detail["subject_id"],
        "atlas_kc_id": detail["atlas_kc_id"],
        "compiled_rev": detail["compiled_rev"],
        "updated_at": _iso_now(now),
        "mastery_tier_readonly": honest["epistemic_tier"],
        "m_live_readonly": honest["m_live"],
        "retrievability_readonly": honest["retrievability"],
        "verified_attempts_readonly": honest["verified_attempts"],
        "lint_status": detail["lint_status"],
        "aliases": detail["aliases"],
        "tags": detail["tags"],
    }
    full_md = render_wiki_markdown(
        frontmatter=frontmatter,
        compiled_md=detail["compiled_md"],
        compiled_hash=detail["compiled_hash"],
        user_section_md=new_user_md,
    )
    atomic_write_text(file_path, full_md)

    conn.execute(
        """UPDATE wiki_pages
           SET user_section_md = ?, user_section_hash = ?, updated_at = ?
           WHERE user_id = ? AND workspace_id = ? AND page_key = ?""",
        (new_user_md, new_user_hash, now, uid, ws, parsed.page_key),
    )
    conn.execute(
        """INSERT INTO wiki_page_revisions (
               revision_id, user_id, workspace_id, page_key, base_compiled_rev,
               author_kind, status, compiled_md, user_section_md, diff_summary,
               model_id, safety_checked, created_at, decided_at
           ) VALUES (?, ?, ?, ?, ?, 'user_edit', 'applied', ?, ?, 'User section updated', '', 1, ?, ?)""",
        (
            f"wrev_{uuid.uuid4().hex[:16]}",
            uid,
            ws,
            parsed.page_key,
            detail["compiled_rev"],
            detail["compiled_md"],
            new_user_md,
            now,
            now,
        ),
    )
    _prune_old_revisions(conn, user_id=uid, workspace_id=ws, page_key=parsed.page_key)
    append_wiki_audit_log(root, f"`user_edit` **{parsed.page_key}**")

    return get_wiki_page_detail(
        conn,
        parsed.page_key,
        user_id=uid,
        workspace_id=ws,
        wiki_root=root,
        allowed_material_ids=allowed_material_ids,
    )


def _validate_llm_refine_gates(
    candidate_md: str,
    *,
    allowed_pages: set[int],
    workspace_id: str,
) -> tuple[bool, list[str]]:
    """Enforce the 3 Track B safety gates: [p.N] zero-fabrication, LaTeX balance, 0 injection."""
    reasons: list[str] = []

    cited_pages = {int(m.group(1)) for m in _PAGE_CITE_RE.finditer(candidate_md)}
    if cited_pages and not cited_pages.issubset(allowed_pages):
        reasons.append("fabricated_page_citation")

    latex_ok, latex_reason = check_latex_delimiters_balanced(candidate_md)
    if not latex_ok:
        reasons.append(latex_reason)

    san = scan_wiki_prompt_injection(candidate_md, workspace_id=workspace_id)
    if san.injection_detected:
        reasons.append("prompt_injection_detected")

    return len(reasons) == 0, reasons


def _execute_llm_refine_worker(
    *,
    db_path: Path,
    wiki_root: Path,
    user_id: str,
    workspace_id: str,
) -> None:
    """Single-thread Track B worker (batch cap <= 2, max_tokens <= 1200, Layer 1 only)."""
    from deeptutor.runtime.resource_guard import CRITICAL, get_resource_guard
    from deeptutor.services.llm import complete
    from deeptutor.services.model_selection.tasks import TaskKind, task_llm_scope

    guard = get_resource_guard()
    if guard.level == CRITICAL or guard.diagnostics_summary().get("background_paused"):
        return

    with open_wiki_db(db_path) as conn:
        jobs = [
            dict(r)
            for r in conn.execute(
                """SELECT job_id, page_key FROM wiki_compile_outbox
                   WHERE user_id = ? AND workspace_id = ? AND mode = 'llm_refine' AND status = 'queued'
                   ORDER BY priority DESC, created_at ASC LIMIT ?""",
                (user_id, workspace_id, MAX_LLM_REFINE_BATCH),
            ).fetchall()
        ]
        if not jobs:
            return
        now = time.time()
        for job in jobs:
            conn.execute(
                "UPDATE wiki_compile_outbox SET status = 'running', attempts = attempts + 1, updated_at = ? WHERE job_id = ?",
                (now, job["job_id"]),
            )

    for job in jobs:
        job_id = str(job["job_id"])
        page_key = str(job["page_key"])
        try:
            parsed = validate_page_key(page_key)
            with open_wiki_db(db_path) as conn:
                page_row = conn.execute(
                    """SELECT compiled_rev, user_section_md FROM wiki_pages
                       WHERE user_id = ? AND workspace_id = ? AND page_key = ?""",
                    (user_id, workspace_id, page_key),
                ).fetchone()
                base_rev = int(page_row["compiled_rev"]) if page_row else 0
                user_snap = str(page_row["user_section_md"] or "") if page_row else ""

                # Anti-hallucination rule: read ONLY Layer 1 raw facts + user-section snapshot!
                if parsed.page_kind == "subject_kc":
                    facts = _collect_subject_kc_layer1_facts(
                        conn,
                        user_id=user_id,
                        workspace_id=workspace_id,
                        subject_id=parsed.subject_id,
                        kc_id=parsed.atlas_kc_id,
                        allowed_material_ids=None,
                    )
                    raw_compiled_md, _ = _render_subject_kc_body(
                        workspace_id=workspace_id,
                        kc_id=parsed.atlas_kc_id,
                        facts=facts,
                    )
                    allowed_pages = set(facts["allowed_pages"])
                else:
                    raw_compiled_md = ""
                    allowed_pages = set()

            if not raw_compiled_md:
                with open_wiki_db(db_path) as conn:
                    conn.execute(
                        "UPDATE wiki_compile_outbox SET status = 'skipped', last_error = 'no_layer1_context', updated_at = ? WHERE job_id = ?",
                        (time.time(), job_id),
                    )
                continue

            prompt = (
                "请基于以下第一层原始事实与用户自检笔记，提炼精简清晰的 4 块学习维基正文（保持 Markdown 与 KaTeX 语法，"
                "严禁捏造未出现的 [p.N] 页码引用，严禁更改或虚构掌握状态数值）：\n\n"
                f"=== Layer 1 原始事实 ===\n{raw_compiled_md[:3600]}\n\n"
                f"=== 用户笔记快照 ===\n{user_snap[:1200]}\n"
            )
            with task_llm_scope(TaskKind.WIKI_REFINE) as scoped_cfg:
                model_id = str(getattr(scoped_cfg, "model", "") or "task_default")
                refined_md = asyncio.run(
                    complete(
                        prompt,
                        system_prompt="你是严谨的 STEM 个人学习维基编辑助手。仅整理事实，不编造引用页码。",
                        max_tokens=MAX_LLM_REFINE_TOKENS,
                    )
                )

            ok, reasons = _validate_llm_refine_gates(
                refined_md, allowed_pages=allowed_pages, workspace_id=workspace_id
            )
            now_done = time.time()
            with open_wiki_db(db_path) as conn:
                if ok and refined_md.strip():
                    conn.execute(
                        """INSERT INTO wiki_page_revisions (
                               revision_id, user_id, workspace_id, page_key, base_compiled_rev,
                               author_kind, status, compiled_md, user_section_md, diff_summary,
                               model_id, safety_checked, created_at, decided_at
                           ) VALUES (?, ?, ?, ?, ?, 'llm_refine', 'pending_review', ?, ?, ?, ?, 1, ?, NULL)""",
                        (
                            f"wrev_{uuid.uuid4().hex[:16]}",
                            user_id,
                            workspace_id,
                            page_key,
                            base_rev,
                            refined_md.strip(),
                            user_snap,
                            "Track B LLM refine proposal (pending review)",
                            model_id,
                            now_done,
                        ),
                    )
                    conn.execute(
                        "UPDATE wiki_compile_outbox SET status = 'done', updated_at = ? WHERE job_id = ?",
                        (now_done, job_id),
                    )
                    append_wiki_audit_log(wiki_root, f"`llm_refine` **{page_key}** staged pending_review")
                else:
                    conn.execute(
                        "UPDATE wiki_compile_outbox SET status = 'failed', last_error = ?, updated_at = ? WHERE job_id = ?",
                        (",".join(reasons) or "empty_output", now_done, job_id),
                    )
        except Exception as exc:
            logger.debug("Wiki Track B refine failed for %s: %s", page_key, exc)
            try:
                with open_wiki_db(db_path) as conn:
                    conn.execute(
                        "UPDATE wiki_compile_outbox SET status = 'failed', last_error = ?, updated_at = ? WHERE job_id = ?",
                        (str(exc)[:240], time.time(), job_id),
                    )
            except Exception:
                pass


def schedule_llm_refine(
    conn: sqlite3.Connection,
    page_key: str,
    *,
    user_id: str | None = None,
    workspace_id: str | None = None,
    wiki_root: Path | None = None,
    run_async: bool = True,
) -> dict[str, Any]:
    """Queue optional Track B LLM refinement (single-thread pool + copy_context + resource_guard)."""
    from deeptutor.runtime.resource_guard import CRITICAL, get_resource_guard

    ensure_wiki_schema(conn)
    uid, ws = scope_keys(user_id, workspace_id)
    parsed = validate_page_key(page_key)
    root = _resolve_wiki_root(wiki_root)

    guard = get_resource_guard()
    now = time.time()
    job_id = f"wjob_{uuid.uuid4().hex[:16]}"
    if guard.level == CRITICAL or guard.diagnostics_summary().get("background_paused"):
        conn.execute(
            """INSERT INTO wiki_compile_outbox (
                   job_id, user_id, workspace_id, page_key, mode, trigger_kind,
                   priority, status, attempts, last_error, created_at, updated_at
               ) VALUES (?, ?, ?, ?, 'llm_refine', 'manual', 40, 'skipped', 0, 'resource_guard_paused', ?, ?)""",
            (job_id, uid, ws, parsed.page_key, now, now),
        )
        return {
            "job_id": job_id,
            "page_key": parsed.page_key,
            "mode": "llm_refine",
            "status": "skipped",
            "reason": "resource_guard_paused",
        }

    conn.execute(
        """INSERT INTO wiki_compile_outbox (
               job_id, user_id, workspace_id, page_key, mode, trigger_kind,
               priority, status, attempts, last_error, created_at, updated_at
           ) VALUES (?, ?, ?, ?, 'llm_refine', 'manual', 40, 'queued', 0, '', ?, ?)""",
        (job_id, uid, ws, parsed.page_key, now, now),
    )

    if run_async:
        db_row = conn.execute("PRAGMA database_list").fetchone()
        db_file = str(db_row[2]) if db_row and len(db_row) >= 3 and db_row[2] else ""
        target_db = Path(db_file) if db_file else default_wiki_db_path()
        ctx = copy_context()
        fut: Future[None] = _REFINE_POOL.submit(
            ctx.run,
            _execute_llm_refine_worker,
            db_path=target_db,
            wiki_root=root,
            user_id=uid,
            workspace_id=ws,
        )
        del fut

    return {
        "job_id": job_id,
        "page_key": parsed.page_key,
        "mode": "llm_refine",
        "status": "queued",
        "max_tokens": MAX_LLM_REFINE_TOKENS,
    }


def decide_revision(
    conn: sqlite3.Connection,
    revision_id: str,
    *,
    action: str,
    user_id: str | None = None,
    workspace_id: str | None = None,
    wiki_root: Path | None = None,
) -> dict[str, Any]:
    """Approve, reject, or rollback a ``wiki_page_revisions`` entry atomically."""
    ensure_wiki_schema(conn)
    uid, ws = scope_keys(user_id, workspace_id)
    clean_action = str(action or "").strip().lower()
    if clean_action not in {"approve", "reject", "rollback"}:
        raise ValueError(f"Invalid revision decision action: {action!r}")

    root = _resolve_wiki_root(wiki_root)
    prev_rf = conn.row_factory
    conn.row_factory = sqlite3.Row
    try:
        rev = conn.execute(
            """SELECT * FROM wiki_page_revisions
               WHERE revision_id = ? AND user_id = ? AND workspace_id = ?""",
            (str(revision_id or "").strip(), uid, ws),
        ).fetchone()
        if rev is None:
            raise KeyError(f"Revision not found: {revision_id!r}")

        page_key = str(rev["page_key"])
        parsed = validate_page_key(page_key)
        file_path = resolve_wiki_file(root, page_key)
        now = time.time()

        if clean_action == "reject":
            conn.execute(
                "UPDATE wiki_page_revisions SET status = 'rejected', decided_at = ? WHERE revision_id = ?",
                (now, rev["revision_id"]),
            )
            append_wiki_audit_log(root, f"`reject_revision` **{page_key}** rev={rev['revision_id']}")
            return {
                "revision_id": str(rev["revision_id"]),
                "page_key": page_key,
                "action": "reject",
                "status": "rejected",
                "compiled_rev": int(rev["base_compiled_rev"] or 0),
            }

        page_row = conn.execute(
            "SELECT * FROM wiki_pages WHERE user_id = ? AND workspace_id = ? AND page_key = ?",
            (uid, ws, page_key),
        ).fetchone()
        old_rev = int(page_row["compiled_rev"]) if page_row is not None else 0
        new_rev = old_rev + 1
        user_md = (
            str(page_row["user_section_md"] or "")
            if page_row is not None
            else str(rev["user_section_md"] or DEFAULT_USER_PLACEHOLDER)
        )
        compiled_md = str(rev["compiled_md"] or "")
        compiled_hash = _sha256_hex(compiled_md)
        honest = _read_kc_honest_state(conn, user_id=uid, workspace_id=ws, kc_id=parsed.atlas_kc_id)

        frontmatter = {
            "schema_version": 1,
            "page_key": page_key,
            "title": str(page_row["title"]) if page_row else page_key,
            "subject_id": parsed.subject_id,
            "atlas_kc_id": parsed.atlas_kc_id,
            "compiled_rev": new_rev,
            "updated_at": _iso_now(now),
            "mastery_tier_readonly": honest["epistemic_tier"],
            "m_live_readonly": honest["m_live"],
            "retrievability_readonly": honest["retrievability"],
            "verified_attempts_readonly": honest["verified_attempts"],
            "lint_status": str(page_row["lint_status"]) if page_row else "clean",
            "aliases": json.loads(page_row["aliases_json"] or "[]") if page_row else [],
            "tags": json.loads(page_row["tags_json"] or "[]") if page_row else [],
        }
        full_md = render_wiki_markdown(
            frontmatter=frontmatter,
            compiled_md=compiled_md,
            compiled_hash=compiled_hash,
            user_section_md=user_md,
        )
        atomic_write_text(file_path, full_md)

        conn.execute(
            """UPDATE wiki_pages
               SET compiled_rev = ?, compiled_hash = ?, is_dirty = 0, updated_at = ?
               WHERE user_id = ? AND workspace_id = ? AND page_key = ?""",
            (new_rev, compiled_hash, now, uid, ws, page_key),
        )
        if clean_action == "approve":
            conn.execute(
                """UPDATE wiki_page_revisions
                   SET status = 'superseded'
                   WHERE user_id = ? AND workspace_id = ? AND page_key = ? AND status = 'applied'""",
                (uid, ws, page_key),
            )
            conn.execute(
                "UPDATE wiki_page_revisions SET status = 'applied', decided_at = ? WHERE revision_id = ?",
                (now, rev["revision_id"]),
            )
            final_status = "applied"
            final_rev_id = str(rev["revision_id"])
        else:
            conn.execute(
                """UPDATE wiki_page_revisions
                   SET status = 'superseded'
                   WHERE user_id = ? AND workspace_id = ? AND page_key = ? AND status = 'applied'""",
                (uid, ws, page_key),
            )
            final_rev_id = f"wrev_{uuid.uuid4().hex[:16]}"
            conn.execute(
                """INSERT INTO wiki_page_revisions (
                       revision_id, user_id, workspace_id, page_key, base_compiled_rev,
                       author_kind, status, compiled_md, user_section_md, diff_summary,
                       model_id, safety_checked, created_at, decided_at
                   ) VALUES (?, ?, ?, ?, ?, 'rollback', 'applied', ?, ?, ?, '', 1, ?, ?)""",
                (
                    final_rev_id,
                    uid,
                    ws,
                    page_key,
                    old_rev,
                    compiled_md,
                    user_md,
                    f"Rollback to {rev['revision_id']}",
                    now,
                    now,
                ),
            )
            final_status = "applied"

        append_wiki_audit_log(root, f"`{clean_action}` **{page_key}** rev={new_rev}")
        return {
            "revision_id": final_rev_id,
            "page_key": page_key,
            "action": clean_action,
            "status": final_status,
            "compiled_rev": new_rev,
        }
    finally:
        conn.row_factory = prev_rf


def import_legacy_notes(
    conn: sqlite3.Connection,
    *,
    source: str = "all",
    user_id: str | None = None,
    workspace_id: str | None = None,
    allowed_material_ids: set[str] | frozenset[str] | None = None,
    wiki_root: Path | None = None,
    notebook_ids: Sequence[str] | None = None,
    doc_ids: Sequence[str] | None = None,
) -> dict[str, Any]:
    """Strictly read-only import of ``workspace/notebook/*.json`` and ``co-writer`` manifests."""
    ensure_wiki_schema(conn)
    uid, ws = scope_keys(user_id, workspace_id)
    clean_src = str(source or "all").strip().lower()
    if clean_src not in {"all", "notebook", "co_writer"}:
        raise ValueError(f"Unsupported legacy import source: {source!r}")

    nb_filter = (
        {str(x).strip() for x in notebook_ids if str(x).strip()}
        if notebook_ids
        else None
    )
    doc_filter = (
        {str(x).strip() for x in doc_ids if str(x).strip()}
        if doc_ids
        else None
    )

    from deeptutor.services.path_service import get_path_service

    root = _resolve_wiki_root(wiki_root)
    ps = get_path_service()
    imported = 0
    deduplicated = 0
    skipped = 0
    touched_keys: list[str] = []

    if clean_src in {"all", "notebook"}:
        nb_dir = ps.get_notebook_dir()
        if nb_dir.is_dir():
            for nb_file in sorted(nb_dir.glob("*.json")):
                if nb_file.name == "notebooks_index.json":
                    continue
                try:
                    nb = json.loads(nb_file.read_text(encoding="utf-8"))
                except (OSError, ValueError):
                    skipped += 1
                    continue
                if not isinstance(nb, dict):
                    continue
                nb_id = str(nb.get("id") or nb_file.stem)
                if nb_filter is not None and nb_id not in nb_filter and nb_file.stem not in nb_filter:
                    continue
                for rec in nb.get("records") or ():
                    if not isinstance(rec, dict):
                        continue
                    meta = rec.get("metadata") if isinstance(rec.get("metadata"), dict) else {}
                    mid = str(meta.get("material_id") or "")
                    if allowed_material_ids is not None and mid and mid not in allowed_material_ids:
                        skipped += 1
                        continue
                    kc_id = str(meta.get("atlas_kc_id") or meta.get("knowledge_point_id") or "")
                    body = str(rec.get("summary") or rec.get("output") or "").strip()
                    if not body:
                        skipped += 1
                        continue
                    rec_id = str(rec.get("id") or hashlib.sha256(body.encode("utf-8")).hexdigest()[:12])
                    receipt = ingest_external_clip(
                        conn,
                        {
                            "source_kind": "notebook_clip",
                            "idempotency_key": f"nb:{nb_id}:{rec_id}",
                            "target_kc_id": kc_id,
                            "material_id": mid,
                            "title": str(rec.get("title") or nb.get("name") or "Notebook Clip"),
                            "excerpt_markdown": body[:4000],
                            "metadata": {"notebook_id": nb_id, "record_id": rec_id},
                        },
                        user_id=uid,
                        workspace_id=ws,
                        wiki_root=root,
                    )
                    if receipt["deduplicated"]:
                        deduplicated += 1
                    else:
                        imported += 1
                    if receipt["target_page_key"] not in touched_keys:
                        touched_keys.append(receipt["target_page_key"])

    if clean_src in {"all", "co_writer"}:
        docs_dir = ps.get_co_writer_docs_dir()
        if docs_dir.is_dir():
            from deeptutor.notes.doc_store import _document_material_ids, CoWriterDocument

            for manifest_path in sorted(docs_dir.glob("doc_*/manifest.json")):
                try:
                    raw = json.loads(manifest_path.read_text(encoding="utf-8"))
                    doc = CoWriterDocument.model_validate(raw)
                except Exception:
                    skipped += 1
                    continue
                if doc_filter is not None and doc.id not in doc_filter:
                    continue
                doc_mids = _document_material_ids(doc)
                if allowed_material_ids is not None and not doc_mids.issubset(allowed_material_ids):
                    skipped += 1
                    continue
                body = str(doc.content or "").strip()
                if not body:
                    skipped += 1
                    continue
                first_mid = next(iter(sorted(doc_mids)), "")
                receipt = ingest_external_clip(
                    conn,
                    {
                        "source_kind": "co_writer_import",
                        "idempotency_key": f"cowriter:{doc.id}:r{doc.revision}",
                        "material_id": first_mid,
                        "title": doc.title or f"Co-Writer {doc.id}",
                        "excerpt_markdown": body[:6000],
                        "metadata": {"doc_id": doc.id, "revision": doc.revision},
                    },
                    user_id=uid,
                    workspace_id=ws,
                    wiki_root=root,
                )
                if receipt["deduplicated"]:
                    deduplicated += 1
                else:
                    imported += 1
                if receipt["target_page_key"] not in touched_keys:
                    touched_keys.append(receipt["target_page_key"])

    for pk in touched_keys:
        compile_page_deterministic(
            conn,
            pk,
            user_id=uid,
            workspace_id=ws,
            wiki_root=root,
            trigger_kind="external_ingest",
            allowed_material_ids=allowed_material_ids,
        )

    return {
        "source": clean_src,
        "imported_count": imported,
        "deduplicated_count": deduplicated,
        "skipped_count": skipped,
        "target_page_keys": touched_keys,
        "mutates_verified_mastered": False,
        "mutates_fsrs": False,
    }


__all__ = [
    "DEFAULT_USER_PLACEHOLDER",
    "USER_END_MARKER",
    "USER_START_MARKER",
    "WikiHashConflictError",
    "append_wiki_audit_log",
    "compile_page_deterministic",
    "decide_revision",
    "edit_user_section",
    "extract_dual_fences",
    "get_wiki_page_detail",
    "get_wiki_tree",
    "import_legacy_notes",
    "render_wiki_markdown",
    "schedule_llm_refine",
]
