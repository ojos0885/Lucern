"""Select TeX packages used by the document's actual math islands."""

import re

from .scanner import extract_math_islands


def to_overleaf_preamble(markdown):
    math = " ".join(span.body for span in extract_math_islands(markdown))
    packages = {
        "mhchem": r"\\(?:ce|pu)\b",
        "physics": r"\\(?:dv|pdv|qty|braket|bra|ket|comm|anticomm|eval|abs|norm)\b",
        "bm": r"\\bm\b",
        "upgreek": r"\\up(?:alpha|beta|gamma|delta|mu|pi|theta|phi|omega)\b",
        "gensymb": r"\\(?:degree|celsius|ohm|perthousand)\b",
        "cancel": r"\\(?:cancel|bcancel|xcancel)\b",
    }
    return "".join(
        r"\usepackage" + ("[version=4]" if pkg == "mhchem" else "") + "{" + pkg + "}\n"
        for pkg, pattern in packages.items()
        if re.search(pattern, math)
    )
