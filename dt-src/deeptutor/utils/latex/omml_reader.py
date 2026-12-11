"""Read native, editable Office Math as LaTeX while retaining Word document order."""

from __future__ import annotations

import re
from typing import Any

MATH_NS = "http://schemas.openxmlformats.org/officeDocument/2006/math"
_OPERATORS = dict(
    zip(
        "∑∏∫∬∭∮⋃⋂⋁⋀",
        ("sum", "prod", "int", "iint", "iiint", "oint", "bigcup", "bigcap", "bigvee", "bigwedge"),
        strict=True,
    )
)
_GREEK = dict(
    zip(
        "αβγδεζηθικλμνξοπρστυφχψω",
        "alpha beta gamma delta epsilon zeta eta theta iota kappa lambda mu nu xi omicron pi rho sigma tau upsilon phi chi psi omega".split(),
        strict=True,
    )
)
_SYMBOLS = {
    "∞": "infty",
    "≤": "leq",
    "≥": "geq",
    "≠": "ne",
    "→": "to",
    "←": "leftarrow",
    "↔": "leftrightarrow",
    "×": "times",
    "·": "cdot",
    "∈": "in",
    "∂": "partial",
    "∇": "nabla",
    "∅": "emptyset",
    "±": "pm",
    "≈": "approx",
    "⇒": "Rightarrow",
    "Δ": "Delta",
    "Γ": "Gamma",
    "Ω": "Omega",
    **_GREEK,
    **_OPERATORS,
}
_ACCENTS = {
    "^": "hat",
    "ˆ": "hat",
    "̂": "hat",
    "~": "tilde",
    "˜": "tilde",
    "→": "vec",
    "⃗": "vec",
    "˙": "dot",
    "¨": "ddot",
}
_FENCES = {
    "{": r"\{",
    "}": r"\}",
    "‖": r"\Vert ",
    "⌊": r"\lfloor ",
    "⌋": r"\rfloor ",
    "⌈": r"\lceil ",
    "⌉": r"\rceil ",
    "⟨": r"\langle ",
    "⟩": r"\rangle ",
}


def _tag(node):
    return node.tag.rsplit("}", 1)[-1]


def _children(node, tag):
    return [child for child in node if _tag(child) == tag]


def _property(node, group, attr, default=""):
    prop = node.find(f"{{{MATH_NS}}}{group}/{{{MATH_NS}}}{attr}")
    return default if prop is None else prop.get(f"{{{MATH_NS}}}val", default)


def _group(text):
    return "{" + text + "}"


def _sequence(children):
    output = ""
    for child in children:
        piece = omml_to_latex(child)
        if piece and piece[0].isalpha() and re.search(r"\\[a-zA-Z]+$", output):
            output += " "
        output += piece
    return output


def omml_to_latex(node):
    """Serialize the supported OMML tree, including equations created directly in Word."""
    tag = _tag(node)

    def arg(name):
        return _sequence(_children(node, name))

    if tag.endswith("Pr") or tag in {"ctrlPr", "mc", "mcs"}:
        return ""
    if tag == "t":
        return node.text or ""
    if tag == "r":
        raw = "".join(t.text or "" for t in _children(node, "t"))
        properties = node.find(f"{{{MATH_NS}}}rPr")
        if properties is not None and properties.find(f"{{{MATH_NS}}}aln") is not None:
            return "&" + raw
        if properties is not None and properties.find(f"{{{MATH_NS}}}nor") is not None:
            return r"\text" + _group(
                raw.replace("\\", r"\textbackslash ").replace("{", r"\{").replace("}", r"\}")
            )
        value = "".join(
            "\\" + _SYMBOLS[c] + " " if c in _SYMBOLS else "-" if c == "−" else c for c in raw
        )
        style = _property(node, "rPr", "sty")
        alphabet = _property(node, "rPr", "scr")
        macro = {
            "double-struck": "mathbb",
            "fraktur": "mathfrak",
            "script": "mathcal",
            "sans-serif": "mathsf",
            "monospace": "mathtt",
        }.get(alphabet)
        if macro:
            value = "\\" + macro + _group(value)
        if "b" in style:
            value = r"\mathbf" + _group(value)
        return value
    if tag == "f":
        command = "binom" if _property(node, "fPr", "type") == "noBar" else "frac"
        return "\\" + command + _group(arg("num")) + _group(arg("den"))
    if tag == "rad":
        degree = arg("deg")
        return r"\sqrt" + ("[" + degree + "]" if degree else "") + _group(arg("e"))
    if tag in {"sSup", "sSub", "sSubSup", "sPre", "nary"}:
        sub, sup, base = arg("sub"), arg("sup"), arg("e")
        scripts = ("_" + _group(sub) if sub else "") + ("^" + _group(sup) if sup else "")
        if tag == "sPre":
            return "{}" + scripts + base
        if tag == "nary":
            op = _property(node, "naryPr", "chr", "∫")
            return "\\" + _OPERATORS.get(op, "int") + scripts + " " + base
        return _group(base) + scripts
    if tag == "d":
        left = _property(node, "dPr", "begChr", "(")
        right = _property(node, "dPr", "endChr", ")")
        exprs = _children(node, "e")
        if (
            left == "("
            and right == ")"
            and len(exprs) == 1
            and len(exprs[0]) == 1
            and _tag(exprs[0][0]) == "f"
            and _property(exprs[0][0], "fPr", "type") == "noBar"
        ):
            return omml_to_latex(exprs[0][0])
        if (
            left == "{"
            and right == ""
            and len(exprs) == 1
            and len(exprs[0]) == 1
            and _tag(exprs[0][0]) == "eqArr"
        ):
            return (
                omml_to_latex(exprs[0][0])
                .replace(r"\begin{aligned}", r"\begin{cases}")
                .replace(r"\end{aligned}", r"\end{cases}")
            )
        sep = _property(node, "dPr", "sepChr", "|")
        return (
            r"\left"
            + (_FENCES.get(left, left) or ".")
            + sep.join(omml_to_latex(c) for c in _children(node, "e"))
            + r"\right"
            + (_FENCES.get(right, right) or ".")
        )
    if tag in {"acc", "bar", "groupChr"}:
        if tag == "acc":
            cmd = _ACCENTS.get(_property(node, "accPr", "chr"), "hat")
        elif tag == "bar":
            cmd = "underline" if _property(node, "barPr", "pos") == "bot" else "overline"
        else:
            cmd = "underbrace" if _property(node, "groupChrPr", "pos") == "bot" else "overbrace"
        return "\\" + cmd + _group(arg("e"))
    if tag in {"limUpp", "limLow"}:
        return _group(arg("e")) + ("^" if tag == "limUpp" else "_") + _group(arg("lim"))
    if tag == "borderBox":
        strike = _property(node, "borderBoxPr", "strikeBLTR") or _property(
            node, "borderBoxPr", "strikeTLBR"
        )
        return ("\\" + ("cancel" if strike else "boxed")) + _group(arg("e"))
    if tag == "eqArr":
        return (
            r"\begin{aligned}"
            + r" \\ ".join(omml_to_latex(c) for c in _children(node, "e"))
            + r"\end{aligned}"
        )
    if tag == "m":
        rows = [
            " & ".join(omml_to_latex(c) for c in _children(row, "e"))
            for row in _children(node, "mr")
        ]
        return r"\begin{matrix}" + r" \\ ".join(rows) + r"\end{matrix}"
    return _sequence(node)


def _local_name(tag):
    return tag.rsplit("}", 1)[-1]


def _namespace(tag):
    return tag[1 : tag.find("}")] if tag.startswith("{") else ""


def _child_with_local_name(node, name):
    return next((child for child in node if _tag(child) == name), None)


def _attribute_with_local_name(node, name):
    return next((v for k, v in node.attrib.items() if _local_name(k) == name), "")


def _omml_leaf_text(node: Any) -> str:
    """Flatten only math leaves, for an explicit unsupported-node warning."""
    return "".join(
        child.text or ""
        for child in node.iter()
        if _namespace(child.tag) == MATH_NS and _local_name(child.tag) == "t"
    ).strip()


def _omml_children(node: Any) -> str:
    return "".join(omml_to_text(child) for child in node)


def _omml_argument(node: Any, name: str) -> str:
    child = _child_with_local_name(node, name)
    return omml_to_text(child).strip() if child is not None else ""


def _omml_property(node: Any, property_name: str, value_name: str, default: str = "") -> str:
    """Return one ``m:val``-style value from a direct OMML property child."""
    properties = _child_with_local_name(node, property_name)
    value_node = _child_with_local_name(properties, value_name) if properties is not None else None
    return _attribute_with_local_name(value_node, "val") if value_node is not None else default


def _math_atom(text: str, *, script_operand: bool = False) -> str:
    """Parenthesise a compound operand while leaving simple atoms readable."""
    text = text.strip()
    if not text:
        return "?"
    if script_operand and ("^" in text or "_" in text):
        return f"({text})"
    if re.fullmatch(r"[\w.]+(?:_[\w.]+)?(?:\^[\w.]+)?", text, flags=re.UNICODE):
        return text
    root = re.fullmatch(r"(?:sqrt|root)(\(.*\))", text)
    grouped = root.group(1) if root else text
    if grouped.startswith(("(", "[")):
        opening, closing = ("(", ")") if grouped[0] == "(" else ("[", "]")
        depth = 0
        for index, char in enumerate(grouped):
            if char == opening:
                depth += 1
            elif char == closing:
                depth -= 1
                if depth == 0:
                    if index == len(grouped) - 1:
                        return text
                    break
    return f"({text})"


def omml_to_text(node: Any) -> str:
    """Render a supported Office Math subtree as unambiguous plain math.

    This intentionally produces model-readable text rather than presentation
    markup. Unsupported structural nodes are labelled with their leaf content
    so a formula can never silently turn into a different, plausible problem.
    """
    if node is None:
        return ""
    name = _local_name(node.tag)
    if _namespace(node.tag) != MATH_NS:
        from deeptutor.utils.document_images import render_docx_text

        return "".join(render_docx_text(child) for child in node)

    if name == "t":
        return node.text or ""
    if name.endswith("Pr") or name in {"ctrlPr", "degHide"}:
        return ""
    if name in {
        "oMath",
        "r",
        "e",
        "num",
        "den",
        "sup",
        "sub",
        "deg",
        "lim",
        "fName",
    }:
        return _omml_children(node)

    if name == "oMathPara":
        expression = _omml_children(node).strip()
        return f"\n{expression}\n" if expression else ""

    if name == "f":
        numerator = _omml_argument(node, "num")
        denominator = _omml_argument(node, "den")
        return f"{_math_atom(numerator)}/{_math_atom(denominator)}"

    if name == "sSup":
        base = _omml_argument(node, "e")
        exponent = _omml_argument(node, "sup")
        return (
            f"{_math_atom(base, script_operand=True)}^{_math_atom(exponent, script_operand=True)}"
        )

    if name == "sSub":
        base = _omml_argument(node, "e")
        subscript = _omml_argument(node, "sub")
        return (
            f"{_math_atom(base, script_operand=True)}_{_math_atom(subscript, script_operand=True)}"
        )

    if name == "sSubSup":
        base = _omml_argument(node, "e")
        subscript = _omml_argument(node, "sub")
        exponent = _omml_argument(node, "sup")
        return f"{_math_atom(base, script_operand=True)}_{_math_atom(subscript, script_operand=True)}^{_math_atom(exponent, script_operand=True)}"

    if name == "rad":
        expression = _omml_argument(node, "e")
        degree = _omml_argument(node, "deg")
        properties = _child_with_local_name(node, "radPr")
        degree_hidden = (
            _child_with_local_name(properties, "degHide") if properties is not None else None
        )
        hidden_value = (
            _attribute_with_local_name(degree_hidden, "val").lower()
            if degree_hidden is not None
            else ""
        )
        if not degree or hidden_value in {"1", "true", "on"}:
            return f"sqrt({expression or '?'})"
        return f"root({degree}, {expression or '?'})"

    if name == "d":
        begin = _omml_property(node, "dPr", "begChr", "(")
        end = _omml_property(node, "dPr", "endChr", ")")
        separator = _omml_property(node, "dPr", "sepChr", "|")
        expressions = [
            omml_to_text(child).strip() for child in node if _local_name(child.tag) == "e"
        ]
        content = separator.join(expression for expression in expressions if expression)
        return f"{begin}{content}{end}"

    flattened = _omml_leaf_text(node) or name
    return f"[unsupported equation: {flattened}]"
