"""Recover short TeX operands in model output, without guessing word boundaries."""

import re

from .balanced import read_group

# A JSON decoder may already have turned the first two characters of a
# control word into one control character. Never replace tabs or CRs alone.
_DECODED = re.compile(
    r"(?:\frac|\tfrac)(?=[ \t]*[{\d])"
    r"|\x08(?:eta(?![a-zA-Z])|(?:oxed|egin|ar)(?=[ \t]*\{))"
    r"|\t(?:imes(?![a-zA-Z])|heta(?![a-zA-Z])|ext(?=[ \t]*\{))"
    r"|\r(?:ightarrow(?![a-zA-Z])|ight(?=[ \t]*[)\]}|.\\]))"
)
_PREFIX = {"\f": "f", "\t": "t", "\b": "b", "\r": "r"}
_TEXT = re.compile(r"\\(?:text(?:sf|tt|bf|it|rm|normal)?|operatorname|mbox)\s*(?=\{)")
_JOINED_PRODUCT = re.compile(
    r"(?<=[0-9})])(?P<op>\\times|\\cdot|\times)"
    r"(?:(?P<command>sqrt(?=\d)|[dt]?frac(?=\d\d))|(?=[xyznt](?![A-Za-z])))"
)
_MISSING_SLASH = re.compile(
    r"(?<![a-zA-Z0-9_\\])(?:[dt]?frac(?=\d{2}(?![a-zA-Z0-9_]))|sqrt(?=\d(?![a-zA-Z0-9_])))"
)
_OPERAND = r"(?:\{[^{}$\n]*\}|[0-9a-zA-Z])"
_FRACTION = re.compile(rf"(?<!\\)(\\[dt]?frac)(?![a-zA-Z])[ \t]*({_OPERAND})[ \t]*({_OPERAND})")
_ROOT = re.compile(r"(?<!\\)(\\sqrt(?:\[\d+\])?)[ \t]*(\d)")


def restore_decoded_commands(text: str) -> str:
    """Repair before splitting lines or checking whitespace at a math delimiter."""
    return _DECODED.sub(lambda m: "\\" + _PREFIX[m[0][0]] + m[0][1:], text)


def _fraction(match: re.Match[str]) -> str:
    command, top, bottom = match.groups()
    if top.startswith("{") and bottom.startswith("{"):
        return match[0]
    return command + "".join(x if x.startswith("{") else "{" + x + "}" for x in (top, bottom))


def _product(match: re.Match[str]) -> str:
    operator = r"\times" if match["op"] == "\times" else match["op"]
    return operator + ("\\" + match["command"] if match["command"] else " ")


def _expand(text: str) -> str:
    text = _JOINED_PRODUCT.sub(_product, text)
    text = _MISSING_SLASH.sub(r"\\\g<0>", text)
    text = _FRACTION.sub(_fraction, text)
    return _ROOT.sub(r"\1{\2}", text)


def expand_compact_commands(text: str) -> str:
    """Group single TeX tokens, leaving text arguments and any trailing operators intact."""
    parts = []
    cursor = 0
    while match := _TEXT.search(text, cursor):
        parts.append(_expand(text[cursor : match.start()]))
        group = read_group(text, match.end())
        cursor = group[1] if group else len(text)
        parts.append(text[match.start() : cursor])
    parts.append(_expand(text[cursor:]))
    return "".join(parts)
