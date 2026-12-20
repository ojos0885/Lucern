"""Utility helpers for the visualize pipeline."""

from __future__ import annotations

from dataclasses import dataclass, field
import html as html_lib
import json
import re
from typing import Any

import defusedxml.ElementTree as ET

from deeptutor.utils.json_parser import parse_json_response


def extract_json_object(text: str) -> dict[str, Any]:
    """Extract a JSON object from raw model output via authoritative ``parse_json_response``."""
    raw = (text or "").strip()
    if not raw:
        return {}
    parsed = parse_json_response(raw, fallback=None)
    if isinstance(parsed, dict):
        return parsed
    raise json.JSONDecodeError("No JSON object found", raw, 0)

MAX_PAYLOAD_CHARS = 200_000

_MERMAID_KEYWORDS = (
    "graph",
    "flowchart",
    "sequenceDiagram",
    "classDiagram",
    "stateDiagram-v2",
    "stateDiagram",
    "erDiagram",
    "gantt",
    "mindmap",
    "pie",
    "journey",
    "gitGraph",
    "timeline",
    "quadrantChart",
    "requirementDiagram",
    "sankey-beta",
    "xychart-beta",
    "block-beta",
    "C4Context",
)


def extract_code_block(text: str, language: str = "") -> str:
    """Extract a fenced code block from LLM output.

    If *language* is given the block must start with that tag;
    otherwise any triple-backtick fence is accepted.
    """
    # Closing fence may sit on the same line as the last content line.
    if language:
        pattern = rf"```{re.escape(language)}\s*\n([\s\S]*?)\n?```"
    else:
        pattern = r"```[A-Za-z]*\s*\n([\s\S]*?)\n?```"
    match = re.search(pattern, text or "", re.IGNORECASE)
    if match:
        return match.group(1).strip()
    return (text or "").strip()


def extract_html_document(text: str) -> str:
    """Robustly extract an HTML document from LLM repair/generation output.

    Handles ```html ... ``` fences, bare ``` ... ``` fences, unclosed trailing
    fences, JSON envelopes ({"html": "..."} / {"payload": "..."}), and prose
    wrapping ``<!doctype html>...</html>`` or ``<html...>...</html>``.
    """
    raw = (text or "").strip()
    if not raw:
        return ""

    # 1. Explicit ```html fence, then generic ``` fence.
    for lang in ("html", ""):
        fenced = extract_code_block(raw, lang)
        if fenced != raw and "<" in fenced:
            raw = fenced.strip()
            break
    else:
        # Unclosed leading fence (e.g. model hit token ceiling before closing ```).
        unclosed = re.match(r"^```(?:html)?\s*\r?\n([\s\S]+)$", raw, re.IGNORECASE)
        if unclosed and "<" in unclosed.group(1):
            raw = re.sub(r"\n?```\s*$", "", unclosed.group(1)).strip()

    # 2. JSON wrapper (e.g. {"html": "<!doctype html>..."} or {"payload": "..."}).
    if raw.startswith("{") and raw.endswith("}"):
        try:
            parsed = json.loads(raw)
        except json.JSONDecodeError:
            parsed = None
        if isinstance(parsed, dict):
            for key in ("html", "payload", "code", "document", "content"):
                val = parsed.get(key)
                if isinstance(val, str) and "<" in val:
                    raw = val.strip()
                    break

    # 3. Strip surrounding prose when a complete <!doctype html>/<html> block is embedded.
    doc_match = re.search(
        r"(<!doctype\s+html\b[\s\S]*?</html\s*>|<html\b[^>]*>[\s\S]*?</html\s*>)",
        raw,
        re.IGNORECASE,
    )
    if doc_match:
        return doc_match.group(1).strip()

    # 4. If prose precedes <!doctype html> or <html> without a closing </html> yet.
    start_match = re.search(r"(<!doctype\s+html\b|<html\b)", raw, re.IGNORECASE)
    if start_match and start_match.start() > 0:
        return raw[start_match.start() :].strip()

    return raw


def is_valid_html_document(html: str) -> bool:
    """Heuristic check that *html* looks like a renderable HTML fragment."""
    if not html:
        return False
    lowered = html.lower()
    return "<html" in lowered or "<!doctype" in lowered or "<body" in lowered or "<div" in lowered


def build_fallback_html(*, title: str, summary: str = "", note: str = "") -> str:
    """Build a minimal, XSS-safe fallback HTML page aligned with Warm Paper / Night Study."""
    raw_title = (title or "Visualization").strip() or "Visualization"
    raw_summary = (summary or "").strip()
    raw_note = (note or "").strip()
    has_cjk = bool(re.search(r"[\u4e00-\u9fff]", raw_title + raw_summary + raw_note))
    lang = "zh-CN" if has_cjk else "en"
    safe_title = html_lib.escape(raw_title, quote=True)
    default_summary = (
        "未能生成可渲染的可视化文档。" if has_cjk else "No renderable HTML visualization was produced."
    )
    safe_summary = html_lib.escape(raw_summary or default_summary, quote=True).replace("\n", "<br>")
    safe_note = html_lib.escape(raw_note, quote=True).replace("\n", "<br>")
    note_label = "说明" if has_cjk else "Note"
    note_block = (
        f'<aside class="note"><strong>{note_label}</strong><p>{safe_note}</p></aside>'
        if safe_note
        else ""
    )

    return f"""<!DOCTYPE html>
<html lang="{lang}" data-register="paper">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>{safe_title}</title>
<style>
  body{{margin:0;padding:16px;background:var(--dt-bg,#f7f5f0);color:var(--dt-fg,#1e1b18);font:400 14.5px/1.65 var(--dt-font-ui,"Geist","PingFang SC","Noto Sans CJK SC",system-ui,sans-serif);}}
  .card{{max-width:46rem;margin:0 auto;background:var(--dt-surface,#fff);border:1px solid var(--dt-border,#e3ddd1);border-radius:10px;padding:20px 24px;}}
  h1{{margin:0 0 10px;font:600 1.25rem/1.3 var(--dt-font-serif,"Lora",Georgia,"Noto Serif CJK SC",serif);color:var(--dt-fg,#1e1b18);}}
  .summary{{color:var(--dt-fg-2,#4c463f);}}
  .note{{margin-top:14px;padding:10px 14px;border:1px solid var(--dt-border,#e3ddd1);border-radius:8px;background:var(--dt-accent-dim,#f3e7dc);color:var(--dt-fg,#1e1b18);}}
  .note strong{{display:block;font-size:12px;color:var(--dt-accent,#a84b18);margin-bottom:4px;}}
  .note p{{margin:0;}}
</style>
</head>
<body><main class="card"><h1>{safe_title}</h1><div class="summary">{safe_summary}</div>{note_block}</main></body>
</html>"""


def _strip_outer_fence(text: str) -> str:
    """Drop a single wrapping triple-backtick fence, if present."""
    stripped = (text or "").strip()
    match = re.match(r"^```[A-Za-z]*\s*\n?([\s\S]*?)\n?```$", stripped)
    return match.group(1).strip() if match else stripped


def validate_visualization(code: str, render_type: str) -> tuple[bool, str]:
    """Cheap, deterministic, local render-ability check.

    Returns ``(ok, error)``. When ``ok`` is False, ``error`` is a short,
    LLM-actionable message used to drive a single repair pass — none of these
    failures need an LLM call to *discover*. This replaces the generic LLM
    review for the text render types: only when local validation fails do we
    spend a model call (a targeted repair, not an open-ended review).
    """
    text = (code or "").strip()
    if not text:
        return False, "Generated code is empty."

    if render_type == "svg":
        if "<svg" not in text.lower():
            return False, "SVG must contain a root <svg> element."
        try:
            root = ET.fromstring(text)
        except ET.ParseError as exc:
            return False, f"SVG is not well-formed XML: {exc}"
        tag = root.tag.split("}")[-1].lower()
        if tag != "svg":
            return False, f"Root element must be <svg>, found <{tag}>."
        # Case-sensitive: SVG only honors the camelCase ``viewBox``; a
        # lowercase ``viewbox`` is ignored by the browser and collapses the
        # figure, so it must NOT pass validation.
        if "viewBox" not in root.attrib:
            return False, (
                "SVG root is missing a viewBox attribute (must be camelCase "
                "`viewBox`, required for responsive scaling)."
            )
        return True, ""

    if render_type == "chartjs":
        candidate = _strip_outer_fence(text)
        try:
            config = json.loads(candidate)
        except (json.JSONDecodeError, TypeError):
            return False, (
                "Chart.js config must be strict JSON: double-quoted keys, no "
                "function callbacks, no comments, no trailing commas."
            )
        if not isinstance(config, dict):
            return False, "Chart.js config must be a JSON object."
        missing = [field for field in ("type", "data") if field not in config]
        if missing:
            return False, f"Chart.js config is missing required field(s): {', '.join(missing)}."
        return True, ""

    if render_type == "mermaid":
        first_line = next((ln.strip() for ln in text.splitlines() if ln.strip()), "")
        # `---` front-matter and `%%{init}` directives are valid lead-ins.
        if (
            first_line.startswith(_MERMAID_KEYWORDS)
            or first_line.startswith("%%")
            or first_line.startswith("---")
        ):
            return True, ""
        return False, (
            "Mermaid code must start with a valid diagram keyword (graph, "
            "flowchart, sequenceDiagram, classDiagram, stateDiagram-v2, "
            "erDiagram, gantt, mindmap, ...)."
        )

    if render_type == "mindmap":
        if text.startswith("```"):
            return False, "Mermaid mindmap output must be raw DSL without a Markdown fence."
        lines = [
            (line, len(line) - len(line.lstrip()))
            for line in text.splitlines()
            if line.strip() and not line.lstrip().startswith("%%")
        ]
        if not lines or lines[0][0].strip() != "mindmap":
            return False, "Mermaid mindmap output must start with the `mindmap` keyword."
        if len(lines) < 2:
            return False, "Mermaid mindmap output must contain exactly one non-empty root node."
        root_indent = lines[1][1]
        if any(indent <= root_indent for _, indent in lines[2:]):
            return False, "Mermaid mindmap output must contain exactly one non-empty root node."
        if not any(indent > root_indent for _, indent in lines[2:]):
            return False, "Mermaid mindmap output needs at least one child branch."
        return True, ""

    if render_type == "html":
        if is_valid_html_document(text):
            return True, ""
        return False, "Output does not look like a renderable HTML document."

    # Unknown render types are not gated.
    return True, ""


@dataclass
class VisualizationAuditReport:
    """Result of the 4-rule 0-token visualization audit and validation."""

    ok: bool
    normalized_payload: str
    data: Any = None
    error: str = ""
    hard_errors: list[str] = field(default_factory=list)
    soft_warnings: list[str] = field(default_factory=list)
    auto_repaired: bool = False
    geom_intercepted: bool = False
    motherboard_id: str | None = None
    honest_degradation: bool = False


_OPT_IN_KIT_RE = re.compile(
    r"<(?:html|body)\b[^>]*\bdata-(?:register|lucern-kit)(?:\s*=|[\s/>])",
    re.IGNORECASE,
)

_STANDARD_HTML_TAGS = frozenset(
    {
        "html",
        "head",
        "body",
        "title",
        "base",
        "link",
        "meta",
        "style",
        "script",
        "noscript",
        "template",
        "main",
        "header",
        "nav",
        "section",
        "article",
        "aside",
        "footer",
        "h1",
        "h2",
        "h3",
        "h4",
        "h5",
        "h6",
        "p",
        "hr",
        "pre",
        "blockquote",
        "ol",
        "ul",
        "li",
        "dl",
        "dt",
        "dd",
        "figure",
        "figcaption",
        "div",
        "a",
        "em",
        "strong",
        "small",
        "s",
        "cite",
        "q",
        "dfn",
        "abbr",
        "ruby",
        "rt",
        "rp",
        "data",
        "time",
        "code",
        "var",
        "samp",
        "kbd",
        "sub",
        "sup",
        "i",
        "b",
        "u",
        "mark",
        "bdi",
        "bdo",
        "span",
        "br",
        "wbr",
        "ins",
        "del",
        "picture",
        "source",
        "img",
        "iframe",
        "embed",
        "object",
        "param",
        "video",
        "audio",
        "track",
        "map",
        "area",
        "table",
        "caption",
        "colgroup",
        "col",
        "tbody",
        "thead",
        "tfoot",
        "tr",
        "td",
        "th",
        "form",
        "label",
        "input",
        "button",
        "select",
        "datalist",
        "optgroup",
        "option",
        "textarea",
        "output",
        "progress",
        "meter",
        "fieldset",
        "legend",
        "details",
        "summary",
        "dialog",
        "menu",
        "slot",
        "canvas",
        "svg",
        "math",
    }
)

_VOID_HTML_TAGS = frozenset(
    {
        "area",
        "base",
        "br",
        "col",
        "embed",
        "hr",
        "img",
        "input",
        "link",
        "meta",
        "param",
        "source",
        "track",
        "wbr",
    }
)

_OPTIONAL_END_TAGS = frozenset(
    {
        "p",
        "li",
        "dt",
        "dd",
        "tr",
        "td",
        "th",
        "thead",
        "tbody",
        "tfoot",
        "option",
        "optgroup",
        "colgroup",
        "caption",
        "rb",
        "rt",
        "rp",
    }
)

_P_CLOSERS = frozenset(
    {
        "address",
        "article",
        "aside",
        "blockquote",
        "details",
        "dialog",
        "div",
        "dl",
        "fieldset",
        "figcaption",
        "figure",
        "footer",
        "form",
        "h1",
        "h2",
        "h3",
        "h4",
        "h5",
        "h6",
        "header",
        "hgroup",
        "hr",
        "main",
        "menu",
        "nav",
        "ol",
        "p",
        "pre",
        "section",
        "table",
        "ul",
    }
)

_HTML_RAW_TEXT_TAGS = frozenset({"script", "style", "textarea", "title"})
_RAW_MASK_CONTAINERS = ("script", "style", "pre", "code", "textarea", "noscript", "svg")

_BLOCK_TAG_SPAN_RE = re.compile(
    r"</?(?:p|div|li|ul|ol|tr|td|th|table|h[1-6]|figure|figcaption|section|article|"
    r"header|footer|main|aside|nav|details|summary|hr|br)(?:\s[^<>$]*)?>",
    re.IGNORECASE,
)
_PAIRED_INLINE_HTML_RE = re.compile(
    r"<([A-Za-z]\w*)(?:\s[^<>$]*)?>[\s\S]*?</\1\s*>",
)
_KATEX_LT_TOKEN_RE = re.compile(r"<([A-Za-z])")


def _blank_preserve_newlines(match_or_text: re.Match[str] | str) -> str:
    text = match_or_text.group(0) if isinstance(match_or_text, re.Match) else match_or_text
    return re.sub(r"[^\n]", " ", text)


def _find_html_comment_end(html: str, lt: int) -> int:
    """Return exclusive end index of an HTML5 comment starting with `<!--` at `lt`."""
    if html.startswith("<!-->", lt):
        return lt + 5
    if html.startswith("<!--->", lt):
        return lt + 6
    search_from = lt + 4
    end_std = html.find("-->", search_from)
    end_bang = html.find("--!>", search_from)
    if end_std == -1 and end_bang == -1:
        return len(html)
    if end_std == -1:
        return end_bang + 4
    if end_bang == -1:
        return end_std + 3
    return (end_std + 3) if end_std < end_bang else (end_bang + 4)


def _blank_html_comments(raw: str) -> str:
    """Mask HTML5 comments (including `<!-->`, `<!--->`, `--!>`) preserving newlines."""
    chars = list(raw)
    n = len(raw)
    pos = 0
    while pos < n:
        lt = raw.find("<!--", pos)
        if lt == -1:
            break
        end_pos = _find_html_comment_end(raw, lt)
        for idx in range(lt, end_pos):
            if chars[idx] != "\n":
                chars[idx] = " "
        pos = end_pos
    return "".join(chars)


def _scan_tag_end(html: str, start: int) -> tuple[int, bool]:
    """Return ``(closing_gt_index, self_closing)`` using HTML5 tag-state rules."""
    n = len(html)
    i = start + 1
    if i < n and html[i] == "/":
        i += 1
    # state: 0=tagName, 1=beforeAttrName, 2=attrName, 3=afterAttrName,
    #        4=beforeAttrValue, 5=quotedAttrValue, 6=unquotedAttrValue
    state = 0
    quote = ""
    slash_pending = False
    while i < n:
        ch = html[i]
        if state == 0:
            if ch == ">":
                return i, slash_pending
            if ch == "/":
                slash_pending = True
                state = 1
            elif ch.isspace():
                slash_pending = False
                state = 1
            else:
                slash_pending = False
        elif state == 1:
            if ch == ">":
                return i, slash_pending
            if ch == "/":
                slash_pending = True
            elif ch.isspace():
                slash_pending = False
            else:
                slash_pending = False
                state = 2
        elif state == 2:
            if ch == ">":
                return i, slash_pending
            if ch == "=":
                slash_pending = False
                state = 4
            elif ch == "/":
                slash_pending = True
                state = 1
            elif ch.isspace():
                slash_pending = False
                state = 3
            else:
                slash_pending = False
        elif state == 3:
            if ch == ">":
                return i, slash_pending
            if ch == "=":
                slash_pending = False
                state = 4
            elif ch == "/":
                slash_pending = True
                state = 1
            elif not ch.isspace():
                slash_pending = False
                state = 2
        elif state == 4:
            if ch == ">":
                return i, False
            if ch in ('"', "'"):
                quote = ch
                slash_pending = False
                state = 5
            elif not ch.isspace():
                slash_pending = False
                state = 6
        elif state == 5:
            slash_pending = False
            if ch == quote:
                state = 1
        elif state == 6:
            slash_pending = False
            if ch == ">":
                return i, False
            if ch.isspace():
                state = 1
        i += 1
    return -1, False


def _find_tag_end(html: str, start: int) -> int:
    """Return index of closing `>` for tag starting at `start` using HTML5 tag-state rules."""
    gt, _ = _scan_tag_end(html, start)
    return gt


def _find_raw_text_close_tag(html: str, tag: str, search_from: int) -> tuple[int, int] | None:
    """Return ``(body_end, close_tag_end_excl)`` for ``</tag...>`` or None."""
    close_re = re.compile(rf"</{tag}(?=[\s/>])", re.IGNORECASE)
    m = close_re.search(html, search_from)
    if not m:
        return None
    gt, _ = _scan_tag_end(html, m.start())
    if gt == -1:
        return None
    return m.start(), gt + 1


def _is_clean_html_tag_interior(interior: str) -> bool:
    """Return True if attribute region has no unquoted `$`, `\\`, or invalid bare tokens."""
    n = len(interior)
    i = 0
    while i < n:
        ch = interior[i]
        if ch.isspace():
            i += 1
            continue
        if ch == "/" and i == n - 1:
            return True
        if not (ch.isalpha() or ch in "_:"):
            return False
        while i < n and (interior[i].isalnum() or interior[i] in "_:.-"):
            i += 1
        while i < n and interior[i].isspace():
            i += 1
        if i < n and interior[i] == "=":
            i += 1
            while i < n and interior[i].isspace():
                i += 1
            if i >= n:
                return False
            q = interior[i]
            if q in ('"', "'"):
                end_q = interior.find(q, i + 1)
                if end_q == -1:
                    return False
                i = end_q + 1
            else:
                val_start = i
                while i < n and not interior[i].isspace():
                    if interior[i] in ('$', '\\', '<', '"', "'", "`"):
                        return False
                    i += 1
                if i == val_start:
                    return False
    return True


def _mask_non_prose_html(html: str) -> str:
    """Mask comments, raw containers, and genuine HTML5 tags in a single left-to-right pass."""
    chars = list(html)
    n = len(html)
    pos = 0
    raw_container_set = set(_RAW_MASK_CONTAINERS)
    tag_start_re = re.compile(r"</?([A-Za-z][A-Za-z0-9-]*)(?=[\s/>])")

    def _mask(start: int, end: int) -> None:
        for idx in range(start, end):
            if chars[idx] != "\n":
                chars[idx] = " "

    while pos < n:
        lt = html.find("<", pos)
        if lt == -1:
            break

        if html.startswith("<!--", lt):
            end_pos = _find_html_comment_end(html, lt)
            _mask(lt, end_pos)
            pos = end_pos
            continue

        m = tag_start_re.match(html, lt)
        if not m:
            pos = lt + 1
            continue

        is_close = html[lt + 1] == "/"
        tag_name = m.group(1)
        lower_tag = tag_name.lower()
        after_name = m.end()

        if not is_close and lower_tag in raw_container_set:
            gt, self_closing = _scan_tag_end(html, lt)
            if gt == -1:
                pos = after_name
                continue
            if lower_tag == "svg" and self_closing:
                end_pos = gt + 1
            else:
                close_info = _find_raw_text_close_tag(html, lower_tag, gt + 1)
                end_pos = close_info[1] if close_info is not None else n
            _mask(lt, end_pos)
            pos = end_pos
            continue

        if lower_tag not in _STANDARD_HTML_TAGS and "-" not in tag_name:
            pos = after_name
            continue

        gt, _ = _scan_tag_end(html, lt)
        if gt == -1:
            pos = after_name
            continue
        interior = html[after_name:gt]
        if _is_clean_html_tag_interior(interior):
            _mask(lt, gt + 1)
            pos = gt + 1
        else:
            pos = after_name

    return "".join(chars)


def _is_unescaped_at(text: str, idx: int) -> bool:
    backslashes = 0
    j = idx - 1
    while j >= 0 and text[j] == "\\":
        backslashes += 1
        j -= 1
    return (backslashes % 2) == 0


def _extract_math_spans(html: str, masked: str) -> list[tuple[int, int, bool]]:
    """Return list of (content_start, content_end, is_single_dollar) on masked HTML."""
    spans: list[tuple[int, int, bool]] = []
    covered = [False] * len(masked)

    def _add_span(c_start: int, c_end: int, full_start: int, full_end: int, single: bool) -> None:
        spans.append((c_start, c_end, single))
        for k in range(full_start, full_end):
            covered[k] = True

    n = len(masked)

    # 1. $$...$$ (forward scan for unescaped opening and closing $$)
    pos = 0
    while pos < n - 1:
        if masked[pos] == "$" and masked[pos + 1] == "$" and _is_unescaped_at(masked, pos):
            end = pos + 2
            found = -1
            while end < n - 1:
                if masked[end] == "$" and masked[end + 1] == "$" and _is_unescaped_at(masked, end):
                    found = end
                    break
                end += 1
            if found != -1:
                _add_span(pos + 2, found, pos, found + 2, False)
                pos = found + 2
                continue
            pos += 2
            continue
        pos += 1

    # 2. \[...\]
    pos = 0
    while pos < n - 1:
        if covered[pos] or covered[pos + 1]:
            pos += 1
            continue
        if masked[pos] == "\\" and masked[pos + 1] == "[" and _is_unescaped_at(masked, pos):
            end = pos + 2
            found = -1
            while end < n - 1:
                if covered[end] or covered[end + 1]:
                    break
                if masked[end] == "\\" and masked[end + 1] == "]" and _is_unescaped_at(masked, end):
                    found = end
                    break
                end += 1
            if found != -1:
                _add_span(pos + 2, found, pos, found + 2, False)
                pos = found + 2
                continue
            pos += 2
            continue
        pos += 1

    # 3. \(...\)
    pos = 0
    while pos < n - 1:
        if covered[pos] or covered[pos + 1]:
            pos += 1
            continue
        if masked[pos] == "\\" and masked[pos + 1] == "(" and _is_unescaped_at(masked, pos):
            end = pos + 2
            found = -1
            while end < n - 1:
                if covered[end] or covered[end + 1]:
                    break
                if masked[end] == "\\" and masked[end + 1] == ")" and _is_unescaped_at(masked, end):
                    found = end
                    break
                end += 1
            if found != -1:
                _add_span(pos + 2, found, pos, found + 2, False)
                pos = found + 2
                continue
            pos += 2
            continue
        pos += 1

    # 4. Single $...$ with 3 zero-false-positive guards.
    i = 0
    while i < n:
        if covered[i] or masked[i] != "$":
            i += 1
            continue
        if not _is_unescaped_at(masked, i) or (i + 1 < n and masked[i + 1] == "$"):
            i += 2 if (i + 1 < n and masked[i + 1] == "$") else 1
            continue
        # Search for matching closing single $.
        j = i + 1
        matched = False
        while j < n:
            if covered[j]:
                break
            if masked[j] == "$" and _is_unescaped_at(masked, j):
                if j + 1 < n and masked[j + 1] == "$":
                    break
                orig_body = html[i + 1 : j]
                masked_body = masked[i + 1 : j]
                # Guard 1: disallow blank line or block-tag spanning (with complete closing '>').
                if "\n\n" in orig_body or _BLOCK_TAG_SPAN_RE.search(orig_body):
                    i = j
                    matched = True
                    break
                # Guard 2: currency filter.
                after_char = masked[j + 1] if j + 1 < n else ""
                has_math_op = bool(re.search(r"[<>=^_\\]", masked_body))
                starts_digit_space = bool(re.match(r"^\s*\d[\d.,]*\s+", masked_body))
                if after_char.isdigit() or (starts_digit_space and not has_math_op):
                    i = j + 1
                    matched = True
                    break
                # Guard 3: reject spans containing paired inline HTML tags.
                if _PAIRED_INLINE_HTML_RE.search(orig_body):
                    i = j + 1
                    matched = True
                    break
                _add_span(i + 1, j, i, j + 1, True)
                i = j + 1
                matched = True
                break
            j += 1
        if not matched:
            i += 1

    return spans


def find_katex_lt_hazards(html: str) -> list[tuple[int, int, str, str]]:
    """Find raw `<letter` inside KaTeX/math spans that HTML5 parsers parse as tags.

    Returns list of ``(offset, line_number, token, snippet)``.
    """
    if not html:
        return []
    masked = _mask_non_prose_html(html)
    spans = _extract_math_spans(html, masked)
    hazards: list[tuple[int, int, str, str]] = []
    seen_offsets: set[int] = set()
    for c_start, c_end, _ in spans:
        segment = masked[c_start:c_end]
        for m in _KATEX_LT_TOKEN_RE.finditer(segment):
            abs_off = c_start + m.start()
            if abs_off in seen_offsets or not _is_unescaped_at(html, abs_off):
                continue
            seen_offsets.add(abs_off)
            line_no = html[:abs_off].count("\n") + 1
            tok = m.group(0)
            snippet = html[c_start:c_end].strip().replace("\n", " ")[:60]
            hazards.append((abs_off, line_no, tok, snippet))
    hazards.sort(key=lambda item: item[0])
    return hazards


def escape_katex_lt_in_html(html: str) -> str:
    """Deterministically replace offending raw `<` in KaTeX math spans with `&lt;`."""
    hazards = find_katex_lt_hazards(html)
    if not hazards:
        return html
    offsets = {off for off, _, _, _ in hazards}
    out: list[str] = []
    last = 0
    for off in sorted(offsets):
        out.append(html[last:off])
        out.append("&lt;")
        last = off + 1
    out.append(html[last:])
    return "".join(out)


def _parse_attrs_dict(attr_str: str) -> dict[str, str]:
    attrs: dict[str, str] = {}
    s = attr_str or ""
    n = len(s)
    i = 0
    while i < n:
        while i < n and (s[i].isspace() or s[i] == "/"):
            i += 1
        if i >= n:
            break
        name_start = i
        while i < n and s[i] not in "=/>" and not s[i].isspace():
            i += 1
        key = s[name_start:i].lower()
        while i < n and s[i].isspace():
            i += 1
        val = ""
        if i < n and s[i] == "=":
            i += 1
            while i < n and s[i].isspace():
                i += 1
            if i < n and s[i] in ('"', "'"):
                q = s[i]
                end_q = s.find(q, i + 1)
                if end_q != -1:
                    val = s[i + 1 : end_q]
                    i = end_q + 1
                else:
                    val = s[i + 1 :]
                    i = n
            else:
                val_start = i
                while i < n and not s[i].isspace():
                    i += 1
                val = s[val_start:i]
        if key and key not in attrs:
            attrs[key] = val
    return attrs


def _iter_html_tokens(raw: str):
    """Linear tokenizer yielding (kind, line, tag, attrs_dict, self_closing, text) tuples."""
    n = len(raw)
    pos = 0
    line = 1
    foreign_depth = 0
    tag_head_re = re.compile(r"<(/)?([A-Za-z][A-Za-z0-9:-]*)")

    while pos < n:
        lt = raw.find("<", pos)
        if lt == -1:
            chunk = raw[pos:]
            if chunk:
                yield ("text", line, "", {}, False, chunk)
            break
        if lt > pos:
            chunk = raw[pos:lt]
            yield ("text", line, "", {}, False, chunk)
            line += chunk.count("\n")

        if raw.startswith("<!--", lt):
            end_pos = _find_html_comment_end(raw, lt)
            line += raw[lt:end_pos].count("\n")
            pos = end_pos
            continue

        if raw[lt : lt + 2] in ("<!", "<?"):
            gt = raw.find(">", lt + 2)
            end_pos = (gt + 1) if gt != -1 else n
            line += raw[lt:end_pos].count("\n")
            pos = end_pos
            continue

        m = tag_head_re.match(raw, lt)
        if not m:
            yield ("text", line, "", {}, False, "<")
            pos = lt + 1
            continue

        is_close = bool(m.group(1))
        tag = m.group(2).lower()
        after_name = m.end()
        if after_name < n and not (raw[after_name].isspace() or raw[after_name] in (">", "/")):
            yield ("text", line, "", {}, False, "<")
            pos = lt + 1
            continue

        gt, self_closing = _scan_tag_end(raw, lt)
        if gt == -1:
            yield ("text", line, "", {}, False, "<")
            pos = lt + 1
            continue

        tag_line = line
        raw_inner = raw[after_name:gt]
        attr_text = raw_inner.rstrip()[:-1] if self_closing and raw_inner.rstrip().endswith("/") else raw_inner
        attrs = {} if is_close else _parse_attrs_dict(attr_text)
        line += raw[lt : gt + 1].count("\n")
        pos = gt + 1

        if is_close:
            if tag in ("svg", "math") and foreign_depth > 0:
                foreign_depth -= 1
            yield ("end", tag_line, tag, {}, False, "")
            continue

        if tag in ("svg", "math") and not self_closing:
            foreign_depth += 1

        yield ("start", tag_line, tag, attrs, self_closing, "")

        # Raw-text elements in HTML context (outside <svg>/<math>) are never self-closing: consume until </tag>.
        if foreign_depth == 0 and tag in _HTML_RAW_TEXT_TAGS:
            close_info = _find_raw_text_close_tag(raw, tag, pos)
            if close_info is not None:
                body_end, close_end = close_info
                raw_body = raw[pos:body_end]
                if raw_body:
                    yield ("raw_text", line, tag, {}, False, raw_body)
                    line += raw_body.count("\n")
                close_line = line
                line += raw[body_end:close_end].count("\n")
                pos = close_end
                yield ("end", close_line, tag, {}, False, "")
            else:
                raw_body = raw[pos:]
                if raw_body:
                    yield ("raw_text", line, tag, {}, False, raw_body)
                    line += raw_body.count("\n")
                pos = n


def check_html_structure_and_refs(html: str) -> list[str]:
    """Rule 2: Check HTML/SVG tag pairing and `#fig-id` / `#id` cross-references."""
    errors: list[str] = []
    stack: list[tuple[str, int]] = []
    all_ids: set[str] = set()
    fig_ids: set[str] = set()
    numbered_fig_ids: set[str] = set()

    # Track <figure id="..."> -> <figcaption> -> .fig-n nesting
    fig_stack: list[tuple[str, bool]] = []  # (fig_id, in_figcaption)
    # Track active <a> for cross-ref text/child checking
    active_a: dict[str, Any] | None = None
    anchors: list[dict[str, Any]] = []

    def _in_foreign() -> bool:
        return any(t in ("svg", "math") for t, _ in stack)

    def _pop_optional_for_start(next_tag: str) -> None:
        while stack:
            top_tag, _ = stack[-1]
            if top_tag not in _OPTIONAL_END_TAGS:
                break
            if (
                (top_tag == "li" and next_tag == "li")
                or (top_tag == "p" and next_tag in _P_CLOSERS)
                or (top_tag in ("dt", "dd") and next_tag in ("dt", "dd"))
                or (top_tag in ("td", "th") and next_tag in ("td", "th", "tr", "thead", "tbody", "tfoot"))
                or (top_tag == "tr" and next_tag in ("tr", "thead", "tbody", "tfoot"))
                or (top_tag in ("thead", "tbody", "tfoot") and next_tag in ("thead", "tbody", "tfoot"))
                or (top_tag == "option" and next_tag in ("option", "optgroup"))
                or (top_tag == "optgroup" and next_tag == "optgroup")
            ):
                stack.pop()
            else:
                break

    for kind, line_no, tag, attrs, self_closing, text in _iter_html_tokens(html):
        if kind == "text":
            if active_a is not None:
                active_a["text"].append(text)
            continue
        if kind == "raw_text":
            continue
        if kind == "start":
            if active_a is not None:
                active_a["has_children"] = True

            el_id = (attrs.get("id") or "").strip()
            if el_id:
                all_ids.add(el_id)
                if tag == "figure":
                    fig_ids.add(el_id)

            if tag == "figure" and not self_closing:
                fig_stack.append((el_id, False))
            elif tag == "figcaption" and fig_stack and not self_closing:
                fid, _ = fig_stack[-1]
                fig_stack[-1] = (fid, True)
            elif fig_stack and fig_stack[-1][1]:
                cls_tokens = set((attrs.get("class") or "").split())
                if "fig-n" in cls_tokens and fig_stack[-1][0]:
                    numbered_fig_ids.add(fig_stack[-1][0])

            if tag == "a" and not self_closing:
                href = (attrs.get("href") or "").strip()
                if href.startswith("#") and len(href) > 1:
                    active_a = {
                        "line": line_no,
                        "target": href[1:],
                        "text": [],
                        "has_children": False,
                    }

            foreign = _in_foreign() or tag in ("svg", "math")
            if not foreign:
                _pop_optional_for_start(tag)

            if self_closing:
                if tag in _VOID_HTML_TAGS or foreign:
                    continue
                errors.append(
                    f"line {line_no} <{tag}/>: non-void HTML element cannot self-close; use <{tag}></{tag}>"
                )
                if tag in _HTML_RAW_TEXT_TAGS:
                    stack.append((tag, line_no))
                continue

            if not foreign and tag in _VOID_HTML_TAGS:
                continue

            stack.append((tag, line_no))
        elif kind == "end":
            if tag == "a" and active_a is not None:
                anchors.append(active_a)
                active_a = None
            if tag == "figcaption" and fig_stack:
                fid, _ = fig_stack[-1]
                fig_stack[-1] = (fid, False)
            elif tag == "figure" and fig_stack:
                fig_stack.pop()

            if tag in _VOID_HTML_TAGS and not _in_foreign():
                continue

            match_idx = -1
            for idx in range(len(stack) - 1, -1, -1):
                if stack[idx][0] == tag:
                    match_idx = idx
                    break
            if match_idx == -1:
                errors.append(f"line {line_no} </{tag}>: closes nothing; remove it")
                continue

            while len(stack) - 1 > match_idx:
                unclosed_tag, unclosed_line = stack.pop()
                if unclosed_tag not in _OPTIONAL_END_TAGS:
                    errors.append(
                        f"line {unclosed_line} <{unclosed_tag}>: never closed; add </{unclosed_tag}>"
                    )
            stack.pop()

    while stack:
        unclosed_tag, unclosed_line = stack.pop()
        if unclosed_tag not in _OPTIONAL_END_TAGS:
            errors.append(
                f"line {unclosed_line} <{unclosed_tag}>: never closed; add </{unclosed_tag}>"
            )

    for anchor in anchors:
        target = anchor["target"]
        a_line = anchor["line"]
        a_text = "".join(anchor["text"]).strip()
        is_fig_auto_ref = (not anchor["has_children"]) and (
            not a_text or bool(re.fullmatch(r"(?:(?:fig\.?|图)\s*\d*)", a_text, re.IGNORECASE))
        )
        if is_fig_auto_ref:
            if target not in numbered_fig_ids:
                errors.append(
                    f'line {a_line} <a>: href="#{target}" names no numbered <figure>'
                )
        elif target.startswith("fig-"):
            if target not in fig_ids:
                errors.append(
                    f'line {a_line} <a>: href="#{target}" references missing <figure id="{target}">'
                )
        elif target not in all_ids:
            errors.append(
                f'line {a_line} <a>: href="#{target}" references missing id "{target}"'
            )

    return errors


_SVG_RAMP_CLASSES = frozenset(
    {
        "c-gray",
        "c-blue",
        "c-teal",
        "c-coral",
        "c-pink",
        "c-purple",
        "c-green",
        "c-amber",
        "c-red",
    }
)
_SVG_BASE_TEXT_CLASSES = frozenset({"t", "th", "ts"}) | _SVG_RAMP_CLASSES
_HTML_KIT_SVG_CLASSES = _SVG_BASE_TEXT_CLASSES | frozenset(
    {
        "ve-n",
        "ve-el",
        "ve-tag",
        "ve-bnd-t",
        "ve-axis-t",
        "ve-x",
        "ve-co",
        "ve-dim",
        "ve-vals",
        "ve-stack",
        "ve-waffle",
        "ve-bars",
        "sub",
        "ve-kind",
    }
)
_SVG_SKIP_ANCESTORS = frozenset({"defs", "marker", "symbol", "clippath", "mask", "pattern"})
_BLACK_RGB_RE = re.compile(
    r"^(?:rgb\(\s*0\s*,\s*0\s*,\s*0\s*\)|rgba\(\s*0\s*,\s*0\s*,\s*0\s*,\s*(?:1(?:\.0+)?|0(?:\.0+)?)\s*\))$",
    re.IGNORECASE,
)


def _is_black_or_invisible_fill(value: str) -> bool:
    norm = value.strip().lower()
    if norm in {"", "#000", "#000000", "black", "none", "transparent"}:
        return True
    return bool(_BLACK_RGB_RE.match(norm))


def _extract_inline_style_fill(style_attr: str) -> str:
    if not style_attr:
        return ""
    found = ""
    for decl in style_attr.split(";"):
        if ":" not in decl:
            continue
        prop, val = decl.split(":", 1)
        if prop.strip().lower() == "fill":
            found = val.strip()
    return found


_CONDITIONAL_AT_RULE_RE = re.compile(
    r"@(?:media|supports|container|document)\b",
    re.IGNORECASE,
)
_BARE_SVG_TEXT_SELECTOR_RE = re.compile(
    r"^(?:(?:html|body|main|figure)\s+(?:>\s*)?)?(?:svg\s*(?:>\s*)?)?text$",
    re.IGNORECASE,
)


def _strip_conditional_at_rules(css: str) -> str:
    """Remove balanced-brace `@media`/`@supports`/`@container`/`@document` blocks."""
    out: list[str] = []
    n = len(css)
    pos = 0
    while pos < n:
        m = _CONDITIONAL_AT_RULE_RE.search(css, pos)
        if not m:
            out.append(css[pos:])
            break
        out.append(css[pos : m.start()])
        i = m.end()
        quote: str | None = None
        brace_open = -1
        while i < n:
            ch = css[i]
            if quote is not None:
                if ch == "\\" and i + 1 < n:
                    i += 2
                    continue
                if ch == quote:
                    quote = None
            else:
                if ch in ('"', "'"):
                    quote = ch
                elif ch == "{":
                    brace_open = i
                    break
                elif ch == ";":
                    break
            i += 1
        if brace_open == -1:
            pos = min(n, i + 1)
            out.append(" ")
            continue
        depth = 1
        j = brace_open + 1
        quote = None
        while j < n and depth > 0:
            ch = css[j]
            if quote is not None:
                if ch == "\\" and j + 1 < n:
                    j += 2
                    continue
                if ch == quote:
                    quote = None
            else:
                if ch in ('"', "'"):
                    quote = ch
                elif ch == "{":
                    depth += 1
                elif ch == "}":
                    depth -= 1
            j += 1
        out.append(" ")
        pos = j
    return "".join(out)


_TRANSIENT_OR_STRUCTURAL_PSEUDO_RE = re.compile(
    r"::|:(?:hover|focus|focus-visible|focus-within|active|target|visited|disabled|enabled|"
    r"checked|indeterminate|empty|first-child|last-child|nth-child|nth-last-child|"
    r"only-child|first-of-type|last-of-type|nth-of-type|nth-last-of-type|only-of-type)\b",
    re.IGNORECASE,
)


def _split_top_level_css(text: str, seps: set[str]) -> list[str]:
    parts: list[str] = []
    cur: list[str] = []
    paren = 0
    bracket = 0
    quote: str | None = None
    i = 0
    n = len(text)
    while i < n:
        ch = text[i]
        if quote is not None:
            cur.append(ch)
            if ch == "\\" and i + 1 < n:
                cur.append(text[i + 1])
                i += 2
                continue
            if ch == quote:
                quote = None
        else:
            if ch in ('"', "'"):
                quote = ch
                cur.append(ch)
            elif ch == "(":
                paren += 1
                cur.append(ch)
            elif ch == ")" and paren > 0:
                paren -= 1
                cur.append(ch)
            elif ch == "[":
                bracket += 1
                cur.append(ch)
            elif ch == "]" and bracket > 0:
                bracket -= 1
                cur.append(ch)
            elif paren == 0 and bracket == 0 and ch in seps:
                part = "".join(cur).strip()
                if part:
                    parts.append(part)
                cur = []
                i += 1
                continue
            else:
                cur.append(ch)
        i += 1
    tail = "".join(cur).strip()
    if tail:
        parts.append(tail)
    return parts


def _strip_negated_pseudo_args(sel: str) -> str:
    """Replace `:not(...)` contents with `:not()` so excluded classes are never collected."""
    out: list[str] = []
    n = len(sel)
    i = 0
    not_re = re.compile(r":not\s*\(", re.IGNORECASE)
    while i < n:
        m = not_re.search(sel, i)
        if not m:
            out.append(sel[i:])
            break
        out.append(sel[i : m.start()])
        out.append(":not()")
        j = m.end()
        depth = 1
        quote: str | None = None
        while j < n and depth > 0:
            ch = sel[j]
            if quote is not None:
                if ch == "\\" and j + 1 < n:
                    j += 2
                    continue
                if ch == quote:
                    quote = None
            else:
                if ch in ('"', "'"):
                    quote = ch
                elif ch == "(":
                    depth += 1
                elif ch == ")":
                    depth -= 1
            j += 1
        i = j
    return "".join(out)


def _strip_css_attr_brackets(sel: str) -> str:
    return re.sub(r"\[[^\]]*\]", "", sel)


def _extract_style_css_chunks(html: str) -> list[str]:
    """Collect CSS bodies from genuine `<style>` elements (ignoring HTML comments and `<script>`)."""
    chunks: list[str] = []
    in_style = False
    cur_style: list[str] = []
    for kind, _, tag, _, self_closing, text in _iter_html_tokens(html):
        if kind == "raw_text" and tag == "style":
            chunks.append(text)
            in_style = False
            cur_style = []
        elif kind == "start" and tag == "style" and not self_closing:
            in_style = True
            cur_style = []
        elif kind == "text" and in_style:
            cur_style.append(text)
        elif kind == "end" and tag == "style" and in_style:
            if cur_style:
                chunks.append("".join(cur_style))
            in_style = False
            cur_style = []
    return chunks


def _collect_html_style_fill_rules(html: str) -> tuple[bool, set[str], set[str], set[str]]:
    """Return ``(text_rule_has_safe_fill, any_classes, text_only_classes, anc_only_classes)``."""
    text_safe = False
    any_classes: set[str] = set()
    text_classes: set[str] = set()
    anc_classes: set[str] = set()

    for raw_css in _extract_style_css_chunks(html):
        css = re.sub(r"/\*[\s\S]*?\*/", "", raw_css)
        css = _strip_conditional_at_rules(css)
        for rule_m in re.finditer(r"([^{}]+)\{([^{}]+)\}", css):
            selector = rule_m.group(1).strip()
            body = rule_m.group(2)
            fill_val = ""
            for decl in body.split(";"):
                if ":" not in decl:
                    continue
                prop, val = decl.split(":", 1)
                if prop.strip().lower() == "fill":
                    fill_val = val.strip()
            if not fill_val or _is_black_or_invisible_fill(fill_val):
                continue

            for sel_part in _split_top_level_css(selector, {","}):
                norm_sel = re.sub(r"\s+", " ", sel_part).strip()
                if not norm_sel or _TRANSIENT_OR_STRUCTURAL_PSEUDO_RE.search(norm_sel):
                    continue
                if _BARE_SVG_TEXT_SELECTOR_RE.fullmatch(norm_sel):
                    text_safe = True
                    continue

                cleaned_sel = _strip_css_attr_brackets(_strip_negated_pseudo_args(norm_sel))
                compounds = _split_top_level_css(cleaned_sel, {" ", ">", "+", "~"})
                if not compounds:
                    continue
                subject = compounds[-1]
                subj_tag_m = re.match(r"^([A-Za-z_][\w-]*)", subject)
                subj_tag = subj_tag_m.group(1).lower() if subj_tag_m else ""
                subj_classes = set(re.findall(r"\.([A-Za-z_][\w-]*)", subject))

                if subj_tag == "text":
                    if subj_classes:
                        text_classes |= subj_classes
                    elif len(compounds) > 1:
                        for anc in compounds[:-1]:
                            anc_classes.update(re.findall(r"\.([A-Za-z_][\w-]*)", anc))
                elif subj_tag in ("svg", "g", "a"):
                    anc_classes |= subj_classes
                elif not subj_tag:
                    any_classes |= subj_classes

    return text_safe, any_classes, text_classes, anc_classes


def _visual_col_width(text: str) -> int:
    total = 0
    for ch in text.strip():
        if "\u4e00" <= ch <= "\u9fff" or "\u3000" <= ch <= "\u303f" or "\uff00" <= ch <= "\uffef":
            total += 2
        else:
            total += 1
    return total


def audit_svg_text_legibility(raw: str, render_type: str) -> tuple[list[str], list[str]]:
    """Rule 3: Enforce dark-mode legible SVG <text> fills + <tspan> soft line-width warnings."""
    hard_errors: list[str] = []
    soft_warnings: list[str] = []
    is_standalone = render_type == "svg"
    style_text_safe, style_any_classes, style_text_classes, style_anc_classes = (
        (False, set(), set(), set()) if is_standalone else _collect_html_style_fill_rules(raw)
    )

    stack: list[tuple[str, set[str]]] = []
    in_text: dict[str, Any] | None = None

    def _in_svg_ctx() -> bool:
        return is_standalone or any(t == "svg" for t, _ in stack)

    def _evaluate_text_node(node: dict[str, Any]) -> None:
        plain = "".join(node["all_text"]).strip()
        if not plain:
            return
        line_no: int = node["line"]
        snippet = re.sub(r"\s+", " ", plain)[:40]
        attrs: dict[str, str] = node["attrs"]
        own_classes: set[str] = node["own_classes"]
        anc_classes: set[str] = node["anc_classes"]

        inline_fill = _extract_inline_style_fill(attrs.get("style", ""))
        attr_fill = (attrs.get("fill") or "").strip()
        explicit_fill = inline_fill or attr_fill

        if explicit_fill:
            if _is_black_or_invisible_fill(explicit_fill):
                fill_ok = False
            elif is_standalone:
                norm_fill = explicit_fill.strip().lower()
                if re.search(r"var\(\s*--text\b", norm_fill) or re.search(
                    r"var\(\s*--[^,)]+,", norm_fill
                ):
                    fill_ok = False
                else:
                    fill_ok = True
            else:
                fill_ok = True
        else:
            if is_standalone:
                fill_ok = bool(
                    (own_classes & _SVG_BASE_TEXT_CLASSES) or (anc_classes & _SVG_RAMP_CLASSES)
                )
            else:
                fill_ok = bool(
                    (own_classes & _HTML_KIT_SVG_CLASSES)
                    or (anc_classes & _HTML_KIT_SVG_CLASSES)
                    or style_text_safe
                    or (own_classes & (style_any_classes | style_text_classes))
                    or (anc_classes & (style_any_classes | style_anc_classes))
                )

        if not fill_ok:
            if is_standalone:
                hard_errors.append(
                    f'line {line_no}: SVG <text> "{snippet}" has no theme-safe fill '
                    "(renders invisible black in dark mode, and standalone SVG strips <style>); "
                    'add class="t"/"th"/"ts" or fill="var(--foreground)".'
                )
            else:
                hard_errors.append(
                    f'line {line_no}: SVG <text> "{snippet}" has no theme-safe fill '
                    '(renders invisible black in dark mode); add class="t"/"ve-tag" or fill="var(--text)".'
                )

        tspans: list[str] = node["tspans"]
        outside_text = "".join(node["outside_text"])
        if tspans:
            max_cols = max(
                [_visual_col_width(part) for part in tspans]
                + [_visual_col_width(outside_text)],
                default=0,
            )
        else:
            max_cols = _visual_col_width(plain)
        if max_cols > 34:
            soft_warnings.append(
                f'line {line_no}: SVG <text> "{snippet}" ({max_cols} cols) will not auto-wrap; '
                'split with <tspan x="..." dy="1.2em"> or shorten.'
            )

    for kind, line_no, tag, attrs, self_closing, text in _iter_html_tokens(raw):
        if kind == "text":
            if in_text is not None:
                in_text["all_text"].append(text)
                if in_text["tspan_depth"] > 0:
                    in_text["cur_tspan"].append(text)
                else:
                    in_text["outside_text"].append(text)
            continue
        if kind == "raw_text":
            continue
        if kind == "start":
            classes = set((attrs.get("class") or "").split())
            if tag == "text" and _in_svg_ctx() and not any(t in _SVG_SKIP_ANCESTORS for t, _ in stack):
                if not self_closing:
                    anc_classes: set[str] = set()
                    for _, cls_set in stack:
                        anc_classes |= cls_set
                    in_text = {
                        "line": line_no,
                        "attrs": attrs,
                        "own_classes": classes,
                        "anc_classes": anc_classes,
                        "all_text": [],
                        "outside_text": [],
                        "tspans": [],
                        "tspan_depth": 0,
                        "cur_tspan": [],
                    }
                continue
            if in_text is not None and tag == "tspan" and not self_closing:
                in_text["tspan_depth"] += 1
                if in_text["tspan_depth"] == 1:
                    in_text["cur_tspan"] = []
                continue
            if not self_closing:
                stack.append((tag, classes))
        elif kind == "end":
            if in_text is not None and tag == "tspan":
                if in_text["tspan_depth"] > 0:
                    in_text["tspan_depth"] -= 1
                    if in_text["tspan_depth"] == 0:
                        in_text["tspans"].append("".join(in_text["cur_tspan"]))
                        in_text["cur_tspan"] = []
                continue
            if in_text is not None and tag == "text":
                _evaluate_text_node(in_text)
                in_text = None
                continue
            for idx in range(len(stack) - 1, -1, -1):
                if stack[idx][0] == tag:
                    del stack[idx:]
                    break

    return hard_errors, soft_warnings


_EXT_CDN_URL_RE = re.compile(
    r"https?://(?:fonts\.googleapis\.com|fonts\.gstatic\.com|cdn\.jsdelivr\.net|unpkg\.com|cdnjs\.cloudflare\.com)",
    re.IGNORECASE,
)
_EXT_SCRIPT_SRC_RE = re.compile(
    r"<script\b[^>]*\bsrc\s*=\s*(?:[\"']https?://[^\"']+[\"']|https?://[^\s>]+)",
    re.IGNORECASE,
)
_EVAL_CALL_RE = re.compile(r"\beval\s*\(|\bnew\s+Function\s*\(")
_BACKDROP_FILTER_RE = re.compile(r"(?:-webkit-)?backdrop-filter\s*:", re.IGNORECASE)
_NEON_VIOLET_HEX_RE = re.compile(
    r"#(?:a855f7|c026d3|d946ef|ec4899|8b5cf6|7c3aed|9333ea|ff00ff)\b",
    re.IGNORECASE,
)
_VIOLET_GRADIENT_RE = re.compile(
    r"linear-gradient\s*\([^)]*(?:#(?:a855f7|c026d3|d946ef|ec4899|8b5cf6|7c3aed|9333ea|ff00ff)|purple|fuchsia|magenta|violet)",
    re.IGNORECASE,
)
_BODY_100VH_CSS_RE = re.compile(
    r"\bbody\s*\{[^}]*(?:min-height|height)\s*:\s*100vh\b",
    re.IGNORECASE,
)
_BODY_100VH_ATTR_RE = re.compile(
    r"<body\b[^>]*\bstyle\s*=\s*[\"'][^\"']*(?:min-height|height)\s*:\s*100vh",
    re.IGNORECASE,
)
_FORBIDDEN_CJK_FONT_RE = re.compile(r"\b(?:SimSun|Microsoft YaHei|STSong)\b", re.IGNORECASE)
_FONT_FAMILY_DECL_RE = re.compile(r"font-family\s*:\s*([^;{}]+)", re.IGNORECASE)
_GOOD_FONT_FALLBACK_RE = re.compile(
    r"system-ui|-apple-system|Geist|Lora|PingFang|HarmonyOS|Noto|Source Han|Songti|Georgia|serif|monospace",
    re.IGNORECASE,
)
_EMOJI_BULLET_RE = re.compile(
    r"<(?:h[1-6]|li)\b[^>]*>\s*[\U0001F300-\U0001FAFF\u2600-\u27BF]",
    re.IGNORECASE,
)
_DECORATIVE_NUM_RE = re.compile(
    r"<(?:h[1-6]|span|div)\b[^>]*class\s*=\s*[\"'][^\"']*(?:step-num|badge|kicker|eyebrow)[^\"']*[\"'][^>]*>\s*0[1-9]\s*<"
    r"|<h[1-6]\b[^>]*>\s*0[1-9][\s./—-]+",
    re.IGNORECASE,
)
_BODY_TEXT_CENTER_RE = re.compile(r"\bbody\s*\{[^}]*text-align\s*:\s*center", re.IGNORECASE)
_BORDER_LEFT_RADIUS_RULE_RE = re.compile(r"\{[^{}]*\}", re.DOTALL)


def audit_anti_slop(
    raw: str,
    render_type: str,
    *,
    attempt: int = 1,
) -> tuple[list[str], list[str]]:
    """Rule 4: Tiered Anti-Slop audit (Tier 1A always block, Tier 1B soften on attempt>=2, Tier 2 soft)."""
    hard_errors: list[str] = []
    soft_warnings: list[str] = []
    no_comments = _blank_html_comments(raw)
    is_kit = render_type == "html" and bool(_OPT_IN_KIT_RE.search(no_comments))

    def _emit_tier1b(msg: str) -> None:
        if attempt <= 1:
            hard_errors.append(msg)
        else:
            soft_warnings.append(msg)

    # Tier 1A (Kit mode external CDNs & dynamic eval)
    if is_kit:
        cdn_m = _EXT_CDN_URL_RE.search(no_comments) or _EXT_SCRIPT_SRC_RE.search(no_comments)
        if cdn_m:
            ln = raw[: cdn_m.start()].count("\n") + 1
            hard_errors.append(
                f"line {ln}: Kit v2 offline sandbox forbids external CDN/Google Fonts assets."
            )
        eval_m = _EVAL_CALL_RE.search(no_comments)
        if eval_m:
            ln = raw[: eval_m.start()].count("\n") + 1
            hard_errors.append(
                f"line {ln}: eval()/new Function() is forbidden by Kit v2 offline CSP."
            )

    # Tier 1B (Hard block on attempt 1; soft warning on attempt >= 2)
    bf_m = _BACKDROP_FILTER_RE.search(no_comments)
    if bf_m:
        ln = raw[: bf_m.start()].count("\n") + 1
        _emit_tier1b(f"line {ln}: avoid glassmorphism backdrop-filter on learning cards.")

    # Exempt .c-purple and .c-pink ramp definitions from svg-theme.css / kit.
    css_without_ramps = re.sub(
        r"(?:\.dt-svg-root\s+)?\.c-(?:purple|pink)\b[^{]*\{[^}]*\}",
        _blank_preserve_newlines,
        no_comments,
        flags=re.IGNORECASE,
    )
    neon_m = _NEON_VIOLET_HEX_RE.search(css_without_ramps) or _VIOLET_GRADIENT_RE.search(
        css_without_ramps
    )
    if neon_m:
        ln = raw[: neon_m.start()].count("\n") + 1
        _emit_tier1b(
            f"line {ln}: avoid neon violet/fuchsia accents or gradients; use Warm Paper / Night Study tokens."
        )

    vh_m = _BODY_100VH_CSS_RE.search(no_comments) or _BODY_100VH_ATTR_RE.search(no_comments)
    if vh_m:
        ln = raw[: vh_m.start()].count("\n") + 1
        _emit_tier1b(
            f"line {ln}: do not set min-height/height: 100vh on body (breaks iframe ResizeObserver)."
        )

    cjk_font_m = _FORBIDDEN_CJK_FONT_RE.search(no_comments)
    if cjk_font_m:
        ln = raw[: cjk_font_m.start()].count("\n") + 1
        _emit_tier1b(f"line {ln}: avoid legacy CJK font '{cjk_font_m.group(0)}'.")
    else:
        for ff_m in _FONT_FAMILY_DECL_RE.finditer(no_comments):
            stack_val = ff_m.group(1)
            if re.search(r"\b(?:Inter|Roboto|Arial)\b", stack_val, re.IGNORECASE) and not _GOOD_FONT_FALLBACK_RE.search(stack_val):
                ln = raw[: ff_m.start()].count("\n") + 1
                _emit_tier1b(
                    f"line {ln}: avoid bare Inter/Roboto/Arial font-family without system-ui/CJK fallback."
                )
                break

    # Tier 2 (Always soft_warnings)
    em_m = _EMOJI_BULLET_RE.search(no_comments)
    if em_m:
        ln = raw[: em_m.start()].count("\n") + 1
        soft_warnings.append(f"line {ln}: avoid leading emoji bullets in headings or list items.")

    num_m = _DECORATIVE_NUM_RE.search(no_comments)
    if num_m:
        ln = raw[: num_m.start()].count("\n") + 1
        soft_warnings.append(f"line {ln}: avoid decorative 01/02/03 numbering badges.")

    ctr_m = _BODY_TEXT_CENTER_RE.search(no_comments)
    if ctr_m:
        ln = raw[: ctr_m.start()].count("\n") + 1
        soft_warnings.append(f"line {ln}: avoid global body {{ text-align: center }}.")

    for rule_m in _BORDER_LEFT_RADIUS_RULE_RE.finditer(no_comments):
        block = rule_m.group(0)
        if re.search(r"\bborder-left\s*:", block, re.IGNORECASE) and re.search(
            r"\bborder-radius\s*:", block, re.IGNORECASE
        ):
            ln = raw[: rule_m.start()].count("\n") + 1
            soft_warnings.append(
                f"line {ln}: avoid mixing border-left accent stripe with border-radius on cards."
            )
            break

    return hard_errors, soft_warnings


_LEGACY_CJK_FONT_TOKEN_RE = re.compile(
    r"""(?:\s*,\s*)?["']?(?:Microsoft YaHei|SimSun|STSong)["']?(?:\s*,\s*)?""",
    re.IGNORECASE,
)
_FONT_FAMILY_PROP_RE = re.compile(r"(font-family\s*:\s*)([^;{}]+)", re.IGNORECASE)
_HEAD_OPEN_TAG_RE = re.compile(r"<head(?:\s[^>]*)?>", re.IGNORECASE)
_HTML_OPEN_TAG_RE = re.compile(r"<html(?:\s[^>]*)?>", re.IGNORECASE)
_INLINE_SCRIPT_OPEN_RE = re.compile(r"<script(?P<attrs>(?:\s[^>]*)?)>", re.IGNORECASE)
_INLINE_SVG_VIEWBOX_RE = re.compile(r"(<svg\b[^>]*?)\bviewbox(\s*=)", re.IGNORECASE)
_CANVAS_CASE_TYPO_MAP: dict[str, str] = {
    "moveto": "moveTo",
    "lineto": "lineTo",
    "beginpath": "beginPath",
    "closepath": "closePath",
    "fillrect": "fillRect",
    "strokerect": "strokeRect",
    "clearrect": "clearRect",
    "quadraticcurveto": "quadraticCurveTo",
    "beziercurveto": "bezierCurveTo",
}
# Masking a JS string produces whitespace. Once a complete argument/index
# has matched, reconsidering how its spaces were divided between the three
# quantifiers cannot change the receiver. Commit that group, but leave the
# outer chain backtrackable so the final .moveTo etc. can still match.
_JS_CANVAS_RECV_PATTERN = (
    r"[A-Za-z_$][\w$]*"
    r"(?:\s*(?:\.\s*[A-Za-z_$][\w$]*|(?>\[\s*[^\[\]]{1,40}\s*\])|(?>\(\s*[^()]{0,40}\s*\))))*"
)
_CANVAS_CASE_TYPO_RE = re.compile(
    rf"(?<!\.)\b({_JS_CANVAS_RECV_PATTERN})\s*\.\s*"
    r"(moveto|lineto|beginpath|closepath|fillrect|strokerect|clearrect|quadraticcurveto|beziercurveto)"
    r"(\s*\()",
    re.IGNORECASE,
)
_CANVAS_PATH_CALL_RE = re.compile(
    rf"(?<!\.)\b(?P<recv>{_JS_CANVAS_RECV_PATTERN})\s*\.\s*"
    r"(?P<method>moveTo|lineTo|quadraticCurveTo|bezierCurveTo|arc)\s*\(",
)
_CANVAS_MIN_ARGS: dict[str, int] = {
    "moveTo": 2,
    "lineTo": 2,
    "quadraticCurveTo": 4,
    "bezierCurveTo": 6,
    "arc": 5,
}
_CANVAS_SAFE_PT_HELPER = (
    "function __dtSafeCanvasPt(c,m,a){if(!c||typeof c[m]!=='function')return;"
    "var n=function(v){var x=Number(v);return Number.isFinite(x)?x:0;};"
    "if(Array.isArray(a)){c[m](n(a[0]),n(a[1]));}"
    "else if(a&&typeof a==='object'){c[m](n(a.x??a[0]),n(a.y??a[1]));}"
    "else{c[m](n(a),0);}}"
)
_USE_STRICT_PREFIX_RE = re.compile(r"""^\s*(["'])use strict\1\s*;?[ \t]*(?:\r?\n)?""")
_JS_REGEX_PREFIX_KEYWORDS = frozenset(
    {
        "return",
        "case",
        "throw",
        "typeof",
        "void",
        "delete",
        "in",
        "instanceof",
        "of",
        "else",
        "do",
        "yield",
        "await",
        "new",
    }
)
_JS_REGEX_PREFIX_PUNCT = frozenset("=([{}.,;:!?&|^~+-*%<>") - frozenset(".")
_DOM_ID_DEREF_RE = re.compile(
    r"""\bdocument\s*\.\s*(?:getElementById\(\s*(['"])([^'"\n]+)\1\s*\)|querySelector\(\s*(['"])#([A-Za-z_][\w:-]*)\3\s*\))\s*\.(?!\s*\?)"""
)
_HTML_ID_ATTR_RE = re.compile(r"""\bid\s*=\s*(?:["']([^"']+)["']|([^\s"'=<>`/]+))""", re.IGNORECASE)
_DYNAMIC_ID_ASSIGN_RE = re.compile(
    r"""(?:\.id\s*=\s*['"]([^'"]+)['"]|setAttribute\(\s*['"]id['"]\s*,\s*['"]([^'"]+)['"]|\bid\s*=\s*['"]([^'"]+)['"])"""
)
_CTX_METHOD_USE_RE = re.compile(
    r"(?<!\.)\bctx\s*\.\s*(?:moveTo|lineTo|beginPath|closePath|stroke|fill|arc|fillRect|strokeRect|clearRect|fillText)\s*\("
)
_CTX_DECL_RE = re.compile(
    r"(?:\b(?:const|let|var|function)\b[^;=\n]*\bctx\b"
    r"|\b(?:const|let|var)\s*\{[^}]*\bctx\b[^}]*\}"
    r"|\b(?:const|let|var)\s*\[[^\]]*\bctx\b[^\]]*\]"
    r"|\bctx\s*="
    r"|\([^)]*\bctx\b[^)]*\))"
)


def _extract_inline_script_spans(html: str) -> list[tuple[int, int]]:
    """Return ``(body_start, body_end)`` spans for inline JS ``<script>`` blocks."""
    spans: list[tuple[int, int]] = []
    n = len(html)
    pos = 0
    while pos < n:
        lt = html.find("<", pos)
        if lt == -1:
            break
        if html.startswith("<!--", lt):
            pos = _find_html_comment_end(html, lt)
            continue
        m = _INLINE_SCRIPT_OPEN_RE.match(html, lt)
        if not m:
            pos = lt + 1
            continue
        attrs = _parse_attrs_dict(m.group("attrs") or "")
        body_start = m.end()
        close_info = _find_raw_text_close_tag(html, "script", body_start)
        if close_info is None:
            body_end = n
            pos = n
        else:
            body_end, pos = close_info
        script_type = (attrs.get("type") or "").strip().lower()
        is_js_type = script_type in {
            "",
            "text/javascript",
            "application/javascript",
            "module",
            "text/ecmascript",
            "application/ecmascript",
        }
        if is_js_type and "src" not in attrs and body_end > body_start:
            spans.append((body_start, body_end))
    return spans


def _mask_js_non_code(js: str) -> tuple[str, list[tuple[str, int]]]:
    """Return an equal-length JS string with comments, strings, templates, and regexes masked."""
    n = len(js)
    chars = list(js)
    errors: list[tuple[str, int]] = []
    i = 0
    line = 1
    prev_token = ""
    tpl_expr_brace_stack: list[int] = []

    def _mask(start: int, end: int) -> None:
        for k in range(start, end):
            if chars[k] != "\n":
                chars[k] = " "

    while i < n:
        ch = js[i]
        nxt = js[i + 1] if i + 1 < n else ""

        # Line comment
        if ch == "/" and nxt == "/":
            nl = js.find("\n", i + 2)
            end = nl if nl != -1 else n
            _mask(i, end)
            i = end
            continue

        # Block comment
        if ch == "/" and nxt == "*":
            start_line = line
            end_idx = js.find("*/", i + 2)
            if end_idx == -1:
                errors.append(("unterminated block comment /*", start_line))
                _mask(i, n)
                break
            line += js[i : end_idx + 2].count("\n")
            _mask(i, end_idx + 2)
            i = end_idx + 2
            continue

        # Single / double quoted string
        if ch in ("'", '"'):
            quote = ch
            start = i
            start_line = line
            i += 1
            closed = False
            while i < n:
                c = js[i]
                if c == "\\" and i + 1 < n:
                    if js[i + 1] == "\n":
                        line += 1
                    i += 2
                    continue
                if c == "\n":
                    errors.append((f"unterminated string literal ({quote})", start_line))
                    line += 1
                    i += 1
                    break
                if c == quote:
                    closed = True
                    i += 1
                    break
                i += 1
            else:
                if not closed:
                    errors.append((f"unterminated string literal ({quote})", start_line))
            _mask(start, i)
            prev_token = "STR"
            continue

        # Template literal (supports nested ${...})
        if ch == "`":
            start = i
            start_line = line
            i += 1
            while i < n:
                c = js[i]
                if c == "\\" and i + 1 < n:
                    if js[i + 1] == "\n":
                        line += 1
                    i += 2
                    continue
                if c == "\n":
                    line += 1
                    i += 1
                    continue
                if c == "$" and i + 1 < n and js[i + 1] == "{":
                    _mask(start, i + 2)
                    tpl_expr_brace_stack.append(1)
                    i += 2
                    prev_token = "{"
                    break
                if c == "`":
                    i += 1
                    _mask(start, i)
                    prev_token = "STR"
                    break
                i += 1
            else:
                errors.append(("unterminated template literal", start_line))
                _mask(start, n)
            continue

        # Resume template literal when closing `${...}` brace pops back to 0
        if ch == "}" and tpl_expr_brace_stack:
            tpl_expr_brace_stack[-1] -= 1
            if tpl_expr_brace_stack[-1] == 0:
                tpl_expr_brace_stack.pop()
                chars[i] = " "
                start = i + 1
                start_line = line
                i += 1
                while i < n:
                    c = js[i]
                    if c == "\\" and i + 1 < n:
                        if js[i + 1] == "\n":
                            line += 1
                        i += 2
                        continue
                    if c == "\n":
                        line += 1
                        i += 1
                        continue
                    if c == "$" and i + 1 < n and js[i + 1] == "{":
                        _mask(start, i + 2)
                        tpl_expr_brace_stack.append(1)
                        i += 2
                        prev_token = "{"
                        break
                    if c == "`":
                        i += 1
                        _mask(start, i)
                        prev_token = "STR"
                        break
                    i += 1
                else:
                    errors.append(("unterminated template literal", start_line))
                    _mask(start, n)
                continue
            prev_token = "}"
            i += 1
            continue

        if ch == "{" and tpl_expr_brace_stack:
            tpl_expr_brace_stack[-1] += 1
            prev_token = "{"
            i += 1
            continue

        # Regex literal heuristic (skip when `/` is division)
        if ch == "/" and (
            prev_token == ""
            or prev_token in _JS_REGEX_PREFIX_KEYWORDS
            or (len(prev_token) == 1 and prev_token in _JS_REGEX_PREFIX_PUNCT)
        ):
            start = i
            j = i + 1
            in_class = False
            found_close = False
            while j < n:
                c = js[j]
                if c == "\\" and j + 1 < n:
                    j += 2
                    continue
                if c == "\n":
                    break
                if c == "[":
                    in_class = True
                elif c == "]" and in_class:
                    in_class = False
                elif c == "/" and not in_class:
                    found_close = True
                    j += 1
                    while j < n and js[j].isalpha():
                        j += 1
                    break
                j += 1
            if found_close:
                _mask(start, j)
                prev_token = "REGEX"
                i = j
                continue

        if ch == "\n":
            line += 1
            i += 1
            continue
        if ch.isspace():
            i += 1
            continue

        if ch.isalpha() or ch in ("_", "$"):
            j = i + 1
            while j < n and (js[j].isalnum() or js[j] in ("_", "$")):
                j += 1
            prev_token = js[i:j]
            i = j
            continue
        if ch.isdigit():
            j = i + 1
            while j < n and (js[j].isalnum() or js[j] == "."):
                j += 1
            prev_token = "NUM"
            i = j
            continue

        if (ch == "+" and nxt == "+") or (ch == "-" and nxt == "-"):
            prev_token = ch + nxt
            i += 2
            continue

        prev_token = ch
        i += 1

    return "".join(chars), errors


def _find_matching_paren(masked_js: str, open_idx: int) -> int:
    """Return index of matching ``)`` for ``(`` at *open_idx*, or ``-1``."""
    depth = 0
    n = len(masked_js)
    for idx in range(open_idx, n):
        ch = masked_js[idx]
        if ch == "(":
            depth += 1
        elif ch == ")":
            depth -= 1
            if depth == 0:
                return idx
    return -1


def _split_top_level_js_args(raw_inner: str, masked_inner: str) -> list[str]:
    """Split a JS call argument slice on top-level commas (preserving nested calls)."""
    args: list[str] = []
    start = 0
    p_depth = 0
    b_depth = 0
    c_depth = 0
    for idx, ch in enumerate(masked_inner):
        if ch == "(":
            p_depth += 1
        elif ch == ")" and p_depth > 0:
            p_depth -= 1
        elif ch == "[":
            b_depth += 1
        elif ch == "]" and b_depth > 0:
            b_depth -= 1
        elif ch == "{":
            c_depth += 1
        elif ch == "}" and c_depth > 0:
            c_depth -= 1
        elif ch == "," and p_depth == 0 and b_depth == 0 and c_depth == 0:
            piece = raw_inner[start:idx].strip()
            if piece:
                args.append(piece)
            start = idx + 1
    tail = raw_inner[start:].strip()
    if tail:
        args.append(tail)
    return args


def _find_top_level_semicolon(masked_inner: str) -> int:
    """Return index of a single top-level ``;`` inside call args, or ``-1``."""
    found = -1
    p_depth = 0
    b_depth = 0
    c_depth = 0
    for idx, ch in enumerate(masked_inner):
        if ch == "(":
            p_depth += 1
        elif ch == ")" and p_depth > 0:
            p_depth -= 1
        elif ch == "[":
            b_depth += 1
        elif ch == "]" and b_depth > 0:
            b_depth -= 1
        elif ch == "{":
            c_depth += 1
        elif ch == "}" and c_depth > 0:
            c_depth -= 1
        elif ch == ";" and p_depth == 0 and b_depth == 0 and c_depth == 0:
            if found != -1:
                return -1
            found = idx
    return found


def repair_canvas_and_svg_typos(html: str) -> tuple[str, list[str]]:
    """Deterministically repair common Canvas 2D and inline SVG typos in HTML widgets.

    - Fixes lowercase inline SVG ``viewbox=`` -> ``viewBox=``.
    - Fixes case typos on Canvas 2D methods (e.g. ``ctx.moveto(`` -> ``ctx.moveTo(``).
    - Fixes semicolon separators inside ``moveTo(x; y)`` / ``lineTo(x; y)``.
    - Safely wraps single-argument non-spread ``ctx.moveTo(arg)`` / ``ctx.lineTo(arg)``
      calls via ``__dtSafeCanvasPt`` so array ``[x, y]``, point ``{x, y}``, and scalar
      typos never throw ``CanvasRenderingContext2D: 2 arguments required, but only 1 present``.
    - Inserts a missing ``beginPath()`` before the first statement-level ``moveTo`` when a
      script strokes/fills paths without ever calling ``beginPath()``.
    """
    text = str(html or "")
    if not text or text.lstrip().startswith("{"):
        return text, []

    notes: list[str] = []

    # 1. Fix inline SVG lowercase `viewbox=` inside HTML documents.
    fixed_svg = _INLINE_SVG_VIEWBOX_RE.sub(r"\1viewBox\2", text)
    if fixed_svg != text:
        notes.append("auto-repaired lowercase SVG viewbox attribute to viewBox.")
        text = fixed_svg

    spans = _extract_inline_script_spans(text)
    if not spans:
        return text, notes

    out_chunks: list[str] = []
    cursor = 0
    for body_start, body_end in spans:
        out_chunks.append(text[cursor:body_start])
        script = text[body_start:body_end]
        masked, _ = _mask_js_non_code(script)

        # 2a. Fix Canvas 2D method case typos on real code offsets only.
        case_edits: list[tuple[int, int, str]] = []
        for m in _CANVAS_CASE_TYPO_RE.finditer(masked):
            raw_method = script[m.start(2) : m.end(2)]
            canonical = _CANVAS_CASE_TYPO_MAP.get(raw_method.lower(), raw_method)
            if raw_method != canonical:
                case_edits.append((m.start(2), m.end(2), canonical))
        if case_edits:
            rebuilt: list[str] = []
            pos = 0
            for s_idx, e_idx, repl in case_edits:
                rebuilt.append(script[pos:s_idx])
                rebuilt.append(repl)
                pos = e_idx
            rebuilt.append(script[pos:])
            script = "".join(rebuilt)
            masked, _ = _mask_js_non_code(script)
            notes.append("auto-repaired Canvas 2D method capitalization typos.")

        # 2b. Auto-insert missing beginPath() when a script strokes/fills moveTo paths without beginPath().
        if ".beginPath(" not in masked and (".stroke(" in masked or ".fill(" in masked):
            for first_path_m in re.finditer(
                r"(?<!\.)\b(?P<recv>[A-Za-z_$][\w$]*(?:\.[A-Za-z_$][\w$]*|\[\s*\d+\s*\])*)\s*\.\s*moveTo\s*\(",
                masked,
            ):
                recv_name = first_path_m.group("recv") or ""
                if recv_name and re.search(
                    rf"(?<!\.)\b{re.escape(recv_name)}\s*\.\s*(?:stroke|fill)\s*\(",
                    masked,
                ):
                    prefix = masked[: first_path_m.start()].rstrip()
                    safe_stmt_boundary = (
                        not prefix
                        or prefix[-1] in "{};"
                        or (
                            "\n" in masked[len(prefix) : first_path_m.start()]
                            and not prefix.endswith((")", "else", "=>", ",", "?", ":", "&&", "||"))
                        )
                    )
                    if safe_stmt_boundary:
                        idx = first_path_m.start()
                        script = f"{script[:idx]}{recv_name}.beginPath();{script[idx:]}"
                        notes.append(
                            f"auto-inserted missing {recv_name}.beginPath() before Canvas path drawing."
                        )
                        masked, _ = _mask_js_non_code(script)
                        break

        # 2c. Inspect moveTo/lineTo calls for semicolon typos and single-argument crashes.
        call_edits: list[tuple[int, int, str]] = []
        needs_safe_pt_helper = False
        fixed_single_arg_methods: set[str] = set()
        for m in _CANVAS_PATH_CALL_RE.finditer(masked):
            method = m.group("method")
            if method not in {"moveTo", "lineTo"}:
                continue
            open_paren = m.end() - 1
            close_paren = _find_matching_paren(masked, open_paren)
            if close_paren == -1:
                continue
            raw_inner = script[open_paren + 1 : close_paren]
            masked_inner = masked[open_paren + 1 : close_paren]
            args = _split_top_level_js_args(raw_inner, masked_inner)
            if len(args) == 1:
                single_arg = args[0]
                if single_arg.startswith("..."):
                    continue
                semi = _find_top_level_semicolon(masked_inner)
                if semi != -1:
                    fixed_inner = raw_inner[:semi] + "," + raw_inner[semi + 1 :]
                    call_edits.append((open_paren + 1, close_paren, fixed_inner))
                    notes.append(f"auto-repaired semicolon separator in {method}(...).")
                    continue
                recv = script[m.start("recv") : m.end("recv")]
                call_edits.append(
                    (
                        m.start("recv"),
                        close_paren + 1,
                        f'__dtSafeCanvasPt({recv},"{method}",{single_arg})',
                    )
                )
                needs_safe_pt_helper = True
                fixed_single_arg_methods.add(method)

        if call_edits:
            # Guard against nested edits by keeping non-overlapping sorted spans.
            call_edits.sort(key=lambda item: item[0])
            rebuilt = []
            pos = 0
            for s_idx, e_idx, repl in call_edits:
                if s_idx < pos:
                    continue
                rebuilt.append(script[pos:s_idx])
                rebuilt.append(repl)
                pos = e_idx
            rebuilt.append(script[pos:])
            script = "".join(rebuilt)
            if needs_safe_pt_helper and "function __dtSafeCanvasPt" not in script:
                strict_m = _USE_STRICT_PREFIX_RE.match(script)
                if strict_m is not None:
                    script = (
                        f"{script[: strict_m.end()]}"
                        f"{_CANVAS_SAFE_PT_HELPER}\n"
                        f"{script[strict_m.end() :].lstrip()}"
                    )
                else:
                    script = f"\n{_CANVAS_SAFE_PT_HELPER}\n{script.lstrip()}"
            if fixed_single_arg_methods:
                methods_txt = "/".join(sorted(fixed_single_arg_methods))
                notes.append(
                    f"auto-repaired single-argument Canvas {methods_txt}(...) via 2-arg guard helper."
                )
            masked, _ = _mask_js_non_code(script)

        out_chunks.append(script)
        cursor = body_end

    out_chunks.append(text[cursor:])
    return "".join(out_chunks), notes


def audit_inline_script_safety(html: str, *, attempt: int = 1) -> tuple[list[str], list[str]]:
    """Static precheck for inline ``<script>`` syntax balance, Canvas arity, and DOM refs."""
    hard_errors: list[str] = []
    soft_warnings: list[str] = []
    spans = _extract_inline_script_spans(html)
    if not spans:
        return hard_errors, soft_warnings

    html_ids: set[str] = set()
    # Collect static HTML ids outside scripts/comments.
    no_scripts = _blank_html_comments(html)
    for body_start, body_end in spans:
        no_scripts = (
            no_scripts[:body_start]
            + (" " * (body_end - body_start))
            + no_scripts[body_end:]
        )
    for id_m in _HTML_ID_ATTR_RE.finditer(no_scripts):
        found_id = (id_m.group(1) or id_m.group(2) or "").strip()
        if found_id:
            html_ids.add(found_id)

    all_scripts_concat = "\n".join(html[s:e] for s, e in spans)
    dynamic_ids: set[str] = set()
    for dyn_m in _DYNAMIC_ID_ASSIGN_RE.finditer(all_scripts_concat):
        val = (dyn_m.group(1) or dyn_m.group(2) or dyn_m.group(3) or "").strip()
        if val:
            dynamic_ids.add(val)
    known_ids = html_ids | dynamic_ids
    masked_scripts_by_span = [
        (body_start, body_end, html[body_start:body_end], *_mask_js_non_code(html[body_start:body_end]))
        for body_start, body_end in spans
    ]
    ctx_declared_anywhere = bool(
        _CTX_DECL_RE.search("\n".join(masked_chunk for _, _, _, masked_chunk, _ in masked_scripts_by_span))
    )

    def _emit_tier1(msg: str) -> None:
        if attempt <= 1:
            hard_errors.append(msg)
        else:
            soft_warnings.append(msg)

    for body_start, body_end, script, masked, lex_errors in masked_scripts_by_span:
        base_line = html[:body_start].count("\n") + 1

        for err_msg, rel_line in lex_errors[:3]:
            hard_errors.append(
                f"line {base_line + rel_line - 1}: {err_msg} in inline <script>."
            )

        # 1. Balanced delimiters (), [], {}
        delim_stack: list[tuple[str, int]] = []
        matching_open = {")": "(", "]": "[", "}": "{"}
        ln = base_line
        for ch in masked:
            if ch == "\n":
                ln += 1
            elif ch in "([{":
                delim_stack.append((ch, ln))
            elif ch in ")]}":
                if not delim_stack or delim_stack[-1][0] != matching_open[ch]:
                    hard_errors.append(
                        f"line {ln}: unbalanced closing '{ch}' in inline <script>."
                    )
                    break
                delim_stack.pop()
        if delim_stack and not any("unbalanced" in e for e in hard_errors):
            open_ch, open_ln = delim_stack[-1]
            hard_errors.append(
                f"line {open_ln}: unclosed '{open_ch}' in inline <script>."
            )

        # 2. Canvas 2D path method arity check (catches 0-arg moveTo/lineTo and under-arity curves/arc)
        for m in _CANVAS_PATH_CALL_RE.finditer(masked):
            method = m.group("method")
            min_args = _CANVAS_MIN_ARGS[method]
            open_paren = m.end() - 1
            close_paren = _find_matching_paren(masked, open_paren)
            if close_paren == -1:
                continue
            raw_inner = script[open_paren + 1 : close_paren]
            masked_inner = masked[open_paren + 1 : close_paren]
            args = _split_top_level_js_args(raw_inner, masked_inner)
            if any(arg.startswith("...") for arg in args):
                continue
            if len(args) < min_args:
                ln = base_line + masked[: m.start()].count("\n")
                _emit_tier1(
                    f"line {ln}: Canvas 2D {method}() requires at least {min_args} numeric arguments "
                    f"(got {len(args)})."
                )

        # 3. Undeclared `ctx` canvas context usage
        if not ctx_declared_anywhere:
            ctx_m = _CTX_METHOD_USE_RE.search(masked)
            if ctx_m is not None:
                ln = base_line + masked[: ctx_m.start()].count("\n")
                hard_errors.append(
                    f"line {ln}: Canvas variable 'ctx' is used without declaration in <script>."
                )

        # 4. Direct non-optional dereference of getElementById/querySelector("#id") missing in HTML
        for dom_m in _DOM_ID_DEREF_RE.finditer(script):
            # Ignore matches inside masked comments/strings.
            if masked[dom_m.start() : dom_m.start() + 8] != "document":
                continue
            target_id = (dom_m.group(2) or dom_m.group(4) or "").strip()
            if target_id and target_id not in known_ids:
                ln = base_line + script[: dom_m.start()].count("\n")
                _emit_tier1(
                    f'line {ln}: DOM element id "{target_id}" referenced in <script> does not exist in HTML.'
                )

    return hard_errors, soft_warnings


def _with_default_viewport(text: str) -> str:
    """Layout metadata is an embedding default, independent of content repair."""
    lowered = text.lower()
    if 'name="viewport"' not in lowered and "name='viewport'" not in lowered:
        viewport_tag = '<meta name="viewport" content="width=device-width, initial-scale=1">'
        if _HEAD_OPEN_TAG_RE.search(text):
            text = _HEAD_OPEN_TAG_RE.sub(lambda m: f"{m.group(0)}\n{viewport_tag}", text, count=1)
        elif _HTML_OPEN_TAG_RE.search(text):
            text = _HTML_OPEN_TAG_RE.sub(
                lambda m: f"{m.group(0)}\n<head>{viewport_tag}</head>", text, count=1
            )
    return text


def normalize_html_boilerplate(
    raw_payload: str,
    *,
    inject_viewport: bool = True,
    fix_canvas_typos: bool = True,
) -> str:
    """Deterministically repair trivial HTML boilerplate omissions on visual payloads.

    Leaves JSON geometry/motherboard payloads untouched, strips legacy CJK font names
    (``Microsoft YaHei`` / ``SimSun`` / ``STSong``) inside ``font-family`` declarations,
    optionally injects a missing ``<meta name="viewport">`` tag, and deterministically
    auto-repairs common Canvas 2D / inline SVG typos (single-arg ``moveTo``/``lineTo``,
    method case typos, missing ``beginPath()``, lowercase ``viewbox``) so otherwise valid
    interactive STEM widgets pass Attempt 1 across standalone, inline, and /btw self-heal
    paths without wasting a regeneration round or crashing in the sandbox.
    """
    text = str(raw_payload or "").strip()
    if not text or text.startswith("{"):
        return text
    if inject_viewport:
        text = _with_default_viewport(text)

    def _clean_font_decl(match: re.Match[str]) -> str:
        prefix, value = match.group(1), match.group(2)
        cleaned = _LEGACY_CJK_FONT_TOKEN_RE.sub(", ", value)
        cleaned = re.sub(r"\s*,\s*,+", ", ", cleaned).strip(" ,")
        if not cleaned:
            cleaned = 'system-ui, "PingFang SC", "Noto Sans CJK SC", sans-serif'
        return f"{prefix}{cleaned}"

    text = _FONT_FAMILY_PROP_RE.sub(_clean_font_decl, text)
    if fix_canvas_typos:
        text, _ = repair_canvas_and_svg_typos(text)
    return text


def audit_visualization_payload(
    raw: str,
    render_type: str,
    *,
    attempt: int = 1,
) -> VisualizationAuditReport:
    """Run the 4-rule + inline-script safety 0-token audit on ``html`` or ``svg`` payloads."""
    text = str(raw or "").strip()
    if not text:
        return VisualizationAuditReport(
            ok=False,
            normalized_payload=text,
            error="Generated code is empty.",
            hard_errors=["Generated code is empty."],
        )
    if len(text) > MAX_PAYLOAD_CHARS:
        err = f"Payload exceeds {MAX_PAYLOAD_CHARS} character limit."
        return VisualizationAuditReport(
            ok=False,
            normalized_payload=text,
            error=err,
            hard_errors=[err],
        )

    rtype = (render_type or "").strip().lower()
    hard_errors: list[str] = []
    soft_warnings: list[str] = []
    auto_repaired = False
    working = text

    if rtype == "html":
        # Compare like for like. Adding viewport metadata must not suggest a
        # broken expression, script or canvas was repaired on this attempt.
        embedded = text if _OPT_IN_KIT_RE.search(text) else _with_default_viewport(text)
        normalized_text = normalize_html_boilerplate(
            embedded, inject_viewport=False, fix_canvas_typos=False
        )
        normalized_text, canvas_repair_notes = repair_canvas_and_svg_typos(normalized_text)
        if canvas_repair_notes:
            soft_warnings.extend(canvas_repair_notes)
        working = normalized_text
        auto_repaired = working != embedded
        hazards = find_katex_lt_hazards(working)
        escaped_for_downstream = escape_katex_lt_in_html(working) if hazards else working
        if hazards:
            if attempt <= 1:
                for _, ln, tok, snippet in hazards:
                    hard_errors.append(
                        f"line {ln}: raw '{tok}' inside math '{snippet}' will be parsed as an HTML tag "
                        "and truncate the page; replace '<' with '&lt;' or '\\lt'."
                    )
            else:
                working = escaped_for_downstream
                auto_repaired = True

        hard_errors.extend(check_html_structure_and_refs(escaped_for_downstream))
        script_hard, script_soft = audit_inline_script_safety(
            escaped_for_downstream, attempt=attempt
        )
        hard_errors.extend(script_hard)
        soft_warnings.extend(script_soft)
        svg_hard, svg_soft = audit_svg_text_legibility(escaped_for_downstream, "html")
        hard_errors.extend(svg_hard)
        soft_warnings.extend(svg_soft)
        if "<svg" in escaped_for_downstream.lower():
            from deeptutor.learning.whiteboard_conflicts import detect_svg_layout_conflicts

            conflict_report = detect_svg_layout_conflicts(escaped_for_downstream)
            soft_warnings.extend(c.message for c in conflict_report.conflicts[:4])
        slop_hard, slop_soft = audit_anti_slop(escaped_for_downstream, "html", attempt=attempt)
        hard_errors.extend(slop_hard)
        soft_warnings.extend(slop_soft)
    elif rtype == "svg":
        fixed_svg, svg_repair_notes = repair_canvas_and_svg_typos(text)
        if svg_repair_notes:
            soft_warnings.extend(svg_repair_notes)
        if fixed_svg != text:
            working = fixed_svg
            auto_repaired = True
        svg_hard, svg_soft = audit_svg_text_legibility(working, "svg")
        hard_errors.extend(svg_hard)
        soft_warnings.extend(svg_soft)
        from deeptutor.learning.whiteboard_conflicts import detect_svg_layout_conflicts

        conflict_report = detect_svg_layout_conflicts(working)
        soft_warnings.extend(c.message for c in conflict_report.conflicts[:4])
        slop_hard, slop_soft = audit_anti_slop(working, "svg", attempt=attempt)
        hard_errors.extend(slop_hard)
        soft_warnings.extend(slop_soft)

    ok = len(hard_errors) == 0
    return VisualizationAuditReport(
        ok=ok,
        normalized_payload=working,
        data=working if ok else None,
        error="; ".join(hard_errors[:5]),
        hard_errors=hard_errors,
        soft_warnings=soft_warnings,
        auto_repaired=auto_repaired,
    )


def validate_and_audit_visualization(
    visualizer_id: str,
    raw: str,
    *,
    attempt: int = 1,
    lang: str = "zh",
    registry: Any = None,
    plugin: Any = None,
) -> VisualizationAuditReport:
    """Shared validation + 4-rule audit entry point (Patch #1: single audit pass)."""
    vid = (visualizer_id or "").strip().lower()
    text = str(raw or "").strip()
    if not text:
        return VisualizationAuditReport(
            ok=False,
            normalized_payload=text,
            error="Generated code is empty.",
            hard_errors=["Generated code is empty."],
        )
    if len(text) > MAX_PAYLOAD_CHARS:
        err = f"Payload exceeds {MAX_PAYLOAD_CHARS} character limit."
        return VisualizationAuditReport(
            ok=False,
            normalized_payload=text,
            error=err,
            hard_errors=[err],
        )

    active_plugin = plugin
    if active_plugin is None:
        if registry is None:
            from deeptutor.visualizers.registry import get_visualizer_registry

            registry = get_visualizer_registry()
        active_plugin = registry.get(vid)

    if active_plugin is None:
        err = f"Visualizer '{vid}' is unavailable."
        return VisualizationAuditReport(
            ok=False,
            normalized_payload=text,
            error=err,
            hard_errors=[err],
        )

    if vid == "html":
        from deeptutor.visualizers.geom_interceptor import intercept_geom_v1_payload

        geom_res = intercept_geom_v1_payload(text, attempt=attempt, lang=lang)
        if geom_res.intercepted and isinstance(geom_res.report, VisualizationAuditReport):
            return geom_res.report

    if vid in {"html", "svg"}:
        audit = audit_visualization_payload(text, vid, attempt=attempt)
        if not audit.ok:
            return audit
        struct_fn = getattr(active_plugin.validator, "_check_structure", None)
        if callable(struct_fn):
            ok, data, err = struct_fn(audit.normalized_payload)
        else:
            ok, data, err = active_plugin.validate_payload(audit.normalized_payload)
        if not ok:
            return VisualizationAuditReport(
                ok=False,
                normalized_payload=audit.normalized_payload,
                data=None,
                error=err,
                hard_errors=[err] if err else [],
                soft_warnings=audit.soft_warnings,
                auto_repaired=audit.auto_repaired,
            )
        return VisualizationAuditReport(
            ok=True,
            normalized_payload=audit.normalized_payload,
            data=data,
            error="",
            hard_errors=[],
            soft_warnings=audit.soft_warnings,
            auto_repaired=audit.auto_repaired,
        )

    ok, data, err = active_plugin.validate_payload(text)
    return VisualizationAuditReport(
        ok=ok,
        normalized_payload=text,
        data=data if ok else None,
        error=err,
        hard_errors=[] if ok else [err],
    )


__all__ = [
    "MAX_PAYLOAD_CHARS",
    "VisualizationAuditReport",
    "audit_anti_slop",
    "audit_inline_script_safety",
    "audit_svg_text_legibility",
    "audit_visualization_payload",
    "build_fallback_html",
    "check_html_structure_and_refs",
    "escape_katex_lt_in_html",
    "extract_code_block",
    "extract_html_document",
    "extract_json_object",
    "find_katex_lt_hazards",
    "is_valid_html_document",
    "normalize_html_boilerplate",
    "repair_canvas_and_svg_typos",
    "validate_and_audit_visualization",
    "validate_visualization",
]
