"""Read-only, structural exercise lookup ahead of semantic retrieval.

Completed parses and embedded text of PDFs in the selected KB are read.
No OCR, model call, index write, or global cross-KB search is performed here.
"""

from __future__ import annotations

from dataclasses import dataclass, field
import hashlib
import json
import logging
from pathlib import Path
import re
from typing import Any
import unicodedata

from deeptutor.services.parsing.cache import source_hash_from_path
from deeptutor.services.rag.memory_governor import managed_lru

logger = logging.getLogger(__name__)

MAX_QUESTIONS = 30
MAX_CONTENT = 24000
MAX_TEXT_LAYER_PAGES = 1200
MAX_TEXT_LAYER_PDFS = 4
MAX_SOURCE_BYTES = 64 * 1024 * 1024
_SKIP = {"header", "footer", "page_header", "page_footer", "page_number"}
_PAIR = re.compile(r"(?<![\dA-Za-z.])(\d{1,3})\s*[-.]\s*(\d{1,3})(?!\d|[.-]\d)")
_CHAPTER = re.compile(r"第\s*([零〇一二两三四五六七八九十百\d]+)\s*章")
_START = re.compile(r"^\s*(?:(\d{1,3})\s*[-.]\s*(\d{1,3})[.、]?\s*|(\d{1,3})[.、]\s+)(?=\S)")
_ITEM = re.compile(r"^\s*(\d{1,3})\s+(?=[A-Za-z(\[$\"'])")

_INTENT = re.compile(
    r"习题|思考题|练习题|题干|题目|第.{0,8}题|解答|怎么做|怎么解|problem|exercise", re.I
)
_SECTION = re.compile(r"(?<![\d.])(\d{1,3})\.(\d{1,3})(?![\d.])")
_PROBLEM = re.compile(
    r"第\s*(\d{1,3})\s*题|(?:习题|练习题|(?:exercises?\s+)?problems?|exercises?|#)\s*(\d{1,3})(?![\d.])",
    re.I,
)


def _section_questions(query: str) -> list[tuple[int, int, int]]:
    """Keep an explicit section separate from its following problem number."""
    sections = list(_SECTION.finditer(query))
    questions = []
    for index, section in enumerate(sections):
        end = sections[index + 1].start() if index + 1 < len(sections) else len(query)
        tail = query[section.end() : min(end, section.end() + 160)]
        problem = _PROBLEM.search(tail)
        if problem is None:
            continue
        first = int(problem[1] or problem[2])
        last = first
        span = re.match(
            r"\s*(?:through|to|到|至|[-~～])\s*(\d{1,3})(?!\d)", tail[problem.end() :], re.I
        )
        if span and int(span[1]) > first:
            last = int(span[1])
        for number in range(first, last + 1):
            if number:
                questions.append((int(section[1]), int(section[2]), number))
    return list(dict.fromkeys(questions))


def _normal(text: str) -> str:
    return unicodedata.normalize("NFKC", text).translate(str.maketrans("—–−－", "----"))


def _number(text: str) -> int:
    if text.isdigit():
        return int(text)
    digits = dict(zip("零〇一二两三四五六七八九", [0, 0, 1, 2, 2, 3, 4, 5, 6, 7, 8, 9]))
    value = current = 0
    for char in text:
        if char in digits:
            current = digits[char]
        elif char in "十百":
            value += (current or 1) * (10 if char == "十" else 100)
            current = 0
    return value + current


def requested_exercises(query: str) -> tuple[list[tuple[int, int]], str | None]:
    """Do not interpret formula/figure/section queries or arithmetic as exercises."""
    query = _normal(query)
    section_questions = _section_questions(query)
    if section_questions:
        return list(
            dict.fromkeys((chapter, number) for chapter, _, number in section_questions)
        ), "思考题" if "思考题" in query else "习题"
    if re.search(r"(?:§|section\s+)\d+\.\d+|\d+\.\d+\s*(?:节|EXERCISES\b)", query, re.I):
        return [], None
    explicit = bool(_INTENT.search(query))
    if not explicit and re.search(
        r"公式|方程|图\s*\d|式\s*\d|节|section|equation|figure", query, re.I
    ):
        return [], None
    matches = list(_PAIR.finditer(query))
    bare = re.sub(r"[\d\s.,、;:()\-]+", "", query) == ""
    lookup_request = bool(re.search(r"找|查找|查一下|查下|搜索|lookup|find", query, re.I))
    if not explicit and not bare and not lookup_request:
        return [], None
    keys = []
    for match in matches:
        key = (int(match[1]), int(match[2]))
        if all(key) and key not in keys:
            keys.append(key)
    chapter = _CHAPTER.search(query)
    if not keys and chapter:
        for match in re.finditer(r"第?\s*(\d{1,3})\s*题", query[chapter.end() :]):
            key = (_number(chapter[1]), int(match[1]))
            if all(key) and key not in keys:
                keys.append(key)
    for left, right in zip(matches, matches[1:]):
        if re.fullmatch(r"\s*(?:到|至|~|～)\s*", query[left.end() : right.start()]):
            a, b = (int(left[1]), int(left[2])), (int(right[1]), int(right[2]))
            if a[0] == b[0] and 0 < b[1] - a[1] < MAX_QUESTIONS:
                pos = keys.index(a)
                keys[pos : pos + 1] = [(a[0], n) for n in range(a[1], b[1])]
    kind = (
        "思考题"
        if "思考题" in query
        else "习题"
        if re.search(r"习题|练习题|exercise", query, re.I)
        else None
    )
    return list(dict.fromkeys(keys)), kind


def _text(block: dict[str, Any]) -> str:
    parts = []
    for key in (
        "text",
        "content",
        "body",
        "code_body",
        "table_body",
        "image_caption",
        "image_footnote",
        "table_caption",
        "table_footnote",
    ):
        value = block.get(key)
        if isinstance(value, list):
            value = "\n".join(str(v) for v in value)
        if isinstance(value, str) and value.strip() and value.strip() not in parts:
            parts.append(value.strip())
    return "\n\n".join(parts)


def _page(block: dict[str, Any]) -> int | None:
    try:
        return (
            int(block["original_page"])
            if block.get("original_page") is not None
            else int(block["page_idx"]) + 1
        )
    except (KeyError, TypeError, ValueError):
        return None


@dataclass
class Exercise:
    """One numbered exercise and its contiguous parsed source blocks."""

    chapter: int
    number: int
    kind: str
    ordinal: int
    parts: list[str] = field(default_factory=list)
    pages: set[int] = field(default_factory=set)
    images: bool = False
    page_parts: dict[int, list[str]] = field(default_factory=dict)
    unlocated: bool = False
    section: int | None = None
    source_basis: str = "parsed_blocks"


@dataclass(frozen=True)
class TextLayerRead:
    exercises: tuple[Exercise, ...] = ()
    complete: bool = False
    reason: str | None = None


def collect_exercises(blocks: list[dict[str, Any]]) -> list[Exercise]:
    """Join problem text, equations and tables within exercise sections."""
    chapter = 0
    section_chapter = None
    section_number = None
    kind = None
    current = None
    exercises = []
    for ordinal, block in enumerate(blocks):
        if not isinstance(block, dict) or block.get("type") in _SKIP:
            continue
        text = _text(block)
        normal = _normal(text)
        compact = re.sub(r"\s+", "", normal)
        toc = "……" in text or "..." in text or "…" in text
        heading = _CHAPTER.match(normal)
        chapter_title = heading and (
            block.get("text_level") or not re.search(r"[\d。,$，]", normal[heading.end() :])
        )
        if chapter_title and not toc and len(text) < 100 and "\n" not in text:
            chapter = _number(heading[1])
            section_number = None
            kind = None
            current = None
            continue
        section_heading = re.match(
            r"^\s*(\d{1,3})\s*[.-]\s*(\d{1,3})\s+EXERCISES\b", normal, re.I
        )
        if section_heading:
            kind = "习题"
            section_chapter = chapter = int(section_heading[1])
            section_number = int(section_heading[2])
            current = None
            continue
        if compact in {"习题", "练习题", "思考题", "Exercises", "Problems"}:
            kind = "思考题" if compact == "思考题" else "习题"
            current = None
            section_chapter = None
            section_number = None
            continue
        if not kind:
            continue
        caption = re.fullmatch(r"(?:习题|思考题)\s*(\d+)\s*[-.]\s*(\d+)", normal)
        if caption and block.get("type") != "image":
            if current and int(caption[1]) == current.chapter and int(caption[2]) > current.number:
                current = None
            continue
        if block.get("text_level") and _START.match(normal):
            kind = None
            current = None
            continue
        if block.get("type") == "image":
            if current is not None:
                labels = [(int(m[1]), int(m[2])) for m in _PAIR.finditer(normal)]
                if labels and (current.chapter, current.number) not in labels:
                    if any(c == current.chapter and n > current.number for c, n in labels):
                        current = None
                    continue
                current.images = True
                if _page(block) is not None and _page(block) > 0:
                    current.pages.add(_page(block))
                else:
                    current.unlocated = True
            continue
        if toc:
            current = None
            kind = None
            continue
        if not text or re.fullmatch(r"\d+", text):
            continue
        pieces = (
            re.split(r"\n(?=\s*\d{1,3}(?:[-.]\d{1,3}[.、]?\s*|[.、]\s+)\S)", text)
            if block.get("type") == "text"
            else [text]
        )
        for piece in pieces:
            match = _START.match(_normal(piece)) if block.get("type") == "text" else None
            question = None
            if match:
                c = int(match[1]) if match[1] else chapter
                n = int(match[2] or match[3])
                if c and n and (section_chapter is None or c == section_chapter):
                    question = (c, n)
            elif block.get("type") == "text" and (spaced := _ITEM.match(_normal(piece))):
                n = int(spaced[1])
                c = section_chapter or chapter
                if c and n and (current is None or n > current.number):
                    question = (c, n)
            if question is not None:
                chapter, n = question
                section_chapter = chapter
                current = Exercise(chapter, n, kind, ordinal, section=section_number)
                exercises.append(current)
            if current is not None:
                current.parts.append(piece)
                page = _page(block)
                if page is not None and page > 0:
                    current.pages.add(page)
                    current.page_parts.setdefault(page, []).append(piece)
                else:
                    current.unlocated = True
    return exercises


_ITEM_LINE = re.compile(r"^\s*(\d{1,3})\s+(?=\S)")
_SECTION_LINE = re.compile(r"^\s*(\d{1,3})\.(\d{1,3})\s*$")


@managed_lru(maxsize=8)
def _text_layer_exercises(path: str, mtime_ns: int, size: int) -> TextLayerRead:
    """Rebuild numbered exercises from the PDF text layer."""
    from deeptutor.utils.document_extractor import safe_pdf_text

    if size > MAX_SOURCE_BYTES:
        return TextLayerRead(reason="source_size_limit")
    try:
        from deeptutor.services.pdf_backend import open_pdf

        doc = open_pdf(path)
    except ImportError:
        return TextLayerRead(reason="pdf_reader_unavailable")
    except Exception:
        return TextLayerRead(reason="unreadable_pdf")

    exercises: list[Exercise] = []
    chapter = 0
    section = None
    kind: str | None = None
    current: Exercise | None = None
    instruction: list[str] = []
    group: tuple[int, int] | None = None
    collecting_instruction = False
    ordinal = 0
    has_text = False
    try:
        if doc.page_count > MAX_TEXT_LAYER_PAGES:
            return TextLayerRead(reason="page_count_limit")
        for pi in range(doc.page_count):
            lines = [_normal(line.strip()) for line in safe_pdf_text(doc[pi]).splitlines()]
            has_text = has_text or any(lines)
            page = pi + 1
            skip_header_title = False
            for idx, line in enumerate(lines):
                if skip_header_title:
                    skip_header_title = False
                    continue
                if not line:
                    continue
                if line.isdigit() and (idx < 8 or idx >= len(lines) - 3):
                    continue
                if re.sub(r"\s+", "", line).upper() == "EXERCISES":
                    previous = next((value for value in reversed(lines[:idx]) if value), "")
                    anchor = _SECTION_LINE.match(previous)
                    kind = "习题" if anchor else None
                    chapter = int(anchor[1]) if anchor else 0
                    section = int(anchor[2]) if anchor else None
                    current = None
                    instruction, group = [], None
                    continue
                heading_inline = re.match(
                    r"^\s*(\d{1,3})\.(\d{1,3})\s+EXERCISES\b", line, re.I
                )
                if heading_inline:
                    kind = "习题"
                    chapter = int(heading_inline[1])
                    section = int(heading_inline[2])
                    current = None
                    instruction, group = [], None
                    continue
                heading = _SECTION_LINE.match(line)
                if heading:
                    nxt = lines[idx + 1] if idx + 1 < len(lines) else ""
                    if nxt.upper().startswith("EXERCISES"):
                        kind = "习题"
                        chapter = int(heading[1])
                        section = int(heading[2])
                        current = None
                        instruction, group = [], None
                        continue
                    if kind and nxt and len(nxt) < 80:
                        if (int(heading[1]), int(heading[2])) != (chapter, section):
                            kind = None
                            current = None
                        skip_header_title = idx < 8
                        continue
                if not kind:
                    continue
                group_heading = re.match(
                    r"^(?:In|Problems?|Exercises?)\s+(\d+)\s*-\s*(\d+)\b", line, re.I
                )
                if group_heading:
                    group = (int(group_heading[1]), int(group_heading[2]))
                    instruction, current, collecting_instruction = [line], None, True
                    continue
                item = _ITEM_LINE.match(line)
                if item:
                    number = int(item[1])
                    in_group = group is not None and group[0] <= number <= group[1]
                    if 0 < number <= 200 and (group is None or in_group or number == group[1] + 1):
                        ordinal += 1
                        current = Exercise(
                            chapter,
                            number,
                            kind,
                            ordinal,
                            section=section,
                            source_basis="pdf_text_layer",
                        )
                        if in_group:
                            current.parts.extend(instruction)
                        else:
                            instruction, group = [], None
                        current.parts.append(line)
                        current.pages.add(page)
                        exercises.append(current)
                        collecting_instruction = False
                        continue
                if collecting_instruction:
                    instruction.append(line)
                    continue
                if current is not None:
                    current.parts.append(line)
                    current.pages.add(page)
    except Exception:
        return TextLayerRead(reason="unreadable_pdf")
    finally:
        try:
            doc.close()
        except Exception as exc:
            logger.debug("exercise_lookup:L433 fallback skipped: %s", exc)
    return TextLayerRead(tuple(exercises), has_text, None if has_text else "no_embedded_text")


@managed_lru(maxsize=32)
def _source_hash(path: str, mtime: int, size: int) -> str:
    return source_hash_from_path(Path(path))


@managed_lru(maxsize=8)
def _parsed(path: str, mtime: int, size: int) -> tuple[Exercise, ...]:
    blocks = json.loads(Path(path).read_text(encoding="utf-8"))
    return tuple(collect_exercises(blocks)) if isinstance(blocks, list) else ()


def _parse_for(
    source: Path, cache_root: Path, *, parser_signature: str | None = None
) -> Path | None:
    stat = source.stat()
    digest = _source_hash(str(source), stat.st_mtime_ns, stat.st_size)
    root = cache_root / digest[:2] / digest
    manifests = sorted(
        root.glob("*/manifest.json"), key=lambda p: p.stat().st_mtime_ns, reverse=True
    )
    for manifest in manifests:
        if manifest.parent.name.startswith(".") or not manifest.resolve().is_relative_to(
            cache_root.resolve()
        ):
            continue
        try:
            meta = json.loads(manifest.read_text(encoding="utf-8"))
            if not isinstance(meta, dict) or meta.get("source_hash") != digest:
                continue
            if parser_signature is not None and (
                manifest.parent.name != parser_signature
                or meta.get("signature") != parser_signature
                or not meta.get("created_at")
            ):
                continue
            files = sorted(manifest.parent.rglob("*_content_list.json"))
            files = [
                p
                for p in files
                if not any(s.startswith(".") for s in p.relative_to(manifest.parent).parts)
                and p.resolve().is_relative_to(manifest.parent.resolve())
            ]
            full = [p for p in files if p.name == "full_content_list.json"]
            if full or files:
                return (full or files)[0]
        except (OSError, ValueError, TypeError):
            continue
    return None


def _scoped_pages(source: Path, key: str, catalog: dict[str, Any]) -> dict[int, dict[str, Any]]:
    """Use current indexed page identities; never guess provenance from a filename."""
    from deeptutor.services.pdf_backend import PdfEncryptedError, open_pdf
    from deeptutor.services.rag.source_pages import SOURCE_SCHEMA_VERSION, source_digest

    if catalog.get("schema_version") != SOURCE_SCHEMA_VERSION:
        return {}
    digest = source_digest(source)
    try:
        opened = open_pdf(source)
    except PdfEncryptedError:
        return {}
    with opened as pdf:
        page_count = pdf.page_count
    pages = {}
    for row in catalog.get("pages", []):
        if not isinstance(row, dict) or row.get("document_key") != key:
            continue
        index = row.get("page_index")
        if (
            type(index) is not int
            or not 0 <= index < page_count
            or row.get("source_digest") != digest
            or row.get("source_schema_version") != SOURCE_SCHEMA_VERSION
            or not row.get("parser_signature")
        ):
            return {}
        pages[index + 1] = row
    if len({row["parser_signature"] for row in pages.values()}) != 1:
        return {}
    return pages


def lookup_exercises(
    query: str,
    kb_dir: Path,
    cache_root: Path,
    *,
    document_keys: list[str] | None = None,
    storage_dir: Path | None = None,
    page_window: tuple[int, int] | None = None,
) -> dict[str, Any] | None:
    """Return exact candidates from ready PDF parses, or allow normal retrieval."""
    pairs, kind = requested_exercises(query)
    if not pairs:
        return None
    keys = _section_questions(_normal(query)) or [(chapter, None, number) for chapter, number in pairs]
    if len(keys) > MAX_QUESTIONS:
        content = f"本次包含 {len(keys)} 个题号，请分批检索，每批不超过 {MAX_QUESTIONS} 题，以免遗漏题干。"
        return {
            "query": query,
            "answer": content,
            "content": content,
            "sources": [],
            "provider": "llamaindex",
            "retrieval_method": "exercise_exact",
            "exercise_status": [],
        }
    scoped = document_keys is not None
    catalog = {}
    if scoped:
        if not document_keys or storage_dir is None:
            return None
        try:
            catalog = json.loads((storage_dir / "source_pages.json").read_text(encoding="utf-8"))
            if not isinstance(catalog, dict):
                return None
        except (OSError, ValueError):
            return None
    candidates = {key: [] for key in keys}
    source_pages: dict[Path, dict[int, dict[str, Any]]] = {}
    supported = False
    raw = (kb_dir / "raw").resolve()
    if not raw.is_relative_to(kb_dir.resolve()):
        return None
    seen = set()
    incomplete = False
    incomplete_keys = set()
    fallback_count = 0
    skipped = []
    allowed = None if document_keys is None else {
        key for key in document_keys if isinstance(key, str)
    }
    source_paths = raw.glob("*.pdf") if allowed is None else (raw / key for key in allowed)
    for source in sorted(source_paths):
        source = source.resolve()
        if not source.is_relative_to(raw) or source in seen or source.suffix.lower() != ".pdf":
            continue
        if allowed is not None and source.relative_to(raw).as_posix() not in allowed:
            continue
        seen.add(source)
        try:
            pages = {}
            if scoped:
                pages = _scoped_pages(source, source.relative_to(raw).as_posix(), catalog)
                if not pages:
                    return None
                source_pages[source] = pages
            source_stat = source.stat()
            exercises: tuple[Exercise, ...] = ()
            parsed = _parse_for(
                source,
                cache_root,
                parser_signature=next(iter(pages.values()))["parser_signature"] if scoped else None,
            )
            if parsed is not None:
                stat = parsed.stat()
                exercises = _parsed(str(parsed), stat.st_mtime_ns, stat.st_size)
            supported = supported or bool(exercises)
            missing = []
            for key in keys:
                matches = [exercise for exercise in exercises if _matches(exercise, key, kind)]
                if scoped and any(
                    exercise.unlocated or not exercise.pages or not exercise.pages <= pages.keys()
                    for exercise in matches
                ):
                    return None
                candidates[key].extend((source, exercise) for exercise in matches)
                if not matches:
                    missing.append(key)
            if missing:
                if scoped:
                    if parsed is None or not exercises:
                        return None
                    if source_stat.st_size <= MAX_SOURCE_BYTES and fallback_count < MAX_TEXT_LAYER_PDFS:
                        fallback_count += 1
                        verify_read = _text_layer_exercises(
                            str(source), source_stat.st_mtime_ns, source_stat.st_size
                        )
                        if not verify_read.complete:
                            return None
                        for key in missing:
                            if any(_matches(ex, key, kind) for ex in verify_read.exercises):
                                return None
                    else:
                        return None
                    continue
                if source_stat.st_size > MAX_SOURCE_BYTES or fallback_count >= MAX_TEXT_LAYER_PDFS:
                    incomplete = True
                    incomplete_keys.update(missing)
                    reason = (
                        "source_size_limit"
                        if source_stat.st_size > MAX_SOURCE_BYTES
                        else "pdf_count_limit"
                    )
                    skipped.append({"source": source.name, "reason": reason})
                    continue
                fallback_count += 1
                read = _text_layer_exercises(str(source), source_stat.st_mtime_ns, source_stat.st_size)
                if not read.complete:
                    incomplete = True
                    incomplete_keys.update(missing)
                    skipped.append({"source": source.name, "reason": read.reason})
                supported = supported or bool(read.exercises)
                for key in missing:
                    candidates[key].extend(
                        (source, exercise) for exercise in read.exercises if _matches(exercise, key, kind)
                    )
        except (OSError, ValueError, TypeError):
            if scoped:
                return None
            incomplete = True
            incomplete_keys.update(keys)
            skipped.append({"source": source.name, "reason": "source_read_error"})
            continue
    if page_window is not None:
        lo, hi = page_window
        for key, matches in candidates.items():
            candidates[key] = [
                (source, exercise)
                for source, exercise in matches
                if not exercise.unlocated
                and exercise.pages
                and min(exercise.pages) >= lo
                and max(exercise.pages) <= hi
            ]
    if not supported or (page_window and any(not matches for matches in candidates.values())):
        return None
    parts = [
        "以下按节号/题号定位当前知识库的现有解析或原PDF内嵌文字。同号题须区分书名与节号；"
        "未定位到的题目不代表原书不存在，不能用图号、式号或相似题替代。"
    ]
    if incomplete:
        parts.append("部分PDF文字层因读取预算或不可读内容而未完成核对，候选范围不完整，请缩小来源后再确认。")
    sources = []
    statuses = []
    for key, matches in candidates.items():
        label = f"{key[0]}.{key[1]}#{key[2]}" if key[1] is not None else f"{key[0]}-{key[2]}"
        status = "ambiguous" if len(matches) > 1 else "found" if matches else "not_found"
        if key in incomplete_keys and status == "found":
            status = "needs_source_review"
        statuses.append({"question": label, "status": status, "matches": len(matches)})
        if not matches:
            parts.append(
                f"【{label}】未在本次可读解析与受限PDF文字层范围内定位到。"
                f"文字层读取上限为{MAX_TEXT_LAYER_PDFS}个同库PDF、每文件{MAX_SOURCE_BYTES // (1024 * 1024)}MiB和{MAX_TEXT_LAYER_PAGES}页。"
                "这不证明原书没有该题；不得猜测题干、编造答案或以相邻题替代。"
            )
            continue
        if len(matches) > 1:
            parts.append(
                f"【{label}】存在 {len(matches)} 个候选，下面分别标明书名与题型，请勿混合题干；"
                "作答前先确认具体书名和节号。"
            )
        for source, exercise in matches[:4]:
            pages = sorted(exercise.pages)
            page_label = ", ".join(map(str, pages)) or "未知"
            text = "\n\n".join(exercise.parts)
            section_label = f"{exercise.chapter}.{exercise.section}" if exercise.section is not None else None
            location = f"§{section_label} 第{exercise.number}题" if section_label else label
            title = f"{source.name}｜{exercise.kind} {location}｜PDF页 {page_label}"
            note = (
                "\n[本题涉及图示；文本不能代替图形条件，请核对上述原PDF页。]"
                if exercise.images
                else ""
            )
            excerpt = f"【{title}】\n{text}{note}"
            if sum(map(len, parts)) + len(excerpt) > MAX_CONTENT:
                parts.append(
                    f"【{label}】内容超出本次返回长度，请缩小题号范围或检查原PDF页 {page_label}。"
                )
                statuses[-1]["status"] = "needs_single_query"
                continue
            parts.append(excerpt)
            chunk_id = (
                "exercise-"
                + hashlib.sha256(
                    f"{source}:{key}:{exercise.kind}:{exercise.ordinal}".encode()
                ).hexdigest()[:20]
            )
            if scoped:
                for page in pages:
                    meta = source_pages[source][page]
                    evidence = "\n\n".join(exercise.page_parts.get(page, []))
                    sources.append(
                        {
                            **meta,
                            "title": title,
                            "source": str(source),
                            "page": page,
                            "physical_page": page,
                            "chunk_id": f"{chunk_id}-page-{page}",
                            "score": 1.0,
                            "content": evidence[:200],
                            "evidence_text": evidence[:6000],
                            "question_number": label,
                            "exercise_kind": exercise.kind,
                            "requires_page_review": exercise.images,
                        }
                    )
                continue
            sources.append(
                {
                    "title": title,
                    "content": text[:200],
                    "source": str(source),
                    "page": page_label,
                    "chunk_id": chunk_id,
                    "score": 1.0,
                    "question_number": label,
                    "exercise_kind": exercise.kind,
                    "section": section_label,
                    "source_basis": exercise.source_basis,
                    "page_basis": "pdf",
                    "requires_page_review": exercise.images,
                }
            )
    content = "\n\n".join(parts)
    return {
        "query": query,
        "answer": content,
        "content": content,
        "sources": sources,
        "provider": "llamaindex",
        "retrieval_method": "exercise_exact",
        "exercise_status": statuses,
        "lookup_incomplete": incomplete,
        "lookup_skips": skipped,
    }


def _matches(exercise: Exercise, key: tuple[int, int | None, int], kind: str | None) -> bool:
    chapter, section, number = key
    return (
        exercise.chapter == chapter
        and exercise.number == number
        and (section is None or exercise.section == section)
        and (kind is None or exercise.kind == kind)
    )
