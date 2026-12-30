"""Authored Kit labels for school science templates that share the Kit v2 shell.

The registry sets the document language *after* the builder returns. Attach each
label to its own node and choose dynamic phrases before the first draw. Neither
the shared translator nor the control values are changed.
"""

from __future__ import annotations

from collections.abc import Callable
from functools import cache, wraps
from html import unescape
import json
from pathlib import Path
import re
from typing import Any

_Builder = Callable[[dict[str, Any]], str]
_ROOT = Path(__file__).resolve().parents[2] / "subjects"
_SUBJECTS = {"jchem": "j_chem", "chem": "h_chem", "bio": "h_bio"}
_LITERAL = re.compile(r"""'(?:\\.|[^'\\\n])*'|"(?:\\.|[^"\\\n])*"|\x60(?:\\.|[^\\\x60])*\x60""")
_ARIA = re.compile(r'\baria-label="([^"]*)"')
_PUNCTUATION = str.maketrans(
    {"，": ", ", "、": ", ", "。": ".", "：": " ", "（": " (", "）": ")", "；": ". "}
)


@cache
def _book(subject: str) -> dict[str, Any]:
    path = _ROOT / subject / "kit_en.json"
    return json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {}


def _js(value: Any) -> str:
    # Script literals are data, including text with a less-than sign.
    return json.dumps(value, ensure_ascii=False, separators=(",", ":")).replace("<", "\\u003c")


def _headers(markup: str, params: dict[str, Any], subject: str, words: dict[str, str]) -> list[str]:
    heads = [
        re.search(r"<h1>([^<]*)</h1>", markup),
        re.search(r'<p class="kit-sub">([^<]*)</p>', markup),
        re.search(r"<svg\b[^>]*>\s*<title>([^<]*)</title>", markup),
    ]
    labels = [words.get(unescape(m[1]), "") if m else "" for m in heads]
    for key, index in (("title_zh", 0), ("subtitle_zh", 1)):
        value = params.get(key)
        if not isinstance(value, str) or not value.strip():
            continue
        phrase = value.strip()
        # Preserve arbitrary caller captions already handled by the Kit shell.
        labels[index] = ""
        if index == 0:
            labels[2] = ""
        # Both chemistry courses can open each other's experiments.
        courses = ("j_chem", "h_chem") if subject != "h_bio" else (subject,)
        for course in courses:
            text = _book(course).get("captions", {}).get(phrase)
            if text:
                labels[index] = text
                if index == 0:
                    labels[2] = text
                break
    return labels


def _phrase(value: str, words: dict[str, str]) -> str | None:
    if value in words:
        return words[value]
    # Literal formula lists, masses and units can carry Chinese punctuation
    # even when they contain no words, for example Ag、Cu.
    if not re.search(r"[\u3400-\u9fff]", value):
        latin = value.translate(_PUNCTUATION)
        if latin != value:
            return latin
    if "转移电子数" not in words:
        return None
    # Redox labels can contain a user-supplied equation, element or count.
    for lead in ("原子守恒，两侧净电荷均为 ", "不守恒，"):
        if value.startswith(lead):
            tail = value[len(lead) :].replace("电荷", "Charge").replace("，", ", ")
            return words[lead] + tail
    count = re.fullmatch(
        r"按所写系数转移 (\d+) 个电子。得、失电子数相等，计算转移总数时只计一侧。", value
    )
    if count:
        return words["转移电子数"].replace("{n}", count[1])
    kind = re.fullmatch(r"([A-Z][a-z]?) (元素发生归中|元素发生歧化|有多组价态变化)", value)
    if kind:
        return kind[1] + " " + words[kind[2]]
    return None


def _static(body: str, words: dict[str, str]) -> tuple[str, list[str]]:
    # Keep prose such as "Black solid" out of SVG presentation attributes.
    labels: dict[str, int] = {}

    def mark(tag: str, attribute: str, text: str) -> str:
        index = labels.setdefault(text, len(labels))
        marker = "" if "data-sci-copy=" in tag else ' data-sci-copy="1"'
        return tag[:-1] + marker + f' {attribute}="{index}">'

    # Handle mixed-content labels without replacing the slider, subscript,
    # figure number or other nested node. All inputs here are escaped by _doc.
    pieces = re.split(r"(<[^>]+>)", body)
    svg = False
    for i in range(1, len(pieces), 2):
        tag = pieces[i]
        if tag.startswith("<svg "):
            svg = True
        if tag == "</svg>":
            svg = False
        aria = _ARIA.search(tag)
        if aria and (phrase := words.get(unescape(aria[1]))):
            pieces[i] = mark(tag, "data-sci-aria", phrase)
        raw = pieces[i + 1]
        key = unescape(raw.strip())
        if not key or tag == "<title>":
            continue
        phrase = _phrase(key, words)
        if phrase is None:
            continue
        start = re.match(r"<(\w+)\b", tag)
        if start and i + 2 < len(pieces) and pieces[i + 2] == f"</{start[1]}>":
            pieces[i] = mark(pieces[i], "data-sci-label", phrase)
        else:
            child = "tspan" if svg else "span"
            opening = mark(f"<{child}>", "data-sci-label", phrase)
            pieces[i + 1] = raw.replace(raw.strip(), opening + raw.strip() + f"</{child}>")
    return "".join(pieces), list(labels)


_APPLY = """
if (scienceEnglish) {
  document.querySelectorAll('[data-sci-copy="1"]').forEach(function(node){
    const label=node.getAttribute('data-sci-label'), aria=node.getAttribute('data-sci-aria');
    if(label!==null) node.textContent=labels[label];
    if(aria!==null) node.setAttribute('aria-label',labels[aria]);
  });
  const titles=document.querySelectorAll('title');
  const nodes=[document.querySelector('h1'),document.querySelector('.kit-sub'),titles[1],titles[0]];
  [heads[0],heads[1],heads[2],heads[0]].forEach(function(label,i){
    if(label && nodes[i]) nodes[i].textContent=label;
  });
}
"""


def _translated_data(value: Any, words: dict[str, str]) -> Any:
    if isinstance(value, list):
        return [_translated_data(x, words) for x in value]
    if isinstance(value, dict):
        return {k: _translated_data(x, words) for k, x in value.items()}
    if isinstance(value, str):
        text = _phrase(value, words)
        if text is not None:
            return text
    return value


def _script(js: str, words: dict[str, str], heads: list[str], labels: list[str]) -> str:
    def replace(m: re.Match[str]) -> str:
        value = m[0][1:-1]
        text = _phrase(value, words)
        if js.endswith("JSON.parse(", 0, m.start()) and m[0].startswith('"'):
            data = json.loads(json.loads(m[0]))
            text = _js(_translated_data(data, words))
        if text is None:
            return m[0]
        return "(scienceEnglish?" + _js(text) + ":" + m[0] + ")"

    return (
        "(function(){const scienceEnglish=document.documentElement.getAttribute('lang')==='en';"
        + "const heads="
        + _js(heads)
        + ",labels="
        + _js(labels)
        + ";"
        + _APPLY
        + _LITERAL.sub(replace, js)
        + "\n})();"
    )


def localized_document(
    html: str, params: dict[str, Any], subject: str, words: dict[str, str]
) -> str:
    """Attach labels to either a simulation or its topic-specific concept card."""
    if not words:
        return html
    if "</header>" not in html or "<script>" not in html:
        raise ValueError(f"Missing Kit shell for {subject}")
    lead, _, content = html.partition("</header>")
    body, _, scripts = content.partition("<script>")
    primary, _, bridge = scripts.partition("</script>")
    heads = _headers(html, params, subject, words)
    body, labels = _static(body, words)
    return (
        lead
        + "</header>"
        + body
        + "<script>"
        + _script(primary, words, heads, labels)
        + "</script>"
        + bridge
    )


def bilingual(template_id: str) -> Callable[[_Builder], _Builder]:
    subject = _SUBJECTS[template_id.partition("_")[0]]

    def attach(build: _Builder) -> _Builder:
        @wraps(build)
        def localized(params: dict[str, Any]) -> str:
            html = build(params)
            if 'id="bc-point"' in html:
                # Concept cards use topic-specific labels instead of model controls.
                return html
            words = _book(subject).get("templates", {}).get(template_id)
            return localized_document(html, params, subject, words or {})

        return localized

    return attach
