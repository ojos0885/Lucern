"""Shared native Word equation writer."""

from __future__ import annotations

import re
import unicodedata
from xml.etree import ElementTree as ET

from .mathml import to_mathml

_OMML_NS = "http://schemas.openxmlformats.org/officeDocument/2006/math"
_W_NS = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
_XML_SPACE = "{http://www.w3.org/XML/1998/namespace}space"

_NARY_OPS = {"∑", "∏", "∫", "∬", "∭", "∮", "⋃", "⋂", "⋁", "⋀", "coprod"}
_XML_INVALID_TEXT_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\ud800-\udfff\ufffe\uffff]")


def _sanitize_xml_text(raw: str) -> str:
    return _XML_INVALID_TEXT_RE.sub("", str(raw or ""))


def _local_tag(tag: str) -> str:
    if "}" in tag:
        return tag.rsplit("}", 1)[-1]
    return tag


def _m_el(name: str, attrs: dict[str, str] | None = None) -> ET.Element:
    el = ET.Element(f"{{{_OMML_NS}}}{name}")
    if attrs:
        for k, v in attrs.items():
            el.set(f"{{{_OMML_NS}}}{k}", v)
    return el


def _omml_run(text: str, *, italic: bool = False) -> ET.Element:
    run = _m_el("r")
    if not italic:
        rpr = _m_el("rPr")
        sty = _m_el("sty", {"val": "p"})
        rpr.append(sty)
        run.append(rpr)
    t = _m_el("t")
    t.set(_XML_SPACE, "preserve")
    t.text = text
    run.append(t)
    return run


def _collect_plain_text(node: ET.Element) -> str:
    return "".join(node.itertext()).strip()


def _apply_variant(run, variant):
    old = run.find(f"{{{_OMML_NS}}}rPr")
    if old is not None:
        run.remove(old)
    props = _m_el("rPr")
    alphabet = {
        "double-struck": "double-struck",
        "script": "script",
        "fraktur": "fraktur",
        "sans-serif": "sans-serif",
        "monospace": "monospace",
    }
    for name, value in alphabet.items():
        if name in variant:
            props.append(_m_el("scr", {"val": value}))
            break
    style = (
        "bi"
        if "bold" in variant and "italic" in variant
        else "b"
        if "bold" in variant
        else "i"
        if "italic" in variant
        else "p"
    )
    props.append(_m_el("sty", {"val": style}))
    run.insert(0, props)


def _convert_mathml_node(node: ET.Element) -> list[ET.Element]:
    """Pure-Python recursive MathML -> Word OMML AST translator (zero Microsoft XSL)."""
    tag = _local_tag(node.tag)
    children = list(node)

    if tag in {"math", "mrow", "mstyle", "mpadded", "mphantom", "semantics"}:
        if (
            len(children) == 2
            and _local_tag(children[0].tag) == "mo"
            and _collect_plain_text(children[0]) == "{"
            and _local_tag(children[1].tag) == "mtable"
        ):
            fenced = ET.Element("mfenced", {"open": "{", "close": ""})
            fenced.append(children[1])
            return _convert_mathml_node(fenced)
        if (
            len(children) >= 2
            and _local_tag(children[0].tag) == "mo"
            and _local_tag(children[-1].tag) == "mo"
        ):
            left, right = _collect_plain_text(children[0]), _collect_plain_text(children[-1])
            if (left, right) in {
                ("(", ")"),
                ("[", "]"),
                ("{", "}"),
                ("|", "|"),
                ("‖", "‖"),
                ("⌊", "⌋"),
                ("⌈", "⌉"),
                ("⟨", "⟩"),
            }:
                delim = ET.Element("mfenced", {"open": left, "close": right})
                delim.extend(children[1:-1])
                return _convert_mathml_node(delim)
        elements = []
        for child in children:
            if _local_tag(child.tag) == "annotation":
                continue
            elements.extend(_convert_mathml_node(child))
        for i in range(len(elements) - 1, -1, -1):
            if _local_tag(elements[i].tag) in {"sSubSup", "sSup", "sSub"} and i + 1 < len(elements):
                script = elements[i]
                base = script.find(f"{{{_OMML_NS}}}e")
                if base is not None and not len(base):
                    prescript = _m_el("sPre")
                    for name in ("sub", "sup"):
                        child = script.find(f"{{{_OMML_NS}}}{name}")
                        prescript.append(child if child is not None else _m_el(name))
                    base.append(elements.pop(i + 1))
                    prescript.append(base)
                    elements[i] = prescript
            if _local_tag(elements[i].tag) == "nary":
                operand = elements[i].find(f"{{{_OMML_NS}}}e")
                if operand is not None and not len(operand):
                    j = i + 1
                    while j < len(elements):
                        text = "".join(elements[j].itertext())
                        if len(operand) and text in {"=", "+", "-", "−", ",", ";", "≤", "≥"}:
                            break
                        operand.append(elements.pop(j))
        if variant := node.get("mathvariant"):
            for el in elements:
                for run in el.iter(f"{{{_OMML_NS}}}r"):
                    _apply_variant(run, variant)
        return elements

    if tag in {"mi", "mn", "mo", "mtext", "ms"}:
        text = node.text or ""
        if tag != "mtext":
            text = text.strip()
        if not text:
            return []
        variant = node.get("mathvariant")
        if tag == "mi" and not variant and len(text) == 1:
            description = unicodedata.name(text, "")
            styles = [
                name
                for word, name in (
                    ("BOLD", "bold"),
                    ("ITALIC", "italic"),
                    ("DOUBLE-STRUCK", "double-struck"),
                    ("SCRIPT", "script"),
                    ("FRAKTUR", "fraktur"),
                    ("BLACK-LETTER", "fraktur"),
                    ("SANS-SERIF", "sans-serif"),
                    ("MONOSPACE", "monospace"),
                )
                if word in description
            ]
            normal = unicodedata.normalize("NFKD", text)
            if styles and normal != text:
                variant = "-".join(styles)
                text = normal
        run = _omml_run(text, italic=tag == "mi" and len(text) == 1 and text.isalpha())
        if tag == "mtext":
            run.find(f"{{{_OMML_NS}}}rPr").insert(0, _m_el("nor"))
        if variant:
            _apply_variant(run, variant)
        return [run]

    if tag == "mmultiscripts":
        base = _convert_mathml_node(children[0])
        post, pre = [], []
        current = post
        for child in children[1:]:
            if _local_tag(child.tag) == "mprescripts":
                current = pre
            else:
                current.append(child)
        for pair, side in [(post, "sSubSup"), (pre, "sPre")]:
            for offset in range(0, len(pair), 2):
                box = _m_el(side)
                expr = _m_el("e")
                expr.extend(base)
                sub = _m_el("sub")
                sub.extend(_convert_mathml_node(pair[offset]))
                sup = _m_el("sup")
                if offset + 1 < len(pair):
                    sup.extend(_convert_mathml_node(pair[offset + 1]))
                box.extend((sub, sup, expr) if side == "sPre" else (expr, sub, sup))
                base = [box]
        return base

    if tag == "menclose":
        box = _m_el("borderBox")
        props = _m_el("borderBoxPr")
        notation = node.get("notation", "longdiv").split()
        if "box" not in notation:
            for edge in ("Top", "Bot", "Left", "Right"):
                props.append(_m_el("hide" + edge, {"val": "1"}))
        for flag, word in (
            ("strikeBLTR", "updiagonalstrike"),
            ("strikeTLBR", "downdiagonalstrike"),
            ("strikeH", "horizontalstrike"),
            ("strikeV", "verticalstrike"),
        ):
            if word in notation:
                props.append(_m_el(flag, {"val": "1"}))
        body = _m_el("e")
        for c in children:
            body.extend(_convert_mathml_node(c))
        box.extend((props, body))
        return [box]

    if tag == "mspace":
        return [_omml_run(" ", italic=False)]

    if tag == "mfrac" and len(children) >= 2:
        frac = _m_el("f")
        if re.fullmatch(r"0+(?:\.0+)?(?:px|pt|em|ex|%)?", node.get("linethickness", "")):
            props = _m_el("fPr")
            props.append(_m_el("type", {"val": "noBar"}))
            frac.append(props)
        num = _m_el("num")
        den = _m_el("den")
        for el in _convert_mathml_node(children[0]):
            num.append(el)
        for el in _convert_mathml_node(children[1]):
            den.append(el)
        frac.append(num)
        frac.append(den)
        return [frac]

    if tag == "msup" and len(children) >= 2:
        sup_box = _m_el("sSup")
        base = _m_el("e")
        sup = _m_el("sup")
        for el in _convert_mathml_node(children[0]):
            base.append(el)
        for el in _convert_mathml_node(children[1]):
            sup.append(el)
        sup_box.append(base)
        sup_box.append(sup)
        return [sup_box]

    if tag == "msub" and len(children) >= 2:
        sub_box = _m_el("sSub")
        base = _m_el("e")
        sub = _m_el("sub")
        for el in _convert_mathml_node(children[0]):
            base.append(el)
        for el in _convert_mathml_node(children[1]):
            sub.append(el)
        sub_box.append(base)
        sub_box.append(sub)
        return [sub_box]

    if tag == "msubsup" and len(children) >= 3:
        op_text = _collect_plain_text(children[0])
        if op_text in _NARY_OPS:
            nary = _m_el("nary")
            npr = _m_el("naryPr")
            npr.append(_m_el("chr", {"val": op_text[0]}))
            nary.append(npr)
            sub = _m_el("sub")
            sup = _m_el("sup")
            for el in _convert_mathml_node(children[1]):
                sub.append(el)
            for el in _convert_mathml_node(children[2]):
                sup.append(el)
            nary.append(sub)
            nary.append(sup)
            nary.append(_m_el("e"))
            return [nary]
        box = _m_el("sSubSup")
        base = _m_el("e")
        sub = _m_el("sub")
        sup = _m_el("sup")
        for el in _convert_mathml_node(children[0]):
            base.append(el)
        for el in _convert_mathml_node(children[1]):
            sub.append(el)
        for el in _convert_mathml_node(children[2]):
            sup.append(el)
        box.append(base)
        box.append(sub)
        box.append(sup)
        return [box]

    if tag == "msqrt":
        rad = _m_el("rad")
        rad_pr = _m_el("radPr")
        rad_pr.append(_m_el("degHide", {"val": "1"}))
        rad.append(rad_pr)
        rad.append(_m_el("deg"))
        e = _m_el("e")
        for ch in children:
            for el in _convert_mathml_node(ch):
                e.append(el)
        rad.append(e)
        return [rad]

    if tag == "mroot" and len(children) >= 2:
        rad = _m_el("rad")
        deg = _m_el("deg")
        e = _m_el("e")
        for el in _convert_mathml_node(children[1]):
            deg.append(el)
        for el in _convert_mathml_node(children[0]):
            e.append(el)
        rad.append(deg)
        rad.append(e)
        return [rad]

    if tag in {"munderover", "munder", "mover"} and len(children) >= 2:
        op_text = _collect_plain_text(children[0])
        if op_text in _NARY_OPS:
            nary = _m_el("nary")
            npr = _m_el("naryPr")
            npr.append(_m_el("chr", {"val": op_text[0]}))
            if tag == "munder":
                npr.append(_m_el("supHide", {"val": "1"}))
            elif tag == "mover":
                npr.append(_m_el("subHide", {"val": "1"}))
            nary.append(npr)
            sub = _m_el("sub")
            sup = _m_el("sup")
            if tag in {"munderover", "munder"}:
                for el in _convert_mathml_node(children[1]):
                    sub.append(el)
            if tag == "munderover" and len(children) >= 3:
                for el in _convert_mathml_node(children[2]):
                    sup.append(el)
            elif tag == "mover":
                for el in _convert_mathml_node(children[1]):
                    sup.append(el)
            nary.append(sub)
            nary.append(sup)
            nary.append(_m_el("e"))
            return [nary]
        accent = _collect_plain_text(children[1])
        if tag in {"munder", "mover"} and accent in {"⏞", "⏟", "︷", "︸", "⎴", "⎵"}:
            box = _m_el("groupChr")
            props = _m_el("groupChrPr")
            props.extend(
                (
                    _m_el("chr", {"val": accent}),
                    _m_el("pos", {"val": "top" if tag == "mover" else "bot"}),
                )
            )
            e = _m_el("e")
            e.extend(_convert_mathml_node(children[0]))
            box.extend((props, e))
            return [box]
        if tag in {"munder", "mover"} and (
            node.get("accent") == "true"
            or accent in {"^", "ˆ", "̂", "~", "˜", "→", "⃗", "˙", "¨", "¯", "‾", "_", "―", "̲"}
        ):
            isbar = accent in {"¯", "‾", "_", "―", "̲"}
            name = "bar" if isbar else "acc"
            box = _m_el(name)
            props = _m_el(name + "Pr")
            props.append(
                _m_el("pos", {"val": "top" if tag == "mover" else "bot"})
                if isbar
                else _m_el("chr", {"val": accent})
            )
            e = _m_el("e")
            e.extend(_convert_mathml_node(children[0]))
            box.extend((props, e))
            return [box]
        if tag == "mover":
            lim = _m_el("limUpp")
            e = _m_el("e")
            lim_el = _m_el("lim")
            for el in _convert_mathml_node(children[0]):
                e.append(el)
            for el in _convert_mathml_node(children[1]):
                lim_el.append(el)
            lim.append(e)
            lim.append(lim_el)
            return [lim]
        lim = _m_el("limLow")
        e = _m_el("e")
        lim_el = _m_el("lim")
        for el in _convert_mathml_node(children[0]):
            e.append(el)
        for el in _convert_mathml_node(children[1]):
            lim_el.append(el)
        lim.append(e)
        lim.append(lim_el)
        return [lim]

    if tag == "mfenced":
        d = _m_el("d")
        dpr = _m_el("dPr")
        dpr.append(_m_el("begChr", {"val": node.attrib.get("open", "(")}))
        dpr.append(_m_el("endChr", {"val": node.attrib.get("close", ")")}))
        d.append(dpr)
        e = _m_el("e")
        for ch in children:
            for el in _convert_mathml_node(ch):
                e.append(el)
        d.append(e)
        return [d]

    if tag == "mtable":
        aligns = [c.get("columnalign") for c in children[0]] if children else []
        if (
            aligns in (["right", "left"], ["left", "left"])
            or node.get("columnalign") in {"right left", "left", "right"}
        ) and all(len(list(row)) <= 2 for row in children):
            out = _m_el("eqArr")
            for row in children:
                expr = _m_el("e")
                for i, cell in enumerate(row):
                    if i:
                        mark = _m_el("r")
                        props = _m_el("rPr")
                        props.append(_m_el("aln"))
                        space = _m_el("t")
                        space.set(_XML_SPACE, "preserve")
                        space.text = "\u2003"
                        mark.extend((props, space))
                        expr.append(mark)
                    for c in cell:
                        expr.extend(_convert_mathml_node(c))
                out.append(expr)
            return [out]
        mat = _m_el("m")
        cols = max((len(row) for row in children), default=0)
        if cols:
            props = _m_el("mPr")
            cols_el = _m_el("mcs")
            mc = _m_el("mc")
            cp = _m_el("mcPr")
            cp.extend((_m_el("count", {"val": str(cols)}), _m_el("mcJc", {"val": "center"})))
            mc.append(cp)
            cols_el.append(mc)
            props.append(cols_el)
            mat.append(props)
        for row_node in children:
            if _local_tag(row_node.tag) != "mtr":
                continue
            mr = _m_el("mr")
            for cell_node in list(row_node):
                if _local_tag(cell_node.tag) != "mtd":
                    continue
                e = _m_el("e")
                for ch in list(cell_node):
                    for el in _convert_mathml_node(ch):
                        e.append(el)
                mr.append(e)
            mat.append(mr)
        return [mat]

    # Graceful fallback for any uncommon MathML tag: preserve children or text without losing math.
    if children:
        out = []
        for ch in children:
            out.extend(_convert_mathml_node(ch))
        return out
    txt = _collect_plain_text(node)
    return [_omml_run(txt, italic=False)] if txt else []


def latex_to_omml_xml_checked(latex: str, *, display: bool = False) -> tuple[str, bool]:
    """Convert LaTeX math into native Word OMML XML, returning ``(xml, used_fallback)``.

    ``used_fallback`` is ``True`` if ``latex2mathml`` is unavailable or failed to parse
    the expression and fell back to plain text inside ``<m:oMath>``.
    """
    cleaned = _sanitize_xml_text(latex).strip()
    if not cleaned:
        return "", False

    ET.register_namespace("m", _OMML_NS)
    ET.register_namespace("w", _W_NS)

    omath = _m_el("oMath")
    converted = False
    try:
        from defusedxml import ElementTree as DefusedET

        mathml_str = to_mathml(cleaned, display=display)
        root = DefusedET.fromstring(mathml_str)
        omml_children = _convert_mathml_node(root)
        if omml_children:
            for el in omml_children:
                omath.append(el)
            # A bounded operator at the end of a standalone formula has no operand.
            # Render its limits as scripts on the operator, keeping Word's empty
            # placeholder out of the document while preserving all real limits.
            for parent in list(omath.iter()):
                for index, item in enumerate(list(parent)):
                    operand = (
                        item.find(f"{{{_OMML_NS}}}e") if _local_tag(item.tag) == "nary" else None
                    )
                    if operand is None or len(operand):
                        continue
                    prop = item.find(f"{{{_OMML_NS}}}naryPr/{{{_OMML_NS}}}chr")
                    sign = prop.get(f"{{{_OMML_NS}}}val", "∑") if prop is not None else "∑"
                    box = _m_el("sSubSup")
                    expr = _m_el("e")
                    expr.append(_omml_run(sign))
                    box.append(expr)
                    for label in ("sub", "sup"):
                        child = item.find(f"{{{_OMML_NS}}}{label}")
                        box.append(child if child is not None else _m_el(label))
                    parent.remove(item)
                    parent.insert(index, box)
            converted = True
    except Exception:
        converted = False

    if not converted:
        omath.append(_omml_run(cleaned, italic=False))

    if display:
        para = _m_el("oMathPara")
        para.append(omath)
        return ET.tostring(para, encoding="unicode"), (not converted)
    return ET.tostring(omath, encoding="unicode"), (not converted)


def latex_to_omml_xml(latex: str, *, display: bool = False) -> str:
    """Convert a LaTeX math expression into native Word OMML XML (`m:oMath` or `m:oMathPara`)."""
    xml_str, _ = latex_to_omml_xml_checked(latex, display=display)
    return xml_str
