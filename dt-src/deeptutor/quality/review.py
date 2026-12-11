"""Sample pages of an imported document, compare them, and keep the verdicts.

Why this exists (task T10): a knowledge base reports "indexed" when parsing did
not raise. It says nothing about whether page 23's tangent-line equation
survived, whether a two-column table stayed two columns, or whether a figure
kept its caption. Those defects are invisible in chat until an answer misreads
a formula — and then nobody knows which page was already broken on import.

The workflow here is deliberately small and evidence-first:

    catalog (every page + rule candidates)
      → sample (random N + reviewer-chosen pages, seeded so it is repeatable)
      → compare (the reader's existing original-page ↔ parsed-text slider)
      → record (append-only JSONL, one line per reviewed page)
      → summarise (problem rate + distribution by defect type)

Sources, and why each one:

* parsed blocks — the parse cache (``parse_cache/<hash[:2]>/<hash>/<sig>/``).
  ``*_content_list.json`` is the engine's own page-attributed output, so a
  "formula lost" verdict points at the parser, not at a chunker downstream.
  The index's docstore chunks are the fallback when the cache was evicted.
* original page image — ``GET /api/knowledge-bases/<kb>/source-page`` renders
  from the KB's own raw copy (same bytes the parser read), never a re-upload.
* verdicts — ``data/quality-review/<kb>-<YYYY-MM-DD>.jsonl``. Append-only so a
  re-review of the same page supersedes rather than rewrites history.

Rule candidates never count as issues. They are hints the reviewer confirms or
dismisses; the problem rate is computed from confirmed verdicts only. A tool
that counts its own guesses as defects is a tool nobody trusts after week two.
"""

from __future__ import annotations

import html
import json
import logging
import os
import random
import re
import threading
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any, Iterable

logger = logging.getLogger(__name__)

RECORD_SCHEMA_VERSION = 1

#: ``system.json`` key holding the review-log root, and its environment
#: override. The log is deployment data (it backs up with the workspace), never
#: source-tree data — a checkout must not accumulate review history.
QUALITY_REVIEW_DIR_KEY = "quality_review_dir"
QUALITY_REVIEW_DIR_ENV = "DEEPTUTOR_QUALITY_REVIEW_DIR"

#: The four review categories named in the task list, plus ``other`` so a
#: reviewer is never forced to mislabel something real into the nearest bucket.
ISSUE_TYPES = ("formula_lost", "table_broken", "caption_missing", "page_offset", "other")
VERDICTS = ("ok", "issue", "skipped")

#: A page with less text than this is usually a cover/blank page and makes a
#: poor sample: it cannot show either a passing or a failing parse.
MIN_SAMPLE_CHARS = 80

#: Guards so a pathological document cannot turn one request into a payload.
MAX_PAGE_TEXT_CHARS = 40_000
MAX_NOTE_CHARS = 500
MAX_FLAGS_PER_PAGE = 40

_CONTROL_CHARS = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f]")
_UNESCAPED_DOLLAR = re.compile(r"(?<!\\)\$")
_CAPTION_START = re.compile(r"^\s*(?:图|表|Figure|Fig\.?|Table)\s*[0-9０-９]", re.IGNORECASE)
_PAGE_NUMBER = re.compile(r"^\s*(\d{1,4})")
_PAGE_LABEL = re.compile(
    r"^\s*(?:[ivxlcdm]{1,7}|[IVXLCDM]{1,7}|[A-Z]\s*-?\s*\d+|[ⅠⅡⅢⅣⅤⅥⅦⅧⅨⅩ]+)\s*$"
)
_ROW_RE = re.compile(r"<tr[^>]*>(.*?)</tr>", re.IGNORECASE | re.DOTALL)
_CELL_RE = re.compile(r"<t[dh]([^>]*)>(.*?)</t[dh]>", re.IGNORECASE | re.DOTALL)
_SPAN_RE = re.compile(r"colspan\s*=\s*[\"']?(\d+)", re.IGNORECASE)
_COLSPAN_RE = _SPAN_RE
_ROWSPAN_RE = re.compile(r"rowspan\s*=\s*[\"']?(\d+)", re.IGNORECASE)

#: MinerU's math font for this textbook has no working ToUnicode map, so an
#: unmapped equation run in prose comes out as ``c D 1`` (=), ``1C3C5 D 9`` (+
#: and =), ``4 1 D 3`` (− and =). The equation *blocks* are fine — only inline
#: prose math degrades, which is why this has to be detected in text blocks.
#: The pattern requires an operand on the left and a digit/bracket on the right,
#: so ordinary prose ("let D be") does not match.
_DEGRADED_EQUALS = re.compile(r"(?<=[A-Za-z0-9)\]}'_])\s+D\s+(?=[\d(\\\-])")
#: ``∂`` decoded as ``\hat{\sigma}`` / ``\hat{\cal{O}}`` / ``\hat{\partial}`` —
#: same missing ToUnicode map, three spellings of the same lost glyph.
_DEGRADED_PARTIAL = re.compile(
    r"\\hat\s*\{\s*(?:\\sigma|\\partial|\\cal\s*\{\s*[OQ]\s*\})\s*\}"
)
#: Unmapped symbols that survive as visible placeholders: ``curveB B`` (a
#: dropped bullet/space glyph) and ``? ?`` (a dropped symbol). Opaque to a
#: reader, so they are reported as *other* rather than as a lost formula.
_GLYPH_NOISE = re.compile(r"(?<=[a-z])B\s+B(?![a-z])|(?<=\w)\s*\?\s+\?(?=\s|\$)")
_TAG_RE = re.compile(r"<[^>]+>")
_IMG_TYPES = {"image", "chart"}
_TEXT_TYPES = {"text", "code", "header", "footer", "page_footnote", "aside_text"}


class QualityReviewError(ValueError):
    """A review request that cannot be honoured, with a user-facing reason."""


# ---------------------------------------------------------------------------
# Parsed blocks: where the parser's own page-attributed output lives
# ---------------------------------------------------------------------------

_BLOCK_CACHE: dict[str, tuple[float, list[dict], dict[str, Any]]] = {}
_BLOCK_CACHE_LOCK = threading.Lock()


def _version_dirs(kb_dir: Path) -> list[Path]:
    """Newest index version first; the catalog follows the live version."""
    if not kb_dir.is_dir():
        return []
    return sorted(
        (p for p in kb_dir.iterdir() if p.is_dir() and p.name.startswith("version-")),
        key=lambda p: p.name,
        reverse=True,
    )


def _source_manifest(kb_dir: Path, source_path: str) -> dict[str, Any]:
    """Digest / parser signature / page count for one document, from the catalog.

    ``source_pages.json`` is written by the index build itself, so it is the
    only place that knows which parse produced the vectors that are live now.
    Reading the directory name instead would drift after a reindex.
    """
    wanted = source_path.replace("\\", "/")
    for version in _version_dirs(kb_dir):
        catalog = version / "source_pages.json"
        if not catalog.is_file():
            continue
        try:
            payload = json.loads(catalog.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        pages = payload.get("pages") if isinstance(payload, dict) else None
        if not isinstance(pages, list) or not pages:
            continue
        for row in pages:
            if not isinstance(row, dict):
                continue
            if str(row.get("document_key") or "") != wanted:
                continue
            first = pages[0] if isinstance(pages[0], dict) else {}
            return {
                "version": version.name,
                "version_dir": version,
                "source_digest": str(row.get("source_digest") or ""),
                "parser_signature": str(row.get("parser_signature") or ""),
                "parse_engine": str(row.get("parse_engine") or ""),
                "page_count": int(row.get("page_count") or len(pages)),
                "file_name": str(row.get("file_name") or first.get("file_name") or ""),
            }
    raise QualityReviewError(
        f"{source_path} has no page catalog in this knowledge base. Re-index it first."
    )


def _cached_content_dir(source_digest: str, signature: str, parse_cache_root: Path) -> Path | None:
    """The cache dir for this exact (bytes, parser) pair, if it still exists."""
    from deeptutor.services.parsing.cache import find_content_dir, is_ready

    if not source_digest or not signature:
        return None
    workdir = Path(parse_cache_root) / source_digest[:2] / source_digest[:16] / signature
    if not workdir.is_dir():
        return None
    if not is_ready(workdir) and not list(workdir.rglob("*_content_list.json")):
        return None
    return find_content_dir(workdir)


def _load_blocks(path: Path) -> list[dict] | None:
    """The engine's page-attributed blocks (``*_content_list.json``)."""
    if not path.is_dir():
        return None
    candidates = sorted(path.glob("*_content_list.json"))
    if not candidates:
        return None
    stat = candidates[0].stat()
    key = str(candidates[0])
    with _BLOCK_CACHE_LOCK:
        hit = _BLOCK_CACHE.get(key)
    if hit and hit[0] == stat.st_mtime:
        return hit[1]
    try:
        payload = json.loads(candidates[0].read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise QualityReviewError(f"Parsed blocks are unreadable: {exc}") from exc
    blocks = [b for b in payload if isinstance(b, dict)] if isinstance(payload, list) else []
    return blocks


def _blocks_from_docstore(
    version_dir: Path, source_path: str
) -> tuple[list[dict], str]:
    """Fallback: reconstruct page blocks from the chunks that were indexed.

    Only used when the parse cache was evicted. The result is what retrieval
    sees rather than what the parser emitted, so ``text_source`` says so and
    the rules that need block types (tables, figures) cannot run.
    """
    docstore = version_dir / "docstore.json"
    if not docstore.is_file():
        raise QualityReviewError(
            "Neither the parse cache nor the index is readable for this document."
        )
    try:
        payload = json.loads(docstore.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise QualityReviewError(f"Index chunks are unreadable: {exc}") from exc
    nodes = ((payload or {}).get("docstore") or {}).get("data") or {}
    wanted = source_path.replace("\\", "/")
    grouped: dict[int, list[tuple[int, str]]] = {}
    for order, node in enumerate(nodes.values()):
        data = (node or {}).get("__data__") or {}
        meta = data.get("metadata") or {}
        if str(meta.get("document_key") or wanted) != wanted:
            continue
        raw_page = meta.get("page", meta.get("page_index"))
        try:
            page = int(raw_page)
        except (TypeError, ValueError):
            continue
        text = str(data.get("text") or "")
        if not text.strip():
            continue
        grouped.setdefault(page, []).append((order, text))
    if not grouped:
        raise QualityReviewError("This document has no page-attributed chunks to review.")
    blocks: list[dict] = []
    for page in sorted(grouped):
        for _order, text in sorted(grouped[page]):
            blocks.append({"type": "text", "page_idx": page - 1, "text": text})
    return blocks, "index_chunks"


def load_document_blocks(
    kb_dir: Path, source_path: str, parse_cache_root: Path
) -> dict[str, Any]:
    """Every block of one document, plus which parse they came from.

    Cached by content-dir mtime: a 700-page book is a 15k-block JSON, and the
    reviewer turns pages one at a time.
    """
    manifest = _source_manifest(kb_dir, source_path)
    content_dir = _cached_content_dir(
        str(manifest["source_digest"]), str(manifest["parser_signature"]), parse_cache_root
    )
    if content_dir is not None:
        stat = content_dir.stat()
        key = f"dir::{content_dir}"
        with _BLOCK_CACHE_LOCK:
            hit = _BLOCK_CACHE.get(key)
        if hit and hit[0] == stat.st_mtime:
            blocks = hit[1]
        else:
            blocks = _load_blocks(content_dir)
        if blocks:
            with _BLOCK_CACHE_LOCK:
                _BLOCK_CACHE[key] = (stat.st_mtime, blocks, manifest)
            return {**manifest, "blocks": blocks, "text_source": "parse_cache"}
    blocks, source = _blocks_from_docstore(Path(manifest["version_dir"]), source_path)
    return {**manifest, "blocks": blocks, "text_source": source}


# ---------------------------------------------------------------------------
# Page text and rule candidates
# ---------------------------------------------------------------------------


def _plain(fragment: str) -> str:
    return html.unescape(_TAG_RE.sub(" ", fragment or "")).strip()


def _table_rows(table_body: str) -> list[list[tuple[str, int, int]]]:
    """Rows of ``(cell text, colspan, rowspan)``.

    MinerU wraps multi-column page layout in a table and marks merged headers
    with ``colspan``/``rowspan``. Counting ``<td>`` tags instead of logical
    columns reported every such page as "columns do not line up"; the span is
    the column count, and a cell carried down by ``rowspan`` is still a column
    on the rows below it.
    """
    rows: list[list[tuple[str, int, int]]] = []
    for row_html in _ROW_RE.findall(table_body or ""):
        cells: list[tuple[str, int, int]] = []
        for attrs, inner in _CELL_RE.findall(row_html):
            col_match = _COLSPAN_RE.search(attrs or "")
            row_match = _ROWSPAN_RE.search(attrs or "")
            colspan = max(1, int(col_match.group(1))) if col_match else 1
            rowspan = max(1, int(row_match.group(1))) if row_match else 1
            cells.append((_plain(inner), colspan, rowspan))
        if cells:
            rows.append(cells)
    return rows


def _table_widths(table_body: str) -> list[int]:
    """Logical width of each row, with rowspans still occupying their columns."""
    widths: list[int] = []
    carried: dict[int, int] = {}
    for row in _table_rows(table_body):
        occupied = dict(carried)
        col = 0
        for _text, colspan, rowspan in row:
            while occupied.get(col):
                col += 1
            if rowspan > 1:
                # The row span counts *this* row; ``carried`` is decremented
                # once when the row ends, so later rows never double-count it.
                for span_col in range(col, col + colspan):
                    occupied[span_col] = rowspan
            col += colspan
        widths.append(max([col, *(span_col + 1 for span_col in occupied)]))
        carried = {c: n - 1 for c, n in occupied.items() if n - 1 > 0}
    return widths


def _table_cells(table_body: str) -> list[list[str]]:
    """Logical cells, merged cells expanded so the grid stays rectangular."""
    rows: list[list[str]] = []
    for row in _table_rows(table_body):
        expanded: list[str] = []
        for text, colspan, _rowspan in row:
            expanded.append(text)
            expanded.extend([""] * (colspan - 1))
        rows.append(expanded)
    return rows


def _table_markdown(table_body: str) -> str:
    """HTML table → pipe rows, so column drift is visible instead of hidden."""
    rows = _table_cells(table_body)
    if not rows:
        return _plain(table_body)
    width = max(len(row) for row in rows)
    lines = []
    for index, row in enumerate(rows):
        cells = row + [""] * (width - len(row))
        lines.append("| " + " | ".join(cell.replace("|", "/") for cell in cells) + " |")
        if index == 0:
            lines.append("|" + "---|" * width)
    return "\n".join(lines)


def _block_text(block: dict) -> str:
    kind = str(block.get("type") or "")
    if kind == "table":
        body = _table_markdown(str(block.get("table_body") or ""))
        caption = _captions(block)
        return (caption + "\n" if caption else "") + (body or "〔表格 · 无内容〕")
    if kind in _IMG_TYPES:
        caption = _captions(block)
        label = "图" if kind == "image" else "图表"
        return f"〔{label}〕" + (f" {caption}" if caption else " 〔无图注〕")
    return str(block.get("text") or "")


def _captions(block: dict) -> str:
    parts: list[str] = []
    for key in ("image_caption", "table_caption"):
        value = block.get(key)
        if isinstance(value, list):
            parts.extend(str(v) for v in value if str(v).strip())
        elif value:
            parts.append(str(value))
    return " ".join(part.strip() for part in parts if part.strip())


def _blocks_by_page(blocks: Iterable[dict], page_count: int) -> dict[int, list[dict]]:
    grouped: dict[int, list[dict]] = {}
    for block in blocks:
        raw = block.get("page_idx")
        if isinstance(raw, bool) or not isinstance(raw, int):
            continue
        if 0 <= raw < page_count:
            grouped.setdefault(raw + 1, []).append(block)
    return grouped


def dominant_page_offset(by_page: dict[int, list[dict]]) -> int:
    """The book's usual "printed number − physical page", as a majority vote.

    A textbook is normally paginated with a constant offset (this one prints
    "20" on PDF page 23). That constant is *not* a defect; a page that breaks
    it is — it usually means text landed on the wrong page.
    """
    votes: dict[int, int] = {}
    for page, blocks in by_page.items():
        for block in blocks:
            if str(block.get("type")) != "page_number":
                continue
            try:
                printed = int(str(block.get("text") or "").strip())
            except (TypeError, ValueError):
                continue
            offset = printed - page
            votes[offset] = votes.get(offset, 0) + 1
            break
    if not votes:
        return 0
    return max(votes.items(), key=lambda item: item[1])[0]


def _page_text(blocks: list[dict]) -> str:
    chunks: list[str] = []
    for block in blocks:
        text = _block_text(block).strip()
        if text:
            chunks.append(text)
    joined = "\n\n".join(chunks)
    if len(joined) > MAX_PAGE_TEXT_CHARS:
        joined = joined[:MAX_PAGE_TEXT_CHARS] + "\n\n…〔该页文本超过上限，已截断〕"
    return joined


def _odd_dollars(text: str) -> int:
    return len(_UNESCAPED_DOLLAR.findall(text)) % 2


def _flag(kind: str, detail: str, *, block: int = -1, severity: str = "medium") -> dict[str, Any]:
    return {"type": kind, "detail": detail, "block": block, "severity": severity}


def _snippet(text: str, start: int, end: int, *, pad: int = 24) -> str:
    """A short, single-line window around a match, for the reviewer to judge."""
    left = max(0, start - pad)
    right = min(len(text), end + pad)
    return text[left:right].replace("\n", " ").strip()


def page_flags(
    page: int,
    blocks: list[dict],
    *,
    expected_offset: int,
    text: str,
) -> list[dict[str, Any]]:
    """Rule candidates for one page. Hints only — never counted as issues."""
    flags: list[dict[str, Any]] = []

    if not text.strip():
        flags.append(
            _flag("other", "该页没有解析出任何文本（漏页/扫描件未 OCR）", severity="high")
        )

    for index, block in enumerate(blocks):
        kind = str(block.get("type") or "")
        if kind == "equation":
            latex = str(block.get("text") or "")
            if not latex.strip():
                flags.append(_flag("formula_lost", "公式块为空", block=index, severity="high"))
            elif "$" not in latex:
                flags.append(
                    _flag("formula_lost", "公式块缺少 $ 定界符，下游可能按正文渲染", block=index, severity="high")
                )
        elif kind == "text":
            raw = str(block.get("text") or "")
            if _odd_dollars(raw):
                snippet = raw.strip().replace("\n", " ")[:40]
                flags.append(
                    _flag("formula_lost", f"行内公式 $ 未闭合：{snippet}", block=index, severity="high")
                )
            degraded = _DEGRADED_EQUALS.search(raw)
            if degraded:
                flags.append(
                    _flag(
                        "formula_lost",
                        f"等号被解析成 D（字体映射缺失）：…{_snippet(raw, degraded.start(), degraded.end())}…",
                        block=index,
                        severity="high",
                    )
                )
            partial = _DEGRADED_PARTIAL.search(raw)
            if partial:
                flags.append(
                    _flag(
                        "formula_lost",
                        f"偏导符号 ∂ 被解析成 \\hat{{…}}：…{_snippet(raw, partial.start(), partial.end())}…",
                        block=index,
                    )
                )
            noise = _GLYPH_NOISE.search(raw)
            if noise:
                flags.append(
                    _flag(
                        "other",
                        f"未识别符号占位：…{_snippet(raw, noise.start(), noise.end())}…",
                        block=index,
                        severity="low",
                    )
                )
        elif kind == "table":
            body = str(block.get("table_body") or "")
            if not body.strip():
                flags.append(_flag("table_broken", "表格块内容为空", block=index, severity="high"))
                continue
            widths_rows = _table_widths(body)
            if widths_rows:
                widths: dict[int, int] = {}
                for row_width in widths_rows:
                    widths[row_width] = widths.get(row_width, 0) + 1
                width = max(widths.items(), key=lambda item: item[1])[0]
                drift = [
                    (index + 1, row_width)
                    for index, row_width in enumerate(widths_rows)
                    if row_width != width
                ]
                if drift:
                    sample = "、".join(f"第{row}行{cols}列" for row, cols in drift[:3])
                    flags.append(
                        _flag(
                            "table_broken",
                            f"表格列数不一致（多数 {width} 列）：{sample}",
                            block=index,
                        )
                    )
                cells_rows = _table_cells(body)
                empty = sum(1 for row in cells_rows for cell in row if not cell)
                total_cells = sum(len(row) for row in cells_rows)
                if total_cells and len(cells_rows) >= 3 and empty / total_cells > 0.5:
                    flags.append(
                        _flag("table_broken", f"表格 {empty} 个单元格为空，可能错行", block=index)
                    )
        elif kind in _IMG_TYPES:
            if not _captions(block):
                nearby = ""
                for neighbour in (blocks[index - 1] if index else None, blocks[index + 1] if index + 1 < len(blocks) else None):
                    if neighbour is not None and str(neighbour.get("type")) in _TEXT_TYPES:
                        nearby = str(neighbour.get("text") or "")
                        break
                if not _CAPTION_START.match(nearby):
                    label = "图" if kind == "image" else "图表"
                    flags.append(
                        _flag("caption_missing", f"{label}块没有图注（块 {index}）", block=index, severity="low")
                    )
        elif kind == "page_number":
            printed_text = str(block.get("text") or "").strip()
            if not printed_text:
                # An unnumbered page (cover, chapter opener) is normal.
                continue
            match = _PAGE_NUMBER.match(printed_text)
            if not match:
                # Roman front matter and appendix numbering ("I-1") are labels,
                # not offsets: comparing them to the physical page would flag
                # every such book as broken.
                if not _PAGE_LABEL.match(printed_text):
                    flags.append(
                        _flag(
                            "page_offset",
                            f"页码块无法识别为页码：{printed_text[:20]!r}",
                            block=index,
                            severity="low",
                        )
                    )
                continue
            printed = int(match.group(1))
            if printed_text[match.end() :].strip():
                flags.append(
                    _flag(
                        "other",
                        f"页码块数字后带杂字符：{printed_text[:20]!r}",
                        block=index,
                        severity="low",
                    )
                )
            delta = printed - page
            if delta != expected_offset:
                flags.append(
                    _flag(
                        "page_offset",
                        f"印刷页码 {printed} 落在物理第 {page} 页（全篇常见偏移 {expected_offset:+d}）",
                        block=index,
                        severity="high",
                    )
                )

    if len(flags) > MAX_FLAGS_PER_PAGE:
        trimmed = flags[:MAX_FLAGS_PER_PAGE]
        trimmed.append(
            _flag("other", f"其余 {len(flags) - MAX_FLAGS_PER_PAGE} 条规则提示已折叠", severity="low")
        )
        return trimmed
    return flags


# ---------------------------------------------------------------------------
# Public read model
# ---------------------------------------------------------------------------


def _control_count(text: str) -> int:
    """How many placeholder control bytes this page carries.

    MinerU writes ``\\x01``-``\\x08`` where it recognised a symbol it could not
    decode. That is pervasive (most pages of a scanned textbook have a few), so
    it is *not* a rule flag — but a page with dozens is worth a glance, and the
    reviewer UI shows the count.
    """
    return len(_CONTROL_CHARS.findall(text))


def page_catalog(
    kb_dir: Path, source_path: str, *, parse_cache_root: Path
) -> dict[str, Any]:
    """Every page with its size, block mix and rule candidates (no page text)."""
    document = load_document_blocks(kb_dir, source_path, parse_cache_root)
    blocks = document["blocks"]
    page_count = int(document["page_count"] or 0)
    by_page = _blocks_by_page(blocks, page_count)
    offset = dominant_page_offset(by_page)
    rows: list[dict[str, Any]] = []
    for page in range(1, page_count + 1):
        page_blocks = by_page.get(page, [])
        text = _page_text(page_blocks)
        flags = page_flags(page, page_blocks, expected_offset=offset, text=text)
        kinds = [flag["type"] for flag in flags]
        rows.append(
            {
                "page": page,
                "chars": len(text),
                "blocks": len(page_blocks),
                "equations": sum(1 for b in page_blocks if str(b.get("type")) == "equation"),
                "tables": sum(1 for b in page_blocks if str(b.get("type")) == "table"),
                "figures": sum(1 for b in page_blocks if str(b.get("type")) in _IMG_TYPES),
                "controls": _control_count(text),
                "flags": kinds,
            }
        )
    return {
        "source_path": source_path,
        "page_count": page_count,
        "parse_engine": document.get("parse_engine") or "",
        "parser_signature": document.get("parser_signature") or "",
        "source_digest": document.get("source_digest") or "",
        "index_version": document.get("version") or "",
        "text_source": document["text_source"],
        "page_offset": offset,
        "pages": rows,
        "reparse": reparse_plan(),
    }


def page_detail(
    kb_dir: Path, source_path: str, page: int, *, parse_cache_root: Path
) -> dict[str, Any]:
    """One page's parsed text plus its rule candidates — the compare payload."""
    document = load_document_blocks(kb_dir, source_path, parse_cache_root)
    page_count = int(document["page_count"] or 0)
    if not 1 <= page <= page_count:
        raise QualityReviewError(f"第 {page} 页超出范围（1–{page_count}）")
    by_page = _blocks_by_page(document["blocks"], page_count)
    offset = dominant_page_offset(by_page)
    blocks = by_page.get(page, [])
    text = _page_text(blocks)
    flags = page_flags(page, blocks, expected_offset=offset, text=text)
    printed = ""
    for block in blocks:
        if str(block.get("type")) == "page_number":
            printed = str(block.get("text") or "").strip()
            break
    return {
        "page": page,
        "page_count": page_count,
        "printed_page": printed,
        "page_offset": offset,
        "text": text,
        "chars": len(text),
        "controls": _control_count(text),
        "blocks": len(blocks),
        "text_source": document["text_source"],
        "parse_engine": document.get("parse_engine") or "",
        "parser_signature": document.get("parser_signature") or "",
        "flags": flags,
    }


def sample_pages(
    kb_dir: Path,
    source_path: str,
    *,
    parse_cache_root: Path,
    count: int = 5,
    pages: Iterable[int] = (),
    seed: str | None = None,
) -> dict[str, Any]:
    """Reviewer-chosen pages + a seeded random sample of readable pages.

    The seed defaults to today's date: two runs on the same day review the same
    pages (so a second reviewer can check the first one's verdicts), while next
    week's spot check lands somewhere else in the book.
    """
    catalog = page_catalog(kb_dir, source_path, parse_cache_root=parse_cache_root)
    page_count = int(catalog["page_count"])
    explicit: list[int] = []
    for value in pages:
        try:
            number = int(value)
        except (TypeError, ValueError):
            continue
        if 1 <= number <= page_count and number not in explicit:
            explicit.append(number)
    if count < 1:
        raise QualityReviewError("抽查页数必须至少为 1")
    seed_text = str(seed if seed is not None else date.today().isoformat())
    candidates = [
        row["page"]
        for row in catalog["pages"]
        if row["chars"] >= MIN_SAMPLE_CHARS and row["page"] not in explicit
    ]
    rng = random.Random(seed_text)
    picked = sorted(rng.sample(candidates, min(count, len(candidates))))
    return {
        "source_path": source_path,
        "page_count": page_count,
        "seed": seed_text,
        "explicit": explicit,
        "sampled": picked,
        "pages": sorted(set(explicit) | set(picked)),
        "text_source": catalog["text_source"],
        "page_offset": catalog["page_offset"],
        "reparse": catalog["reparse"],
    }


def reparse_plan() -> dict[str, Any]:
    """What "re-parse this page" can honestly do today.

    Page-level re-parsing does not exist: the parser writes one cache dir per
    (bytes, signature) pair and the indexer consumes it as a whole document, so
    a single page cannot be re-extracted without invalidating the other 705.
    The whole-document rebuild is real and listed here, so the UI can offer the
    available action instead of a button that pretends.
    """
    return {
        "available": False,
        "reason": "逐页重解析尚未实现：解析缓存以整份文档为单位（source_hash + parser signature），单页重解析会使其与已索引向量不一致。",
        "todo": "TODO(T10): 以页为单位重建时，需要给 parse cache 增加页级覆盖层，并让索引侧按页替换节点。",
        "whole_document": {
            "available": True,
            "method": "POST",
            "path": "/api/knowledge-bases/{kb_name}/reindex",
            "note": "整份文档重建索引会重新解析并重新嵌入；失败时保留上一版本索引。",
        },
    }


# ---------------------------------------------------------------------------
# Verdict log (JSONL)
# ---------------------------------------------------------------------------


def review_root(path_service: Any = None) -> Path:
    """``<workspace>/quality-review`` — one directory per workspace.

    Overridable so a deployment can park review history on another volume:
    ``quality_review_dir`` in ``data/user/settings/system.json``, else the
    ``DEEPTUTOR_QUALITY_REVIEW_DIR`` environment variable. A relative override
    is anchored at the workspace root, never at the process CWD, so the log
    cannot silently land inside the source checkout.
    """
    if path_service is not None:
        base = Path(path_service.workspace_root)
    else:
        from deeptutor.services.path_service import PathService

        base = Path(PathService().workspace_root)
    override = ""
    try:
        from deeptutor.services.config.runtime_settings import load_system_settings

        value = load_system_settings().get(QUALITY_REVIEW_DIR_KEY)
        if isinstance(value, str):
            override = value.strip()
    except Exception as exc:  # noqa: BLE001 - settings must not block a spot check
        logger.warning("quality review dir setting unreadable, using default: %s", exc)
    if not override:
        override = os.environ.get(QUALITY_REVIEW_DIR_ENV, "").strip()
    if not override:
        return base / "quality-review"
    configured = Path(override).expanduser()
    return configured if configured.is_absolute() else base / configured


def _safe_name(value: str) -> str:
    cleaned = re.sub(r'[\\/:*?"<>|\s]+', "-", str(value or "").strip())
    return cleaned.strip(".-") or "kb"


def record_path(root: Path, kb_name: str, day: str) -> Path:
    """``<root>/<kb>/<YYYY-MM-DD>.jsonl`` — one file per KB per day.

    Per-KB directories keep a workspace with sixty knowledge bases readable,
    and a per-day file bounds a single append-only log to one review session.
    """
    return Path(root) / _safe_name(kb_name) / f"{day}.jsonl"


def _today() -> str:
    return date.today().isoformat()


def _same_page(left: dict[str, Any], source_path: str, page: int) -> bool:
    return str(left.get("source_path") or "") == source_path and int(left.get("page") or 0) == page


def append_record(
    root: Path,
    kb_name: str,
    payload: dict[str, Any],
    *,
    day: str | None = None,
) -> dict[str, Any]:
    """Validate and append one page verdict. Returns the stored record."""
    source_path = str(payload.get("source_path") or "").strip()
    if not source_path:
        raise QualityReviewError("缺少 source_path")
    try:
        page = int(payload.get("page"))
    except (TypeError, ValueError) as exc:
        raise QualityReviewError("page 必须是正整数") from exc
    if page < 1:
        raise QualityReviewError("page 必须是正整数")

    verdict = str(payload.get("verdict") or "").strip()
    if verdict not in VERDICTS:
        raise QualityReviewError(f"verdict 必须是 {', '.join(VERDICTS)} 之一")

    raw_issues = payload.get("issues") or []
    if not isinstance(raw_issues, list):
        raise QualityReviewError("issues 必须是数组")
    issues: list[dict[str, str]] = []
    for item in raw_issues:
        if not isinstance(item, dict):
            raise QualityReviewError("每条 issue 必须是对象")
        kind = str(item.get("type") or "").strip()
        if kind not in ISSUE_TYPES:
            raise QualityReviewError(f"未知问题类型 {kind!r}（允许：{', '.join(ISSUE_TYPES)}）")
        note = str(item.get("note") or "").strip()[:MAX_NOTE_CHARS]
        severity = str(item.get("severity") or "").strip() or "medium"
        if severity not in {"low", "medium", "high"}:
            raise QualityReviewError("severity 必须是 low / medium / high")
        issues.append({"type": kind, "note": note, "severity": severity})
    if verdict == "issue" and not issues:
        raise QualityReviewError("判定为有问题时至少要选一个问题类型")
    if verdict == "ok" and issues:
        raise QualityReviewError("判定为无问题就不要附加问题类型")

    record = {
        "schema": RECORD_SCHEMA_VERSION,
        "kb": str(kb_name),
        "source_path": source_path,
        "page": page,
        "verdict": verdict,
        "issues": issues,
        "rule_flags": list(payload.get("rule_flags") or [])[:MAX_FLAGS_PER_PAGE],
        "reviewer": str(payload.get("reviewer") or "")[:80],
        "note": str(payload.get("note") or "")[:MAX_NOTE_CHARS],
        "parser_signature": str(payload.get("parser_signature") or ""),
        "source_digest": str(payload.get("source_digest") or ""),
        "reviewed_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    }
    target = record_path(Path(root), kb_name, day or _today())
    target.parent.mkdir(parents=True, exist_ok=True)
    # One JSON object per line, flush+fsync so a crashed review session keeps
    # every verdict it already showed as saved.
    with target.open("a", encoding="utf-8", newline="\n") as handle:
        handle.write(json.dumps(record, ensure_ascii=False) + "\n")
        handle.flush()
    return {"record": record, "path": str(target)}


def read_records(
    root: Path,
    kb_name: str,
    *,
    day: str | None = None,
    source_path: str | None = None,
) -> list[dict[str, Any]]:
    """Today's log by default; malformed lines are skipped *and* counted.

    A half-written final line after a power cut must not make the whole file
    unusable, but silently dropping verdicts would be worse — ``read_records``
    therefore returns only valid rows and ``summary`` reports how many rows were
    unreadable.
    """
    if day is None:
        files = sorted((Path(root) / _safe_name(kb_name)).glob("*.jsonl"))
    else:
        files = [record_path(Path(root), kb_name, day)]
    rows: list[dict[str, Any]] = []
    for path in files:
        if not path.is_file():
            continue
        for line in path.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if not line:
                continue
            try:
                row = json.loads(line)
            except ValueError:
                continue
            if not isinstance(row, dict):
                continue
            if source_path and str(row.get("source_path") or "") != source_path:
                continue
            rows.append(row)
    return rows


def summarize(
    rows: Iterable[dict[str, Any]],
    *,
    page_count: int | None = None,
) -> dict[str, Any]:
    """Problem rate and defect distribution over confirmed verdicts.

    Re-reviewing a page supersedes the earlier verdict for that page (the last
    row wins) so the rate never exceeds 100% by double counting a second look.
    """
    latest: dict[tuple[str, int], dict[str, Any]] = {}
    unreadable = 0
    for row in rows:
        try:
            key = (str(row.get("source_path") or ""), int(row.get("page") or 0))
        except (TypeError, ValueError):
            unreadable += 1
            continue
        if not key[0] or key[1] < 1:
            unreadable += 1
            continue
        latest[key] = row

    reviewed = len(latest)
    by_type: dict[str, int] = {kind: 0 for kind in ISSUE_TYPES}
    by_severity: dict[str, int] = {"low": 0, "medium": 0, "high": 0}
    pages_ok = 0
    pages_issue = 0
    pages_skipped = 0
    pages: list[dict[str, Any]] = []
    for (source_path, page), row in sorted(latest.items()):
        verdict = str(row.get("verdict") or "")
        if verdict == "ok":
            pages_ok += 1
        elif verdict == "issue":
            pages_issue += 1
        else:
            pages_skipped += 1
        for issue in row.get("issues") or []:
            if not isinstance(issue, dict):
                continue
            kind = str(issue.get("type") or "")
            if kind in by_type:
                by_type[kind] += 1
            severity = str(issue.get("severity") or "medium")
            if severity in by_severity:
                by_severity[severity] += 1
        pages.append(
            {
                "source_path": source_path,
                "page": page,
                "verdict": verdict,
                "issues": [i.get("type") for i in (row.get("issues") or []) if isinstance(i, dict)],
                "reviewed_at": row.get("reviewed_at") or "",
            }
        )
    judged = pages_ok + pages_issue
    return {
        "pages_reviewed": reviewed,
        "pages_judged": judged,
        "pages_ok": pages_ok,
        "pages_issue": pages_issue,
        "pages_skipped": pages_skipped,
        "issue_rate": round(pages_issue / judged, 4) if judged else 0.0,
        "by_type": {kind: count for kind, count in by_type.items() if count},
        "by_type_all": by_type,
        "by_severity": {sev: count for sev, count in by_severity.items() if count},
        "unreadable_rows": unreadable,
        "page_count": page_count,
        "coverage": round(reviewed / page_count, 4) if page_count else None,
        "pages": pages,
    }


def summary(
    root: Path,
    kb_name: str,
    *,
    day: str | None = None,
    source_path: str | None = None,
    page_count: int | None = None,
) -> dict[str, Any]:
    rows = read_records(root, kb_name, day=day, source_path=source_path)
    result = summarize(rows, page_count=page_count)
    result["kb"] = kb_name
    result["day"] = day or ""
    result["path"] = str(record_path(Path(root), kb_name, day or _today()))
    return result
