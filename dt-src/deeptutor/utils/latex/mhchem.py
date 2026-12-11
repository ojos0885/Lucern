"""Translate common mhchem reaction and unit notation into portable LaTeX."""

from dataclasses import dataclass
import re

from .balanced import read_group


@dataclass(frozen=True)
class ChemicalToken:
    kind: str
    raw: str


_LEX = re.compile(
    r"(?P<command>\\[a-zA-Z]+)|(?P<arrow><=>|<->|->|<-)|(?P<element>[A-Z][a-z]?)"
    r"|(?P<number>\d+(?:\.\d+)?)|(?P<space>\s+)|(?P<symbol>.)",
    re.S,
)
_ARROWS = {
    "->": r"\rightarrow",
    "<-": r"\leftarrow",
    "<=>": r"\rightleftharpoons",
    "<->": r"\leftrightarrow",
}
_CHARGE = re.compile(r"\^(?:\{([\d+-]+)\}|(\d*[+-]+))")
_UNIT = re.compile(
    r"(?P<command>\\[a-zA-Z]+)|(?P<name>[A-Za-zµμΩ]+)(?:\^?(?P<power>-?\d+))?|(?P<space>\s+)"
)


def tokenize_chemistry(body: str) -> tuple[ChemicalToken, ...]:
    return tuple(ChemicalToken(m.lastgroup or "symbol", m[0]) for m in _LEX.finditer(body))


def _unit_latex(match: re.Match[str]) -> str:
    if match["command"]:
        return match[0]
    if match["space"]:
        return r"\,"
    result = r"\mathrm{" + match["name"] + "}"
    return result if match["power"] is None else result + "^{" + match["power"] + "}"


def _arrow_latex(body: str, pos: int, arrow: str) -> tuple[str, int]:
    labels = []
    while len(labels) < 2 and (group := read_group(body, pos, "[", "]")):
        label, pos = group
        labels.append(label)
    result = _ARROWS[arrow]
    if len(labels) == 2 and labels[1]:
        result = r"\underset{\text{" + labels[1] + "}}{" + result + "}"
    if labels and labels[0]:
        result = r"\overset{\text{" + labels[0] + "}}{" + result + "}"
    return result, pos


def chemistry_to_latex(body: str, command: str = "ce") -> str:
    if command == "pu":
        return _UNIT.sub(_unit_latex, body)
    parts = []
    previous = ""
    pos = 0
    while pos < len(body):
        charge = _CHARGE.match(body, pos)
        if charge:
            parts.append("^{" + (charge[1] or charge[2]) + "}")
            pos = charge.end()
            previous = "charge"
            continue
        match = _LEX.match(body, pos)
        kind, value = match.lastgroup, match[0]
        pos = match.end()
        if kind == "element":
            value = r"\mathrm{" + value + "}"
        elif kind == "number" and previous in {"element", ")", "]"}:
            value = "_{" + value + "}"
        elif kind == "arrow":
            value, pos = _arrow_latex(body, pos, value)
        elif value in {"+", "-"} and previous in {"element", "number", ")", "]"}:
            if pos == len(body) or body[pos].isspace():
                value = "^{" + value + "}"
        parts.append(value)
        previous = match[0] if match[0] in {")", "]"} else kind
    return "".join(parts)


def expand_mhchem(tex: str) -> str:
    pattern = re.compile(r"\\(ce|pu)(?=\{)")
    cursor = 0
    parts = []
    for match in pattern.finditer(tex):
        if match.start() < cursor:
            continue
        group = read_group(tex, match.end())
        if group:
            body, end = group
            parts.extend((tex[cursor : match.start()], chemistry_to_latex(body, match[1])))
            cursor = end
    parts.append(tex[cursor:])
    return "".join(parts)
