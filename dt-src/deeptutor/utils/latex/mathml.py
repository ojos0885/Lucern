"""Convert the shared academic dialect to well-formed presentation MathML."""

import re

from .macros import expand_macros
from .mhchem import expand_mhchem


def to_mathml(tex, *, display=False):
    from latex2mathml.converter import convert

    expanded = expand_mhchem(expand_macros(tex))
    # The converter otherwise drops the upright style of single chemical symbols.
    expanded = re.sub(
        r"\\mathrm\{([A-Za-z0-9 ]+)\}", lambda match: r"\text{" + match[1] + "}", expanded
    )

    # latex2mathml's aligned path emits a literal ampersand in <mi>; its native
    # array parser preserves row and alignment markers as proper MathML cells.
    expanded = re.sub(
        r"\\begin\{(?:align|aligned|flalign|eqnarray)\*?\}",
        lambda _: r"\begin{array}{rl}",
        expanded,
    )
    expanded = re.sub(
        r"\\begin\{(?:alignat|alignedat)\*?\}\s*\{(\d+)\}",
        lambda m: r"\begin{array}{" + ("rl" * max(1, min(8, int(m.group(1))))) + "}",
        expanded,
    )
    expanded = re.sub(
        r"\\begin\{(?:gather|gathered|multline)\*?\}",
        lambda _: r"\begin{array}{c}",
        expanded,
    )
    expanded = re.sub(
        r"\\end\{(?:align|aligned|alignat|alignedat|flalign|eqnarray|gather|gathered|multline)\*?\}",
        lambda _: r"\end{array}",
        expanded,
    )
    return convert(expanded, display="block" if display else "inline")
