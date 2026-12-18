"""Apache-2.0 clean-room Document Layout AST for structured textbooks & papers.

Inspired conceptually by structured document representation systems (such as Docling),
this module is a 100% original Apache-2.0 clean-room Python implementation with zero
AGPL source code or third-party parser dependencies.

Parses multi-page documents (Markdown pages, plain paginated text, or Lucern's
engine-agnostic ``ParsedDocument.blocks``) into:

    DocumentAst(title, toc_tree, sections, blocks)

distinguishing heading hierarchy, prose paragraphs, display/interline math formulas,
tables, and figure/table captions, while preserving 1-based ``page_no`` provenance
and full ``heading_path`` section breadcrumbs on every block.
"""

from __future__ import annotations

from collections.abc import Iterator, Mapping, Sequence
from dataclasses import dataclass, field
import re
from typing import Any, Literal

BlockType = Literal["heading", "paragraph", "formula", "table", "caption", "list", "code"]

_MD_HEADING_RE = re.compile(r"^(#{1,6})\s+(.+?)\s*#*\s*$")
_ZH_CHAPTER_RE = re.compile(r"^第\s*[零一二三四五六七八九十百千万0-9]+\s*[篇部章](?:(?:\s+|[:：、.\-—])\s*(.+))?$")
_ZH_SECTION_RE = re.compile(r"^第\s*[零一二三四五六七八九十百千万0-9]+\s*节(?:(?:\s+|[:：、.\-—])\s*(.+))?$")
_EN_CHAPTER_RE = re.compile(
    r"^(?:Chapter|Part)\s+[0-9IVXLC]+(?:\.[0-9]+)?(?:(?P<sep>\s*[:：.\-—]\s*|\s+)(?P<title>.+))?$",
    re.IGNORECASE,
)
_NUM_HEADING_RE = re.compile(r"^(?P<sec>§\s*)?(?P<num>[0-9]+(?:\.[0-9]+){1,3})\s+(?P<title>\S.{0,80})$")
_UNIT_TOKEN_RE = re.compile(
    r"^(?:m/s\^?\d*|m·s|m|cm|mm|km|nm|μm|kg|g|mg|mol|L|mL|Pa|kPa|MPa|Hz|kHz|MHz|GHz|V|mV|A|mA|W|kW|J|kJ|N|K|s|ms|ns|min|h|hr|%|°C|°F|Ω|kΩ|eV|MeV)\b"
)
_CAPTION_RE = re.compile(
    r"^(?:(?P<zh_kind>图|表)\s*[0-9一二三四五六七八九十]+(?:[.\-—][0-9]+)?(?P<zh_sep>\s*[:：.\-—]|\s+)|"
    r"(?P<en_kind>Figure|Fig\.|Table|Tab\.)\s*[0-9]+(?:\.[0-9]+)?(?P<en_sep>\s*[:：.\-—]|\s+))(?P<rest>\S.*)$",
    re.IGNORECASE,
)
_NARRATIVE_CAP_VERBS = frozenset(
    {
        "shows",
        "show",
        "illustrates",
        "illustrate",
        "demonstrates",
        "demonstrate",
        "summarizes",
        "summarize",
        "presents",
        "present",
        "depicts",
        "depict",
        "compares",
        "compare",
        "indicates",
        "indicate",
        "lists",
        "list",
        "contains",
        "contain",
        "gives",
        "give",
        "reports",
        "report",
        "is",
        "are",
        "was",
        "were",
        "can",
        "will",
        "has",
        "have",
        "in",
        "and",
        "to",
        "of",
        "from",
    }
)
_LIST_ITEM_RE = re.compile(r"^(?:[-*+]|[0-9]+[.)])\s+.+")
_PAGE_MARKER_RE = re.compile(
    r"^(?:<!--\s*page\s*[:=]?\s*(\d+)\s*-->|---\s*page\s+(\d+)\s*---)$",
    re.IGNORECASE,
)
_TABLE_SEP_RE = re.compile(r"^\|?\s*:?-{2,}:?\s*(?:\|\s*:?-{2,}:?\s*)+\|?$")
_BEGIN_ENV_RE = re.compile(r"^\\begin\{(equation\*?|align\*?|gather\*?|multline\*?)\}")
_END_ENV_RE = re.compile(r"\\end\{(equation\*?|align\*?|gather\*?|multline\*?)\}\s*$")


@dataclass(frozen=True, slots=True)
class LayoutBlock:
    """Atomic typed document layout element with page provenance and heading breadcrumb."""

    block_id: str
    block_type: BlockType
    text: str
    page_no: int
    heading_path: tuple[str, ...]
    section_id: str
    level: int | None = None
    bbox: tuple[float, float, float, float] | None = None
    latex: str | None = None
    table_rows: tuple[tuple[str, ...], ...] | None = None
    caption_target: Literal["figure", "table"] | None = None
    metadata: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "block_id": self.block_id,
            "block_type": self.block_type,
            "text": self.text,
            "page_no": self.page_no,
            "heading_path": list(self.heading_path),
            "section_id": self.section_id,
            "level": self.level,
            "bbox": list(self.bbox) if self.bbox is not None else None,
            "latex": self.latex,
            "table_rows": [list(r) for r in self.table_rows] if self.table_rows is not None else None,
            "caption_target": self.caption_target,
            "metadata": dict(self.metadata),
        }

    @classmethod
    def from_dict(cls, raw: Mapping[str, Any]) -> LayoutBlock:
        bbox_raw = raw.get("bbox")
        bbox = (
            (float(bbox_raw[0]), float(bbox_raw[1]), float(bbox_raw[2]), float(bbox_raw[3]))
            if isinstance(bbox_raw, (list, tuple)) and len(bbox_raw) == 4
            else None
        )
        rows_raw = raw.get("table_rows")
        table_rows = (
            tuple(tuple(str(cell) for cell in row) for row in rows_raw)
            if isinstance(rows_raw, (list, tuple))
            else None
        )
        return cls(
            block_id=str(raw["block_id"]),
            block_type=raw["block_type"],  # type: ignore[arg-type]
            text=str(raw.get("text") or ""),
            page_no=max(1, int(raw.get("page_no", 1))),
            heading_path=tuple(str(p) for p in (raw.get("heading_path") or ())),
            section_id=str(raw.get("section_id") or "sec-0"),
            level=int(raw["level"]) if raw.get("level") is not None else None,
            bbox=bbox,
            latex=str(raw["latex"]) if raw.get("latex") is not None else None,
            table_rows=table_rows,
            caption_target=raw.get("caption_target"),  # type: ignore[arg-type]
            metadata=dict(raw.get("metadata") or {}),
        )


@dataclass(slots=True)
class TocNode:
    """Hierarchical Table-of-Contents node spanning a section and its child subsections."""

    node_id: str
    title: str
    level: int
    page_start: int
    page_end: int
    heading_path: tuple[str, ...]
    section_id: str
    children: list[TocNode] = field(default_factory=list)
    block_ids: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "node_id": self.node_id,
            "title": self.title,
            "level": self.level,
            "page_start": self.page_start,
            "page_end": self.page_end,
            "heading_path": list(self.heading_path),
            "section_id": self.section_id,
            "children": [child.to_dict() for child in self.children],
            "block_ids": list(self.block_ids),
        }

    @classmethod
    def from_dict(cls, raw: Mapping[str, Any]) -> TocNode:
        return cls(
            node_id=str(raw["node_id"]),
            title=str(raw["title"]),
            level=int(raw.get("level", 1)),
            page_start=max(1, int(raw.get("page_start", 1))),
            page_end=max(1, int(raw.get("page_end", 1))),
            heading_path=tuple(str(p) for p in (raw.get("heading_path") or ())),
            section_id=str(raw.get("section_id") or raw["node_id"]),
            children=[cls.from_dict(c) for c in (raw.get("children") or [])],
            block_ids=[str(bid) for bid in (raw.get("block_ids") or [])],
        )


@dataclass(slots=True)
class DocumentSection:
    """Flat section container linked to its TOC node and constituent typed blocks."""

    section_id: str
    title: str
    level: int
    heading_path: tuple[str, ...]
    page_start: int
    page_end: int
    blocks: list[LayoutBlock] = field(default_factory=list)
    summary: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "section_id": self.section_id,
            "title": self.title,
            "level": self.level,
            "heading_path": list(self.heading_path),
            "page_start": self.page_start,
            "page_end": self.page_end,
            "block_ids": [b.block_id for b in self.blocks],
            "summary": self.summary,
        }


@dataclass(slots=True)
class DocumentAst:
    """Canonical structured layout AST for long textbooks and academic papers."""

    title: str
    toc_tree: list[TocNode]
    sections: list[DocumentSection]
    blocks: list[LayoutBlock]
    page_count: int = 1
    subject_id: str | None = None
    material_id: str | None = None
    metadata: dict[str, Any] = field(default_factory=dict)

    def iter_toc_nodes(self) -> Iterator[TocNode]:
        """Yield all TOC nodes in pre-order traversal."""
        def _walk(nodes: Sequence[TocNode]) -> Iterator[TocNode]:
            for node in nodes:
                yield node
                yield from _walk(node.children)

        return _walk(self.toc_tree)

    def get_section(self, section_id: str) -> DocumentSection | None:
        for sec in self.sections:
            if sec.section_id == section_id:
                return sec
        return None

    def get_subtree_section_ids(self, node_id: str) -> list[str]:
        """Return ``section_id`` of ``node_id`` plus all descendant TOC nodes."""
        target: TocNode | None = None
        for node in self.iter_toc_nodes():
            if node.node_id == node_id or node.section_id == node_id:
                target = node
                break
        if target is None:
            return []

        ids: list[str] = []

        def _collect(n: TocNode) -> None:
            ids.append(n.section_id)
            for child in n.children:
                _collect(child)

        _collect(target)
        return ids

    def to_dict(self) -> dict[str, Any]:
        return {
            "title": self.title,
            "page_count": self.page_count,
            "subject_id": self.subject_id,
            "material_id": self.material_id,
            "metadata": dict(self.metadata),
            "toc_tree": [n.to_dict() for n in self.toc_tree],
            "sections": [s.to_dict() for s in self.sections],
            "blocks": [b.to_dict() for b in self.blocks],
        }

    @classmethod
    def from_dict(cls, raw: Mapping[str, Any]) -> DocumentAst:
        blocks = [LayoutBlock.from_dict(b) for b in (raw.get("blocks") or [])]
        block_by_id = {b.block_id: b for b in blocks}
        toc_tree = [TocNode.from_dict(n) for n in (raw.get("toc_tree") or [])]
        sections: list[DocumentSection] = []
        for sraw in raw.get("sections") or []:
            sblocks = [block_by_id[bid] for bid in (sraw.get("block_ids") or []) if bid in block_by_id]
            sections.append(
                DocumentSection(
                    section_id=str(sraw["section_id"]),
                    title=str(sraw.get("title") or ""),
                    level=int(sraw.get("level", 1)),
                    heading_path=tuple(str(p) for p in (sraw.get("heading_path") or ())),
                    page_start=max(1, int(sraw.get("page_start", 1))),
                    page_end=max(1, int(sraw.get("page_end", 1))),
                    blocks=sblocks,
                    summary=str(sraw.get("summary") or ""),
                )
            )
        raw_page_count = raw.get("page_count")
        default_page_count = max((b.page_no for b in blocks), default=0)
        resolved_page_count = _safe_int(raw_page_count, default_page_count)
        return cls(
            title=str(raw.get("title") or ""),
            toc_tree=toc_tree,
            sections=sections,
            blocks=blocks,
            page_count=max(0, resolved_page_count if resolved_page_count is not None else default_page_count),
            subject_id=str(raw["subject_id"]) if raw.get("subject_id") else None,
            material_id=str(raw["material_id"]) if raw.get("material_id") else None,
            metadata=dict(raw.get("metadata") or {}),
        )


def _safe_int(value: Any, default: int | None = None) -> int | None:
    if value is None or isinstance(value, bool):
        return default
    if isinstance(value, int):
        return value
    if isinstance(value, float):
        return int(value) if value.is_integer() else default
    if isinstance(value, str):
        cleaned = value.strip()
        if not cleaned:
            return default
        try:
            return int(cleaned)
        except ValueError:
            return default
    return default


def _safe_bbox(raw: Any) -> tuple[float, float, float, float] | None:
    if not isinstance(raw, (list, tuple)) or len(raw) != 4:
        return None
    try:
        return (float(raw[0]), float(raw[1]), float(raw[2]), float(raw[3]))
    except (TypeError, ValueError):
        return None


def _detect_heading(line: str) -> tuple[int, str] | None:
    stripped = line.strip()
    if not stripped:
        return None
    md = _MD_HEADING_RE.match(stripped)
    if md:
        return len(md.group(1)), md.group(2).strip()
    if len(stripped) <= 90 and not stripped.endswith(("。", ".", "；", ";", "，", ",")):
        if _ZH_CHAPTER_RE.match(stripped):
            return 1, stripped
        if _ZH_SECTION_RE.match(stripped):
            return 2, stripped
        en_ch = _EN_CHAPTER_RE.match(stripped)
        if en_ch:
            sep = (en_ch.group("sep") or "").strip()
            ch_title = (en_ch.group("title") or "").strip()
            if not ch_title or sep or ch_title[0].isupper() or ch_title[0].isdigit() or ("\u4e00" <= ch_title[0] <= "\u9fff"):
                return 1, stripped
        num = _NUM_HEADING_RE.match(stripped)
        if num:
            dots = num.group("num").count(".")
            title_part = num.group("title").strip()
            has_sec_mark = bool(num.group("sec"))
            # Avoid mistaking decimal quantities ("9.8 m/s^2 is gravity", "3.14 kg of copper") for headings
            if dots <= 3 and len(title_part) <= 64:
                if has_sec_mark:
                    return min(6, dots + 1), stripped
                if _UNIT_TOKEN_RE.match(title_part):
                    return None
                first_ch = title_part[0]
                is_cjk = "\u4e00" <= first_ch <= "\u9fff"
                is_upper = first_ch.isupper()
                is_digit_label = first_ch.isdigit() and bool(re.match(r"^[0-9]+[-A-Z\u4e00-\u9fff]", title_part))
                if is_cjk or is_upper or is_digit_label:
                    return min(6, dots + 1), stripped
    return None


def _detect_caption(line: str) -> Literal["figure", "table"] | None:
    stripped = line.strip()
    m = _CAPTION_RE.match(stripped)
    if not m:
        return None
    zh_kind = m.group("zh_kind")
    en_kind = (m.group("en_kind") or "").lower()
    if en_kind:
        sep = (m.group("en_sep") or "").strip()
        rest = (m.group("rest") or "").strip()
        first_word = re.split(r"[\s,.;:!?()]+", rest, maxsplit=1)[0].lower()
        # Reject English narrative prose like "Figure 1 shows that..." when no caption delimiter is present
        if not sep and first_word in _NARRATIVE_CAP_VERBS:
            return None
    if zh_kind == "表" or en_kind.startswith("tab"):
        return "table"
    return "figure"


def _parse_pipe_row(line: str) -> tuple[str, ...]:
    trimmed = line.strip()
    if trimmed.startswith("|"):
        trimmed = trimmed[1:]
    if trimmed.endswith("|") and not trimmed.endswith(r"\|"):
        trimmed = trimmed[:-1]
    cells: list[str] = []
    buf: list[str] = []
    in_math = False
    idx = 0
    length = len(trimmed)
    while idx < length:
        ch = trimmed[idx]
        if ch == "\\" and idx + 1 < length and trimmed[idx + 1] in ("|", "$"):
            buf.append(trimmed[idx + 1])
            idx += 2
            continue
        if ch == "$":
            in_math = not in_math
            buf.append(ch)
            idx += 1
            continue
        if ch == "|" and not in_math:
            cells.append("".join(buf).strip())
            buf.clear()
            idx += 1
            continue
        buf.append(ch)
        idx += 1
    cells.append("".join(buf).strip())
    return tuple(cells)


def _match_single_line_display_formula(stripped: str) -> str | None:
    if stripped.startswith("$$") and stripped.endswith("$$") and len(stripped) > 4 and stripped.count("$$") == 2:
        inner = stripped[2:-2].strip()
        return inner if inner else None
    if (
        stripped.startswith(r"\[")
        and stripped.endswith(r"\]")
        and len(stripped) > 4
        and stripped.count(r"\[") == 1
        and stripped.count(r"\]") == 1
    ):
        inner = stripped[2:-2].strip()
        return inner if inner else None
    return None


def _has_closing_marker(lines: Sequence[str], start_idx: int, end_marker: str) -> bool:
    for j in range(start_idx, len(lines)):
        cur = lines[j].strip()
        if not cur:
            continue
        if cur.startswith("```") or _detect_heading(cur) is not None:
            return False
        if _match_single_line_display_formula(cur) is not None:
            return False
        if cur.endswith(end_marker):
            return True
    return False


def _has_closing_env(lines: Sequence[str], start_idx: int, env_name: str) -> bool:
    close_token = f"\\end{{{env_name}}}"
    for j in range(start_idx, len(lines)):
        cur = lines[j].strip()
        if not cur:
            continue
        if cur.startswith("```") or _detect_heading(cur) is not None:
            return False
        if close_token in cur:
            return True
    return False


def _build_section_summary(blocks: Sequence[LayoutBlock], max_chars: int = 220) -> str:
    snippets: list[str] = []
    total = 0
    for blk in blocks:
        if blk.block_type == "heading":
            continue
        piece = re.sub(r"\s+", " ", blk.text).strip()
        if not piece:
            continue
        snippets.append(piece)
        total += len(piece)
        if total >= max_chars:
            break
    joined = " ".join(snippets)
    if len(joined) > max_chars:
        return joined[: max_chars - 1].rstrip() + "…"
    return joined


def _propagate_toc_page_ranges(nodes: Sequence[TocNode]) -> tuple[int, int]:
    if not nodes:
        return 1, 1
    min_p = 10**9
    max_p = 1
    for node in nodes:
        if node.children:
            c_start, c_end = _propagate_toc_page_ranges(node.children)
            node.page_start = min(node.page_start, c_start)
            node.page_end = max(node.page_end, c_end)
        min_p = min(min_p, node.page_start)
        max_p = max(max_p, node.page_end)
    return min_p, max_p


class DocLayoutAstParser:
    """Clean-room structured layout AST builder supporting paginated text & block lists."""

    def parse_pages(
        self,
        pages: Sequence[str | tuple[int, str]],
        *,
        title: str = "",
        subject_id: str | None = None,
        material_id: str | None = None,
        metadata: Mapping[str, Any] | None = None,
    ) -> DocumentAst:
        normalized_pages: list[tuple[int, str]] = []
        for idx, item in enumerate(pages, start=1):
            if isinstance(item, tuple) and len(item) == 2:
                normalized_pages.append((max(1, int(item[0])), str(item[1] or "")))
            else:
                normalized_pages.append((idx, str(item or "")))

        if not normalized_pages:
            return DocumentAst(
                title=title or "Untitled Document",
                toc_tree=[],
                sections=[],
                blocks=[],
                page_count=0,
                subject_id=subject_id,
                material_id=material_id,
                metadata=dict(metadata or {}),
            )

        toc_roots: list[TocNode] = []
        toc_stack: list[TocNode] = []
        sections: list[DocumentSection] = []
        section_by_id: dict[str, DocumentSection] = {}
        all_blocks: list[LayoutBlock] = []
        sec_counter = 0
        blk_counter = 0

        def _ensure_root_section(page_no: int) -> DocumentSection:
            if sections:
                return sections[-1]
            sec = DocumentSection(
                section_id="sec-0",
                title=title or "Front Matter",
                level=0,
                heading_path=(),
                page_start=page_no,
                page_end=page_no,
            )
            sections.append(sec)
            section_by_id[sec.section_id] = sec
            return sec

        def _current_heading_path() -> tuple[str, ...]:
            return tuple(node.title for node in toc_stack)

        def _register_heading(level: int, heading_text: str, page_no: int) -> tuple[DocumentSection, TocNode]:
            nonlocal sec_counter, blk_counter
            while toc_stack and toc_stack[-1].level >= level:
                toc_stack.pop()
            sec_counter += 1
            sec_id = f"sec-{sec_counter}"
            path = tuple(node.title for node in toc_stack) + (heading_text,)
            node = TocNode(
                node_id=f"toc-{sec_counter}",
                title=heading_text,
                level=level,
                page_start=page_no,
                page_end=page_no,
                heading_path=path,
                section_id=sec_id,
            )
            if toc_stack:
                toc_stack[-1].children.append(node)
            else:
                toc_roots.append(node)
            toc_stack.append(node)

            sec = DocumentSection(
                section_id=sec_id,
                title=heading_text,
                level=level,
                heading_path=path,
                page_start=page_no,
                page_end=page_no,
            )
            sections.append(sec)
            section_by_id[sec_id] = sec

            blk_counter += 1
            hblk = LayoutBlock(
                block_id=f"blk-{blk_counter}",
                block_type="heading",
                text=heading_text,
                page_no=page_no,
                heading_path=path,
                section_id=sec_id,
                level=level,
            )
            sec.blocks.append(hblk)
            node.block_ids.append(hblk.block_id)
            all_blocks.append(hblk)
            return sec, node

        def _append_block(
            block_type: BlockType,
            text: str,
            page_no: int,
            *,
            latex: str | None = None,
            table_rows: tuple[tuple[str, ...], ...] | None = None,
            caption_target: Literal["figure", "table"] | None = None,
        ) -> None:
            nonlocal blk_counter
            clean = text.strip()
            if not clean:
                return
            sec = section_by_id[toc_stack[-1].section_id] if toc_stack else _ensure_root_section(page_no)
            sec.page_end = max(sec.page_end, page_no)
            for active_node in toc_stack:
                active_node.page_end = max(active_node.page_end, page_no)
            blk_counter += 1
            blk = LayoutBlock(
                block_id=f"blk-{blk_counter}",
                block_type=block_type,
                text=clean,
                page_no=page_no,
                heading_path=_current_heading_path(),
                section_id=sec.section_id,
                latex=latex,
                table_rows=table_rows,
                caption_target=caption_target,
            )
            sec.blocks.append(blk)
            if toc_stack:
                toc_stack[-1].block_ids.append(blk.block_id)
            all_blocks.append(blk)

        max_page = 1
        for page_no, raw_text in normalized_pages:
            max_page = max(max_page, page_no)
            lines = raw_text.replace("\r\n", "\n").replace("\r", "\n").split("\n")
            i = 0
            n = len(lines)
            para_buf: list[str] = []

            def _flush_para() -> None:
                if para_buf:
                    _append_block("paragraph", "\n".join(para_buf), page_no)
                    para_buf.clear()

            while i < n:
                line = lines[i]
                stripped = line.strip()

                if not stripped:
                    _flush_para()
                    i += 1
                    continue

                # 1. Code fence
                if stripped.startswith("```"):
                    _flush_para()
                    code_lines = [line]
                    i += 1
                    while i < n:
                        code_lines.append(lines[i])
                        if lines[i].strip().startswith("```"):
                            i += 1
                            break
                        i += 1
                    _append_block("code", "\n".join(code_lines), page_no)
                    continue

                # 2. Single-line display formula: $$...$$ or \[...\] (strictly whole-line, not inline prose)
                single_math = _match_single_line_display_formula(stripped)
                if single_math is not None:
                    _flush_para()
                    _append_block("formula", stripped, page_no, latex=single_math)
                    i += 1
                    continue

                # 3. Multi-line display formula: $$ ... $$, \[ ... \], or \begin{equation}...\end{equation}
                # Only treat as a multi-line opener when there is NO inline closing delimiter on the same line
                # and a matching closing delimiter exists later on the page (prevents swallowing following headings).
                if (
                    (stripped == "$$" or (stripped.startswith("$$") and "$$" not in stripped[2:]))
                    and _has_closing_marker(lines, i + 1, "$$")
                ):
                    _flush_para()
                    formula_lines = [stripped]
                    i += 1
                    while i < n:
                        cur = lines[i].strip()
                        formula_lines.append(cur)
                        i += 1
                        if cur.endswith("$$"):
                            break
                    raw_f = "\n".join(formula_lines)
                    inner = raw_f.strip().removeprefix("$$").removesuffix("$$").strip()
                    _append_block("formula", raw_f, page_no, latex=inner)
                    continue

                if (
                    (stripped == r"\[" or (stripped.startswith(r"\[") and r"\]" not in stripped[2:]))
                    and _has_closing_marker(lines, i + 1, r"\]")
                ):
                    _flush_para()
                    formula_lines = [stripped]
                    i += 1
                    while i < n:
                        cur = lines[i].strip()
                        formula_lines.append(cur)
                        i += 1
                        if cur.endswith(r"\]"):
                            break
                    raw_f = "\n".join(formula_lines)
                    inner = raw_f.strip().removeprefix(r"\[").removesuffix(r"\]").strip()
                    _append_block("formula", raw_f, page_no, latex=inner)
                    continue

                env_match = _BEGIN_ENV_RE.match(stripped)
                if env_match and (_END_ENV_RE.search(stripped) or _has_closing_env(lines, i + 1, env_match.group(1))):
                    _flush_para()
                    formula_lines = [stripped]
                    if not _END_ENV_RE.search(stripped):
                        close_token = f"\\end{{{env_match.group(1)}}}"
                        i += 1
                        while i < n:
                            cur = lines[i].strip()
                            formula_lines.append(cur)
                            i += 1
                            if close_token in cur or _END_ENV_RE.search(cur):
                                break
                    else:
                        i += 1
                    raw_f = "\n".join(formula_lines)
                    _append_block("formula", raw_f, page_no, latex=raw_f)
                    continue

                # 4. Markdown pipe table
                if "|" in stripped and i + 1 < n and _TABLE_SEP_RE.match(lines[i + 1].strip()):
                    _flush_para()
                    table_lines = [stripped, lines[i + 1].strip()]
                    rows: list[tuple[str, ...]] = [_parse_pipe_row(stripped)]
                    i += 2
                    while i < n and "|" in lines[i].strip() and lines[i].strip():
                        row_line = lines[i].strip()
                        table_lines.append(row_line)
                        rows.append(_parse_pipe_row(row_line))
                        i += 1
                    _append_block("table", "\n".join(table_lines), page_no, table_rows=tuple(rows))
                    continue

                # 5. Figure / Table caption
                cap_target = _detect_caption(stripped)
                if cap_target is not None:
                    _flush_para()
                    _append_block("caption", stripped, page_no, caption_target=cap_target)
                    i += 1
                    continue

                # 6. Heading
                heading = _detect_heading(stripped)
                if heading is not None:
                    _flush_para()
                    level, htext = heading
                    _register_heading(level, htext, page_no)
                    i += 1
                    continue

                # 7. List block
                if _LIST_ITEM_RE.match(stripped):
                    _flush_para()
                    list_lines = [stripped]
                    i += 1
                    while i < n and lines[i].strip() and _LIST_ITEM_RE.match(lines[i].strip()):
                        list_lines.append(lines[i].strip())
                        i += 1
                    _append_block("list", "\n".join(list_lines), page_no)
                    continue

                para_buf.append(stripped)
                i += 1

            _flush_para()

        _propagate_toc_page_ranges(toc_roots)
        for sec in sections:
            sec.summary = _build_section_summary(sec.blocks)

        resolved_title = title.strip() if title else ""
        if not resolved_title:
            if toc_roots:
                resolved_title = toc_roots[0].title
            else:
                resolved_title = "Untitled Document"

        return DocumentAst(
            title=resolved_title,
            toc_tree=toc_roots,
            sections=sections,
            blocks=all_blocks,
            page_count=max_page,
            subject_id=subject_id,
            material_id=material_id,
            metadata=dict(metadata or {}),
        )

    def parse_markdown(
        self,
        markdown: str,
        *,
        title: str = "",
        subject_id: str | None = None,
        material_id: str | None = None,
        metadata: Mapping[str, Any] | None = None,
    ) -> DocumentAst:
        """Parse Markdown text with optional ``<!-- page: N -->`` or form-feed ``\\f`` page breaks."""
        raw = str(markdown or "").replace("\r\n", "\n").replace("\r", "\n")
        if not raw.strip():
            return self.parse_pages(
                [],
                title=title,
                subject_id=subject_id,
                material_id=material_id,
                metadata=metadata,
            )
        if "\f" in raw:
            pages = [(idx, chunk) for idx, chunk in enumerate(raw.split("\f"), start=1)]
            return self.parse_pages(
                pages,
                title=title,
                subject_id=subject_id,
                material_id=material_id,
                metadata=metadata,
            )

        pages_acc: list[tuple[int, list[str]]] = []
        current_page = 1
        current_lines: list[str] = []
        for line in raw.split("\n"):
            m = _PAGE_MARKER_RE.match(line.strip())
            if m:
                if current_lines or pages_acc:
                    pages_acc.append((current_page, current_lines))
                    current_lines = []
                current_page = max(1, int(m.group(1) or m.group(2)))
                continue
            current_lines.append(line)
        pages_acc.append((current_page, current_lines))

        pages_tuples = [(pno, "\n".join(lines)) for pno, lines in pages_acc]
        return self.parse_pages(
            pages_tuples,
            title=title,
            subject_id=subject_id,
            material_id=material_id,
            metadata=metadata,
        )

    def parse_content_blocks(
        self,
        blocks: Sequence[Mapping[str, Any]],
        *,
        title: str = "",
        subject_id: str | None = None,
        material_id: str | None = None,
        metadata: Mapping[str, Any] | None = None,
    ) -> DocumentAst:
        """Convert Lucern ``ParsedDocument.blocks`` (content_list-shaped dicts) into ``DocumentAst``."""
        toc_roots: list[TocNode] = []
        toc_stack: list[TocNode] = []
        sections: list[DocumentSection] = []
        section_by_id: dict[str, DocumentSection] = {}
        all_blocks: list[LayoutBlock] = []
        sec_counter = 0
        blk_counter = 0
        max_page = 0

        def _ensure_front_section(page_no: int) -> DocumentSection:
            if sections:
                return sections[-1]
            sec = DocumentSection(
                section_id="sec-0",
                title=title or "Front Matter",
                level=0,
                heading_path=(),
                page_start=page_no,
                page_end=page_no,
            )
            sections.append(sec)
            section_by_id[sec.section_id] = sec
            return sec

        for item in blocks:
            if not isinstance(item, Mapping):
                continue
            raw_type = str(item.get("type") or item.get("block_type") or "text").lower()
            parsed_page_no = _safe_int(item.get("page_no"))
            if parsed_page_no is not None:
                page_no = max(1, parsed_page_no)
            else:
                parsed_page_idx = _safe_int(item.get("page_idx"), 0)
                page_no = max(1, (parsed_page_idx if parsed_page_idx is not None else 0) + 1)
            raw_text = item.get("text")
            if raw_text is None or str(raw_text).strip() == "":
                raw_text = item.get("content")
            if raw_text is None or str(raw_text).strip() == "":
                raw_text = item.get("table_body")
            text = str(raw_text or "").strip()
            bbox = _safe_bbox(item.get("bbox"))

            raw_level = item.get("text_level") if item.get("text_level") is not None else item.get("level")
            parsed_level = _safe_int(raw_level)
            is_heading = raw_type in {"title", "heading", "section_header"} or (
                raw_type == "text" and parsed_level is not None and parsed_level >= 1
            )
            if is_heading and text:
                max_page = max(max_page, page_no)
                level = max(1, min(6, parsed_level if parsed_level is not None and parsed_level >= 1 else 1))
                while toc_stack and toc_stack[-1].level >= level:
                    toc_stack.pop()
                sec_counter += 1
                sec_id = f"sec-{sec_counter}"
                path = tuple(n.title for n in toc_stack) + (text,)
                node = TocNode(
                    node_id=f"toc-{sec_counter}",
                    title=text,
                    level=level,
                    page_start=page_no,
                    page_end=page_no,
                    heading_path=path,
                    section_id=sec_id,
                )
                if toc_stack:
                    toc_stack[-1].children.append(node)
                else:
                    toc_roots.append(node)
                toc_stack.append(node)
                sec = DocumentSection(
                    section_id=sec_id,
                    title=text,
                    level=level,
                    heading_path=path,
                    page_start=page_no,
                    page_end=page_no,
                )
                sections.append(sec)
                section_by_id[sec_id] = sec
                blk_counter += 1
                hblk = LayoutBlock(
                    block_id=f"blk-{blk_counter}",
                    block_type="heading",
                    text=text,
                    page_no=page_no,
                    heading_path=path,
                    section_id=sec_id,
                    level=level,
                    bbox=bbox,
                )
                sec.blocks.append(hblk)
                node.block_ids.append(hblk.block_id)
                all_blocks.append(hblk)
                continue

            if not text:
                # Extract caption arrays or strings if present on image/table dicts
                caps = item.get("image_caption") or item.get("table_caption")
                if isinstance(caps, str) and caps.strip():
                    text = caps.strip()
                    raw_type = "table_caption" if item.get("table_caption") else "image_caption"
                elif isinstance(caps, (list, tuple)) and caps:
                    text = " ".join(str(c) for c in caps if c).strip()
                    raw_type = "table_caption" if item.get("table_caption") else "image_caption"
            if not text:
                continue
            max_page = max(max_page, page_no)

            block_type: BlockType
            latex: str | None = None
            table_rows: tuple[tuple[str, ...], ...] | None = None
            caption_target: Literal["figure", "table"] | None = None
            if raw_type in {"equation", "interline_equation", "formula"}:
                block_type = "formula"
                clean_f = text.strip()
                if clean_f.startswith("$$") and clean_f.endswith("$$"):
                    latex = clean_f[2:-2].strip()
                elif clean_f.startswith(r"\[") and clean_f.endswith(r"\]"):
                    latex = clean_f[2:-2].strip()
                else:
                    latex = clean_f
            elif raw_type == "table":
                block_type = "table"
                raw_rows = item.get("table_rows")
                if isinstance(raw_rows, (list, tuple)) and raw_rows:
                    table_rows = tuple(tuple(str(c) for c in r) for r in raw_rows)
                else:
                    tlines = [ln.strip() for ln in text.splitlines() if ln.strip()]
                    if len(tlines) >= 2 and "|" in tlines[0] and _TABLE_SEP_RE.match(tlines[1]):
                        parsed_rows = [_parse_pipe_row(tlines[0])]
                        for rline in tlines[2:]:
                            if "|" in rline:
                                parsed_rows.append(_parse_pipe_row(rline))
                        table_rows = tuple(parsed_rows)
            elif raw_type in {"caption", "image_caption", "table_caption"}:
                block_type = "caption"
                caption_target = "table" if "table" in raw_type else "figure"
            elif raw_type == "list":
                block_type = "list"
            elif raw_type == "code":
                block_type = "code"
            else:
                cap = _detect_caption(text)
                if cap is not None:
                    block_type = "caption"
                    caption_target = cap
                else:
                    block_type = "paragraph"

            sec = section_by_id[toc_stack[-1].section_id] if toc_stack else _ensure_front_section(page_no)
            sec.page_end = max(sec.page_end, page_no)
            for active in toc_stack:
                active.page_end = max(active.page_end, page_no)
            blk_counter += 1
            blk = LayoutBlock(
                block_id=f"blk-{blk_counter}",
                block_type=block_type,
                text=text,
                page_no=page_no,
                heading_path=tuple(n.title for n in toc_stack),
                section_id=sec.section_id,
                bbox=bbox,
                latex=latex,
                table_rows=table_rows,
                caption_target=caption_target,
            )
            sec.blocks.append(blk)
            if toc_stack:
                toc_stack[-1].block_ids.append(blk.block_id)
            all_blocks.append(blk)

        _propagate_toc_page_ranges(toc_roots)
        for sec in sections:
            sec.summary = _build_section_summary(sec.blocks)

        resolved_title = title.strip() or (toc_roots[0].title if toc_roots else "Untitled Document")
        return DocumentAst(
            title=resolved_title,
            toc_tree=toc_roots,
            sections=sections,
            blocks=all_blocks,
            page_count=max_page if all_blocks else 0,
            subject_id=subject_id,
            material_id=material_id,
            metadata=dict(metadata or {}),
        )


def parse_pages_to_ast(
    pages: Sequence[str | tuple[int, str]],
    *,
    title: str = "",
    subject_id: str | None = None,
    material_id: str | None = None,
    metadata: Mapping[str, Any] | None = None,
) -> DocumentAst:
    return DocLayoutAstParser().parse_pages(
        pages,
        title=title,
        subject_id=subject_id,
        material_id=material_id,
        metadata=metadata,
    )


def parse_markdown_to_ast(
    markdown: str,
    *,
    title: str = "",
    subject_id: str | None = None,
    material_id: str | None = None,
    metadata: Mapping[str, Any] | None = None,
) -> DocumentAst:
    return DocLayoutAstParser().parse_markdown(
        markdown,
        title=title,
        subject_id=subject_id,
        material_id=material_id,
        metadata=metadata,
    )


def parse_content_blocks_to_ast(
    blocks: Sequence[Mapping[str, Any]],
    *,
    title: str = "",
    subject_id: str | None = None,
    material_id: str | None = None,
    metadata: Mapping[str, Any] | None = None,
) -> DocumentAst:
    return DocLayoutAstParser().parse_content_blocks(
        blocks,
        title=title,
        subject_id=subject_id,
        material_id=material_id,
        metadata=metadata,
    )


__all__ = [
    "BlockType",
    "DocLayoutAstParser",
    "DocumentAst",
    "DocumentSection",
    "LayoutBlock",
    "TocNode",
    "parse_content_blocks_to_ast",
    "parse_markdown_to_ast",
    "parse_pages_to_ast",
]
