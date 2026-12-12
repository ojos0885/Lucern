"""Generate offline MathML for printed worksheets and inline local KaTeX fonts when available."""

import base64
from functools import lru_cache
from html import escape
from pathlib import Path

from .mathml import to_mathml
from .scanner import scan_spans

_PRESENTATION_TAGS = frozenset(
    "math mrow mi mn mo ms mtext mspace mfrac msqrt mroot msub msup msubsup "
    "munder mover munderover mmultiscripts mprescripts none mtable mtr mtd "
    "mlabeledtr mstyle mpadded mphantom menclose mfenced".split()
)


def printable_math(text, *, failures: set[str] | None = None):
    """Keep a failed island printable, including its original delimiters."""
    source = str(text or "")
    parts = []
    for span in scan_spans(source):
        if span.kind != "math":
            parts.append(escape(span.body))
            continue
        try:
            from xml.etree import ElementTree as et

            from defusedxml.ElementTree import fromstring

            node = fromstring(to_mathml(span.body, display=span.display))
            if node.tag.rsplit("}", 1)[-1] != "math":
                raise ValueError("Expected MathML")
            for child in node.iter():
                name = child.tag.rsplit("}", 1)[-1]
                if name not in _PRESENTATION_TAGS:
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
        except Exception as exc:
            # Both optional parsers and converters raise their own exception classes.
            if failures is not None:
                failures.add("dependency" if isinstance(exc, ImportError) else "formula")
            original = escape(source[span.start : span.end])
            parts.append(f'<code class="math-fallback">{original}</code>')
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
