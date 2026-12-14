"""Derive a chapter/section outline from a PDF's own text layer.

Why this exists: many textbooks ship a PDF with no bookmark tree at all, or
with a trivial one (a "merged" upload often carries one entry per merged file:
``Calc Cover.pdf`` → page 1, ``mitres_18_001_full_book.pdf`` → page 2). The
reader then has no contents to show and cannot offer 「只问这一章」, even though
the printed chapter headings are right there in the text.

This module reads the typography the book already uses — body size vs heading
size plus the printed numbering (``第X章`` / ``CHAPTER N`` / ``n.n`` / ``考点N``)
— and returns :class:`OutlineEntry` rows in the same shape the EPUB spine and
PDF bookmarks produce. It is a pure function over an open PdfBackend document: no
I/O, no store writes. ``extract._extract_pdf`` calls it only when the embedded
bookmarks are missing or uninformative, and the caller decides whether to keep
the result.

Honesty rules:

* At least three chapter rows are required, otherwise nothing is returned. A
  scanned book (no text layer) or a text without printed headings stays
  outline-less rather than gaining invented ones.
* A page that prints several chapter markers is a contents page, not three
  chapters starting there; its rows are dropped.
* Returns ``synthesised=False``: these rows point at real printed headings, so
  they are as trustworthy as an embedded bookmark (and unlike the legacy
  one-row-per-page fallback, must not be filtered out by the reader).
"""

from __future__ import annotations

from collections import Counter
import logging
import math
import re
from typing import TYPE_CHECKING, Any, Iterable

from deeptutor.reading.models import OutlineEntry

if TYPE_CHECKING:
    from deeptutor.services.pdf_backend.types import TextLine

logger = logging.getLogger(__name__)

#: Text below this size is never a heading, whatever it says.
_BODY_FLOOR = 5.0
#: A heading line is at least this much larger than the body text.
_HEADING_RATIO = 1.15
#: The chapter's own title line (printed larger than its siblings) is at least
#: this much larger; it names the heading that has no title on the same line.
_TITLE_RATIO = 1.4
#: Longer than this is prose, not a heading.
_MAX_HEADING_CHARS = 90
#: A hard cap: a pathological PDF cannot turn a page-open into a huge model
#: payload (the outline is rendered into the assistant's context too).
_MAX_ROWS = 400
#: A page carrying at least this many chapter markers is a contents page.
_TOC_PAGE_CHAPTERS = 3
#: Minimum chapter rows before the derivation is trusted at all.
_MIN_CHAPTERS = 3

_CHAPTER = re.compile(
    r"^\s*(第\s*[一二三四五六七八九十百零〇两0-9]+\s*(?:章|部分)"
    r"|CHAPTER\s+\d+|Chapter\s+\d+|PART\s+[IVXLCDM]+)",
    re.IGNORECASE,
)
# BUG-55: Bare-numbered monograph chapters (`1 Variational Mechanics`, `2 Symplectic Manifolds`)
# printed at heading font size without the literal word "Chapter".
_BARE_CHAPTER = re.compile(r"^\s*(\d{1,2})\s+([A-Z][A-Za-z][A-Za-z0-9\s,\-:;'()]{2,76})$")
_BARE_CHAPTER_SKIP_RE = re.compile(
    r"(?:^\s*\d+\s+(?:exercises?|problems?|references?|bibliography|figure|table|lemma|theorem|proposition|corollary|example|remark)\b|"
    r"(?:[.…·]{2,}|…)\s*\d+\s*$|"
    r"\|\s*[^|]+\s*\||"
    r"[,;]\s*$|\b(?:we|us|let\s+us|this\s+formula|in\s+order\s+to|note\s+that|it\s+is|can\s+be|will\s+be|have\s+been)\b)",
    re.IGNORECASE,
)


def _looks_like_bare_chapter_title(text: str) -> bool:
    """Reject body prose sentences prefixed by a page number (e.g. '21 To invert this formula, we...')."""
    m = _BARE_CHAPTER.match(text)
    if not m or _BARE_CHAPTER_SKIP_RE.search(text):
        return False
    body = m.group(2).strip()
    words = re.findall(r"[A-Za-z]+", body)
    if not words or len(words) > 10:
        return False
    long_words = [w for w in words if len(w) >= 4]
    if long_words:
        cap_ratio = sum(1 for w in long_words if w[0].isupper()) / len(long_words)
        if cap_ratio < 0.60:
            return False
    return True


_PART_ONLY_RE = re.compile(r"^\s*PART\s+[IVXLCDM0-9]+\b", re.IGNORECASE)
_SECTION = re.compile(
    r"^\s*(§\s*\d+|\d+(?:\.\d+)+"
    r"|[一二三四五六七八九十]+、"
    r"|第\s*[一二三四五六七八九十0-9]+\s*节"
    r"|考点\s*[一二三四五六七八九十]+)",
    re.IGNORECASE,
)
# A decorative "CHAPTER" word is often appended as its own larger span; it is
# part of the artwork, not the heading's name.
_DECORATIVE_CHAPTER = re.compile(r"\s*CHAPTER\s*$", re.IGNORECASE)
# Justification spaces between two CJK characters are typography, not text
# ("租　赁" is printed "租赁").
_CJK_GAP = re.compile(r"(?<=[\u4e00-\u9fff])\s+(?=[\u4e00-\u9fff])")


_NON_HEADING_RE = re.compile(r"^\s*\||\|\s*$|[.…·]{2,}\s*\d*\s*$")
_NUMBERED_TITLE_RE = re.compile(r"^\s*(\d{1,3})[.)、]\s+\S")


def _numbered_title(text: str) -> int | None:
    match = _NUMBERED_TITLE_RE.match(text)
    if not match and _looks_like_bare_chapter_title(text):
        match = _BARE_CHAPTER.match(text)
    return int(match[1]) if match else None


def _dense_contents(lines: list[str]) -> bool:
    numbers = [n for t in lines if (n := _numbered_title(t)) is not None]
    return len(numbers) >= 5 and any(b <= a for a, b in zip(numbers, numbers[1:]))


def _clean(text: str) -> str:
    """One readable line: exotic spaces normalised, runs collapsed."""
    text = text.replace("\u2003", " ").replace("\u2002", " ").replace("\u2009", " ")
    return re.sub(r"\s+", " ", text).strip()


def _join_cjk(text: str) -> str:
    return _CJK_GAP.sub("", text)


def outline_lines(visible_lines: Iterable[TextLine]) -> list[tuple[str, float]]:
    """Keep only the text and type sizes required by the chapter detector."""
    return [(text, line.max_font_size) for line in visible_lines if (text := _clean(line.text))]


def _page_lines(doc: object) -> list[list[tuple[str, float]]]:
    """Return each visible line and its largest span size in physical points."""
    pages: list[list[tuple[str, float]]] = []
    for page in doc:  # type: ignore[union-attr]
        try:
            visible_lines = page.text_lines()
        except Exception:  # a malformed page must not lose the whole book
            logger.debug("PDF page text extraction failed; skipping page", exc_info=True)
            pages.append([])
            continue
        pages.append(outline_lines(visible_lines))
    return pages


def _body_size(pages: Iterable[Iterable[tuple[str, float]]]) -> float:
    """Character-weighted mode of span sizes — the size most of the book is in."""
    weight: dict[float, int] = {}
    for lines in pages:
        for text, size in lines:
            if size < _BODY_FLOOR:
                continue
            weight[round(size, 1)] = weight.get(round(size, 1), 0) + len(text)
    if not weight:
        return 0.0
    return max(weight.items(), key=lambda item: item[1])[0]


def _chapter_title(lines: list[tuple[str, float]], pos: int, rest: str, title_floor: float) -> str:
    """The heading's name: on the same line when printed there, else just after."""
    rest = _DECORATIVE_CHAPTER.sub("", rest).strip()
    if rest:
        return _join_cjk(rest)
    for text, size in lines[pos + 1 : pos + 3]:
        if size < title_floor:
            continue
        if len(text) > 60 or _CHAPTER.match(text) or _SECTION.match(text):
            continue
        return _join_cjk(_DECORATIVE_CHAPTER.sub("", text).strip())
    return ""


def derive_pdf_outline(doc: object) -> tuple[OutlineEntry, ...]:
    """Chapter (level 1) and section (level 2) rows from the printed text.

    Returns an empty tuple when the document does not look like it prints
    numbered chapters (fewer than three chapter headings, or no text layer).
    """
    return derive_outline_from_lines(_page_lines(doc))


def derive_outline_from_lines(pages: list[list[tuple[str, float]]]) -> tuple[OutlineEntry, ...]:
    """Recover a printed outline without reopening pages already read during import."""
    body = _body_size(pages)
    if body <= 0:
        return ()
    heading_floor = body * _HEADING_RATIO
    title_floor = body * _TITLE_RATIO

    raw: list[tuple[int, str, int]] = []
    numbered = []
    for index, lines in enumerate(pages, start=1):
        if _dense_contents([text for text, _ in lines]):
            continue
        for pos, (text, size) in enumerate(lines):
            if (
                size < heading_floor
                or len(text) > _MAX_HEADING_CHARS
                or text.count("|") >= 2
                or _NON_HEADING_RE.search(text)
            ):
                continue
            chapter = _CHAPTER.match(text)
            if chapter:
                marker = _clean(chapter.group(0))
                title = _chapter_title(lines, pos, text[chapter.end() :], title_floor)
                raw.append((index, f"{marker} {title}".strip(), 1))
            elif size >= body * 1.25 and (n := _numbered_title(text)) is not None:
                numbered.append((index, text, n))
            elif _SECTION.match(text):
                raw.append((index, text[:_MAX_HEADING_CHARS], 2))

    explicit = [title for _, title, level in raw if level == 1]
    parts_only = bool(explicit and all(_PART_ONLY_RE.match(title) for title in explicit))
    if (len(explicit) < _MIN_CHAPTERS or (parts_only and len(pages) > 20 * len(explicit))) and len(
        numbered
    ) >= _MIN_CHAPTERS:
        ordered = []
        for page, title, number in numbered:
            if not ordered or (page > ordered[-1][0] and number == ordered[-1][2] + 1):
                ordered.append((page, title, number))
        if len(ordered) >= _MIN_CHAPTERS:
            raw = [row for row in raw if row[2] == 2]
            raw.extend((page, title, 1) for page, title, _ in ordered)
    return _outline_rows(sorted(raw, key=lambda row: row[0]))


def derive_indexed_outline(blocks: list[dict], searchable: set[int]) -> tuple[OutlineEntry, ...]:
    """Use numbered headings actually marked by the parser on verified physical pages."""
    raw = []
    for block in blocks:
        index = block.get("page_idx", block.get("page_index"))
        if type(index) is not int or index not in searchable or block.get("type") != "text":
            continue
        level = block.get("text_level")
        if type(level) is not int or level < 1 or not isinstance(block.get("text"), str):
            continue
        text = _join_cjk(_clean(block["text"]))
        if len(text) > _MAX_HEADING_CHARS or text.count("|") >= 2 or _NON_HEADING_RE.search(text):
            continue
        chapter = _CHAPTER.match(text)
        marker = chapter or _SECTION.match(text)
        if marker:
            title = text[marker.end():].strip(" .、：:—-")
            if title:
                label = f"{marker.group().strip()} {title}" if chapter else text
                raw.append((index + 1, label, 1 if chapter else 2))
    return _outline_rows(sorted(raw, key=lambda row: row[0]))


def _outline_rows(raw: list[tuple[int, str, int]]) -> tuple[OutlineEntry, ...]:
    chapter_pages: dict[int, int] = {}
    for page, _, level in raw:
        if level == 1:
            chapter_pages[page] = chapter_pages.get(page, 0) + 1
    # A contents page lists many chapters on one page; those are references,
    # not starts. Drop its rows instead of inventing a chapter at the TOC.
    toc_pages = {page for page, count in chapter_pages.items() if count >= _TOC_PAGE_CHAPTERS}
    rows: list[tuple[int, str, int]] = [row for row in raw if row[0] not in toc_pages]

    # Running headers repeat on every page at heading size in some layouts;
    # keep the first occurrence of an identical heading.
    deduped: list[tuple[int, str, int]] = []
    seen: set[tuple[str, str, int]] = set()
    chapter = ""
    for page, title, level in rows:
        key = (chapter if level == 2 else "", title, level)
        if key in seen:
            continue
        if level == 1:
            chapter = title
        seen.add(key)
        deduped.append((page, title, level))

    chapters = [row for row in deduped if row[2] == 1]
    if len(chapters) < _MIN_CHAPTERS:
        return ()

    # Front-matter sections (preface headings numbered 一、二、…) come before
    # the first chapter; they read as top-level rows, not as children of it.
    first_chapter_page = min(page for page, _, level in deduped if level == 1)
    normalised = [
        (page, title, 1 if level == 2 and page < first_chapter_page else level)
        for page, title, level in deduped
    ]

    return tuple(
        OutlineEntry(locator=page, title=title, level=level)
        for page, title, level in normalised[:_MAX_ROWS]
    )


__all__ = ["derive_pdf_outline", "derive_indexed_outline", "derive_outline_from_lines", "outline_lines"]


MAX_CHAPTER_NODES = 36


_IMAGE_PLACEHOLDER_RE = re.compile(
    r"\[图片\s*\d+\s*[:：][^\]]*\]|!\[[^\]]*\]\([^)]*\)|\[image\s*\d*\s*:[^\]]*\]",
    re.I,
)


_HEADING_RE = re.compile(
    r"(?m)^[ \t]*(?:"
    r"(?:chapter|part|unit|lecture|lesson|module)\s+(?:\d+|[IVXLCDM]+)\b[^\n]{0,110}"
    r"|(?:section|§)\s*\d+(?:\.\d+){0,2}\b[^\n]{0,100}"
    r"|第\s*[一二三四五六七八九十百0-9]+\s*[章讲篇单元编][^\n]{0,80}"
    r"|\d{1,2}\.\d{1,2}\s+[^\n]{2,90}"
    r")$",
    re.I,
)


_OPTIONAL_ADVANCED_RE = re.compile(
    r"(?:\*\s*$|^\s*\*|\b(?:optional|appendix|appendices|further\s+reading|selected\s+topics|"
    r"advanced\s+topics|solutions?\s+to|answers?\s+to|index|bibliography|references|epilogue|preface)\b|"
    r"选学|选读|附录|拓展阅读|延伸阅读|习题解答|参考答案|参考文献|索引|前言|序言|星号)",
    re.I,
)


_FRONT_MATTER_SKIP_RE = re.compile(
    r"(?:\b(?:table\s+of\s+contents|contents|copyright|acknowledg(?:e)?ments?|preface|foreword|"
    r"cover|title\s+page|about\s+this\s+book|about\s+the\s+authors?|dedication|colophon|"
    r"how\s+to\s+use\s+this\s+book|to\s+the\s+reader|prologue)\b|"
    r"^(?:目录|总目录|前言|序|序言|自序|再版序|译者序|推荐序|推荐语|版权|版权页|致谢|出版说明|"
    r"编写说明|内容提要|内容简介|作者简介|本书特点|科目介绍|考情分析|复习指导|使用说明|"
    r"第\s*0\s*章.*(?:前言|导读|说明|介绍)?|一[、.]\s*(?:本书特点|科目介绍|前言|编写说明))|"
    r"(?:^|\s)(?:前言|序言|推荐语|出版说明|版权页|作者简介|致谢|本书特点|科目介绍)(?:\s|$))",
    re.I,
)


_BACK_MATTER_SKIP_RE = re.compile(
    r"(?:\b(?:bibliography|references|subject\s+index|author\s+index|index|colophon|afterword|"
    r"copyright(?:\s+page)?|imprint|legal\s+notice)\b|"
    r"^(?:参考文献|参考书目|索引|名词索引|后记|版权页|封底)$)",
    re.I,
)


_GENERIC_SUBSECTION_RE = re.compile(
    r"^(?:exercises|problems|problem\s+sets?|solutions?|answers?|further\s+reading|"
    r"review\s+questions|summary|chapter\s+summary|key\s+terms|"
    r"习题|练习题?|参考答案|本章小结|思考题|拓展阅读)$",
    re.I,
)


_UNIVERSAL_BOILERPLATE_RE = re.compile(
    r"^(?:"
    r"table\s+of\s+contents|contents|dedication|preface|foreword|acknowledg(?:e)?ments?|"
    r"about\s+the\s+authors?|about\s+this\s+book|copyright(?:\s+page)?|colophon|"
    r"bibliography|references|subject\s+index|author\s+index|index|title\s+page|cover|"
    r"imprint|legal\s+notice|list\s+of\s+(?:figures|tables)|"
    r"目录|总目录|前言|序|序言|致谢|版权|版权页|作者简介|参考文献|参考书目|索引|封底"
    r")[\s.:：-]*$",
    re.I,
)


_DEFINITION_SIGNAL_RE = re.compile(
    r"(?:\b(?:definition|theorem|law|principle|rule|fundamental|axiom|proposition)\b|"
    r"定义|定理|定律|原则|基本概念|核心概念|公理|准则|要点|本章小结|summary|key\s+concepts?)",
    re.I,
)


_EXAMPLE_SIGNAL_RE = re.compile(
    r"(?:\b(?:example\s*\d*|worked\s+example|exercise|problem\s*\d*|application)\b|"
    r"例题|例\s*\d+|典型例题|真题|练习|习题|案例分析|应用举例)",
    re.I,
)


_EN_STOP = frozenset(
    {
        "the",
        "and",
        "for",
        "that",
        "this",
        "with",
        "from",
        "have",
        "were",
        "been",
        "being",
        "which",
        "their",
        "there",
        "these",
        "those",
        "where",
        "when",
        "what",
        "will",
        "would",
        "could",
        "should",
        "about",
        "into",
        "over",
        "under",
        "between",
        "through",
        "during",
        "before",
        "after",
        "above",
        "below",
        "chapter",
        "section",
        "page",
        "figure",
        "table",
        "example",
        "exercise",
        "problem",
        "solution",
        "using",
        "based",
        "given",
        "shown",
        "since",
        "thus",
        "therefore",
        "however",
        "also",
        "then",
        "than",
        "each",
        "other",
        "such",
        "only",
        "some",
        "more",
        "most",
        "very",
        "much",
        "many",
        "both",
        "same",
        "first",
        "second",
        "third",
        "note",
        "notes",
        "part",
        "book",
        "text",
        "study",
    }
)


_ZH_STOP = frozenset(
    {
        "我们",
        "可以",
        "如果",
        "因为",
        "所以",
        "但是",
        "然而",
        "以及",
        "或者",
        "并且",
        "其中",
        "通过",
        "进行",
        "具有",
        "属于",
        "需要",
        "应当",
        "一般",
        "通常",
        "主要",
        "问题",
        "方法",
        "过程",
        "结果",
        "分析",
        "研究",
        "讨论",
        "介绍",
        "说明",
        "如下",
        "本章",
        "本节",
        "内容",
        "例题",
        "习题",
        "练习",
        "思考",
        "参考",
        "如图",
        "所示",
        "一个",
        "一种",
        "这个",
        "这些",
        "那个",
        "它们",
        "自己",
        "不同",
        "相同",
        "其他",
        "图片",
        "扫描",
        "页段",
    }
)


def _strip_image_placeholders(text: str) -> str:
    """Remove auto-generated `[图片 N: ...]` / markdown image stubs before measuring readable text."""
    if not text:
        return ""
    return _IMAGE_PLACEHOLDER_RE.sub(" ", text)


def _extract_terms(text: str, *, max_terms: int = 80) -> Counter[str]:
    """Extract distinctive bilingual concept terms (EN words >= 4 chars + ZH 2-4 char stems)."""
    counts: Counter[str] = Counter()
    cleaned = _strip_image_placeholders(text)
    if not cleaned:
        return counts
    for w in re.findall(r"[A-Za-z][A-Za-z0-9_-]{3,28}", cleaned):
        wl = w.casefold()
        if wl in _EN_STOP or wl.isdigit() or re.fullmatch(r"image[-_]?\d*", wl):
            continue
        counts[wl] += 1
    for seg in re.findall(r"[\u4e00-\u9fff]{2,14}", cleaned):
        if len(seg) <= 4:
            if seg not in _ZH_STOP:
                counts[seg] += 1
        else:
            for size in (2, 3):
                for i in range(0, min(len(seg) - size + 1, 18), 2):
                    tok = seg[i : i + size]
                    if tok not in _ZH_STOP:
                        counts[tok] += 1
    if len(counts) > max_terms:
        return Counter(dict(counts.most_common(max_terms)))
    return counts


def _extract_body_only_terms(body_text: str, title: str, *, max_terms: int = 24) -> list[str]:
    """Extract top body concept terms strictly excluding any token/substring present in the chapter title."""
    title_low = (title or "").casefold()
    title_terms = set(_extract_terms(title, max_terms=30).keys())
    body_counts = _extract_terms(body_text, max_terms=80)
    out: list[str] = []
    for term, _cnt in body_counts.most_common(max_terms * 3):
        t_low = term.casefold()
        if t_low in title_terms or t_low in title_low:
            continue
        if any(len(tt) >= 2 and (tt in t_low or t_low in tt) for tt in title_terms):
            continue
        out.append(term)
        if len(out) >= max_terms:
            break
    return out


def _cosine_similarity(a: Counter[str], b: Counter[str]) -> float:
    if not a or not b:
        return 0.0
    common = set(a.keys()) & set(b.keys())
    if not common:
        return 0.0
    dot = sum(a[k] * b[k] for k in common)
    na = math.sqrt(sum(v * v for v in a.values()))
    nb = math.sqrt(sum(v * v for v in b.values()))
    if na <= 0 or nb <= 0:
        return 0.0
    return dot / (na * nb)


def _sample_unit_texts(
    reading_store: Any, material_id: str, unit_count: int
) -> tuple[dict[int, str], int]:
    """Efficiently sample pages of a textbook (all pages if <= 140, evenly strided if huge)."""
    if unit_count <= 0:
        return {}, 0
    if unit_count <= 140:
        locs = list(range(1, unit_count + 1))
    else:
        step = max(1, unit_count // 120)
        locs = sorted(set(list(range(1, unit_count + 1, step)) + [1, unit_count]))
    texts: dict[int, str] = {}
    scanned_empty = 0
    for loc in locs:
        try:
            txt = reading_store.unit_text(material_id, loc) or ""
        except Exception:
            txt = ""
        clean = _strip_image_placeholders(txt)
        texts[loc] = clean
        if len(clean.strip()) < 45:
            scanned_empty += 1
    return texts, scanned_empty


def _compress_outline_entries(
    entries: list[dict[str, Any]], unit_count: int
) -> list[dict[str, Any]]:
    """Collapse excessively fine-grained PDF bookmarks (> MAX_CHAPTER_NODES) to chapter-level granularity.

    - Descends past coarse Part I / Part II wrapper levels (< 6 entries) to real chapter nodes at `min_lvl + 1`.
    - Keeps end-of-chapter generic entries (`Exercises`, `Problems`, etc.) folded into their parent chapter span.
    - Collapses consecutive duplicate running-header entries.
    """
    clean: list[dict[str, Any]] = []
    seen_starts: set[tuple[int, str]] = set()
    for row in entries:
        loc = max(1, min(unit_count, int(row["locator"])))
        title = re.sub(r"\s+", " ", str(row["title"] or "")).strip()[:120]
        if not title or _NON_HEADING_RE.search(title):
            continue
        key = (loc, title.casefold())
        if key in seen_starts:
            continue
        seen_starts.add(key)
        clean.append({"locator": loc, "title": title, "level": max(1, int(row.get("level") or 1))})
    clean.sort(key=lambda r: (r["locator"], r["level"]))

    pages: dict[int, list[str]] = {}
    for row in clean:
        pages.setdefault(row["locator"], []).append(row["title"])
    contents_pages = {page for page, titles in pages.items() if _dense_contents(titles)}
    clean = [row for row in clean if row["locator"] not in contents_pages]
    if len(clean) > MAX_CHAPTER_NODES:
        level = min(row["level"] for row in clean)
        top = [row for row in clean if row["level"] == level]
        selected = []
        for index, chapter in enumerate(top):
            end = top[index + 1]["locator"] if index + 1 < len(top) else unit_count + 1
            selected.append(chapter)
            if end - chapter["locator"] > 40:
                selected.extend(
                    row
                    for row in clean
                    if row["level"] == level + 1 and chapter["locator"] < row["locator"] < end
                )
        clean = selected
    if len(clean) > MAX_CHAPTER_NODES:
        # Merge adjacent page windows and retain a descriptive range at either end.
        width = max(1, math.ceil(unit_count / MAX_CHAPTER_NODES))
        windows: dict[int, list[dict[str, Any]]] = {}
        for row in clean:
            windows.setdefault((row["locator"] - 1) // width, []).append(row)
        clean = [
            {
                **group[0],
                "title": group[0]["title"]
                if len(group) == 1
                else f"{group[0]['title']} – {group[-1]['title']}",
            }
            for group in windows.values()
        ]

    # Collapse consecutive identical titles (e.g. repeated running headers on adjacent pages)
    deduped: list[dict[str, Any]] = []
    for row in clean:
        if deduped and deduped[-1]["title"].casefold() == row["title"].casefold():
            continue
        deduped.append(row)
    return deduped


def extract_textbook_chapters(
    reading_store: Any,
    material_id: str,
    *,
    language: str = "zh",
) -> dict[str, Any]:
    """3-Tier Structure Extraction Fallback:
    1) Native PDF/EPUB TOC (`outline.json` with `synthesised=False`)
    2) Multilingual heading scan across pages (`Chapter N` / `第X章` / `1.1 ...`)
    3) TextTiling lexical-shift segmentation (or equal blocks on pure scanned image PDFs)
    """
    zh = (language or "zh").lower().startswith("zh")
    manifest = reading_store.manifest(material_id)
    unit_count = max(1, int(getattr(manifest, "unit_count", 1) or 1))
    title = str(getattr(manifest, "title", "") or getattr(manifest, "filename", "") or material_id)
    needs_ocr_pages = tuple(getattr(manifest, "needs_vision_ocr_pages", ()) or ())

    sampled_texts, _ = _sample_unit_texts(reading_store, material_id, unit_count)
    unreadable = set(manifest.scan_empty_pages) | set(manifest.garbled_text_pages)
    scanned_ratio = len(unreadable) / unit_count
    if not manifest.visual_page_buckets_known and needs_ocr_pages:
        # Legacy manifests only stored the union. Use the already-loaded
        # page sample to distinguish unreadable scans from optional review.
        from deeptutor.reading.formula_repair import classify_page_visual_need

        legacy_flagged = set(needs_ocr_pages)
        unreadable_sample = sum(
            classify_page_visual_need(text, has_images=True) in {"scan_empty", "garbled_text"}
            for page, text in sampled_texts.items()
            if page in legacy_flagged
        )
        scanned_ratio = unreadable_sample / max(1, len(sampled_texts))
    visual_review_ratio = len(needs_ocr_pages) / unit_count
    ocr_needed = scanned_ratio >= 0.55
    total_clean_chars = sum(len(v.strip()) for v in sampled_texts.values())

    raw_outline = reading_store.outline(material_id) or ()
    native_entries = [
        {"locator": e.locator, "title": e.title, "level": e.level}
        for e in raw_outline
        if not getattr(e, "synthesised", False) and str(getattr(e, "title", "") or "").strip()
    ]

    extraction_mode = "native_outline"
    boundaries: list[dict[str, Any]] = []

    # Tier 1: Native outline
    if len(native_entries) >= 2:
        boundaries = _compress_outline_entries(native_entries, unit_count)
        if ocr_needed:
            extraction_mode = "native_outline_with_scanned_pages"
    else:
        # Tier 2: Multilingual heading scan across sampled units (skip repeated running headers)
        scanned_headings: list[dict[str, Any]] = []
        seen_heading_cf: set[str] = set()
        for loc in sorted(sampled_texts):
            txt = sampled_texts[loc]
            if not txt.strip():
                continue
            head_chunk = txt[:1400]
            if _dense_contents(head_chunk.splitlines()):
                continue
            for m in _HEADING_RE.finditer(head_chunk):
                if _NON_HEADING_RE.search(m.group(0)):
                    continue
                cand = re.sub(r"\s+", " ", m.group(0)).strip()[:110]
                cand_cf = cand.casefold()
                if len(cand) >= 3 and cand_cf not in seen_heading_cf:
                    seen_heading_cf.add(cand_cf)
                    scanned_headings.append({"locator": loc, "title": cand, "level": 1})
                    break
        # R22-LOW-02: Avoid collapsing >=30-page books into <=2 chapters when heading scan barely matched.
        min_headings_needed = 3 if unit_count >= 30 else 2
        if len(scanned_headings) >= min_headings_needed and scanned_ratio < 0.85:
            extraction_mode = "multilingual_heading_scan"
            boundaries = _compress_outline_entries(scanned_headings, unit_count)
        else:
            # Tier 3: Pure scanned image PDFs -> honest OCR-needed blocks; else TextTiling
            if ocr_needed and (scanned_ratio >= 0.85 or total_clean_chars < 300):
                extraction_mode = "scanned_page_blocks_ocr_needed"
                block_size = max(
                    1, min(36, math.ceil(unit_count / min(12, max(2, math.ceil(unit_count / 12)))))
                )
                for start in range(1, unit_count + 1, block_size):
                    end = min(unit_count, start + block_size - 1)
                    lbl = (
                        f"扫描页段 p.{start}–{end}（待 OCR 识别）"
                        if zh
                        else f"Scanned Block p.{start}-{end} (OCR needed)"
                    )
                    boundaries.append({"locator": start, "title": lbl, "level": 1})
            else:
                extraction_mode = "texttiling_semantic_segments"
                locs_sorted = sorted(sampled_texts)
                term_vecs = {
                    loc: _extract_terms(sampled_texts[loc], max_terms=45) for loc in locs_sorted
                }
                target_blocks = max(2, min(14, math.ceil(unit_count / 10)))
                if len(locs_sorted) <= target_blocks:
                    cut_locs = locs_sorted
                else:
                    valleys: list[tuple[float, int]] = []
                    for idx in range(1, len(locs_sorted)):
                        sim = _cosine_similarity(
                            term_vecs[locs_sorted[idx - 1]], term_vecs[locs_sorted[idx]]
                        )
                        valleys.append((sim, locs_sorted[idx]))
                    valleys.sort(key=lambda item: (item[0], item[1]))
                    chosen = [1]
                    min_gap = max(1, unit_count // (target_blocks * 2))
                    for _sim, loc in valleys:
                        if len(chosen) >= target_blocks:
                            break
                        if all(abs(loc - prev) >= min_gap for prev in chosen):
                            chosen.append(loc)
                    cut_locs = sorted(chosen)
                for idx, start in enumerate(cut_locs):
                    snippet_txt = sampled_texts.get(start, "").strip()
                    first_line = next(
                        (ln.strip() for ln in snippet_txt.splitlines() if len(ln.strip()) >= 4), ""
                    )
                    top_kw = ", ".join(k for k, _ in term_vecs.get(start, Counter()).most_common(2))
                    label_body = first_line[:48] if first_line else (top_kw or f"p.{start}")
                    lbl = (
                        f"主题段 {idx + 1} · {label_body}"
                        if zh
                        else f"Topic Block {idx + 1} · {label_body}"
                    )
                    boundaries.append({"locator": start, "title": lbl, "level": 1})

    if not boundaries:
        boundaries = [{"locator": 1, "title": title[:80], "level": 1}]

    # Filter universal boilerplate (anywhere) plus front/back-matter boilerplate (keeping >= 2 nodes when possible)
    if len(boundaries) >= 3:
        front_window = max(2, min(8, int(math.ceil(len(boundaries) * 0.28))))
        back_window = max(2, min(5, int(math.ceil(len(boundaries) * 0.18))))
        filtered: list[dict[str, Any]] = []
        for idx, b in enumerate(boundaries):
            t_clean = str(b["title"] or "").strip()
            if _UNIVERSAL_BOILERPLATE_RE.match(t_clean):
                continue
            if idx < front_window and _FRONT_MATTER_SKIP_RE.search(t_clean):
                continue
            if (
                len(boundaries) >= 4
                and idx >= len(boundaries) - back_window
                and _BACK_MATTER_SKIP_RE.search(t_clean)
            ):
                continue
            filtered.append(b)
        if len(filtered) >= 2:
            boundaries = filtered

    # Group chapters that share identical start_locator (e.g. single-unit EPUBs) so each gets its own text slice
    loc_counts = Counter(max(1, int(b["locator"])) for b in boundaries)

    chapters: list[dict[str, Any]] = []
    for idx, b in enumerate(boundaries):
        start_loc = max(1, int(b["locator"]))
        next_start = (
            int(boundaries[idx + 1]["locator"]) if idx + 1 < len(boundaries) else (unit_count + 1)
        )
        end_loc = max(
            start_loc, min(unit_count, next_start - 1 if next_start > start_loc else start_loc)
        )
        span_pages = max(1, end_loc - start_loc + 1)

        span_locs = [loc for loc in sorted(sampled_texts) if start_loc <= loc <= end_loc]
        if not span_locs:
            try:
                raw_txt = reading_store.unit_text(material_id, start_loc) or ""
            except Exception:
                raw_txt = ""
            span_text = _strip_image_placeholders(raw_txt)
        else:
            span_text = "\n".join(sampled_texts[loc] for loc in span_locs[:12])

        # Slice shared-unit text by chapter heading boundaries so multi-chapter single-unit EPUBs
        # don't assign Chapter I's excerpt to Chapter III (R21-MED-01).
        if start_loc == end_loc and loc_counts[start_loc] >= 2 and span_text:
            low_span = span_text.casefold()
            cur_t = (
                re.sub(r"^\s*(?:[IVXLCDM]+\.?|\d+(?:\.\d+)*)\s+", "", str(b["title"] or ""))
                .strip()
                .casefold()
            )
            pos = low_span.find(cur_t) if len(cur_t) >= 3 else -1
            if pos >= 0:
                end_pos = len(span_text)
                for j in range(idx + 1, len(boundaries)):
                    if int(boundaries[j]["locator"]) != start_loc:
                        break
                    nxt_t = (
                        re.sub(
                            r"^\s*(?:[IVXLCDM]+\.?|\d+(?:\.\d+)*)\s+",
                            "",
                            str(boundaries[j]["title"] or ""),
                        )
                        .strip()
                        .casefold()
                    )
                    if len(nxt_t) >= 3:
                        npos = low_span.find(nxt_t, pos + len(cur_t))
                        if npos > pos:
                            end_pos = npos
                            break
                sliced = span_text[pos:end_pos].strip()
                if len(sliced) >= 40:
                    span_text = sliced

        body_terms = _extract_terms(span_text, max_terms=65)
        dag_terms = (
            body_terms
            if len(body_terms) >= 6
            else _extract_terms(f"{b['title']}\n{span_text}", max_terms=65)
        )
        body_only_top = _extract_body_only_terms(span_text, b["title"], max_terms=8)
        is_optional = bool(_OPTIONAL_ADVANCED_RE.search(b["title"]))
        def_hits = len(_DEFINITION_SIGNAL_RE.findall(span_text[:12000]))
        ex_hits = len(_EXAMPLE_SIGNAL_RE.findall(span_text[:12000]))
        char_est = max(len(span_text.strip()), span_pages * (400 if ocr_needed else 900))

        node_id = f"ch_{len(chapters) + 1:02d}_p{start_loc}"
        chapters.append(
            {
                "node_id": node_id,
                "order_index": len(chapters),
                "title": b["title"],
                "start_locator": start_loc,
                "end_locator": end_loc,
                "page_span": span_pages,
                "char_estimate": char_est,
                "is_optional_advanced": is_optional,
                "definition_hits": def_hits,
                "example_hits": ex_hits,
                "top_terms": body_only_top,
                "_term_counts": dag_terms,
                "_sample_text": span_text[:4500],
            }
        )

    if not chapters:
        chapters.append(
            {
                "node_id": "ch_01_p1",
                "order_index": 0,
                "title": title[:80],
                "start_locator": 1,
                "end_locator": unit_count,
                "page_span": unit_count,
                "char_estimate": max(900, unit_count * 600),
                "is_optional_advanced": False,
                "definition_hits": 1,
                "example_hits": 0,
                "top_terms": [],
                "_term_counts": Counter(),
                "_sample_text": sampled_texts.get(1, "")[:4500],
            }
        )

    return {
        "material_id": material_id,
        "title": title,
        "unit_count": unit_count,
        "extraction_mode": extraction_mode,
        "scanned_ratio": round(min(1.0, scanned_ratio), 3),
        "visual_review_ratio": round(min(1.0, visual_review_ratio), 3),
        "ocr_needed_warning": ocr_needed,
        "needs_vision_ocr_pages_count": len(needs_ocr_pages),
        "chapters": chapters,
    }
