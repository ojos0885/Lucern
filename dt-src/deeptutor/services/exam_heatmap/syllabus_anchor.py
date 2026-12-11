"""Custom syllabus anchor tree extraction and BM25 + constrained-LLM mapping.

Supports arbitrary user subjects (university finals, CPA, RuanKao, teacher
certification, graduate exams) without depending on the built-in 10-subject atlas.
Priority order:
1. ``custom_syllabus`` — extracted from ``syllabus`` documents in the KB
2. ``textbook_toc``    — extracted from ``textbook`` / ``slides`` TOC or headings
3. ``atlas_subject``   — fallback to built-in Lucern subject atlas
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
import json
from pathlib import Path
import re
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from .kc_mapper import (
    Bm25KcIndex,
    KcIndexDoc,
    LlmKcDisambigOutput,
    _build_doc,
    _default_llm_disambig,
)
from .models import ConfidenceTier, MappingSource, confidence_tier_from_score

AnchorSource = Literal["custom_syllabus", "textbook_toc", "atlas_subject"]

_MAX_SYLLABUS_PAGES = 60
_MAX_TOC_SCAN_PAGES = 15

_CHAPTER_HEADING_RE = re.compile(
    r"^(?:#{1,2}\s+)?"
    r"(?:(第\s*[一二三四五六七八九十百\d]+\s*[章单元部分模块篇])"
    r"|((?:Chapter|Unit|Module|Part)\s+\d+(?:\.\d+)?)"
    r"|([一二三四五六七八九十]+\s*[、.．]))\s*(.+)$",
    re.I,
)
_SECTION_HEADING_RE = re.compile(
    r"^(?:#{2,4}\s+)?"
    r"(?:(\d+(?:\.\d+){1,2})(?:\s+|(?=[\u4e00-\u9fffA-Za-z]))"
    r"|(第\s*[一二三四五六七八九十\d]+\s*节)\s*"
    r"|(（[一二三四五六七八九十\d]+）)\s*"
    r"|(\(\d+\))\s*"
    r"|(\d{1,2}\s*[、.．])\s*)(.+)$"
)
_MARKDOWN_HEADING_RE = re.compile(r"^(#{1,4})\s+(.+)$")
_REQUIREMENT_PREFIX_RE = re.compile(
    r"^(?:【?(掌握|熟悉|了解|理解|重点掌握|熟练掌握|考核要点|考试内容|考点|知识点)】?\s*[:：]\s*)(.+)$"
)
_BOILERPLATE_TITLE_RE = re.compile(
    r"^(?:封面|版权页?|扉页|前言|序言?|自序|致谢|目录|总目录|参考文献|参考书目|参考教材|附录|索引|习题答案|参考答案"
    r"|cover|preface|foreword|table\s+of\s+contents|contents|acknowledg(?:e)?ments|references|bibliography|index|appendix)\b",
    re.I,
)
_ADMIN_SECTION_RE = re.compile(
    r"(?:课程性质|考试说明|考核说明|考试形式|考核形式|考试方式|考核方式|考试时间|答题时间|试卷满分|满分\s*\d+"
    r"|试卷结构|题型比例|分值比例|题型分布|成绩评定|评分标准|命题原则|参考书目|参考教材|推荐教材|答题要求|注意事项"
    r"|exam\s+format|exam\s+duration|grading\s+policy|question\s+types|score\s+distribution|references?)",
    re.I,
)
_CONTAINER_META_HEADING_RE = re.compile(
    r"^(?:考核内容与考核要点|考核内容与要求|考试内容与考核要点|考试内容与要求|考试范围与考核内容"
    r"|考核内容|考试内容|考试范围|考查内容|考查范围|考核要点|教学内容与要求|课程内容"
    r"|exam\s+content|assessment\s+content|course\s+content|syllabus\s+content)$",
    re.I,
)
_ADMIN_ITEM_LINE_RE = re.compile(
    r"^(?:(?:单项|多项)?选择题|填空题|判断题|简答题|论述题|计算(?:分析)?题|综合(?:应用)?题|案例分析题|证明题)\s*(?:约?\s*\d+\s*[%分]|[:：])",
    re.I,
)
_TOC_DOT_LEADER_RE = re.compile(r"[.·…\s]{3,}\d+\s*$")
_KEYWORD_SPLIT_RE = re.compile(r"[、，,；;：:（）()\[\]【】/\n\t]+")


class _SyllabusLlmAnchorRow(BaseModel):
    model_config = ConfigDict(extra="forbid")

    chapter: str = Field(default="", max_length=120)
    title: str = Field(min_length=1, max_length=160)
    keywords: list[str] = Field(default_factory=list, max_length=12)
    requirement_level: str = Field(default="", max_length=32)


class SyllabusAnchorLlmOutput(BaseModel):
    """Constrained fallback schema for unstructured syllabus plain text only.

    Physically forbids scores, frequencies, or exam years (`extra="forbid"`).
    """

    model_config = ConfigDict(extra="forbid")

    items: list[_SyllabusLlmAnchorRow] = Field(default_factory=list, max_length=60)


@dataclass(frozen=True, slots=True)
class SyllabusAnchorItem:
    anchor_id: str
    title: str
    chapter: str
    level: int = 1
    keywords: tuple[str, ...] = ()
    source_file: str = ""
    page_1based: int | None = None
    requirement_level: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "anchor_id": self.anchor_id,
            "title": self.title,
            "chapter": self.chapter,
            "level": self.level,
            "keywords": list(self.keywords),
            "source_file": self.source_file,
            "page_1based": self.page_1based,
            "requirement_level": self.requirement_level,
        }


@dataclass(frozen=True, slots=True)
class SyllabusAnchorTree:
    anchor_source: AnchorSource
    source_files: tuple[str, ...]
    items: tuple[SyllabusAnchorItem, ...]
    note: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "anchor_source": self.anchor_source,
            "source_files": list(self.source_files),
            "item_count": len(self.items),
            "items": [item.to_dict() for item in self.items],
            "note": self.note,
        }


def _clean_heading_title(raw: str) -> str:
    text = _TOC_DOT_LEADER_RE.sub("", str(raw or "").strip())
    text = re.sub(r"\s+", " ", text).strip(" \t-:：—–•·")
    return text[:140]


def _is_boilerplate_title(title: str) -> bool:
    cleaned = _clean_heading_title(title)
    if len(cleaned) < 2:
        return True
    if re.fullmatch(r"[\d\W]+", cleaned):
        return True
    return bool(_BOILERPLATE_TITLE_RE.match(cleaned))


def _extract_keywords(text: str, *, limit: int = 24) -> list[str]:
    out: list[str] = []
    seen: set[str] = set()
    for part in _KEYWORD_SPLIT_RE.split(str(text or "")):
        tok = part.strip(" .。;；-•*")
        if len(tok) < 2 or len(tok) > 40:
            continue
        if tok.isdigit():
            continue
        key = tok.casefold()
        if key in seen:
            continue
        seen.add(key)
        out.append(tok)
        if len(out) >= limit:
            break
    return out


def _read_document_pages(path: Path, *, max_pages: int = _MAX_SYLLABUS_PAGES) -> tuple[list[tuple[int, str]], list[tuple[int, str, int]]]:
    """Return ``(pages[(page_1based, text)], pdf_toc[(level, title, page_1based)])``."""
    suffix = path.suffix.lower()
    if suffix == ".pdf":
        from deeptutor.services.pdf_backend import open_pdf

        pages: list[tuple[int, str]] = []
        toc_rows: list[tuple[int, str, int]] = []
        try:
            with open_pdf(path) as doc:
                try:
                    for entry in doc.toc() or ():
                        title = _clean_heading_title(entry.title)
                        if title and not _is_boilerplate_title(title):
                            toc_rows.append((max(1, int(entry.level)), title, max(1, int(entry.page))))
                except Exception:
                    toc_rows = []
                limit = min(len(doc), max_pages)
                for idx in range(limit):
                    txt = str(doc[idx].extract_text() or "").strip()
                    pages.append((idx + 1, txt))
        except Exception:
            return [], []
        return pages, toc_rows

    if suffix in {".md", ".markdown", ".txt", ".rst"}:
        try:
            text = path.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            return [], []
        return [(1, text)], []

    try:
        from deeptutor.utils.document_extractor import extract_text_from_path

        extracted = str(extract_text_from_path(path) or "")
        return ([(1, extracted)], []) if extracted.strip() else ([], [])
    except Exception:
        return [], []


def _parse_structured_lines(
    pages: Sequence[tuple[int, str]],
    *,
    source_file: str,
    prefix: str = "syl",
) -> list[SyllabusAnchorItem]:
    """Deterministically parse chapters, numbered sections, and assessment要点 from lines."""
    raw_items: list[dict[str, Any]] = []
    current_chapter = ""
    current_item: dict[str, Any] | None = None
    in_admin_section = False

    for page_no, page_text in pages:
        for raw_line in (page_text or "").splitlines():
            line = raw_line.strip()
            if not line or len(line) < 2:
                continue
            # Ignore pure page numbers / exam headers
            if re.fullmatch(r"[-—\s]*\d+[-—\s]*", line):
                continue

            ch_match = _CHAPTER_HEADING_RE.match(line)
            if ch_match:
                marker = (ch_match.group(1) or ch_match.group(2) or ch_match.group(3) or "").strip()
                rest = _clean_heading_title(ch_match.group(4))
                full_title = _clean_heading_title(f"{marker} {rest}" if rest else marker)
                if _ADMIN_SECTION_RE.search(rest or full_title) or _is_boilerplate_title(rest or full_title):
                    in_admin_section = True
                    current_chapter = ""
                    current_item = None
                    continue
                if _CONTAINER_META_HEADING_RE.match(rest):
                    in_admin_section = False
                    current_chapter = ""
                    current_item = None
                    continue
                in_admin_section = False
                if not _is_boilerplate_title(full_title) and len(full_title) <= 100:
                    current_chapter = full_title
                    current_item = {
                        "title": full_title,
                        "chapter": full_title,
                        "level": 1,
                        "keywords": _extract_keywords(rest or full_title),
                        "source_file": source_file,
                        "page_1based": page_no,
                        "requirement_level": "",
                    }
                    raw_items.append(current_item)
                    continue

            if in_admin_section:
                continue

            req_match = _REQUIREMENT_PREFIX_RE.match(line)
            if req_match:
                req_label = req_match.group(1)
                body = req_match.group(2).strip()
                kws = _extract_keywords(body)
                if current_item is not None:
                    current_item["keywords"].extend(kws)
                    if req_label in {"掌握", "熟悉", "了解", "理解", "重点掌握", "熟练掌握"} and not current_item["requirement_level"]:
                        current_item["requirement_level"] = req_label
                else:
                    title = _clean_heading_title(body[:80])
                    if title and not _is_boilerplate_title(title) and not _ADMIN_SECTION_RE.search(title):
                        current_item = {
                            "title": title,
                            "chapter": current_chapter or title,
                            "level": 2 if current_chapter else 1,
                            "keywords": list(kws),
                            "source_file": source_file,
                            "page_1based": page_no,
                            "requirement_level": req_label if req_label in {"掌握", "熟悉", "了解", "理解", "重点掌握", "熟练掌握"} else "",
                        }
                        raw_items.append(current_item)
                continue

            sec_match = _SECTION_HEADING_RE.match(line)
            if sec_match:
                marker = next((g for g in sec_match.groups()[:5] if g), "").strip()
                rest = _clean_heading_title(sec_match.group(6))
                if (
                    not rest
                    or len(rest) > 100
                    or _is_boilerplate_title(rest)
                    or _ADMIN_SECTION_RE.search(rest)
                    or _ADMIN_ITEM_LINE_RE.match(rest)
                ):
                    continue
                # Detect requirement suffix/tag inside line e.g. "(掌握)"
                req = ""
                for cand in ("重点掌握", "熟练掌握", "掌握", "熟悉", "了解", "理解"):
                    if cand in line:
                        req = cand
                        break
                title = f"{marker} {rest}".strip() if marker and not marker.endswith("、") else rest
                current_item = {
                    "title": title,
                    "chapter": current_chapter or title,
                    "level": 2 if current_chapter else 1,
                    "keywords": _extract_keywords(rest),
                    "source_file": source_file,
                    "page_1based": page_no,
                    "requirement_level": req,
                }
                raw_items.append(current_item)
                continue

            md_match = _MARKDOWN_HEADING_RE.match(line)
            if md_match:
                hashes, body = md_match.group(1), _clean_heading_title(md_match.group(2))
                if body and _ADMIN_SECTION_RE.search(body):
                    if len(hashes) <= 2:
                        in_admin_section = True
                        current_chapter = ""
                        current_item = None
                    continue
                if body and _CONTAINER_META_HEADING_RE.match(body):
                    in_admin_section = False
                    current_chapter = ""
                    current_item = None
                    continue
                if body and not _is_boilerplate_title(body):
                    in_admin_section = False
                    lvl = min(3, len(hashes))
                    if lvl == 1:
                        current_chapter = body
                    current_item = {
                        "title": body,
                        "chapter": current_chapter or body,
                        "level": lvl,
                        "keywords": _extract_keywords(body),
                        "source_file": source_file,
                        "page_1based": page_no,
                        "requirement_level": "",
                    }
                    raw_items.append(current_item)
                    continue

            # Attach bullet/body concept descriptions as keywords to the active anchor
            if current_item is not None and len(line) <= 240:
                bullet = re.sub(r"^[-*•·]\s+", "", line)
                if len(current_item["keywords"]) < 24:
                    current_item["keywords"].extend(_extract_keywords(bullet, limit=10))

    # Collapse redundant parent chapter nodes that have explicit child sub-items?
    # Keep chapters that have no children, and keep sub-items (carrying parent chapter name)
    # so weight rollups map cleanly to distinct exam syllabus entries without double-bucket dilution.
    chapters_with_children = {
        item["chapter"] for item in raw_items if item["level"] >= 2 and item["chapter"]
    }
    pruned: list[dict[str, Any]] = []
    for item in raw_items:
        if item["level"] == 1 and item["title"] in chapters_with_children:
            # Propagate chapter-level keywords down to its children before skipping bare container
            ch_kws = item["keywords"]
            for child in raw_items:
                if child["level"] >= 2 and child["chapter"] == item["title"]:
                    child["keywords"].extend(ch_kws)
            continue
        pruned.append(item)

    items: list[SyllabusAnchorItem] = []
    seen_titles: set[str] = set()
    for idx, item in enumerate(pruned, start=1):
        title = item["title"]
        chapter = item["chapter"] or title
        display = title if (chapter == title or chapter in title) else f"{chapter} · {title}"
        norm_key = display.casefold()
        if norm_key in seen_titles:
            continue
        seen_titles.add(norm_key)
        dedup_kws = tuple(dict.fromkeys(k for k in item["keywords"] if k))[:28]
        items.append(
            SyllabusAnchorItem(
                anchor_id=f"{prefix}.{idx:03d}",
                title=display,
                chapter=chapter,
                level=int(item["level"]),
                keywords=dedup_kws,
                source_file=source_file,
                page_1based=item["page_1based"],
                requirement_level=str(item.get("requirement_level") or ""),
            )
        )
    return items


def _items_from_toc_rows(
    toc_rows: Sequence[tuple[int, str, int]],
    *,
    source_file: str,
    prefix: str,
) -> list[SyllabusAnchorItem]:
    items: list[SyllabusAnchorItem] = []
    current_chapter = ""
    seen: set[str] = set()
    for level, title, page in toc_rows:
        cleaned = _clean_heading_title(title)
        if not cleaned or _is_boilerplate_title(cleaned):
            continue
        if level == 1:
            current_chapter = cleaned
        # Prefer chapter + level-2 sections; skip overly deep level-4+ noise
        if level > 2:
            continue
        chapter = current_chapter or cleaned
        display = cleaned if (chapter == cleaned or chapter in cleaned) else f"{chapter} · {cleaned}"
        key = display.casefold()
        if key in seen:
            continue
        seen.add(key)
        items.append(
            SyllabusAnchorItem(
                anchor_id=f"{prefix}.{len(items) + 1:03d}",
                title=display,
                chapter=chapter,
                level=level,
                keywords=tuple(_extract_keywords(cleaned)),
                source_file=source_file,
                page_1based=page,
            )
        )
    # If there are level-2 items under a chapter, drop bare chapter containers to avoid split buckets
    chapters_with_children = {it.chapter for it in items if it.level >= 2}
    if chapters_with_children:
        items = [it for it in items if not (it.level == 1 and it.title in chapters_with_children)]
    return items


def _fallback_llm_syllabus_parse(
    plain_text: str,
    *,
    source_file: str,
    llm_caller: Callable[[str], SyllabusAnchorLlmOutput | dict[str, Any] | None] | None = None,
) -> list[SyllabusAnchorItem]:
    """Optional constrained JSON completion for unstructured plain-text syllabus only."""
    sample = str(plain_text or "").strip()[:6000]
    if len(sample) < 40:
        return []
    raw_out: Any = None
    if llm_caller is not None:
        try:
            raw_out = llm_caller(sample)
        except Exception:
            raw_out = None
    else:
        try:
            import asyncio

            from deeptutor.services.llm import factory
            from deeptutor.services.llm.config import get_llm_config
            from deeptutor.services.llm.structured_output import generate_structured_json

            cfg = get_llm_config()
            if not getattr(cfg, "model", None) or not getattr(cfg, "api_key", None):
                return []

            prompt = (
                "Extract the structured syllabus topics from the text below.\n"
                "Return ONLY topic titles, parent chapter names, keywords, and requirement levels.\n"
                "NEVER output scores, point weights, exam frequencies, or years.\n\n"
                f"{sample}"
            )

            async def _run():
                return await generate_structured_json(
                    factory.complete,
                    prompt=prompt,
                    system_prompt="You extract curriculum syllabus anchor topics strictly matching the schema.",
                    schema=SyllabusAnchorLlmOutput,
                    purpose="syllabus_anchor_extract",
                    max_tokens=1000,
                )

            try:
                asyncio.get_running_loop()
                from concurrent.futures import ThreadPoolExecutor

                with ThreadPoolExecutor(max_workers=1) as pool:
                    res = pool.submit(asyncio.run, _run()).result(timeout=30)
            except RuntimeError:
                res = asyncio.run(_run())
            if res.ok and isinstance(res.data, dict):
                raw_out = res.data
        except Exception:
            raw_out = None

    validated: SyllabusAnchorLlmOutput | None = None
    if isinstance(raw_out, SyllabusAnchorLlmOutput):
        validated = raw_out
    elif isinstance(raw_out, dict):
        try:
            validated = SyllabusAnchorLlmOutput.model_validate(raw_out)
        except Exception:
            validated = None
    if validated is None or not validated.items:
        return []

    out: list[SyllabusAnchorItem] = []
    for idx, row in enumerate(validated.items, start=1):
        title = _clean_heading_title(row.title)
        if not title:
            continue
        chapter = _clean_heading_title(row.chapter) or title
        display = title if (chapter == title or chapter in title) else f"{chapter} · {title}"
        out.append(
            SyllabusAnchorItem(
                anchor_id=f"syl.llm.{idx:03d}",
                title=display,
                chapter=chapter,
                level=2 if row.chapter and row.chapter != row.title else 1,
                keywords=tuple(dict.fromkeys([*row.keywords, *_extract_keywords(title)])),
                source_file=source_file,
                requirement_level=row.requirement_level,
            )
        )
    return out


def _hub_outline_for_kb_files(kb_dir: Path, target_files: Sequence[str]) -> list[SyllabusAnchorItem]:
    """Read genuine (non-synthesised) outline entries from DocumentHub if already indexed."""
    try:
        from deeptutor.services.doc_hub.catalog import DocumentHub

        hub = DocumentHub.for_kb(kb_dir)
        if not hub.db_path.is_file():
            return []
        exact_wanted = {str(f).replace("\\", "/").strip("/") for f in target_files if f}
        base_to_rel: dict[str, str] = {}
        base_counts: dict[str, int] = {}
        for rel in exact_wanted:
            base = rel.rsplit("/", 1)[-1]
            base_counts[base] = base_counts.get(base, 0) + 1
            base_to_rel[base] = rel
        items: list[SyllabusAnchorItem] = []
        with hub.connect(read_only=True) as conn:
            rows = conn.execute(
                """
                SELECT DISTINCT d.doc_id, d.filename, m.metadata_json
                FROM collection_documents c
                JOIN documents d ON d.doc_id = c.doc_id
                LEFT JOIN ir_source_meta m ON m.doc_id = d.doc_id
                WHERE c.collection_kind = 'kb' AND c.collection_id IN (?, ?)
                """,
                (kb_dir.name, f"account:kb:{kb_dir.name}"),
            ).fetchall()
            row_base_counts: dict[str, int] = {}
            for row in rows:
                rf = str(row["filename"] or "").replace("\\", "/").strip("/")
                rb = rf.rsplit("/", 1)[-1] if rf else ""
                if rb:
                    row_base_counts[rb] = row_base_counts.get(rb, 0) + 1

            matched_doc_idx = 0
            for row in rows:
                fname = str(row["filename"] or "").replace("\\", "/").strip("/")
                fbase = fname.rsplit("/", 1)[-1] if fname else ""
                if fname not in exact_wanted:
                    # Legacy bare-basename fallback only; never cross-match distinct subdirs (exams/ch1.pdf vs books/ch1.pdf).
                    if not (
                        fbase
                        and base_counts.get(fbase, 0) == 1
                        and row_base_counts.get(fbase, 0) == 1
                        and ("/" not in fname or "/" not in base_to_rel[fbase])
                    ):
                        continue
                raw_meta = row["metadata_json"]
                if not isinstance(raw_meta, str) or not raw_meta:
                    continue
                try:
                    meta = json.loads(raw_meta)
                except ValueError:
                    continue
                outline = meta.get("outline")
                if not isinstance(outline, list):
                    continue
                toc_rows: list[tuple[int, str, int]] = []
                for entry in outline:
                    if not isinstance(entry, dict) or entry.get("synthesised"):
                        continue
                    title = str(entry.get("title") or "").strip()
                    if not title:
                        continue
                    lvl = int(entry.get("level") or 1)
                    loc = int(entry.get("locator") or entry.get("start_page") or 1)
                    toc_rows.append((lvl, title, loc))
                if toc_rows:
                    matched_doc_idx += 1
                    doc_prefix = f"toc{matched_doc_idx}" if len(target_files) > 1 or matched_doc_idx > 1 else "toc"
                    items.extend(_items_from_toc_rows(toc_rows, source_file=fname, prefix=doc_prefix))
        return items
    except Exception:
        return []


def _extract_syllabus_items(
    kb_dir: Path,
    syllabus_files: Sequence[str],
    *,
    allow_llm_fallback: bool = False,
    llm_caller: Callable[[str], SyllabusAnchorLlmOutput | dict[str, Any] | None] | None = None,
) -> list[SyllabusAnchorItem]:
    raw_dir = kb_dir / "raw"
    items: list[SyllabusAnchorItem] = []
    plain_texts: list[tuple[str, str]] = []
    for idx, rel in enumerate(syllabus_files, start=1):
        path = raw_dir / rel
        if not path.is_file():
            continue
        pages, toc_rows = _read_document_pages(path, max_pages=_MAX_SYLLABUS_PAGES)
        prefix = f"syl{idx}" if len(syllabus_files) > 1 else "syl"
        parsed = _parse_structured_lines(pages, source_file=rel, prefix=prefix)
        toc_items = _items_from_toc_rows(toc_rows, source_file=rel, prefix=prefix) if toc_rows else []
        # Prefer PDF outline when structured line parsing found very few items; otherwise use line items (richer keywords)
        file_items: list[SyllabusAnchorItem] = []
        if len(toc_items) >= 2 and len(parsed) < 2:
            file_items = toc_items
        elif parsed:
            file_items = parsed
        elif toc_items:
            file_items = toc_items
        items.extend(file_items)
        if len(file_items) < 2:
            joined = "\n".join(txt for _, txt in pages if txt)
            if joined.strip():
                plain_texts.append((rel, joined))

    if len(items) < 2 and allow_llm_fallback and plain_texts:
        llm_collected: list[SyllabusAnchorItem] = []
        for rel, joined in plain_texts:
            llm_collected.extend(
                _fallback_llm_syllabus_parse(
                    joined, source_file=rel, llm_caller=llm_caller
                )
            )
        if llm_collected:
            items = llm_collected

    return items


def _extract_textbook_toc_items(
    kb_dir: Path,
    reference_files: Sequence[str],
) -> list[SyllabusAnchorItem]:
    hub_items = _hub_outline_for_kb_files(kb_dir, reference_files)
    if len(hub_items) >= 2:
        return hub_items

    raw_dir = kb_dir / "raw"
    items: list[SyllabusAnchorItem] = []
    for idx, rel in enumerate(reference_files, start=1):
        path = raw_dir / rel
        if not path.is_file():
            continue
        pages, toc_rows = _read_document_pages(path, max_pages=_MAX_TOC_SCAN_PAGES)
        prefix = f"toc{idx}" if len(reference_files) > 1 else "toc"
        if toc_rows:
            items.extend(_items_from_toc_rows(toc_rows, source_file=rel, prefix=prefix))
        else:
            parsed = _parse_structured_lines(pages, source_file=rel, prefix=prefix)
            if parsed:
                items.extend(parsed)
    return items


def _resolve_kb_subject_id(kb_dir: Path, explicit_subject_id: str | None) -> str | None:
    if explicit_subject_id and explicit_subject_id.strip():
        return explicit_subject_id.strip()
    meta_path = kb_dir / "metadata.json"
    if meta_path.is_file():
        try:
            meta = json.loads(meta_path.read_text(encoding="utf-8"))
            if isinstance(meta, dict) and meta.get("subject_id"):
                return str(meta["subject_id"]).strip()
        except (OSError, ValueError):
            pass
    cfg_path = kb_dir.parent / "kb_config.json"
    if cfg_path.is_file():
        try:
            cfg = json.loads(cfg_path.read_text(encoding="utf-8"))
            entry = (cfg.get("knowledge_bases") or {}).get(kb_dir.name)
            if isinstance(entry, dict) and entry.get("subject_id"):
                return str(entry["subject_id"]).strip()
        except (OSError, ValueError):
            pass
    return None


def _extract_atlas_items(subject_id: str | None) -> tuple[list[SyllabusAnchorItem], str]:
    from deeptutor.learning.atlas.loader import get_atlas_registry

    reg = get_atlas_registry()
    resolved_subj = subject_id if (subject_id and reg.get_subject_or_none(subject_id) is not None) else None
    if resolved_subj is not None:
        kcs = list(reg.iter_subject_kcs(resolved_subj))
    else:
        kcs = list(reg.iter_all_kcs())

    items: list[SyllabusAnchorItem] = []
    for kc in kcs:
        chapter = str(getattr(kc, "unit_id", "") or kc.module_id or kc.subject_id)
        extra_kws = tuple(str(m) for m in (getattr(kc, "misconception_codes", ()) or ()) if m)
        items.append(
            SyllabusAnchorItem(
                anchor_id=str(kc.atlas_kc_id),
                title=str(kc.name_zh or kc.atlas_kc_id),
                chapter=chapter,
                level=2,
                keywords=extra_kws,
                source_file=f"atlas:{kc.subject_id}",
            )
        )
    return items, resolved_subj or "all_atlas"


def build_syllabus_anchor_tree(
    kb_dir: Path,
    *,
    roles_by_file: Mapping[str, str] | None = None,
    subject_id: str | None = None,
    allow_llm_fallback: bool = False,
    llm_caller: Callable[[str], SyllabusAnchorLlmOutput | dict[str, Any] | None] | None = None,
) -> SyllabusAnchorTree:
    """Build the anchor tree following priority: custom_syllabus -> textbook_toc -> atlas_subject."""
    from deeptutor.knowledge.doc_roles import resolve_kb_document_roles

    kb_path = Path(kb_dir)
    if roles_by_file is None:
        roles_map, _ = resolve_kb_document_roles(kb_path, persist_auto=False, sync_hub=False)
    else:
        roles_map = dict(roles_by_file)

    syllabus_files = sorted(rel for rel, r in roles_map.items() if r == "syllabus")
    textbook_files = sorted(rel for rel, r in roles_map.items() if r == "textbook")
    slides_files = sorted(rel for rel, r in roles_map.items() if r == "slides")

    # 1. Custom syllabus PDF / Markdown / TXT
    if syllabus_files:
        syl_items = _extract_syllabus_items(
            kb_path,
            syllabus_files,
            allow_llm_fallback=allow_llm_fallback,
            llm_caller=llm_caller,
        )
        if syl_items:
            return SyllabusAnchorTree(
                anchor_source="custom_syllabus",
                source_files=tuple(syllabus_files),
                items=tuple(syl_items),
                note=f"已从资料组自定义考纲提取 {len(syl_items)} 条考核锚点（零内置学科图谱依赖）。",
            )

    # 2. Textbook / slides TOC fallback
    ref_files = [*textbook_files, *slides_files]
    if ref_files:
        toc_items = _extract_textbook_toc_items(kb_path, ref_files)
        if toc_items:
            return SyllabusAnchorTree(
                anchor_source="textbook_toc",
                source_files=tuple(ref_files),
                items=tuple(toc_items),
                note=(
                    f"资料组未检测到独立考纲文件，已自动降级采用教材/讲义目录提取 {len(toc_items)} 条章节锚点。"
                ),
            )

    # 3. Built-in atlas fallback
    resolved_subject = _resolve_kb_subject_id(kb_path, subject_id)
    atlas_items, atlas_label = _extract_atlas_items(resolved_subject)
    return SyllabusAnchorTree(
        anchor_source="atlas_subject",
        source_files=(f"atlas:{atlas_label}",),
        items=tuple(atlas_items),
        note=(
            f"资料组无独立考纲与可解析教材目录，已降级采用内置学科图谱（{atlas_label}）作为锚点。"
        ),
    )


def build_anchor_bm25_index(tree: SyllabusAnchorTree) -> Bm25KcIndex:
    """Build an in-memory ``Bm25KcIndex`` over any ``SyllabusAnchorTree``."""
    docs: list[KcIndexDoc] = []
    for item in tree.items:
        extra_parts = [item.chapter, *item.keywords]
        docs.append(
            _build_doc(
                item.anchor_id,
                item.title,
                tree.anchor_source,
                item.chapter,
                " ".join(extra_parts),
            )
        )
    return Bm25KcIndex(docs)


def map_question_to_anchor(
    question_text: str,
    index: Bm25KcIndex,
    *,
    allow_llm_disambig: bool = False,
    llm_caller: Callable[[str, list[dict[str, Any]]], LlmKcDisambigOutput | dict[str, Any] | None] | None = None,
) -> dict[str, Any]:
    """Map one question to the anchor tree via BM25 + optional constrained Top-8 LLM disambiguation."""
    candidates, s_det = index.search_top_k(question_text, top_k=8)
    if not candidates:
        return {
            "anchor_id": None,
            "anchor_title": None,
            "secondary_anchor_ids": [],
            "mapping_confidence": 0.0,
            "confidence_tier": "low",
            "mapping_source": "deterministic_bm25",
            "top_candidates": [],
        }

    by_id = {c["kc_id"]: c["name_zh"] for c in candidates}
    mapped_id = candidates[0]["kc_id"]
    secondary_ids: list[str] = []
    conf = s_det
    source: MappingSource = "deterministic_bm25"

    if allow_llm_disambig and 0.40 <= s_det < 0.85:
        allowed_ids = set(by_id.keys())
        caller = llm_caller or _default_llm_disambig
        raw_out = None
        try:
            raw_out = caller(question_text, candidates[:8])
        except Exception:
            raw_out = None
        validated: LlmKcDisambigOutput | None = None
        if isinstance(raw_out, LlmKcDisambigOutput):
            validated = raw_out
        elif isinstance(raw_out, dict):
            try:
                validated = LlmKcDisambigOutput.model_validate(raw_out)
            except Exception:
                validated = None
        if validated is not None and validated.selected_kc_id in allowed_ids:
            mapped_id = validated.selected_kc_id
            if (
                validated.secondary_kc_id
                and validated.secondary_kc_id in allowed_ids
                and validated.secondary_kc_id != mapped_id
            ):
                secondary_ids = [validated.secondary_kc_id]
            conf = max(s_det, 0.82) if s_det >= 0.55 else max(s_det, 0.68)
            source = "llm_top8_disambig"

    tier: ConfidenceTier = confidence_tier_from_score(conf)
    return {
        "anchor_id": mapped_id,
        "anchor_title": by_id.get(mapped_id, mapped_id),
        "secondary_anchor_ids": secondary_ids,
        "mapping_confidence": round(max(0.0, min(1.0, conf)), 4),
        "confidence_tier": tier,
        "mapping_source": source,
        "top_candidates": candidates,
    }


__all__ = [
    "AnchorSource",
    "SyllabusAnchorItem",
    "SyllabusAnchorLlmOutput",
    "SyllabusAnchorTree",
    "build_anchor_bm25_index",
    "build_syllabus_anchor_tree",
    "map_question_to_anchor",
]
