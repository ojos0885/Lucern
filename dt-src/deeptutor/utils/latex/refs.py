"""Resolve document equation labels and references outside code spans."""

import re

from .scanner import scan_spans

_LABEL = re.compile(r"\\label\{([^{}]+)\}")
_TAG = re.compile(r"\\tag\*?\{([^{}]+)\}")
_REF = re.compile(r"\\(eqref|ref)\{([^{}]+)\}")


def equation_anchor_id(label: str) -> str:
    slug = re.sub(r"[^a-z0-9_-]+", "-", label.strip().lower()).strip("-")
    return "dt-eq-" + (slug or "eq")


def resolve_equation_refs(markdown: str) -> str:
    numbers = {}
    next_number = 1
    pieces = []
    for span in scan_spans(markdown):
        raw = markdown[span.start : span.end]
        if span.kind == "math" and span.display and (label := _LABEL.search(raw)):
            key = label[1].strip()
            tag = _TAG.search(raw)
            number = numbers.get(key) or (tag[1].strip() if tag else str(next_number))
            if key not in numbers and not tag:
                next_number += 1
            numbers.setdefault(key, number)
            if not tag:
                raw = raw[: label.end()] + r"\tag{" + number + "}" + raw[label.end() :]
            if raw.startswith(r"\begin{"):
                raw = "$$\n" + raw + "\n$$"
        pieces.append((span.kind, raw))

    def reference(match):
        key = match[2].strip()
        if key not in numbers:
            return match[0]
        label = numbers[key]
        if match[1] == "eqref":
            label = "(" + label + ")"
        return "[" + label + "](#" + equation_anchor_id(key) + ")"

    return "".join(_REF.sub(reference, raw) if kind == "prose" else raw for kind, raw in pieces)
