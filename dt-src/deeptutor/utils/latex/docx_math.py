"""Keep display layout and Markdown formatting when inserting native Office Math."""

from copy import deepcopy
from dataclasses import dataclass
import re
import uuid

from .omml import latex_to_omml_xml_checked
from .refs import resolve_equation_refs
from .scanner import scan_spans


@dataclass
class OmmlExportReport:
    equations: int = 0
    fallback: int = 0

    def fields(self):
        return {
            "omml_equations_count": self.equations,
            "omml_fallback_count": self.fallback,
            "omml_native_count": self.equations - self.fallback,
        }


@dataclass(frozen=True)
class Formula:
    latex: str
    display: bool
    number: str


def mask_formulas(markdown):
    """Reserve single-run placeholders before parsing structural Markdown and tables."""
    text = resolve_equation_refs(markdown)
    prefix = "LucernEquation" + uuid.uuid4().hex + "E"
    protected = {}
    parts = []
    for span in scan_spans(text):
        if span.kind != "math":
            parts.append(text[span.start : span.end])
            continue
        token = prefix + str(len(protected)) + "Z"
        tag = re.search(r"\\tag\*?\{([^{}]+)\}", span.body)
        latex = re.sub(r"\\(?:tag\*?|label)\{[^{}]*\}", "", span.body)
        latex = re.sub(r"\\(?:begin|end)\{equation\*?\}", "", latex)
        protected[token] = Formula(latex, span.display, tag[1].strip() if tag else "")
        parts.append("\n" + token + "\n" if span.display else token)
    return "".join(parts), prefix, protected


def insert_formulas(document, prefix, formulas):
    from docx.enum.text import WD_TAB_ALIGNMENT
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn
    from docx.text.paragraph import Paragraph
    from lxml import etree

    report = OmmlExportReport()
    if not formulas:
        return report
    pattern = re.compile("(" + prefix + r"\d+Z)")
    for leaf in list(document.element.iter(qn("w:t"))):
        if prefix not in (leaf.text or ""):
            continue
        source_run = leaf.getparent()
        parent = source_run.getparent()
        for part in pattern.split(leaf.text):
            if not part:
                continue
            if part not in formulas:
                run = deepcopy(source_run)
                text = run.find(qn("w:t"))
                text.text = part
                text.set("{http://www.w3.org/XML/1998/namespace}space", "preserve")
                source_run.addprevious(run)
                continue
            item = formulas[part]
            xml, fallback = latex_to_omml_xml_checked(item.latex, display=item.display)
            if xml:
                source_run.addprevious(etree.fromstring(xml.encode()))
                report.equations += 1
                report.fallback += int(fallback)
            if item.number:
                paragraph = Paragraph(parent, document)
                section = document.sections[-1]
                width = section.page_width - section.left_margin - section.right_margin
                paragraph.paragraph_format.tab_stops.add_tab_stop(width, WD_TAB_ALIGNMENT.RIGHT)
                run = OxmlElement("w:r")
                run.append(OxmlElement("w:tab"))
                text = OxmlElement("w:t")
                text.text = "(" + item.number + ")"
                run.append(text)
                source_run.addprevious(run)
        parent.remove(source_run)
    return report
