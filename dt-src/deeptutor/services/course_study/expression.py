"""A bounded exact grammar for numbers and affine equalities in student work.

Unsupported syntax is unverified. Never turn a failed parse into a negative grade.
"""

from __future__ import annotations

from fractions import Fraction
import re
from typing import TypeAlias
import unicodedata

Q = Fraction
Point: TypeAlias = tuple[Q, Q]
Linear: TypeAlias = dict[str, Q]
_NUMBER = r"(?:\d{1,9}(?:\.\d{1,7})?|\.\d{1,7})"
_TOKEN = re.compile(rf"{_NUMBER}|[a-zπ()+*/-]")
_FRAC = re.compile(r"\\(?:d|t)?frac\{([^{}]{1,55})\}\{([^{}]{1,55})\}")
_SCRIPTS = str.maketrans(
    {
        "⁰": "^0",
        "¹": "^1",
        "²": "^2",
        "³": "^3",
        "⁴": "^4",
        "⁵": "^5",
        "⁶": "^6",
        "⁷": "^7",
        "⁸": "^8",
        "⁹": "^9",
        "₀": "_0",
        "₁": "_1",
        "₂": "_2",
        "₃": "_3",
        "₄": "_4",
        "₅": "_5",
        "₆": "_6",
        "₇": "_7",
        "₈": "_8",
        "₉": "_9",
    }
)
_SYMBOLS = str.maketrans("−–－×·÷（）［］，；＝：＋", "---**/()[],;=:+")


def notation(s: str) -> str:
    raw = unicodedata.normalize("NFKC", s.translate(_SCRIPTS)).translate(_SYMBOLS).lower()
    for before, after in (
        (r"\left", ""),
        (r"\right", ""),
        (r"\cdot", "*"),
        (r"\times", "*"),
        (r"\pi", "π"),
        (r"\,", ""),
        ("$", ""),
        (r"\sin", "sin"),
        (r"\cos", "cos"),
        (r"\delta", "δ"),
        ("\\ne", "≠"),
    ):
        raw = raw.replace(before, after)
    for _ in range(3):
        raw = _FRAC.sub(r"((\1)/(\2))", raw)
    return raw


def _combine(a: Linear, b: Linear, scale: Q = Q(1)) -> Linear:
    return {k: v for k in a.keys() | b.keys() if (v := a.get(k, Q()) + scale * b.get(k, Q()))}


def _multiply(a: Linear, b: Linear, *, divide: bool) -> Linear:
    if not divide and a.keys() <= {""}:
        a, b = b, a
    if b.keys() - {""}:
        raise ValueError
    factor = Q(1) / b.get("", Q()) if divide else b.get("", Q())
    return {k: v * factor for k, v in a.items()} if factor else {}


def affine(raw: str, variables: str = "") -> Linear | None:
    if not raw or len(raw) > 180 or re.search(r"\d\s+\d", raw):
        return None
    text = re.sub(r"\s+", "", notation(raw)).replace("pi", "π")
    tokens = _TOKEN.findall(text)
    if not 1 <= len(tokens) <= 65 or "".join(tokens) != text:
        return None
    tokens.append("")
    pos = 0

    def take() -> str:
        nonlocal pos
        pos += 1
        return tokens[pos - 1]

    def atom() -> Linear:
        value = take()
        if value == "(":
            inner = total()
            if take() != ")":
                raise ValueError
            return inner
        if value in ("-", "+"):
            return _combine({}, atom(), Q(-1 if value == "-" else 1))
        if value and value in variables:
            return {value: Q(1)}
        if not re.fullmatch(_NUMBER, value):
            raise ValueError
        return {"": Q(value)} if Q(value) else {}

    def product() -> Linear:
        row = atom()
        while (op := tokens[pos]) and op not in ("+", "-", ")"):
            if op in ("/", "*"):
                take()
            elif op not in variables and op != "(":
                raise ValueError
            elif op in variables and pos > 1 and tokens[pos - 2] == "/":
                # "1/2t" can mean 1/(2t) or t/2. Require unambiguous grouping.
                raise ValueError
            row = _multiply(row, atom(), divide=op == "/")
        return row

    def total() -> Linear:
        row = product()
        while tokens[pos] in ("+", "-"):
            sign = take()
            row = _combine(row, product(), Q(-1 if sign == "-" else 1))
        return row

    try:
        result = total()
        return result if pos == len(tokens) - 1 else None
    except (ValueError, ZeroDivisionError, IndexError):
        return None


def number(raw: str) -> Q | None:
    value = affine(raw)
    if value is None:
        return None
    return value.get("", Q())


def axis_relation(raw: str, target: str, source: str) -> tuple[Q, Q] | None:
    """Solve an entered equality for target. Accept either direction of a map."""
    s = re.sub(r"\s+", "", notation(raw))
    if not s or len(s) > 170:
        return None
    if target == "u":
        for left, right in (("f", "g"), ("g", "f")):
            match = re.fullmatch(rf"{left}\(([^=]+)\)={right}\(([^=]+)\)", s)
            if match:
                arg1, arg2 = match.groups()
                if left == "g" and arg1 == source:
                    s = target + "=" + arg2
                elif left == "f" and arg1 == target:
                    s = source + "=" + arg2
                elif right == "g" and arg2 == source:
                    s = arg1 + "=" + target
                elif right == "f" and arg2 == target:
                    s = arg1 + "=" + source
                else:
                    return None
                break
    if "=" not in s:
        s = target + "=" + s
    if s.count("=") != 1:
        return None
    a, b = (affine(part, target + source) for part in s.split("="))
    if a is None or b is None:
        return None
    row = _combine(a, b, Q(-1))
    if target not in row or source not in row:
        return None
    return -row.get("", Q()) / row[target], -row[source] / row[target]


def points(raw: str, symbol: str = "") -> list[Point] | None:
    """Read the entire answer. No substring match inside a longer explanation."""
    if not raw or len(raw) > 1024:
        return None
    rest = notation(raw).strip().rstrip("。;")
    result: list[Point] = []
    while rest and len(result) < 30:
        pair = re.match(r"\(([^,()]{1,60}),([^,()]{1,60})\)", rest)
        if not pair and symbol:
            pair = re.match(
                rf"{re.escape(symbol)}\s*(?:\[([^][,;]+)\]|\(([^(),;]+)\))\s*=\s*([^\s,;、]+)", rest
            )
        if not pair:
            return None
        x, y = [number(t) for t in pair.groups() if t is not None]
        if x is None or y is None:
            return None
        result.append((x, y))
        rest = re.sub(r"^(?:[ ,;、\n\t]|→|->)+", "", rest[pair.end() :])
    return sorted(result) if result and not rest else None


def format_points(pairs: list[Point]) -> str:
    return ", ".join(f"({x}, {y})" for x, y in sorted(pairs))
