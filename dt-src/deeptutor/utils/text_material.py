"""Text shared by document extraction and time-aligned video captions."""

import re
from typing import Any

WEBVTT_TIMING_RE = re.compile(
    r"^\s*(?P<start>\d{2}:\d{2}(?::\d{2})?[.,]\d{3})\s+-->\s+"
    r"(?P<end>\d{2}:\d{2}(?::\d{2})?[.,]\d{3})(?:[ \t]+.*)?$"
)


_VTT_BLOCK = re.compile(r"^(?:NOTE(?:[ \t].*)?|STYLE|REGION)$")
_VTT_MARKUP = re.compile(
    r"</?(?:b|i|u|ruby|rt|c|v|lang)(?:\.[^\s.<>]+)*>"
    r"|<(?:v|lang)(?:\.[^\s.<>]+)*[ \t]+[^<>\r\n]+>"
    r"|</?font>|<font(?:[ \t]+(?:color|face|size)\s*=\s*(?:\"[^\"<>]*\"|'[^'<>]*'|[^\s<>]+))+>"
    r"|<\d{2}:\d{2}(?::\d{2})?[.,]\d{3}>",
    re.IGNORECASE,
)


def parse_webvtt(text: str) -> list[dict[str, Any]]:
    """Parse Invidious WebVTT while tolerating malformed leading blanks.

    Some caption endpoints insert a whitespace-only line between a cue timing
    line and its payload. Treat those as leading padding, then collect all
    consecutive payload lines until the next blank separator or timing line.
    """
    lines = text.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    result: list[dict[str, Any]] = []
    index = 0
    while index < len(lines):
        if _VTT_BLOCK.fullmatch(lines[index].strip()):
            index += 1
            while index < len(lines) and lines[index].strip():
                index += 1
            continue
        match = WEBVTT_TIMING_RE.match(lines[index])
        if match is None:
            index += 1
            continue

        index += 1
        body_lines: list[str] = []
        while index < len(lines):
            line = lines[index]
            if WEBVTT_TIMING_RE.match(line):
                break
            if not line.strip():
                index += 1
                if body_lines:
                    break
                continue
            body_lines.append(line)
            index += 1

        # Entity decoding belongs to normalize_cues. Parsing and normalizing
        # the same source must not turn nested &amp;lt; into a literal tag.
        body = re.sub(
            r"\s+",
            " ",
            _VTT_MARKUP.sub("", "\n".join(body_lines)),
        ).strip()
        if body:
            result.append(
                {
                    "start": _vtt_time(match.group("start")),
                    "end": _vtt_time(match.group("end")),
                    "text": body,
                }
            )
    return result


def _vtt_time(value: str) -> float:
    parts = value.replace(",", ".").split(":")
    if len(parts) == 2:
        return int(parts[0]) * 60 + float(parts[1])
    return int(parts[0]) * 3600 + int(parts[1]) * 60 + float(parts[2])


_FRONTMATTER_END = re.compile(r"^(?:---|\.\.\.)[ \t]*$")
_YAML_KEY = re.compile(r"^[A-Za-z0-9_.-]+[ \t]*:")
_MD_FENCE = re.compile(r"^ {0,3}(\x60{3,}|~{3,})([^\n]*)$")
_HIDDEN_LINK = re.compile(r"^ {0,3}\[[^\]\n]+\]:[ \t]*(?:#|<>)[ \t]+")
_REF_LINK_DEF = re.compile(r"^ {0,3}\[([^\]\n]+)\]:[ \t]*(\S+)(?:[ \t]+.*)?$")
_INLINE_RUN = re.compile(r"\x60+")
_COMMENT_TOKEN = re.compile(r"<!--|-->|\x60+")


def _skip_frontmatter(lines: list[str]) -> int:
    if not lines or lines[0].lstrip("\ufeff").rstrip(" \t\n") != "---":
        return 0
    entries = []
    for index, line in enumerate(lines[1:], start=1):
        content = line.rstrip("\n")
        if _FRONTMATTER_END.fullmatch(content):
            keys = [row for row in entries if not row[0].isspace() and not row.startswith("#")]
            if (
                keys
                and any(_YAML_KEY.match(row) for row in keys)
                and all(_YAML_KEY.match(row) or row.startswith("- ") for row in keys)
            ):
                return index + 1
            return 0
        if content.strip():
            if not entries and re.match(r"^ {0,3}#{1,6}\s", content):
                return 0
            entries.append(content)
    return 0


def clean_markdown(text: str) -> str:
    """Read visible Markdown while preserving fenced, indented and inline source examples."""
    lines = text.replace("\r\n", "\n").replace("\r", "\n").splitlines(keepends=True)
    lines = lines[_skip_frontmatter(lines) :]
    # Pair exact-length backtick runs within each paragraph once. A search from
    # each unmatched opener would revisit long malformed paragraphs repeatedly.
    next_run: dict[tuple[int, int], tuple[int, int]] = {}
    following: dict[int, tuple[int, int]] = {}
    for row in range(len(lines) - 1, -1, -1):
        line = lines[row]
        if not line.strip() or _MD_FENCE.match(line.rstrip("\n")):
            following.clear()
            continue
        for match in reversed(list(_INLINE_RUN.finditer(line))):
            length = match.end() - match.start()
            if length in following:
                next_run[(row, match.start())] = following[length]
            following[length] = (row, match.start())

    # B9: Pre-scan reference link usages outside link-definition lines so unreferenced
    # hidden Markdown link definitions (e.g. `[unused]: https://... "hidden prompt"`) are dropped.
    non_def_blob = "\n".join(
        ln for ln in lines if not _REF_LINK_DEF.match(ln.rstrip("\n"))
    ).casefold()

    depth = 0
    fence = ""
    code_end: tuple[int, int] | None = None
    output: list[str] = []
    for row, line in enumerate(lines):
        if not depth and not code_end:
            boundary = _MD_FENCE.match(line.rstrip("\n"))
            if boundary and fence and boundary[1].startswith(fence) and not boundary[2].strip():
                fence = ""
                output.append(line)
                continue
            if not fence and boundary and (boundary[1][0] != "\x60" or "\x60" not in boundary[2]):
                fence = boundary[1]
            if fence or line.startswith(("    ", "\t")):
                output.append(line)
                continue
            if _HIDDEN_LINK.match(line):
                continue
            ref_def = _REF_LINK_DEF.match(line.rstrip("\n"))
            if ref_def is not None:
                label = ref_def.group(1).strip().casefold()
                if f"[{label}]" not in non_def_blob:
                    continue
        pos = 0
        for token in _COMMENT_TOKEN.finditer(line):
            if not depth:
                output.append(line[pos : token.start()])
            pos = token.end()
            value = token[0]
            if code_end:
                output.append(value)
                if (row, token.start()) == code_end:
                    code_end = None
            elif value == "<!--":
                depth += 1
            elif depth:
                if value == "-->":
                    depth -= 1
            else:
                output.append(value)
                if value[0] == "\x60":
                    code_end = next_run.get((row, token.start()))
        if not depth:
            output.append(line[pos:])
        elif line.endswith("\n"):
            output.append("\n")
    return "".join(output)
