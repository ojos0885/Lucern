"""Recover page-local rows from a parser's cross-page table export."""

from __future__ import annotations

from collections import defaultdict
from contextlib import ExitStack
from html.parser import HTMLParser
import json
import math
from pathlib import Path
import unicodedata


def _groups(blocks):
    from deeptutor.services.rag.source_pages import is_page_furniture

    pages = defaultdict(list)
    for pos, block in enumerate(blocks):
        if isinstance(block, dict) and not is_page_furniture(block):
            index = block.get("page_idx")
            if type(index) is int and index >= 0:
                pages[index].append(pos)
    for index, positions in pages.items():
        start = positions[-1]
        head = blocks[start]
        if head.get("type") != "table" or not head.get("table_body"):
            continue
        group = [start]
        following = index + 1
        while following in pages:
            first = pages[following][0]
            tail = blocks[first]
            if tail.get("type") != "table" or tail.get("table_body") or tail.get("img_path"):
                break
            previous_box, next_box = blocks[group[-1]].get("bbox"), tail.get("bbox")
            if (
                not _rect(previous_box)
                or not _rect(next_box)
                or max(*previous_box, *next_box) > 1000
                or any(abs(previous_box[edge] - next_box[edge]) > 60 for edge in (0, 2))
            ):
                break
            group.append(first)
            if len(pages[following]) != 1:
                break
            following += 1
        if len(group) > 1:
            yield group


class _Rows(HTMLParser):
    def __init__(self, html):
        super().__init__()
        self.rows = []
        self.parts = None
        self.feed(html)
        self.close()

    def handle_starttag(self, tag, attrs):
        if tag == "tr":
            self.parts = []
        elif tag in {"td", "th"} and self.parts is not None:
            self.parts.append("|")

    def handle_data(self, data):
        if self.parts is not None:
            self.parts.append("".join(unicodedata.normalize("NFKC", data).split()))

    def handle_endtag(self, tag):
        if tag == "tr" and self.parts is not None:
            self.rows.append("".join(self.parts))
            self.parts = None


def _rect(values):
    return (
        isinstance(values, (list, tuple))
        and len(values) == 4
        and all(type(x) in (int, float) and math.isfinite(x) for x in values)
        and 0 <= values[0] < values[2]
        and 0 <= values[1] < values[3]
    )


def _middle_html(page, block, field):
    size, target = page.get("page_size"), block.get("bbox")
    if not (
        _rect(target)
        and max(target) <= 1000
        and isinstance(size, list)
        and len(size) == 2
        and all(type(v) in (int, float) and math.isfinite(v) and v > 0 for v in size)
    ):
        return None
    matches = [
        item
        for item in page.get(field, [])
        if isinstance(item, dict)
        and item.get("type") == "table"
        and _rect(item.get("bbox"))
        and all(
            abs(value * 1000 / size[i % 2] - target[i]) <= 2 for i, value in enumerate(item["bbox"])
        )
    ]
    if len(matches) != 1:
        return None
    spans = [
        span.get("html", "")
        for part in matches[0].get("blocks", [])
        for line in part.get("lines", [])
        for span in line.get("spans", [])
        if span.get("type") == "table"
    ]
    return "".join(spans) if all(isinstance(html, str) for html in spans) else None


def _local_html(group, middle):
    if not middle:
        return None
    parts, combined_rows, all_rows = [], [], []
    for block in group:
        index = block["page_idx"]
        if index >= len(middle):
            return None
        page = middle[index]
        if not isinstance(page, dict) or type(page.get("page_idx")) is not int or page["page_idx"] != index:
            return None
        exported = _middle_html(page, block, "para_blocks")
        if exported is None or exported != (block.get("table_body") or ""):
            return None
        html = _middle_html(page, block, "preproc_blocks")
        if not html:
            return None
        rows = _Rows(html).rows
        if not rows:
            return None
        parts.append(html)
        all_rows.extend(rows)
        # The merged version elides headers repeated at a page break.
        combined_rows.extend(rows[1:] if combined_rows and rows[0] == combined_rows[0] else rows)
    exported_rows = _Rows(group[0]["table_body"]).rows
    return parts if exported_rows in (all_rows, combined_rows) else None


def _middle_pages(content_path):
    if content_path is None or not content_path.name.endswith("_content_list.json"):
        return []
    file = content_path.with_name(
        content_path.name.removesuffix("_content_list.json") + "_middle.json"
    )
    try:
        if file.is_symlink() or file.resolve().parent != content_path.resolve().parent:
            return []
        if file.stat().st_size > 96 * 1024 * 1024:
            return []
        with file.open("rb") as stream:
            payload = json.load(stream)
        pages = payload.get("pdf_info") if isinstance(payload, dict) else None
        return pages if isinstance(pages, list) and len(pages) <= 20000 else []
    except (OSError, ValueError, RecursionError):
        return []


def open_page_pdf(path, *, expected_digest=None):
    """Open the selected original, checking the indexed digest when required."""
    if path is None:
        return None
    from deeptutor.services.pdf_backend import open_pdf

    from .cache import source_digest_from_path

    path = Path(path)
    try:
        if path.suffix.lower() != ".pdf" or (
            expected_digest and source_digest_from_path(path) != expected_digest
        ):
            return None
        return open_pdf(path)
    except (OSError, ValueError, RuntimeError):
        return None


def pdf_table_text(pdf, block):
    from deeptutor.utils.document_extractor import safe_pdf_text

    if pdf is None or block["page_idx"] >= len(pdf) or not _rect(block.get("bbox")):
        return ""
    from deeptutor.services.pdf_backend import PdfRect

    page = pdf[block["page_idx"]]
    if max(block["bbox"]) > 1000:
        return ""
    box = page.rect
    left, top, right, bottom = block["bbox"]
    rect = PdfRect(
        box.x0 + left * box.width / 1000,
        box.y0 + top * box.height / 1000,
        box.x0 + right * box.width / 1000,
        box.y0 + bottom * box.height / 1000,
    )
    try:
        return safe_pdf_text(page, clip=rect, sort=True).strip()
    except (OSError, ValueError, RuntimeError):
        return ""


def page_local_tables(blocks, content_path: Path | None = None, *, open_pdf=None, position=None):
    """Return patched blocks without modifying cached parser bytes or guessing rows.

    Callers supply an optional opener for the owned original PDF. Without either
    source, keep other content and record the extent of the unlocated table.
    """
    if not isinstance(blocks, list):
        return blocks
    groups = [group for group in _groups(blocks) if position is None or position in group]
    if not groups:
        return blocks
    middle = _middle_pages(content_path)
    result = list(blocks)
    with ExitStack() as stack:
        pdf = None
        for positions in groups:
            group = [blocks[pos] for pos in positions]
            try:
                parts = _local_html(group, middle)
            except (KeyError, TypeError, AttributeError, ValueError, RecursionError):
                parts = None
            if parts is None:
                if open_pdf is not None:
                    opened = open_pdf()
                    if opened is not None:
                        pdf = stack.enter_context(opened)
                    open_pdf = None
                parts = [pdf_table_text(pdf, block) for block in group]
            lo, hi = group[0]["page_idx"] + 1, group[-1]["page_idx"] + 1
            for pos, body in zip(positions, parts):
                if not body:
                    body = (
                        f"[PDF pp. {lo}–{hi}: cross-page table. "
                        "Page-local rows are unavailable; consult the original page.]"
                    )
                result[pos] = {**blocks[pos], "table_body": body}
    return result
