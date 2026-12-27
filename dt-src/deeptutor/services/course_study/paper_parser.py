"""Order text in page space before grouping questions across page breaks.

Unlike an annual heatmap, a paper review needs shared premises, labeled children
and the actual span of each part. No OCR, model call or persisted grade here.
"""

from __future__ import annotations

from collections.abc import Iterable, Iterator
from dataclasses import dataclass, field
import re
import unicodedata

from deeptutor.services.exam_heatmap.pdf_segmenter import _extract_explicit_points
from deeptutor.services.pdf_backend import PdfPage, PdfReadError, open_pdf

from .access import read_unit
from .models import StudyLanguage, StudySource
from .paper_models import PaperItem, PaperPrerequisite, PaperRegion
from .question_task import classify, normalized, read_task
from .store import StudyError, StudyStore, digest

_HEAD = re.compile(
    r"^(?:(?:question|problem|exercise|assignment|task|lab|q)\s*\.?\s*(\d{1,3})\b"
    r"|第\s*([一二三四五六七八九十百\d]+)\s*题"
    r"|(?:作业|练习|习题)\s*([一二三四五六七八九十百\d]+)(?=\s|[（(：:.、]|$)"
    r"|([1-9]\d{0,2})\s*(?:[.．](?!\d)|[、)）]))",
    re.I,
)
_EXERCISES_BANNER_RE = re.compile(
    r"^(?:(?:\d+(?:\.\d+)*\s+)?(?:exercises?|problems?|review\s+exercises?|homework\s+problems?)|课后习题|习题\s*\d*(?:\.\d+)*)\s*$",
    re.I,
)
# Textbook decimal-numbered exercises (e.g. "✓ 2.6 Repeat..." or "2.16 Show that...")
# and dotless numbered textbook problems (e.g. "23 Most drugs...") active only after an Exercises banner.
_TEXTBOOK_DECIMAL_HEAD = re.compile(
    r"^(?:[✓✔✗✘⋆*•·X]\s+)?(\d{1,2}\.\d{1,3})\s+(?=[A-Za-z\u4e00-\u9fff])"
)
_TEXTBOOK_DOTLESS_HEAD = re.compile(r"^([1-9]\d{0,2})\s+(?=[A-Z][a-z]{2,})")
_MCQ_SECTION_RE = re.compile(
    r"(?:单选|多选|选择题|multiple[- ]choice|single[- ]choice)",
    re.I,
)
_MCQ_STEM_RE = re.compile(
    r"(?:［\s*(?:单选|多选)[^］]*］|\[\s*(?:单选|多选)[^\]]*\]|\bselect\s+all\b|"
    r"\bwhich\s+of\s+the\s+following\b|下列(?:结论|说法|选项|各项|描述)?[^\n]{0,16}(?:正确|错误|不正确|属于|不是|符合)|"
    r"（\s*）\s*[。.]?$|\(\s*\)\s*[。.]?$)",
    re.I,
)
_INLINE_MULTI_OPTION_RE = re.compile(r"^[A-H]\s*[.)）、]\s*.+\s+[B-H]\s*[.)）、]\s+")
_UPPER_BARE_CHOICE_RE = re.compile(r"^([A-H])\s*[.)）、](?!\d)")
# A bare repeated number is a review conflict. Only fold a matching running
# title at a page boundary if the paper itself calls it a continuation.
_CONTINUED = re.compile(
    r"(?:[（(]\s*(?:续(?:题|页|上页)?|continued|cont[’']?d\.?)\s*[)）]"
    r"|(?:[—:：-]\s*|\s+)(?:续(?:题|页|上页)?|continued|cont[’']?d\.?))\s*[:：]?$",
    re.I,
)
_PART = re.compile(
    r"^(?:(?:part|小问)\s*([a-z]|[ivx]{1,5}|\d+|[Ⅰ-Ⅻ])\b"
    r"|[(（]\s*([ivx]{1,5}|[a-h]|\d{1,2}|[Ⅰ-Ⅻ]|[一二三四五六七八九十])\s*[)）]"
    r"|([ivx]{1,5}|[a-h]|[Ⅰ-Ⅻ])\s*[.)）、](?!\d))",
    re.I,
)
_FIGURE = re.compile(
    r"(?:见|如|下|上|右|左|根据|观察|已知|所示|参照|依据|由|从)(?:[面侧方边的]{0,2}|所给|所示|以下|给定的|给出的|所给的|提供的|示意)(?:表格|图(?:像|形)?|表[中内所\d])"
    r"|图\s*\d|图像依次|图中(?:给出|数据|所示)|表\s*\d+|如表|[上下左右]表"
    r"|\b(?:figures?\s*(?:\d|[A-Z]\b)|fig\.\s*\d|table\s*\d|shown below|given below|plotted below|plots? below|as shown|"
    r"following (?:discrete-time |feedback |continuous-time )?(?:system|form|plot|table|figure|diagram)|"
    r"following page|(?:left|right) column|waveforms? below|circuit below|shown in the|"
    r"(?:the|this|given|accompanying|above|below|from the)\s+(?:plots?|figures?|diagrams?|charts?|graphs?|tables?)\s+(?:shows?|gives?|depicts?|lists?|contains?|presents?|above|below|provided|illustrates?|of the given)|"
    r"(?:according to|refer to|use|from|in)\s+(?:the|this)\s+(?:plot|figure|diagram|graph|table|chart))\b",
    re.I,
)
# These separate pages belong to the source. Keep them available as
# unassigned pages instead of folding a statistical table into the last task.
_SUPPLEMENT = re.compile(
    r"^(?:extra (?:paper|space|pages?)|blank page|this page (?:is )?intentionally left blank|"
    r"(?:standard )?normal table of .*probabilities|formula (?:sheet|appendix)|"
    r"附录[一二三A-Za-z0-9]?[:： ]*(?:常用公式|正态分布表|临界值表)|草稿纸|空白页)\.?\s*$",
    re.I,
)
_CARRY = re.compile(
    r"^[（(](?:problem|question)\s+(\d+)\s+continued(?: on (?:the )?next page)?[)）]$", re.I
)
_SPLIT_POINTS = re.compile(
    r"[\[(（]\s*(\d{1,4})\s*(?:pts?\.?|points?|marks?|分)\s*[:：]\s*(\d{1,4}(?:\s*[,，、+]\s*\d{1,4})+)\s*[\])）]",
    re.I,
)
_CN_SECTION_BANNER = re.compile(
    r"^(?:[一二三四五六七八九十]+\s*[、.．]|第\s*[一二三四五六七八九十\d]+\s*部分(?:\s|[:：—–\-（(]|$))"
)
_EN_SECTION_HEAD = re.compile(
    r"^(?i:section)\s+(?P<label>[IVX]+|\d+|[A-Z])"
    r"(?P<sep>\s*(?:[:：—–\-]|\.(?!\d))\s*|\s*(?=\()|\s*$|\s+)(?P<rest>.*)$"
)
_EN_PART_HEAD = re.compile(
    r"^(?i:part)\s+(?P<label>[IVX]+|\d+|[A-Z])"
    r"(?P<sep>\s*(?:[:：—–\-]|\.(?!\d))\s*|\s*(?=\()|\s*$|\s+)(?P<rest>.*)$"
)
_SECTION_CATEGORY_RE = re.compile(
    r"\b(?:multiple[- ]choice|single[- ]choice|true\s*/\s*false|true\s+or\s+false|"
    r"fill[- ]in(?:\s+the\s+blanks?)?|short[- ]answers?|long[- ]answers?|free[- ]response|"
    r"problem[- ]solving|calculations?|computations?|proofs?|essays?|coding|programming|"
    r"algorithms?|case\s+stud(?:y|ies)|open[- ]ended|written|definitions?|conceptual|"
    r"theory|applied|problems?|questions?|exercises?)\b",
    re.I,
)
_TRAILING_META_PAREN_RE = re.compile(r"\s*(?:\([^()]*\)|\[[^\[\]]*\])\s*$")
_SECTION_TOTAL_META_RE = re.compile(
    r"\b(?:total|questions?|problems?|items?|parts?)\b|共\s*\d",
    re.I,
)
_TITLE_CONNECTORS = frozenset(
    {
        "of",
        "and",
        "or",
        "to",
        "in",
        "on",
        "for",
        "with",
        "the",
        "a",
        "an",
        "by",
        "from",
        "&",
        "-",
        "–",
        "—",
        "/",
    }
)
_SHORT_PROMPT_STARTERS = frozenset(
    {
        "use",
        "apply",
        "prove",
        "show",
        "verify",
        "compute",
        "calculate",
        "evaluate",
        "find",
        "solve",
        "determine",
        "derive",
        "explain",
        "describe",
        "check",
        "compare",
        "express",
        "sketch",
        "plot",
        "draw",
        "state",
        "let",
        "suppose",
        "assume",
        "given",
        "consider",
        "what",
        "which",
        "why",
        "how",
        "integrate",
        "differentiate",
        "simplify",
        "expand",
        "convert",
        "transform",
        "estimate",
        "bound",
        "justify",
        "discuss",
        "identify",
    }
)
_SECTION_EACH_POINTS = re.compile(
    r"(?:每(?:小)?题(?:各|均为?|为)?|each\s+(?:part|question|problem|item)(?:\s+(?:is\s+)?worth)?)\s*"
    r"(\d{1,3}(?:\.\d+)?)\s*(?:分|pts?\.?|points?|marks?)"
    r"|(\d{1,3}(?:\.\d+)?)\s*(?:分|pts?\.?|points?|marks?)\s*"
    r"(?:each|(?:per\s+|/\s*)(?:小?题|part|question|problem|item))",
    re.I,
)
_BRACKET_POINTS = re.compile(
    r"[\[(（【]\s*(?:本题(?:共)?|共)?\s*(\d{1,3}(?:\.\d+)?)\s*(?:分|pts?\.?|points?|marks?)\s*[\])）】]",
    re.I,
)
_EXPLICIT_CHAPTER_TAG = re.compile(
    r"(?:第\s*[一二三四五六七八九十\d]{1,3}\s*章|chapter\s+\d{1,3})",
    re.I,
)
_BEAMER_CONT_RE = re.compile(r"\s+(II|III|IV|V|VI)$")
_BEAMER_FIRST_RE = re.compile(r"\s+(I|II|III|IV|V)$")
_END = re.compile(
    r"^(?:mit opencourseware|terms of use|end of (?:the )?(?:exam|paper)|参考答案|答案与解析|"
    r"(?:速查答案表|答案速查(?:表)?|参考答案速查|quick answer (?:key|table))(?:\s*$|[:：])|"
    r"评分标准|参考解答|仅供教师(?:核对|参考)|教师(?:用卷|版答案)|"
    r"(?:answer key|marking (?:guide|scheme)|instructor(?:'s)? (?:copy|key))(?:\s|[:：]|$)|"
    r"solutions?(?:\s*$|[:：]|\s+(?:to|for|manual|guide|key)\b))",
    re.I,
)
_FURNITURE = re.compile(r"^(?:\d{1,3}|第?\s*\d+\s*页(?:.*共.*页)?|page\s+\d+(?: of \d+)?)$", re.I)


@dataclass(frozen=True)
class Row:
    text: str
    top: float
    left: float = 0.0


def _lines(page: PdfPage) -> list[Row]:
    # PDF content streams can paint the marks before the heading, or draw
    # a graph's labels before the text at the top. Join same-baseline fragments.
    lines = []
    rect = page.rect
    for line in page.text_lines():
        box = line.bbox.normalized(rect)
        text = line.text.strip()
        if text and not ((box.y0 < 0.075 or box.y0 > 0.93) and _FURNITURE.fullmatch(text)):
            lines.append(Row(text, max(0.0, min(0.99, box.y0)), box.x0))
    lines.sort(key=lambda row: row.top)
    merged = []
    i = 0
    while i < len(lines):
        start = i
        i += 1
        while i < len(lines) and lines[i].top - lines[start].top <= 0.004:
            i += 1
        group = sorted(lines[start:i], key=lambda row: row.left)
        merged.append(Row(" ".join(row.text for row in group), lines[start].top, group[0].left))
    return merged


def _pages(
    store: StudyStore, source: StudySource, count: int, pdf: bool
) -> Iterator[tuple[int, list[Row]]]:
    if pdf:
        path = store.reader.render_path(source.material_id)
        if path is None:
            raise StudyError("material_unavailable", 403)
        try:
            with open_pdf(path) as document:
                if len(document) != count:
                    raise StudyError("source_changed", 409)
                for index, page in enumerate(document, 1):
                    yield index, _lines(page)
        except (PdfReadError, OSError) as exc:
            raise StudyError("paper_unreadable", 422) from exc
    else:
        for index in range(1, count + 1):
            lines = read_unit(store, source, index).splitlines()
            yield (
                index,
                [Row(text.strip(), i / len(lines)) for i, text in enumerate(lines) if text.strip()],
            )


def _extract_section_each_points(text: str) -> float | None:
    norm = unicodedata.normalize("NFKC", text)
    match = _SECTION_EACH_POINTS.search(norm)
    if not match:
        return None
    raw = match.group(1) or match.group(2)
    val = float(raw)
    return val if 0 < val <= 1000 else None


def _is_title_case_heading(title: str) -> bool:
    words = [w.strip(",:;/()[]") for w in title.split() if w.strip(",:;/()[]")]
    if not words or len(words) > 8:
        return False
    for idx, word in enumerate(words):
        if idx > 0 and word.lower() in _TITLE_CONNECTORS:
            continue
        if not (word[0].isupper() or word[0].isdigit()):
            return False
    return True


def _looks_like_heading_title(rest: str, *, allow_topic_title: bool) -> bool:
    trimmed = rest.strip()
    if not trimmed:
        return allow_topic_title
    had_paren = trimmed.startswith("(")
    title = _TRAILING_META_PAREN_RE.sub("", trimmed).strip(" :：—–-")
    if not title:
        # Pure parenthetical metadata such as "(30 points total)" or "(4 questions)"
        return allow_topic_title or bool(_SECTION_TOTAL_META_RE.search(trimmed))
    if had_paren:
        # Parenthetical prefix followed by more text (e.g. "(5 pts): Express H(s)..."
        # or "(morning class) has 30 students.") is a subpart/prose, not a section heading.
        return False
    if title[-1] in ".?!:;" or re.search(r"[=$\\\[\]]|[A-Za-z]\([A-Za-z0-9,+\-\s]+\)", title):
        return False
    words = title.split()
    if len(words) > 8:
        return False
    first_word = re.sub(r"[^A-Za-z]", "", words[0]).lower()
    if first_word in _SHORT_PROMPT_STARTERS:
        return False
    if _SECTION_CATEGORY_RE.search(title) and _is_title_case_heading(title):
        return True
    return allow_topic_title and _is_title_case_heading(title)


def _is_section_banner(text: str, *, has_open: bool) -> bool:
    norm = unicodedata.normalize("NFKC", text).strip()
    if _CN_SECTION_BANNER.match(norm):
        return True
    sec_match = _EN_SECTION_HEAD.match(norm)
    if sec_match:
        if _extract_section_each_points(norm) is not None:
            return True
        sep = sec_match.group("sep")
        rest = sec_match.group("rest").strip()
        if not rest:
            return True
        if any(ch in sep for ch in ":：—–-."):
            return not (has_open and re.search(r"[=$\\]", rest))
        return _looks_like_heading_title(rest, allow_topic_title=True)
    part_match = _EN_PART_HEAD.match(norm)
    if not part_match:
        return False
    if _extract_section_each_points(norm) is not None:
        return True
    sep = part_match.group("sep")
    label = part_match.group("label")
    rest = part_match.group("rest").strip()
    if not has_open:
        if not rest or any(ch in sep for ch in ":：—–-."):
            return True
        return _looks_like_heading_title(rest, allow_topic_title=True)
    # Inside an open question, only treat `Part <ID>` as a section banner when it
    # has section-level structure rather than a subpart prompt or single-item marks.
    is_later_roman = bool(re.fullmatch(r"[IVX]+", label)) and label != "I"
    return _looks_like_heading_title(rest, allow_topic_title=is_later_roman)


@dataclass
class _Open:
    item_id: str
    parent_id: str | None
    number: str
    rows: list[str] = field(default_factory=list)
    regions: list[PaperRegion] = field(default_factory=list)
    section_marks: float | None = None

    def span(self, page: int, start: float, end: float):
        if end > start:
            self.regions.append(PaperRegion(page=page, box=[0.015, start, 0.985, end]))

    def finish(self, language: StudyLanguage) -> PaperItem:
        prompt = "\n".join(self.rows)
        if len(prompt) > 16_000 or len(self.regions) > 48:
            raise StudyError("paper_needs_split")
        # Never assign the heading's marks to its child parts.
        points = next(
            (
                p
                for line in self.rows[:2]
                if (
                    p := _extract_explicit_points(line)
                    or (float(m.group(1)) if (m := _BRACKET_POINTS.search(line)) else None)
                )
            ),
            None,
        )
        marks = points if points and points <= 1000 else None
        if marks is None and self.parent_id is None and self.section_marks is not None:
            marks = self.section_marks
        chapter_tags = [
            " ".join(m.group(0).split())
            for m in _EXPLICIT_CHAPTER_TAG.finditer("\n".join(self.rows[:2]))
        ]
        dedup_concepts = list(dict.fromkeys(chapter_tags))[:4]
        return PaperItem(
            item_id=self.item_id,
            parent_id=self.parent_id,
            number=self.number,
            prompt=prompt,
            regions=self.regions,
            marks=marks,
            concepts=dedup_concepts,
            needs_figure=bool(_FIGURE.search(normalized(prompt))),
            method=classify(prompt, language),
        )


def _nested_parts(items: list[PaperItem]) -> None:
    """Recover a local stem before a sequence like (b) • (i) • (ii).

    A single (i) could be the ninth letter, so require the second label
    under the same main question. Stop before the next enclosing part.
    """

    def kind(row: PaperItem) -> str:
        return unicodedata.normalize("NFKC", row.number).strip().lower()

    romans = ("i", "ii", "iii", "iv", "v", "vi", "vii", "viii", "ix", "x", "xi", "xii")
    for start, anchor in enumerate(items[:-2]):
        if not anchor.parent_id or not re.fullmatch(
            "[a-h]|[0-9]{1,2}|[一二三四五六七八九十]", kind(anchor)
        ):
            continue
        block = []
        for label, child in zip(romans, items[start + 1 : start + 13], strict=False):
            if child.parent_id != anchor.parent_id or kind(child) != label:
                break
            block.append(child)
        if len(block) >= 2:
            for child in block:
                child.parent_id = anchor.item_id


def _assign_points(items: list[PaperItem]) -> None:
    groups: dict[str, list[PaperItem]] = {}
    for part in items:
        if part.parent_id:
            groups.setdefault(part.parent_id, []).append(part)
    for part in items:
        each_val = _extract_section_each_points(part.prompt[:200])
        if each_val is not None:
            children = groups.get(part.item_id, [])
            if children and all(c.marks is None for c in children):
                if part.marks is None or abs(each_val * len(children) - part.marks) <= 1e-6:
                    for child in children:
                        child.marks = each_val
        printed = _SPLIT_POINTS.search(part.prompt[:180])
        if not printed:
            continue
        total = int(printed[1])
        if not 0 < total <= 1000 or part.marks not in (None, total):
            continue
        part.marks = float(total)
        values = [int(n) for n in re.findall(r"\d+", printed[2])]
        children = groups.get(part.item_id, [])
        if not all(values) or sum(values) != total or len(values) != len(children):
            continue
        if any(
            row.marks not in (None, points) for row, points in zip(children, values, strict=True)
        ):
            continue
        for row, points in zip(children, values, strict=True):
            row.marks = float(points)


def segment_rows(
    pages: Iterable[tuple[int, list[Row]]], fingerprint: str, language: StudyLanguage
) -> list[PaperItem]:
    output: list[PaperItem] = []
    parent_id = None
    current: _Open | None = None
    root: _Open | None = None
    section_each_marks: float | None = None
    in_mcq_section = False
    in_exercises_section = False
    recent_headers: set[str] = set()
    single = _Open("item_" + digest([fingerprint, "unlabelled"])[:24], None, "1")
    # A short worksheet or pasted question can have no printed number at all.
    # Avoid interpreting a whole textbook or a multi-page preamble as one.
    single_ok = True
    for page, lines in pages:
        start = 0.0
        page_has_content = False
        end = 1.0
        stop = False
        single_start = None
        for line in lines:
            text = re.sub(r"^#{1,6}\s+", "", line.text)
            # Never append a printed answer key to the last question on a page.
            if _END.search(text):
                end = max(0.0, line.top - 0.005)
                stop = True
                break
            if line.top < 0.07 and (
                (text in recent_headers and not _HEAD.match(text) and not _PART.match(text))
                or "examination /" in text.lower()
                or re.fullmatch(
                    r".{0,34}\b(?:exam|examination|quiz|midterm)\s+(?:\d{1,3}|[IVX]{1,4})",
                    text,
                    re.I,
                )
            ):
                continue
            if line.top < 0.07:
                recent_headers.add(text)
            if not page_has_content and line.top < 0.22 and _SUPPLEMENT.fullmatch(text):
                if current and current.regions:
                    output.append(current.finish(language))
                current = root = parent_id = None
                page_has_content = False
                single_ok = False
                break
            carry = _CARRY.fullmatch(text)
            if carry and root and carry[1] == root.number:
                continue
            if not current and not output and single_ok:
                if page > 3 or len(single.rows) > 120:
                    single_ok = False
                else:
                    if single_start is None:
                        single_start = max(0.0, line.top - 0.005)
                    single.rows.append(line.text)
            header = _HEAD.match(text) if line.left < 0.4 else None
            if not header and in_exercises_section and line.left < 0.35:
                header = _TEXTBOOK_DECIMAL_HEAD.match(text) or (
                    _TEXTBOOK_DOTLESS_HEAD.match(text) if line.left < 0.22 else None
                )
            if (
                not header
                and line.left < 0.65
                and _EXERCISES_BANNER_RE.match(unicodedata.normalize("NFKC", text).strip())
            ):
                if current:
                    if page_has_content:
                        current.span(page, start, max(0.0, line.top - 0.005))
                    if current.regions:
                        output.append(current.finish(language))
                current = root = parent_id = None
                page_has_content = False
                section_each_marks = None
                in_mcq_section = False
                in_exercises_section = True
                continue
            if (
                not header
                and line.left < 0.65
                and _is_section_banner(text, has_open=current is not None)
            ):
                if current:
                    if page_has_content:
                        current.span(page, start, max(0.0, line.top - 0.005))
                    if current.regions:
                        output.append(current.finish(language))
                current = root = parent_id = None
                page_has_content = False
                section_each_marks = _extract_section_each_points(text)
                in_mcq_section = bool(_MCQ_SECTION_RE.search(text))
                continue
            if current is None and not header:
                each_val = _extract_section_each_points(text)
                if each_val is not None:
                    section_each_marks = each_val
            if (
                header
                and not page_has_content
                and line.top < 0.3
                and current
                and current.regions
                and current.regions[-1].page == page - 1
                and root
                and root.rows
                and next(value for value in header.groups() if value) == root.number
            ):
                continued = _CONTINUED.search(text)
                beamer_cont = _BEAMER_CONT_RE.search(text) if not continued else None
                if continued:
                    tail = text[header.end() : continued.start()].strip(" .：:、")
                    original = re.sub(r"^#{1,6}\s+", "", root.rows[0])
                    title = _HEAD.sub("", original).strip(" .：:、")
                    if not tail or tail.casefold() == title.casefold():
                        continue
                elif beamer_cont:
                    tail = text[header.end() : beamer_cont.start()].strip(" .：:、")
                    original = re.sub(r"^#{1,6}\s+", "", root.rows[0])
                    orig_title = _HEAD.sub("", original).strip(" .：:、")
                    orig_base = _BEAMER_FIRST_RE.sub("", orig_title).strip(" .：:、")
                    if tail and tail.casefold() == orig_base.casefold():
                        continue
            part = _PART.match(text) if parent_id and not header and line.left < 0.4 else None
            if part and _UPPER_BARE_CHOICE_RE.match(text):
                root_head = "\n".join(root.rows[:4]) if root else ""
                root_is_mcq = in_mcq_section or bool(_MCQ_STEM_RE.search(root_head))
                if root_is_mcq or _INLINE_MULTI_OPTION_RE.match(text):
                    part = None
            marker = header or part
            if marker:
                if current:
                    if page_has_content:
                        current.span(page, start, max(0.0, line.top - 0.005))
                    if current.regions:
                        output.append(current.finish(language))
                number = next(value for value in marker.groups() if value)
                item_id = "item_" + digest([fingerprint, page, len(output), number])[:24]
                current = _Open(
                    item_id,
                    parent_id if part else None,
                    number,
                    section_marks=None if part else section_each_marks,
                )
                if header:
                    parent_id = item_id
                    root = current
                start = max(0.0, line.top - 0.005)
                if len(output) >= 400:
                    raise StudyError("paper_needs_split")
            if current:
                page_has_content = True
                current.rows.append(line.text)
        if current and (not stop or page_has_content):
            # Full continuation pages may contain only a shared drawing.
            current.span(page, start, end)
        if single_start is not None:
            single.span(page, single_start, end)
        if stop:
            break
    if not current and not output and single_ok and single.regions:
        text = "\n".join(single.rows)
        if len(text) <= 6000 and read_task(text, language).requests:
            current = single
    if current and current.regions:
        output.append(current.finish(language))
    _nested_parts(output)
    _assign_points(output)
    for j, item in enumerate(output):
        if not item.parent_id:
            continue
        # Only suggest an edge when the question explicitly names a preceding
        # sibling. A reference to given values is not a dependency on the answer.
        ref = re.search(
            r"(?:(?:沿用|用|依据|根据|取)\s*第?|\b(?:from|in|of)\s+part\s*)[(（]?\s*"
            r"([ivx]{1,5}|[Ⅰ-Ⅻ]|\d{1,2}|[a-h])(?:[)）]|问|\b)",
            item.prompt,
            re.I,
        )
        if ref:
            previous = [
                i
                for i in output[:j]
                if i.parent_id == item.parent_id and i.number.casefold() == ref[1].casefold()
            ]
            if len(previous) == 1:
                result = re.search(r"(?:结果|结论|答案|\bresult\b|\banswer\b)", item.prompt, re.I)
                item.dependencies = [
                    PaperPrerequisite(
                        item_id=previous[0].item_id, use="result" if result else "given"
                    )
                ]
    return output


def segment_paper(
    store: StudyStore,
    source: StudySource,
    count: int,
    pdf: bool,
    fingerprint: str,
    language: StudyLanguage,
) -> list[PaperItem]:
    return segment_rows(_pages(store, source, count, pdf), fingerprint, language)
