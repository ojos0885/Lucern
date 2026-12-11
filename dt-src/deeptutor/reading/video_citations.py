"""Preserve the exact timed evidence read in a video turn when saving its article."""

import re
from urllib.parse import quote, urlencode

_TIME = r"(?:\d{1,2}:)?[0-5]?\d:[0-5]\d"
_CLOCK = re.compile(rf"(?<![!\[])\[({_TIME}(?:\s*[,，、;–—\-]\s*{_TIME})*)\](?!\()")
_SKIP = re.compile(
    r"(?ms)^ *(\x60{3,}|~{3,})[^\n]*\n.*?^ *\1[^\n]*$|(\x60+)[^\n]*?\2|\[[^\]\n]*\]\([^\n)]*\)"
)
_ID = re.compile(r"^[\w-]{1,160}$", re.ASCII)


def source_path(workspace, session, material, revision, scope):
    if not all(isinstance(value, str) and _ID.fullmatch(value) for value in (workspace, material)):
        return ""
    path = "/learning/reading/" + quote(workspace, safe="")
    if session and _ID.fullmatch(session):
        path += "/sessions/" + quote(session, safe="")
    return (
        path + "?" + urlencode({"material": material, "rev": revision, "dt_workspace": scope or ""})
    )


def link_article(content, evidence):
    if not isinstance(evidence, dict) or not evidence.get("path") or not evidence.get("times"):
        return content
    path, times = evidence["path"], evidence["times"]

    def replace(match):
        tokens = re.split(r"([,，、;–—\-]\s*)", match[1])
        changed = False
        for i in range(0, len(tokens), 2):
            clock = tokens[i].strip()
            seconds = 0
            for value in clock.split(":"):
                seconds = seconds * 60 + int(value)
            locator = times.get(str(seconds))
            if locator:
                tokens[i] = f"[{clock}]({path}&at={seconds}&cue={locator})"
                changed = True
            else:
                tokens[i] = f"[{clock}]"
        return "".join(tokens) if changed else match[0]

    chunks = []
    offset = 0
    for match in _SKIP.finditer(content):
        token = match[0]
        internal = re.fullmatch(rf"\[({_TIME})\]\(/learning/reading/[^)\n]*\)", token)
        if internal and not _verified_link(match, evidence):
            token = "[" + internal[1] + "]"
        chunks.extend((_CLOCK.sub(replace, content[offset : match.start()]), token))
        offset = match.end()
    chunks.append(_CLOCK.sub(replace, content[offset:]))
    return "".join(chunks)


def _verified_link(match, evidence):
    link = re.fullmatch(rf"\[({_TIME})\]\(([^)\n]+)\)", match[0])
    if not link:
        return None
    seconds = 0
    for part in link[1].split(":"):
        seconds = seconds * 60 + int(part)
    locator = evidence["times"].get(str(seconds))
    if locator and link[2] == f"{evidence['path']}&at={seconds}&cue={locator}":
        return seconds, locator
    return None


def cited_times(content, evidence):
    """Return only visible, exact timestamp links from the verified transcript."""
    if not evidence.get("path"):
        return []
    found = {}
    for match in _SKIP.finditer(content):
        identity = _verified_link(match, evidence)
        if identity:
            found[identity] = None
    return list(found)
