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
from .store import StudyError, StudyStore, digest

_HEAD = re.compile(
    r"^(?:(?:question|problem|exercise|q)\s*\.?\s*(\d{1,3})\b"
    r"|第\s*([一二三四五六七八九十百\d]+)\s*题"
    r"|([1-9]\d{0,2})\s*(?:[.．](?!\d)|[、)）]))",
    re.I,
)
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
    r"(?:见|如|下|上|右|左|根据|由|给出|观察|已知).{0,5}图|图\s*\d|图像依次"
    r"|\b(?:figure|fig\.|diagram|shown below|given below|plotted below|plots? below|as shown|"
    r"following (?:discrete-time |feedback |continuous-time )?(?:system|form)|"
    r"following page|(?:left|right) column|waveforms? below|circuit below|shown in the)\b",
    re.I,
)
_END = re.compile(
    r"^(?:mit opencourseware|terms of use|end of (?:the )?(?:exam|paper)|参考答案|答案与解析|"
    r"评分标准|参考解答|仅供教师(?:核对|参考)|教师(?:用卷|版答案)|"
    r"(?:answer key|solutions?|marking (?:guide|scheme)|instructor(?:'s)? (?:copy|key))(?:\s|[:：]|$))",
    re.I,
)
_FURNITURE = re.compile(r"^(?:\d{1,3}|第?\s*\d+\s*页(?:.*共.*页)?|page\s+\d+(?: of \d+)?)$", re.I)
_METHODS = (
    (r"周期|periodic|fundamental period", "判断最小周期", "Fundamental period"),
    (
        r"反求.*图|反推.*图|还原.*图|reconstruct (?:the )?(?:original )?graph|recover .* graph",
        "从变换图反推原图",
        "Recover a graph",
    ),
    (
        r"零状态|零输入|zero[- ](?:state|input)",
        "零状态与零输入",
        "Zero-state and zero-input responses",
    ),
    (r"能量|\benergy\b", "求信号能量", "Signal energy"),
    (
        r"翻转|平移|反推|原图|反求|time (?:revers|shift|scal)|[afgx]\s*[\[(]\s*[+−-]?\d+\s*[-−+]\s*\d*\s*[nt]",
        "信号的翻转与平移",
        "Shifts and reversals",
    ),
    (r"z\s*-?\s*transform|[zZ]变换", "求 Z 变换", "Z transform"),
    (
        r"aliasing|sampling|sampled|混叠|采样|reconstruction",
        "采样与重建",
        "Sampling and reconstruction",
    ),
    (r"inverse fourier|傅里叶逆变换", "傅里叶逆变换", "Inverse Fourier transform"),
    (r"feedback|反馈", "反馈系统分析", "Feedback systems"),
    (r"stability|稳定性", "稳定性判断", "Stability"),
    (r"filtering|滤波", "滤波器分析", "Filter analysis"),
    (r"fourier|spectrum|bandwidth|频域|频谱|傅里叶", "频谱分析", "Spectral analysis"),
    (r"frequency response|频率响应", "频率响应", "Frequency response"),
    (r"system design|系统设计", "系统设计", "System design"),
    (r"taylor|泰勒", "泰勒展开", "Taylor expansion"),
)


def classify(prompt: str, language: StudyLanguage) -> str:
    for pattern, zh, en in _METHODS:
        if re.search(pattern, prompt, re.I):
            return zh if language == "zh" else en
    return ""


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
        path = store.reader.raw_path(source.material_id)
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


@dataclass
class _Open:
    item_id: str
    parent_id: str | None
    number: str
    rows: list[str] = field(default_factory=list)
    regions: list[PaperRegion] = field(default_factory=list)

    def span(self, page: int, start: float, end: float):
        if end > start:
            self.regions.append(PaperRegion(page=page, box=[0.015, start, 0.985, end]))

    def finish(self, language: StudyLanguage) -> PaperItem:
        prompt = "\n".join(self.rows)
        if len(prompt) > 16_000 or len(self.regions) > 48:
            raise StudyError("paper_needs_split")
        # Never assign the heading's marks to its child parts.
        points = next((p for line in self.rows[:2] if (p := _extract_explicit_points(line))), None)
        return PaperItem(
            item_id=self.item_id,
            parent_id=self.parent_id,
            number=self.number,
            prompt=prompt,
            regions=self.regions,
            marks=points if points and points <= 1000 else None,
            needs_figure=bool(_FIGURE.search(prompt)),
            method=classify(self.rows[0], language) or classify(prompt, language),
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


def segment_rows(
    pages: Iterable[tuple[int, list[Row]]], fingerprint: str, language: StudyLanguage
) -> list[PaperItem]:
    output: list[PaperItem] = []
    parent_id = None
    current: _Open | None = None
    root: _Open | None = None
    recent_headers: set[str] = set()
    for page, lines in pages:
        start = 0.0
        page_has_content = False
        end = 1.0
        stop = False
        for line in lines:
            text = re.sub(r"^#{1,6}\s+", "", line.text)
            # Never append a printed answer key to the last question on a page.
            if _END.search(text):
                end = max(0.0, line.top - 0.005)
                stop = True
                break
            if line.top < 0.07 and (text in recent_headers or ("examination /" in text.lower())):
                continue
            if line.top < 0.07:
                recent_headers.add(text)
            header = _HEAD.match(text) if line.left < 0.4 else None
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
                and (continued := _CONTINUED.search(text))
            ):
                tail = text[header.end() : continued.start()].strip(" .：:、")
                original = re.sub(r"^#{1,6}\s+", "", root.rows[0])
                title = _HEAD.sub("", original).strip(" .：:、")
                if not tail or tail.casefold() == title.casefold():
                    continue
            part = _PART.match(text) if parent_id and not header and line.left < 0.4 else None
            marker = header or part
            if marker:
                if current:
                    if page_has_content:
                        current.span(page, start, max(0.0, line.top - 0.005))
                    if current.regions:
                        output.append(current.finish(language))
                number = next(value for value in marker.groups() if value)
                item_id = "item_" + digest([fingerprint, page, len(output), number])[:24]
                current = _Open(item_id, parent_id if part else None, number)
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
        if stop:
            break
    if current and current.regions:
        output.append(current.finish(language))
    _nested_parts(output)
    parents = {item.item_id: item for item in output}
    for j, item in enumerate(output):
        if item.parent_id and not item.method:
            item.method = parents[item.parent_id].method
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
