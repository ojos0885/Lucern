"""Five structured learning sources for AudioOverview 2.0 (including L1-A video bridge).

Sources supported:
1. ``kb``: Knowledge-base RAG retrieval with bilingual query preservation.
2. ``note``: Co-Writer Markdown note split cleanly by heading sections (N1..Nk), zero blind truncation.
3. ``reading_range``: Textbook/paper page range via ``ReadingStore.read_units`` + ``outline()``.
4. ``fsrs_review``: Strictly read-only ``load_export_rows`` (mistakes / due / cram) + 0-Token exam drill.
5. ``video_lecture``: Compatible with L1-A unlimited SQLite ``media_transcript_cues``
   (``transcript_store.py``), board keyframes (``video_keyframes.py``), lecture sidecar state,
   and legacy Reading ``subtitle-review.json`` (D-L1-5).
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass
import json
from pathlib import Path
import re
from typing import Any

from deeptutor.capabilities.audio_overview.request_config import AudioOverviewRequestConfig

_MAX_QUERY_CHARS = 1_000
_MAX_SNIPPET_CHARS = 2_000
_MAX_CONTEXT_CHARS = 32_000
_SOURCE_FIELDS = ("sources", "citations", "search_results", "documents")
_TITLE_FIELDS = ("title", "source", "filename", "file_name", "document", "document_name", "path")
_LOCATOR_FIELDS = ("locator", "page", "page_number", "section", "url", "source_url")
_SNIPPET_FIELDS = ("snippet", "content", "text", "preview", "excerpt")

RagSearchFunc = Callable[..., Awaitable[dict[str, Any]]]


@dataclass(frozen=True, slots=True)
class SourceCitation:
    source_id: str
    title: str
    locator: str
    snippet: str
    material_id: str = ""
    workspace_id: str = ""
    page_or_timestamp: str = ""
    locator_href: str = ""
    quote: str = ""
    entry_id: int | None = None

    def reference_dict(self) -> dict[str, str]:
        base = {
            "source_id": self.source_id,
            "title": self.title,
            "locator": self.locator,
        }
        if self.material_id:
            base["material_id"] = self.material_id
        if self.workspace_id:
            base["workspace_id"] = self.workspace_id
        if self.page_or_timestamp:
            base["page_or_timestamp"] = self.page_or_timestamp
        if self.locator_href:
            base["locator_href"] = self.locator_href
        return base

    def manifest_dict(self) -> dict[str, Any]:
        return {
            "source_id": self.source_id,
            "material_id": self.material_id or None,
            "workspace_id": self.workspace_id or None,
            "title": self.title,
            "page_or_timestamp": self.page_or_timestamp or self.locator or "",
            "locator_href": self.locator_href or self.locator or "",
            "quote": self.quote or self.snippet[:280],
        }


@dataclass(frozen=True, slots=True)
class RetrievedContext:
    answer: str
    citations: list[SourceCitation]
    source_kind: str = "kb"
    raw_rows: tuple[dict[str, Any], ...] = ()

    @property
    def citation_ids(self) -> set[str]:
        return {citation.source_id for citation in self.citations}


def _first_text(row: Mapping[str, Any], fields: tuple[str, ...]) -> str:
    for field in fields:
        value = row.get(field)
        if value is None:
            continue
        text = str(value).strip()
        if text:
            return text
    return ""


def _citation_title(row: Mapping[str, Any], fallback: str) -> str:
    title = _first_text(row, _TITLE_FIELDS)
    if title and ("/" in title or "\\" in title) and not title.startswith("http"):
        title = Path(title).name
    return title[:200] or fallback


def _source_rows(result: Mapping[str, Any]) -> list[Mapping[str, Any]]:
    for field in _SOURCE_FIELDS:
        value = result.get(field)
        if not isinstance(value, list):
            continue
        rows = [row for row in value if isinstance(row, Mapping)]
        if rows:
            return rows
    return []


def normalize_rag_result(result: Mapping[str, Any], *, error_cls: type[Exception] = ValueError) -> RetrievedContext:
    if result.get("error_type") or result.get("needs_reindex"):
        reason = str(
            result.get("answer") or result.get("content") or "the knowledge base is not searchable"
        )
        raise error_cls(f"RAG retrieval failed: {reason[:500]}")

    citations: list[SourceCitation] = []
    for index, row in enumerate(_source_rows(result), start=1):
        source_id = f"S{index}"
        snippet = _first_text(row, _SNIPPET_FIELDS)[:_MAX_SNIPPET_CHARS]
        locator = _first_text(row, _LOCATOR_FIELDS)[:200]
        mat_id = str(row.get("material_id") or "").strip()
        ws_id = str(row.get("workspace_id") or "").strip()
        page_label = f"p.{locator}" if locator.isdigit() else locator
        href = (
            f"/learning/reading/{ws_id}?material={mat_id}&unit={locator}"
            if (ws_id and mat_id and locator.isdigit())
            else ""
        )
        citations.append(
            SourceCitation(
                source_id=source_id,
                title=_citation_title(row, source_id),
                locator=locator,
                snippet=snippet,
                material_id=mat_id,
                workspace_id=ws_id,
                page_or_timestamp=page_label,
                locator_href=href,
            )
        )

    answer = str(result.get("answer") or result.get("content") or "").strip()
    if not answer and not citations:
        raise error_cls("The knowledge base returned no usable content.")
    return RetrievedContext(answer=answer[:_MAX_CONTEXT_CHARS], citations=citations, source_kind="kb")


def split_note_by_headings(
    *,
    note_id: str,
    title: str,
    content: str,
    max_sections: int = 24,
) -> RetrievedContext:
    """Split a Markdown Co-Writer note cleanly by headings into ``N1..Nk`` grounded sections."""
    lines = (content or "").splitlines()
    sections: list[tuple[str, str]] = []
    cur_heading = title or "Overview"
    buf: list[str] = []
    heading_re = re.compile(r"^\s{0,3}(#{1,6})\s+(.+)$")

    for line in lines:
        m = heading_re.match(line)
        if m:
            body = "\n".join(buf).strip()
            if body:
                sections.append((cur_heading, body))
            cur_heading = m.group(2).strip()[:120]
            buf = []
        else:
            buf.append(line)
    tail = "\n".join(buf).strip()
    if tail:
        sections.append((cur_heading, tail))
    if not sections and content.strip():
        sections.append((title or "Note", content.strip()))

    citations: list[SourceCitation] = []
    answer_parts: list[str] = []
    budget = _MAX_CONTEXT_CHARS
    for idx, (sec_title, body) in enumerate(sections[:max_sections], start=1):
        sid = f"N{idx}"
        snippet = body[:_MAX_SNIPPET_CHARS]
        citations.append(
            SourceCitation(
                source_id=sid,
                title=title or sid,
                locator=f"/co-writer/{note_id}",
                snippet=snippet,
                page_or_timestamp=sec_title,
                locator_href=f"/co-writer/{note_id}",
            )
        )
        block = f"[{sid}] {sec_title}\n{body}"
        if len(block) > budget:
            block = block[:budget]
        if block:
            answer_parts.append(block)
            budget = max(0, budget - len(block))
        if budget <= 0:
            break

    return RetrievedContext(
        answer="\n\n".join(answer_parts),
        citations=citations,
        source_kind="note",
    )


def load_reading_range_source(
    *,
    reading_store: Any,
    material_id: str,
    workspace_id: str = "",
    page_from: int = 1,
    page_to: int | None = None,
    max_chars: int = _MAX_CONTEXT_CHARS,
) -> RetrievedContext:
    """Read bounded textbook/paper units (<= 40 pages) with clickable ``p.{n}`` locators."""
    manifest = reading_store.manifest(material_id)
    start = max(1, int(page_from or 1))
    end_raw = int(page_to) if page_to is not None else min(manifest.unit_count, start + 9)
    end = min(manifest.unit_count, start + 39, max(start, end_raw))
    rows, truncated = reading_store.read_units(material_id, range(start, end + 1), max_chars=max_chars)
    if not rows:
        raise ValueError(f"No readable pages found in range {start}-{end} for material {material_id}.")

    outline_entries = []
    try:
        outline_entries = reading_store.outline(material_id) or []
    except Exception:
        outline_entries = []
    outline_by_loc = {
        int(getattr(e, "locator", 0)): str(getattr(e, "title", "") or "")
        for e in outline_entries
        if getattr(e, "locator", None)
    }

    citations: list[SourceCitation] = []
    blocks: list[str] = []
    title = str(getattr(manifest, "title", "") or material_id)
    for loc, text in rows:
        sid = f"S{loc}"
        sec_hint = outline_by_loc.get(loc, "")
        href = (
            f"/learning/reading/{workspace_id}?material={material_id}&unit={loc}"
            if workspace_id
            else f"/learning/reading?material={material_id}&unit={loc}"
        )
        citations.append(
            SourceCitation(
                source_id=sid,
                title=title,
                locator=f"p.{loc}",
                snippet=text[:_MAX_SNIPPET_CHARS],
                material_id=material_id,
                workspace_id=workspace_id,
                page_or_timestamp=f"p.{loc}" + (f" ({sec_hint})" if sec_hint else ""),
                locator_href=href,
            )
        )
        blocks.append(f"[{sid} p.{loc}] {text}")

    header = f"Material: {title} (pages {start}-{end}" + (", truncated)" if truncated else ")")
    return RetrievedContext(
        answer=f"{header}\n\n" + "\n\n".join(blocks),
        citations=citations,
        source_kind="reading_range",
    )


def load_fsrs_review_source(
    *,
    db_path: Path,
    fsrs_scope: str = "due",
    entry_ids: list[int] | None = None,
    material_id: str = "",
    limit: int = 20,
    allowed_material_ids: set[str] | None = None,
) -> RetrievedContext:
    """Strictly read-only query of mistakes / due FSRS items (zero FSRS state mutation)."""
    from deeptutor.services.practice.exporter import load_export_rows

    export_scope = "mistakes" if fsrs_scope == "mistakes" else ("due" if fsrs_scope == "due" else "all")
    rows = load_export_rows(
        db_path,
        scope=export_scope,  # type: ignore[arg-type]
        entry_ids=entry_ids[:20] if entry_ids else None,
        material_id=material_id,
        limit=min(20, max(1, int(limit))),
        allowed_material_ids=allowed_material_ids,
    )
    if not rows:
        raise ValueError("No review items or mistakes matched the requested FSRS scope.")

    citations: list[SourceCitation] = []
    blocks: list[str] = []
    for idx, row in enumerate(rows, start=1):
        sid = f"S{idx}"
        entry_id = int(row.get("id") or idx)
        q_text = str(row.get("question_text") or row.get("question") or "").strip()
        ans = str(row.get("correct_answer") or row.get("reference_answer") or "").strip()
        expl = str(row.get("explanation") or row.get("analysis") or "").strip()
        kc = str(row.get("kc_name") or row.get("kc_tag") or "").strip()
        mat = str(row.get("material_id") or "").strip()
        snippet = "\n".join(p for p in (q_text, f"Answer: {ans}" if ans else "", expl) if p)
        citations.append(
            SourceCitation(
                source_id=sid,
                title=kc or f"Review Item #{entry_id}",
                locator=f"entry:{entry_id}",
                snippet=snippet[:_MAX_SNIPPET_CHARS],
                material_id=mat,
                page_or_timestamp=f"#{entry_id}",
                locator_href=f"/learning/practice?entry={entry_id}",
                entry_id=entry_id,
            )
        )
        blocks.append(f"[{sid}] {snippet}")

    return RetrievedContext(
        answer="\n\n".join(blocks)[:_MAX_CONTEXT_CHARS],
        citations=citations,
        source_kind="fsrs_review",
        raw_rows=tuple(rows),
    )


def _format_ts_label(seconds: float) -> str:
    sec = max(0, int(round(seconds)))
    m, s = divmod(sec, 60)
    return f"{m:02d}:{s:02d}"


def load_video_lecture_source(
    *,
    reading_store: Any,
    material_id: str,
    workspace_id: str = "",
    db_path: Path | None = None,
    time_range_sec: tuple[int, int] | None = None,
) -> RetrievedContext:
    """Read video lecture transcript + board keyframes (compatible with L1-A SQLite & legacy JSON)."""
    from deeptutor.reading.video_keyframes import list_video_keyframes
    from deeptutor.video_learning.workbench.transcript_store import (
        TRANSCRIPTS_DB_FILENAME,
        list_transcript_cues,
    )

    title = material_id
    try:
        manifest = reading_store.manifest(material_id)
        title = str(getattr(manifest, "title", "") or material_id)
    except Exception:
        pass

    t_start = float(time_range_sec[0]) if time_range_sec else None
    t_end = float(time_range_sec[1]) if time_range_sec else None

    def _in_range(sec: float) -> bool:
        if t_start is not None and sec < t_start:
            return False
        if t_end is not None and sec > t_end:
            return False
        return True

    citations: list[SourceCitation] = []
    blocks: list[str] = []
    idx = 0

    def _add_chunk(sec: float, label: str, text: str) -> None:
        nonlocal idx
        clean = " ".join((text or "").split()).strip()
        if not clean:
            return
        idx += 1
        sid = f"S{idx}"
        ts_sec = max(0, int(round(sec)))
        ts_href = f"/learning/watching?material={material_id}#t={ts_sec}"
        citations.append(
            SourceCitation(
                source_id=sid,
                title=f"{title} ({label})" if label else title,
                locator=f"#t={ts_sec}",
                snippet=clean[:_MAX_SNIPPET_CHARS],
                material_id=material_id,
                workspace_id=workspace_id,
                page_or_timestamp=f"#t={ts_sec}",
                locator_href=ts_href,
            )
        )
        blocks.append(f"[{sid} {_format_ts_label(sec)}] {clean}")

    # 1. L1-A unlimited SQLite `media_transcript_cues` (ADR-VID-200 / f8541f3)
    cues: list[dict[str, Any]] = []
    reading_root = Path(getattr(reading_store, "root", "."))
    transcript_db = reading_root / TRANSCRIPTS_DB_FILENAME
    if transcript_db.is_file():
        res = list_transcript_cues(transcript_db, material_id, offset=0, limit=2000)
        cues = list(res.get("cues") or [])

    # 2. Lecture sidecar state (digest + notes with blackboard formulas + subtitles)
    sidecar_notes: list[dict[str, Any]] = []
    sidecar_digest: dict[str, Any] | None = None
    if db_path is not None and db_path.is_file():
        try:
            from deeptutor.video_learning.lecture_workbench import load_lecture_sidecar_state

            sidecar = load_lecture_sidecar_state(db_path, workspace_id=workspace_id or "default", material_id=material_id)
            if isinstance(sidecar, dict):
                sidecar_digest = sidecar.get("digest") if isinstance(sidecar.get("digest"), dict) else None
                sidecar_notes = list(sidecar.get("notes") or [])
                if not cues and isinstance(sidecar.get("subtitles"), list):
                    for row in sidecar["subtitles"]:
                        if isinstance(row, dict) and row.get("text"):
                            cues.append(
                                {
                                    "start_ms": int(round(float(row.get("start") or 0) * 1000)),
                                    "text": str(row["text"]),
                                }
                            )
        except Exception:
            pass

    # 3. Legacy Reading `subtitle-review.json` fallback
    if not cues:
        try:
            mat_dir = reading_store._dir(material_id)
            legacy_sub = mat_dir / "subtitle-review.json"
            if legacy_sub.is_file():
                raw_legacy = json.loads(legacy_sub.read_text(encoding="utf-8"))
                legacy_rows = (
                    raw_legacy.get("segments")
                    or raw_legacy.get("cues")
                    or (raw_legacy if isinstance(raw_legacy, list) else [])
                )
                for row in legacy_rows:
                    if isinstance(row, dict) and row.get("text"):
                        st_s = float(row.get("start") or row.get("start_seconds") or 0.0)
                        cues.append({"start_ms": int(round(st_s * 1000)), "text": str(row["text"])})
        except Exception:
            pass

    # Group transcript cues into ~60s windows so citations stay scannable & bounded
    grouped_start: float | None = None
    grouped_buf: list[str] = []
    for cue in cues:
        sec = float(cue.get("start_ms", 0)) / 1000.0
        if not _in_range(sec):
            continue
        txt = str(cue.get("text") or "").strip()
        if not txt:
            continue
        if grouped_start is None:
            grouped_start = sec
        if (sec - grouped_start) >= 60.0 or sum(len(x) for x in grouped_buf) >= 900:
            _add_chunk(grouped_start, _format_ts_label(grouped_start), " ".join(grouped_buf))
            grouped_start = sec
            grouped_buf = [txt]
        else:
            grouped_buf.append(txt)
    if grouped_start is not None and grouped_buf:
        _add_chunk(grouped_start, _format_ts_label(grouped_start), " ".join(grouped_buf))

    # 4. L1-A board keyframes (`video_keyframes.py` captions + OCR equations)
    kf_items: list[dict[str, Any]] = []
    try:
        kf_data = list_video_keyframes(reading_store, material_id)
        kf_items = list(kf_data.get("items") or [])
    except Exception:
        try:
            from deeptutor.reading.video_keyframes import KEYFRAMES_DIR, KEYFRAMES_INDEX

            idx_file = reading_store._dir(material_id) / KEYFRAMES_DIR / KEYFRAMES_INDEX
            if idx_file.is_file():
                raw_kf = json.loads(idx_file.read_text(encoding="utf-8"))
                if isinstance(raw_kf, dict):
                    kf_items = [r for r in (raw_kf.get("items") or []) if isinstance(r, dict)]
        except Exception:
            kf_items = []
    for kf in kf_items[:20]:
        ts = float(kf.get("timestamp") or 0.0)
        if not _in_range(ts):
            continue
        parts = [str(kf.get("caption") or "").strip(), str(kf.get("ocr_text") or "").strip()]
        combined = " — ".join(p for p in parts if p)
        if combined:
            _add_chunk(ts, f"board {_format_ts_label(ts)}", combined)

    # 5. Sidecar notes & digest
    if sidecar_digest and sidecar_digest.get("summary"):
        _add_chunk(t_start or 0.0, "digest", str(sidecar_digest["summary"]))
    for note in sidecar_notes[:12]:
        ts = float(note.get("timestamp") or 0.0)
        if _in_range(ts) and note.get("content"):
            _add_chunk(ts, f"note {_format_ts_label(ts)}", str(note["content"]))

    if not citations:
        raise ValueError(f"No video lecture transcript or board notes found for material {material_id}.")

    return RetrievedContext(
        answer="\n\n".join(blocks)[:_MAX_CONTEXT_CHARS],
        citations=citations[:40],
        source_kind="video_lecture",
    )


def build_rag_query(topic: str, *, language: str) -> str:
    clean_topic = (topic or "").strip()
    if language.startswith("zh") or re.search(r"[\u3400-\u9fff]", clean_topic):
        return (clean_topic or "核心知识点音频概览")[:_MAX_QUERY_CHARS]
    return " ".join(part for part in (clean_topic, "audio overview") if part)[:_MAX_QUERY_CHARS]


async def retrieve_kb_source(
    *,
    topic: str,
    kb_name: str,
    request_config: AudioOverviewRequestConfig,
    language: str,
    rag_search_func: RagSearchFunc | None = None,
    error_cls: type[Exception] = ValueError,
) -> RetrievedContext:
    query = build_rag_query(topic, language=language)
    rag_search = rag_search_func
    if rag_search is None:
        from deeptutor.tools.rag_tool import rag_search as rag_search_impl

        rag_search = rag_search_impl
    result = await rag_search(query, kb_name, top_k=request_config.max_context_chunks)
    return normalize_rag_result(result, error_cls=error_cls)
