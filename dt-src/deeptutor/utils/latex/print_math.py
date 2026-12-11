"""Generate offline MathML for printed worksheets and inline local KaTeX fonts when available."""

import base64
from functools import lru_cache
from html import escape
from pathlib import Path

from .mathml import to_mathml
from .scanner import scan_spans


def printable_math(text):
    from defusedxml.ElementTree import fromstring

    parts = []
    for span in scan_spans(str(text or "")):
        if span.kind != "math":
            parts.append(escape(span.body))
            continue
        raw = span.body
        try:
            mathml = to_mathml(raw, display=span.display)
            node = fromstring(mathml)
            # Emit only trusted presentation tags with typography attributes.
            from xml.etree import ElementTree as et

            for child in node.iter():
                name = child.tag.rsplit("}", 1)[-1]
                if name in {"annotation-xml", "mglyph"} or not name.startswith("m"):
                    raise ValueError("Unrecognized printable math element")
                child.tag = name
                child.attrib = {
                    k: v
                    for k, v in child.attrib.items()
                    if k
                    in {
                        "display",
                        "mathvariant",
                        "linethickness",
                        "accent",
                        "fence",
                        "stretchy",
                        "columnalign",
                        "rowalign",
                        "notation",
                        "open",
                        "close",
                        "separators",
                        "height",
                        "width",
                        "depth",
                        "mathsize",
                    }
                }
            node.set("xmlns", "http://www.w3.org/1998/Math/MathML")
            parts.append(et.tostring(node, encoding="unicode"))
        except (ValueError, TypeError, IndexError, RuntimeError):
            parts.append(escape(span.body))
    return "".join(parts)


@lru_cache(maxsize=1)
def local_math_styles():
    path = (
        Path(__file__).resolve().parents[3]
        / "web"
        / "node_modules"
        / "katex"
        / "dist"
        / "fonts"
        / "KaTeX_Main-Regular.woff2"
    )
    if not path.is_file():
        return "<style>math{font-family:math;}</style>"
    font = base64.b64encode(path.read_bytes()).decode("ascii")
    return (
        "<style>@font-face{font-family:KaTeX_Main;src:url(data:font/woff2;base64,"
        + font
        + ") format('woff2')}math{font-family:math,KaTeX_Main;}</style>"
    )
