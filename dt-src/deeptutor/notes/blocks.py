"""Validate portable BlockNote JSON and derive a read-only Markdown projection."""

from __future__ import annotations

from collections.abc import Callable
import json
import re
from typing import Any
from urllib.parse import unquote
import uuid

MAX_BLOCK_BYTES = 4 * 1024 * 1024
# Blocks with no inline content of their own (BlockNote ``content: "none"``).
LEAF_BLOCK_TYPES = frozenset(
    {
        "learning",
        "noteUpload",
        "clip",
        "math",
        "divider",
        "image",
        "video",
        "audio",
        "file",
        "noteColumn",
        "noteColumns",
        "tableOfContents",
        "webCard",
        "htmlEmbed",
        "taskView",
        "academicAsset",
    }
)

_LUCERN_ASSET_COMMENT_RE = re.compile(
    r"^<!--\s*lucern-asset:([A-Za-z0-9_-]{1,64})(?:@(\d+))?\s*-->$"
)
_LUCERN_ASSET_COMMENT_SEARCH_RE = re.compile(
    r"<!--\s*lucern-asset:([A-Za-z0-9_-]{1,64})(?:@(\d+))?\s*-->"
)
_MD_IMAGE_ALLOW_EMPTY_RE = re.compile(r"^!\[([^\]]*)\]\(([^)]*?)(?:\s+\"[^\"]*\")?\)$")
_ASSET_ID_PROP_RE = re.compile(r"^[A-Za-z0-9_-]{1,64}$")


def _has_ascii_control_or_space(value: str) -> bool:
    return any(ord(c) <= 0x20 or ord(c) == 0x7F for c in value)


def _is_safe_academic_preview_url(value: str) -> bool:
    if not isinstance(value, str) or not value:
        return False
    if _has_ascii_control_or_space(value) or "\\" in value:
        return False
    if not value.startswith("/") or value.startswith("//"):
        return False
    decoded = unquote(value)
    decoded_twice = unquote(decoded)
    for candidate in (decoded, decoded_twice):
        if "\\" in candidate or any(ord(c) < 0x20 or ord(c) == 0x7F for c in candidate):
            return False
        path_only = candidate.split("?", 1)[0].split("#", 1)[0]
        if ".." in path_only.split("/"):
            return False
    return safe_link(value)


def safe_link(value: str) -> bool:
    """Only links the editor can display without executing page-provided code."""
    if not isinstance(value, str):
        return False
    if not value:
        return True
    if _has_ascii_control_or_space(value) or "\\" in value:
        return False
    return bool(re.match(r"^(https?://|mailto:|/(?!/)|#)", value, re.I))


def validate_blocks(blocks: list[dict[str, Any]]) -> list[dict[str, Any]]:
    if len(json.dumps(blocks, ensure_ascii=False).encode()) > MAX_BLOCK_BYTES:
        raise ValueError("Page exceeds the 4 MB block limit")
    ids: set[str] = set()

    def inline(items, depth=0):
        if depth > 16:
            raise ValueError("Inline nesting exceeds 16 levels")
        if isinstance(items, str):
            return
        if not isinstance(items, list):
            raise ValueError("Invalid inline content")
        for item in items:
            if not isinstance(item, dict):
                raise ValueError("Invalid inline content")
            kind = item.get("type")
            if kind == "text":
                if not isinstance(item.get("text"), str) or not isinstance(
                    item.get("styles", {}), dict
                ):
                    raise ValueError("Invalid styled text")
            elif kind == "link":
                if not safe_link(item.get("href")):
                    raise ValueError("Unsupported link URL")
                inline(item.get("content", []), depth + 1)
            elif kind in {"pageLink", "inlineMath", "noteDate"}:
                props = item.get("props", {})
                if not isinstance(props, dict) or any(
                    not isinstance(v, str) for v in props.values()
                ):
                    raise ValueError("Invalid inline properties")
                if kind == "pageLink" and not re.fullmatch(
                    r"[0-9a-f]{8,32}", props.get("pageId", "")
                ):
                    raise ValueError("Invalid linked page ID")
            else:
                raise ValueError("Unsupported inline content")

    def visit(items, depth=0, parent=None):
        if not isinstance(items, list) or depth > 16:
            raise ValueError("Invalid block tree or nesting exceeds 16 levels")
        for block in items:
            if not isinstance(block, dict):
                raise ValueError("Each block must be an object")
            bid = block.get("id")
            if not isinstance(bid, str) or not re.fullmatch(r"[\w-]{1,128}", bid) or bid in ids:
                raise ValueError("Blocks require unique, valid IDs")
            ids.add(bid)
            if len(ids) > 10000:
                raise ValueError("Page exceeds 10000 blocks")
            supported = {
                "paragraph",
                "heading",
                "bulletListItem",
                "numberedListItem",
                "checkListItem",
                "toggleListItem",
                "quote",
                "codeBlock",
                "table",
                "image",
                "video",
                "audio",
                "file",
                "divider",
                "math",
                "clip",
                "learning",
                "noteUpload",
                "callout",
                "toggleHeading",
                "noteColumn",
                "noteColumns",
                "tableOfContents",
                "webCard",
                "htmlEmbed",
                "taskView",
                "academicAsset",
            }
            if block.get("type") not in supported:
                raise ValueError("Unsupported block type")
            if not isinstance(block.get("type"), str) or not isinstance(
                block.get("props", {}), dict
            ):
                raise ValueError("Invalid block type or properties")
            if block["type"] == "noteColumn" and parent != "noteColumns":
                raise ValueError("Column blocks must belong to a columns layout")
            props = block.get("props", {})
            if any(not isinstance(v, (str, int, float, bool)) for v in props.values()):
                raise ValueError("Block properties must be scalar values")
            for name in ("url", "sourceUrl", "previewUrl"):
                if name == "previewUrl" and block["type"] == "academicAsset":
                    continue
                if name in props and not safe_link(props[name]):
                    raise ValueError("Unsupported block URL")
            if block["type"] == "academicAsset":
                preview_url = props.get("previewUrl", "")
                if preview_url and not _is_safe_academic_preview_url(preview_url):
                    raise ValueError("Unsupported academicAsset previewUrl")
                if "assetId" in props:
                    aid_val = props["assetId"]
                    if not isinstance(aid_val, str) or not _ASSET_ID_PROP_RE.fullmatch(aid_val):
                        raise ValueError("Invalid academicAsset assetId")
                if "revision" in props:
                    rev_val = props["revision"]
                    if isinstance(rev_val, bool) or not isinstance(rev_val, int) or rev_val < 1:
                        raise ValueError("academicAsset revision must be a positive integer")
                if "metadata" in props and props["metadata"] != "":
                    try:
                        meta_obj = json.loads(str(props["metadata"]))
                        if not isinstance(meta_obj, dict):
                            raise ValueError()
                    except (ValueError, TypeError):
                        raise ValueError("academicAsset metadata must be a JSON object") from None
            if block["type"] in {"heading", "toggleHeading"} and props.get("level", 1) not in {
                1,
                2,
                3,
                4,
                5,
                6,
            }:
                raise ValueError("Heading level must be between 1 and 6")
            if block["type"] == "learning":
                try:
                    data = json.loads(props.get("data", "{}"))
                    if not isinstance(data, dict):
                        raise ValueError()
                except (ValueError, TypeError):
                    raise ValueError("Learning data must be a JSON object") from None
                for name in (
                    "questions",
                    "cards",
                    "events",
                    "nodes",
                    "edges",
                    "workspace_items",
                    "artifacts",
                ):
                    if name in data and (
                        not isinstance(data[name], list)
                        or any(not isinstance(row, dict) for row in data[name])
                    ):
                        raise ValueError(f"Learning {name} must be a list of objects")
            if block["type"] in LEAF_BLOCK_TYPES:
                # Models often echo the kind as text content ("timeline"); a
                # block without inline content cannot hold it, and the editor
                # refuses the whole page if it is kept.
                block.pop("content", None)
            content = block.get("content", [])
            if block["type"] == "table":
                if not isinstance(content, dict) or not isinstance(content.get("rows"), list):
                    raise ValueError("Invalid table")
                for row in content["rows"]:
                    if not isinstance(row, dict) or not isinstance(row.get("cells"), list):
                        raise ValueError("Invalid table row")
                    for cell in row["cells"]:
                        inline(cell.get("content", []) if isinstance(cell, dict) else cell)
            elif block["type"] not in LEAF_BLOCK_TYPES:
                inline(content)
            if block["type"] == "noteColumns":
                columns = block.get("children", [])
                if (
                    not isinstance(columns, list)
                    or not 2 <= len(columns) <= 5
                    or any(c.get("type") != "noteColumn" for c in columns if isinstance(c, dict))
                ):
                    raise ValueError("Columns require between 2 and 5 column blocks")
            visit(block.get("children", []), depth + 1, block["type"])

    visit(blocks)
    return blocks


def inline_markdown(content: Any) -> str:
    if isinstance(content, str):
        return content
    if not isinstance(content, list):
        return ""
    result = []
    for item in content:
        if not isinstance(item, dict):
            continue
        text = (
            str(item.get("text", ""))
            if item.get("type") == "text"
            else inline_markdown(item.get("content"))
        )
        if item.get("type") in {"math", "inlineMath"}:
            text = "$" + str(item.get("props", {}).get("formula", "")) + "$"
        if item.get("type") == "pageLink":
            props = item.get("props", {})
            text = f"[{props.get('title', 'Page')}](/co-writer/{props.get('pageId', '')})"
        if item.get("type") == "noteDate":
            text = str(item.get("props", {}).get("date", ""))
        styles = item.get("styles") or {}
        for key, marker in (("code", "`"), ("bold", "**"), ("italic", "*"), ("strike", "~~")):
            if styles.get(key):
                text = marker + text + marker
        if item.get("type") == "link":
            text = f"[{text}]({item.get('href', '')})"
        result.append(text)
    return "".join(result)


def blocks_to_markdown(blocks: list[dict[str, Any]], depth: int = 0) -> str:
    parts = []
    for block in blocks:
        kind, props = block.get("type"), block.get("props") or {}
        text = inline_markdown(block.get("content"))
        if kind in {"heading", "toggleHeading"}:
            text = "#" * max(1, min(6, int(props.get("level", 1)))) + " " + text
        elif kind in ("bulletListItem", "numberedListItem", "checkListItem", "toggleListItem"):
            prefix = {
                "bulletListItem": "- ",
                "numberedListItem": "1. ",
                "toggleListItem": "- ",
                "checkListItem": "- [x] " if props.get("checked") else "- [ ] ",
            }[kind]
            text = prefix + text
        elif kind in {"quote", "callout"}:
            text = "\n".join("> " + line for line in text.splitlines())
        elif kind == "codeBlock":
            fence = "`" * max(3, max((len(m[0]) + 1 for m in re.finditer(r"`+", text)), default=3))
            text = f"{fence}{props.get('language', '')}\n{text}\n{fence}"
        elif kind in ("image", "video", "audio", "file"):
            text = f"{'!' if kind == 'image' else ''}[{props.get('caption') or props.get('name', kind)}]({props.get('url', '')})"
        elif kind == "academicAsset":
            asset_id = str(props.get("assetId") or "").strip()
            try:
                revision = int(props.get("revision") or 1)
            except (TypeError, ValueError):
                revision = 1
            caption = str(props.get("caption") or asset_id or "Figure").strip()
            raw_preview = props.get("previewUrl") or ""
            preview_url = (
                raw_preview
                if isinstance(raw_preview, str) and _is_safe_academic_preview_url(raw_preview)
                else ""
            )
            if asset_id:
                text = f"<!-- lucern-asset:{asset_id}@{revision} -->\n![{caption}]({preview_url})"
            else:
                text = f"![{caption}]({preview_url})"
        elif kind == "table":
            rows = (block.get("content") or {}).get("rows", [])
            lines = [
                "| "
                + " | ".join(
                    inline_markdown(c.get("content") if isinstance(c, dict) else c)
                    .replace("|", "\\|")
                    .replace("\n", "<br>")
                    for c in row.get("cells", [])
                )
                + " |"
                for row in rows
            ]
            if lines:
                lines.insert(1, "| " + " | ".join("---" for _ in rows[0].get("cells", [])) + " |")
            text = "\n".join(lines)
        elif kind == "webCard":
            text = f"[{props.get('title') or props.get('url', '')}]({props.get('url', '')})\n\n{props.get('description', '')}"
        elif kind == "htmlEmbed":
            source = str(props.get("source", ""))
            fence = "`" * max(
                3, max((len(m[0]) + 1 for m in re.finditer(r"`+", source)), default=3)
            )
            text = f"{fence}html\n{source}\n{fence}"
        elif kind == "taskView":
            text = "[Workspace tasks](/kanban)"
        elif kind == "tableOfContents":
            text = ""
        elif kind == "divider":
            text = "---"
        elif kind == "math":
            text = "$$\n" + str(props.get("formula", "")) + "\n$$"
        elif kind in ("learning", "clip"):
            text = str(props.get("markdown") or props.get("prompt") or props.get("title") or "")
            if kind == "learning":
                data = json.loads(props.get("data", "{}"))
                if props.get("kind") == "flashcards" and data.get("cards"):
                    text = "\n\n".join(
                        f"**{c.get('front', '')}**\n\n{c.get('back', '')}" for c in data["cards"]
                    )
                if props.get("kind") == "quiz" and data.get("questions"):
                    questions = []
                    for q in data["questions"]:
                        options = q.get("options") or {}
                        option_text = (
                            "\n".join(f"- {k}: {v}" for k, v in options.items())
                            if isinstance(options, dict)
                            else ""
                        )
                        questions.append(
                            f"{q.get('question', '')}\n\n{option_text}\n\nAnswer: {q.get('correct_answer', '')}\n\n{q.get('explanation', '')}"
                        )
                    text = "\n\n".join(questions)
                if props.get("kind") == "timeline" and data.get("events"):
                    text = "\n\n".join(
                        f"{e.get('date', '')} — {e.get('title', '')}\n{e.get('description', '')}"
                        for e in data["events"]
                    )
                for item in data.get("workspace_items", []) or data.get("artifacts", []):
                    if safe_link(item.get("url", "")) and item.get("url"):
                        text += f"\n\n[{item.get('filename') or item.get('title') or 'Media'}]({item['url']})"
            if props.get("sourceUrl"):
                text += f"\n\n[Source]({props['sourceUrl']})"
        if text:
            parts.append("\n".join("  " * depth + line for line in text.splitlines()))
        if block.get("children"):
            parts.append(
                blocks_to_markdown(
                    block["children"], depth if kind in {"noteColumns", "noteColumn"} else depth + 1
                )
            )
    return "\n\n".join(parts)


def walk_blocks(blocks):
    for block in blocks or []:
        yield block
        yield from walk_blocks(block.get("children", []))


def _strip_fenced_code_blocks(markdown_text: str) -> str:
    """Remove fenced code blocks (``` or ~~~) while keeping remaining lines."""
    lines = (markdown_text or "").replace("\r\n", "\n").replace("\r", "\n").split("\n")
    out: list[str] = []
    fence_char: str | None = None
    fence_len = 0
    for line in lines:
        stripped = line.strip()
        if fence_char is None:
            m_open = re.match(r"^(`{3,}|~{3,})", stripped)
            if m_open:
                token = m_open.group(1)
                if token[0] == "~" or "`" not in stripped[len(token) :]:
                    fence_char = token[0]
                    fence_len = len(token)
                    continue
            out.append(line)
        else:
            if re.match(rf"^{re.escape(fence_char)}{{{fence_len},}}\s*$", stripped):
                fence_char = None
                fence_len = 0
    return "\n".join(out)


def extract_academic_asset_refs(
    blocks: list[dict[str, Any]] | None = None,
    content: str = "",
) -> list[tuple[str, str, int]]:
    """Extract `(block_id, asset_id, pinned_revision)` refs from blocks and Markdown comments."""
    refs: list[tuple[str, str, int]] = []
    seen_pairs: set[tuple[str, str]] = set()
    seen_asset_ids: set[str] = set()

    for block in walk_blocks(blocks or []):
        if not isinstance(block, dict) or block.get("type") != "academicAsset":
            continue
        props = block.get("props") or {}
        asset_id = str(props.get("assetId") or "").strip()
        if not asset_id or not _ASSET_ID_PROP_RE.fullmatch(asset_id):
            continue
        try:
            rev = int(props.get("revision") or 1)
        except (TypeError, ValueError):
            rev = 1
        bid = str(block.get("id") or f"blk_{len(refs)}")
        pair = (bid, asset_id)
        if pair not in seen_pairs:
            seen_pairs.add(pair)
            seen_asset_ids.add(asset_id)
            refs.append((bid, asset_id, max(1, rev)))

    stripped_content = _strip_fenced_code_blocks(content or "")
    for idx, m in enumerate(_LUCERN_ASSET_COMMENT_SEARCH_RE.finditer(stripped_content)):
        asset_id = m.group(1)
        if blocks is not None and asset_id in seen_asset_ids:
            continue
        rev = int(m.group(2)) if m.group(2) else 1
        bid = f"md_asset_{idx}_{asset_id}"
        pair = (bid, asset_id)
        if pair not in seen_pairs:
            seen_pairs.add(pair)
            refs.append((bid, asset_id, max(1, rev)))

    return refs


def resolve_workspace_asset(asset_id: str) -> dict[str, Any] | None:
    """Resolve a legacy workspace asset reference (asset studio retired; returns None)."""
    del asset_id
    return None


def _safe_academic_preview_url(raw_url: str) -> str:
    if isinstance(raw_url, str) and _is_safe_academic_preview_url(raw_url):
        return raw_url
    return ""


def _split_pipe_row(line: str) -> list[str]:
    """Split a Markdown pipe-table row on unescaped `|` outside math (`$...$`, `\\(...\\)`) and inline code."""
    from deeptutor.utils.latex.scanner import scan_spans

    s = line.strip()
    if s.startswith("|"):
        s = s[1:]
    if s.endswith("|") and not s.endswith(r"\|"):
        s = s[:-1]

    protected: list[tuple[int, int]] = [
        (sp.start, sp.end) for sp in scan_spans(s) if sp.kind in {"math", "code"}
    ]

    def _in_protected(pos: int) -> bool:
        return any(a <= pos < b for a, b in protected)

    cells: list[str] = []
    start = 0
    i = 0
    n = len(s)
    while i < n:
        if s[i] == "\\":
            i += 2
            continue
        if s[i] == "|" and not _in_protected(i):
            cells.append(s[start:i].strip().replace(r"\|", "|"))
            start = i + 1
        i += 1
    cells.append(s[start:].strip().replace(r"\|", "|"))
    return cells


def _parse_inline_markdown(text: str) -> list[dict[str, Any]]:
    """Parse lightweight Markdown inline formatting into BlockNote inline content."""
    if not text:
        return []
    from deeptutor.utils.latex.scanner import plausible_math_body

    # Match inline code spans FIRST so `$` inside backticks never turns into inlineMath.
    pattern = re.compile(
        r"`([^`\n]+)`"
        r"|(?<!\\)\$\$([^$\n]+)\$\$"
        r"|(?<!\\)\\\(([^\n]+?)\\\)"
        r"|(?<![\\$])\$(?!\s)([^$\n]+?)(?<!\s)\$(?!\$)"
        r"|\[([^\]\n]+)\]\(([^)\s]+)\)"
        r"|\*\*([^\n]+?)\*\*"
        r"|~~([^\n]+?)~~"
        r"|(?<!\*)\*([^*\n]+?)\*(?!\*)"
    )
    out: list[dict[str, Any]] = []
    cursor = 0
    for m in pattern.finditer(text):
        if m.group(4) is not None:
            # Single-dollar candidate: guard currency pairs (`$5 and $10`, `$50 to $100`)
            inner = m.group(4)
            next_ch = text[m.end() : m.end() + 1]
            if (next_ch.isdigit() and not re.search(r"\\[A-Za-z]+|[\^_]", inner)) or not plausible_math_body(
                inner, tight=True
            ):
                continue
        if m.start() > cursor:
            out.append({"type": "text", "text": text[cursor : m.start()], "styles": {}})
        if m.group(1) is not None:
            out.append({"type": "text", "text": m.group(1), "styles": {"code": True}})
        elif m.group(2) is not None or m.group(3) is not None or m.group(4) is not None:
            formula = (m.group(2) if m.group(2) is not None else (m.group(3) if m.group(3) is not None else m.group(4))) or ""
            out.append({"type": "inlineMath", "props": {"formula": formula.strip()}})
        elif m.group(5) is not None:
            href = (m.group(6) or "").strip()
            if safe_link(href):
                out.append(
                    {
                        "type": "link",
                        "href": href,
                        "content": [{"type": "text", "text": m.group(5), "styles": {}}],
                    }
                )
            else:
                out.append({"type": "text", "text": m.group(5), "styles": {}})
        elif m.group(7) is not None:
            out.append({"type": "text", "text": m.group(7), "styles": {"bold": True}})
        elif m.group(8) is not None:
            out.append({"type": "text", "text": m.group(8), "styles": {"strike": True}})
        elif m.group(9) is not None:
            out.append({"type": "text", "text": m.group(9), "styles": {"italic": True}})
        cursor = m.end()
    if cursor < len(text):
        out.append({"type": "text", "text": text[cursor:], "styles": {}})
    return out


def markdown_to_blocks(
    markdown: str,
    *,
    asset_exists_fn: Callable[[str], bool] | None = None,
    resolve_asset_fn: Callable[[str], dict[str, Any] | None] | None = None,
) -> list[dict[str, Any]]:
    """Parse Markdown into validated BlockNote blocks with D6 academicAsset round-trip.

    When external Markdown contains ``<!-- lucern-asset:{id}@{rev} -->`` followed by
    ``![caption](url)``, if the asset exists in the active Workspace, it restores an
    active ``academicAsset`` block; if missing / from another Workspace, it gracefully
    degrades to a standard ``image`` block.
    """
    if resolve_asset_fn is None and asset_exists_fn is None:
        resolve_asset_fn = resolve_workspace_asset

    def _new_id() -> str:
        return uuid.uuid4().hex[:16]

    def _resolve_asset(asset_id: str, rev: int) -> dict[str, Any] | None:
        if asset_exists_fn is not None and not asset_exists_fn(asset_id):
            return None
        if resolve_asset_fn is not None:
            meta = resolve_asset_fn(asset_id)
            if meta is None:
                return None
            return dict(meta)
        return {"asset_id": asset_id, "revision": rev}

    lines = (markdown or "").replace("\r\n", "\n").replace("\r", "\n").split("\n")
    blocks: list[dict[str, Any]] = []
    idx = 0
    table_sep_re = re.compile(r"^\|?\s*:?-+:?\s*(\|\s*:?-+:?\s*)*\|?\s*$")

    while idx < len(lines):
        raw = lines[idx]
        stripped = raw.strip()
        if not stripped:
            idx += 1
            continue

        # D6: <!-- lucern-asset:{id}@{rev} --> followed by ![caption](url)
        m_asset = _LUCERN_ASSET_COMMENT_RE.match(stripped)
        if m_asset:
            asset_id = m_asset.group(1)
            rev = int(m_asset.group(2)) if m_asset.group(2) else 1
            caption = ""
            img_url = ""
            look = idx + 1
            if look < len(lines) and not lines[look].strip():
                look += 1
            if look < len(lines):
                m_img = _MD_IMAGE_ALLOW_EMPTY_RE.match(lines[look].strip())
                if m_img:
                    caption = m_img.group(1).strip()
                    img_url = m_img.group(2).strip()
                    idx = look + 1
                else:
                    idx += 1
            else:
                idx += 1

            resolved = _resolve_asset(asset_id, rev)
            if resolved is not None:
                meta_dict: dict[str, Any] = {}
                mat_id = resolved.get("materialId") or resolved.get("material_id") or ""
                if mat_id:
                    meta_dict["materialId"] = str(mat_id)
                if resolved.get("sourceLocator"):
                    meta_dict["sourceLocator"] = resolved["sourceLocator"]
                if resolved.get("integrityMode"):
                    meta_dict["integrityMode"] = resolved["integrityMode"]
                candidate_preview = _safe_academic_preview_url(img_url) or _safe_academic_preview_url(
                    str(resolved.get("previewUrl") or resolved.get("preview_url") or "")
                )
                blocks.append(
                    {
                        "id": _new_id(),
                        "type": "academicAsset",
                        "props": {
                            "assetId": asset_id,
                            "revision": max(1, rev),
                            "kind": str(resolved.get("kind") or "schematic"),
                            "stylePreset": str(
                                resolved.get("stylePreset")
                                or resolved.get("style_preset")
                                or "nature_double"
                            ),
                            "caption": caption or str(resolved.get("caption") or resolved.get("title") or asset_id),
                            "previewUrl": candidate_preview,
                            "metadata": json.dumps(meta_dict, ensure_ascii=False),
                        },
                        "children": [],
                    }
                )
            else:
                fallback_url = img_url if safe_link(img_url) else ""
                blocks.append(
                    {
                        "id": _new_id(),
                        "type": "image",
                        "props": {
                            "url": fallback_url,
                            "caption": caption or asset_id,
                        },
                        "children": [],
                    }
                )
            continue

        # Block math $$...$$, \[...\], or bare \begin{align|equation|gather|multline|flalign|eqnarray}
        m_single_math = re.match(r"^(?:\$\$(.+?)\$\$|\\\[(.+?)\\\])$", stripped)
        if m_single_math:
            formula = (m_single_math.group(1) or m_single_math.group(2) or "").strip()
            blocks.append(
                {
                    "id": _new_id(),
                    "type": "math",
                    "props": {"formula": formula},
                    "children": [],
                }
            )
            idx += 1
            continue
        if stripped.startswith("$$") and not stripped[2:].endswith("$$"):
            first_tail = stripped[2:].strip()
            end = idx + 1
            while end < len(lines) and not lines[end].strip().endswith("$$"):
                end += 1
            if end < len(lines):
                body_lines = ([first_tail] if first_tail else []) + lines[idx + 1 : end]
                last_head = lines[end].strip()[:-2].strip()
                if last_head:
                    body_lines.append(last_head)
                blocks.append(
                    {
                        "id": _new_id(),
                        "type": "math",
                        "props": {"formula": "\n".join(body_lines).strip()},
                        "children": [],
                    }
                )
                idx = end + 1
                continue
        if stripped.startswith(r"\[") and not stripped[2:].endswith(r"\]"):
            first_tail = stripped[2:].strip()
            end = idx + 1
            while end < len(lines) and not lines[end].strip().endswith(r"\]"):
                end += 1
            if end < len(lines):
                body_lines = ([first_tail] if first_tail else []) + lines[idx + 1 : end]
                last_head = lines[end].strip()[:-2].strip()
                if last_head:
                    body_lines.append(last_head)
                blocks.append(
                    {
                        "id": _new_id(),
                        "type": "math",
                        "props": {"formula": "\n".join(body_lines).strip()},
                        "children": [],
                    }
                )
                idx = end + 1
                continue
        m_env_open = re.match(
            r"^\\begin\{((?:alignedat|alignat|align|equation|gather|multline|flalign|eqnarray)\*?)\}",
            stripped,
        )
        if m_env_open:
            env_name = m_env_open.group(1)
            close_tok = rf"\end{{{env_name}}}"
            if close_tok in stripped:
                blocks.append(
                    {
                        "id": _new_id(),
                        "type": "math",
                        "props": {"formula": stripped},
                        "children": [],
                    }
                )
                idx += 1
                continue
            end = idx + 1
            while end < len(lines) and close_tok not in lines[end]:
                end += 1
            if end < len(lines):
                blocks.append(
                    {
                        "id": _new_id(),
                        "type": "math",
                        "props": {"formula": "\n".join(lines[idx : end + 1]).strip()},
                        "children": [],
                    }
                )
                idx = end + 1
                continue

        # Fenced code block
        m_fence = re.match(r"^(`{3,}|~{3,})(\S*)\s*$", stripped)
        if m_fence:
            fence_char = m_fence.group(1)[0]
            fence_len = len(m_fence.group(1))
            lang = m_fence.group(2)
            end = idx + 1
            close_re = re.compile(rf"^\s*{re.escape(fence_char)}{{{fence_len},}}\s*$")
            while end < len(lines) and not close_re.match(lines[end]):
                end += 1
            code_body = "\n".join(lines[idx + 1 : end])
            blocks.append(
                {
                    "id": _new_id(),
                    "type": "codeBlock",
                    "props": {"language": lang},
                    "content": [{"type": "text", "text": code_body, "styles": {}}],
                    "children": [],
                }
            )
            idx = end + 1 if end < len(lines) else end
            continue

        # Pipe table
        if stripped.startswith("|") and idx + 1 < len(lines) and table_sep_re.match(lines[idx + 1].strip()):
            raw_rows: list[list[str]] = [_split_pipe_row(stripped)]
            idx += 2
            while idx < len(lines) and lines[idx].strip().startswith("|"):
                raw_rows.append(_split_pipe_row(lines[idx]))
                idx += 1
            table_rows = [
                {
                    "cells": [
                        {"content": _parse_inline_markdown(cell)}
                        for cell in row
                    ]
                }
                for row in raw_rows
            ]
            blocks.append(
                {
                    "id": _new_id(),
                    "type": "table",
                    "props": {},
                    "content": {"type": "tableContent", "rows": table_rows},
                    "children": [],
                }
            )
            continue

        # Heading
        m_head = re.match(r"^(#{1,6})\s+(.+)$", stripped)
        if m_head:
            blocks.append(
                {
                    "id": _new_id(),
                    "type": "heading",
                    "props": {"level": len(m_head.group(1))},
                    "content": _parse_inline_markdown(m_head.group(2).strip()),
                    "children": [],
                }
            )
            idx += 1
            continue

        # Divider
        if re.match(r"^([-*_])\1{2,}$", stripped):
            blocks.append({"id": _new_id(), "type": "divider", "props": {}, "children": []})
            idx += 1
            continue

        # Standalone image
        m_img = _MD_IMAGE_ALLOW_EMPTY_RE.match(stripped)
        if m_img:
            img_cap = m_img.group(1).strip()
            img_u = m_img.group(2).strip()
            blocks.append(
                {
                    "id": _new_id(),
                    "type": "image",
                    "props": {
                        "url": img_u if safe_link(img_u) else "",
                        "caption": img_cap,
                    },
                    "children": [],
                }
            )
            idx += 1
            continue

        # Quote
        if stripped.startswith(">"):
            q_lines = []
            while idx < len(lines) and lines[idx].strip().startswith(">"):
                q_lines.append(lines[idx].strip()[1:].lstrip())
                idx += 1
            blocks.append(
                {
                    "id": _new_id(),
                    "type": "quote",
                    "props": {},
                    "content": _parse_inline_markdown("\n".join(q_lines)),
                    "children": [],
                }
            )
            continue

        # Check / bullet / numbered list item
        m_chk = re.match(r"^[-*+]\s+\[([ xX])\]\s+(.*)$", stripped)
        if m_chk:
            blocks.append(
                {
                    "id": _new_id(),
                    "type": "checkListItem",
                    "props": {"checked": m_chk.group(1).lower() == "x"},
                    "content": _parse_inline_markdown(m_chk.group(2).strip()),
                    "children": [],
                }
            )
            idx += 1
            continue

        m_ul = re.match(r"^[-*+]\s+(.*)$", stripped)
        if m_ul:
            blocks.append(
                {
                    "id": _new_id(),
                    "type": "bulletListItem",
                    "props": {},
                    "content": _parse_inline_markdown(m_ul.group(1).strip()),
                    "children": [],
                }
            )
            idx += 1
            continue

        m_ol = re.match(r"^\d+[.)]\s+(.*)$", stripped)
        if m_ol:
            blocks.append(
                {
                    "id": _new_id(),
                    "type": "numberedListItem",
                    "props": {},
                    "content": _parse_inline_markdown(m_ol.group(1).strip()),
                    "children": [],
                }
            )
            idx += 1
            continue

        # Paragraph (collect contiguous prose lines until blank or structural marker)
        para_lines = [stripped]
        idx += 1
        while idx < len(lines):
            nxt = lines[idx].strip()
            if (
                not nxt
                or _LUCERN_ASSET_COMMENT_RE.match(nxt)
                or nxt.startswith(("#", ">", "|", "```", "~~~", "$$"))
                or re.match(r"^([-*+]|\d+[.)])\s+", nxt)
                or _MD_IMAGE_ALLOW_EMPTY_RE.match(nxt)
                or re.match(r"^([-*_])\1{2,}$", nxt)
            ):
                break
            para_lines.append(nxt)
            idx += 1
        blocks.append(
            {
                "id": _new_id(),
                "type": "paragraph",
                "props": {},
                "content": _parse_inline_markdown(" ".join(para_lines)),
                "children": [],
            }
        )

    return blocks


def import_markdown_blocks(
    markdown: str,
    *,
    asset_exists_fn: Callable[[str], bool] | None = None,
    resolve_asset_fn: Callable[[str], dict[str, Any] | None] | None = None,
) -> list[dict[str, Any]]:
    """D6 import helper: parse external Markdown and validate resulting BlockNote blocks."""
    blocks = markdown_to_blocks(
        markdown,
        asset_exists_fn=asset_exists_fn,
        resolve_asset_fn=resolve_asset_fn,
    )
    return validate_blocks(blocks)
