"""Read a model's tool-call arguments without mangling the LaTeX in them.

Tool arguments arrive as a JSON string, and a model writing maths into one
routinely leaves the backslashes unescaped — ``"矩阵如下：\\begin{pmatrix}…"``
rather than ``"\\\\begin{pmatrix}…"``. Strict JSON either rejects that (e.g.
``\\lambda``, ``\\end``) so it falls through to ``json_repair``, or silently
decodes ``\\begin``, ``\\frac``, ``\\theta``, and ``\\right`` as JSON control
characters (``\\b``, ``\\f``, ``\\t``, ``\\r``).

Strict JSON is tried first and honoured verbatim for properly escaped payloads.
When valid JSON still contains an unambiguous single-backslash TeX control
sequence (detected via :func:`sanitize_latex_json_escapes`), or when malformed
JSON falls back to repair, LaTeX backslashes are preserved while real JSON
escapes (``\\n``, ``\\r\\n``, ``\\t`` in prose, ``\\uXXXX``, Windows paths)
keep their meaning.
"""

from __future__ import annotations

import json
import re
from typing import Any

import json_repair

from deeptutor.utils.latex.json_escape import (
    _AMBIGUOUS as _TEX_AMBIGUOUS_COMMANDS,
    sanitize_latex_json_escapes,
)

#: Four hex digits after ``\u`` make it a JSON unicode escape.
_HEX4 = re.compile(r"[0-9a-fA-F]{4}")
#: The control word that follows a backslash, if any.
_WORD = re.compile(r"[A-Za-z]+")
#: Proof that a backslash in this text is LaTeX, not JSON escaping. A document
#: that JSON-escaped its maths has ``\\begin``; one that did not has
#: ``\begin`` or ``\pi``. Only in the second does a ``\\`` mean a row break
#: rather than one escaped backslash — so only then is it preserved.
_LATEX_HINT = re.compile(
    r"(?<!\\)(?:\\\\)*\\(?:"
    r"[\(\[\{]"
    r"|begin\s*\{|end\s*\{"
    r"|(?:frac|sqrt|left|right|text|mathrm|mathbf|sum|int|partial|infty)\b"
    r"|(?:alpha|beta|gamma|delta|theta|lambda|mu|sigma|pi|times|cdot|nabla)\b"
    r")"
)

#: LaTeX commands whose first letter is ``n`` or ``t``. ``\n``/``\t`` are the
#: only escapes a model legitimately writes both ways, so the word that
#: follows decides: ``\theta`` is maths, ``\nNext sentence`` is a newline.
_LATEX_N_OR_T = frozenset(
    """
    nabla ne nearrow neg neq newline nexists ngeq nleq nmid not notin
    nparallel nprec nsim nsubseteq nsucc nsupseteq ntriangleleft
    ntriangleright nu nvdash nwarrow
    tan tanh tau tbinom text textbf textcolor textit textmd textnormal
    textrm textsf textstyle texttt tfrac therefore theta thickapprox
    thicksim thickspace thinspace tilde times tiny top triangle
    triangledown triangleleft trianglelefteq triangleq triangleright
    twoheadleftarrow twoheadrightarrow
    """.split()
) | frozenset(cmd for cmd in _TEX_AMBIGUOUS_COMMANDS if cmd[:1] in {"n", "t"})


def preserve_latex_escapes(text: str) -> str:
    """Escape the literal backslashes in malformed tool arguments.

    A backslash that starts a JSON escape (``"``, ``\\``, ``/``, ``uXXXX``,
    and ``n``/``t`` before a non-command word) is kept as written; every other
    backslash came from prose — LaTeX — and is doubled so decoding leaves a
    backslash in the value instead of an invisible control character.
    """
    if "\\" not in text:
        return text

    # A backslash escaped as JSON and a LaTeX row break look the same on the
    # wire. Only the presence of unescaped maths elsewhere decides which one
    # this document means.
    row_breaks_are_literal = _LATEX_HINT.search(text) is not None

    out: list[str] = []
    index = 0
    end = len(text)

    while index < end:
        char = text[index]
        if char != "\\" or index + 1 >= end:
            out.append(char)
            index += 1
            continue

        following = text[index + 1]

        if following in '"\\/':
            if following == "\\" and row_breaks_are_literal:
                out.append("\\\\\\\\")
            else:
                out.append(char)
                out.append(following)
            index += 2
            continue

        if following == "u" and _HEX4.fullmatch(text[index + 2 : index + 6]):
            out.append(text[index : index + 6])
            index += 6
            continue

        if following == "r" and text[index + 2 : index + 4] == "\\n":
            # A Windows line ending written as escapes (`\r\n`), not `\right`.
            out.append(text[index : index + 4])
            index += 4
            continue

        if following in "nt":
            word = _WORD.match(text, index + 1)
            if word is None or word.group(0) not in _LATEX_N_OR_T:
                out.append(char)
                out.append(following)
                index += 2
                continue

        # Not a JSON escape: a LaTeX control sequence. Keep the backslash.
        out.append("\\\\")
        out.append(following)
        index += 2

    return "".join(out)


def loads_strict_preserving_latex(text: str) -> Any:
    """Decode strict JSON, rescuing single-backslash LaTeX control words.

    Raises the underlying :func:`json.loads` exception when *text* is not valid
    JSON so callers can route malformed payloads through repair logging.
    """
    parsed = json.loads(text)
    if "\\" in text:
        sanitized = sanitize_latex_json_escapes(text)
        if sanitized != text:
            candidate = preserve_latex_escapes(text) if _LATEX_HINT.search(text) else sanitized
            try:
                return json.loads(candidate)
            except (TypeError, ValueError, RecursionError):
                try:
                    return json.loads(sanitized)
                except (TypeError, ValueError, RecursionError):
                    pass
    return parsed


def repair_tool_arguments(text: str) -> Any:
    """Repair malformed argument text, keeping the LaTeX it carries."""
    preserved = preserve_latex_escapes(text)
    try:
        return json.loads(preserved)
    except (TypeError, ValueError, RecursionError):
        return json_repair.loads(preserved)


def load_tool_arguments(arguments: Any) -> Any:
    """Parse argument text, strict JSON first with LaTeX-safe repair fallback."""
    if not isinstance(arguments, str):
        return arguments
    try:
        return loads_strict_preserving_latex(arguments)
    except (TypeError, ValueError, RecursionError):
        return repair_tool_arguments(arguments)


__all__ = [
    "load_tool_arguments",
    "loads_strict_preserving_latex",
    "preserve_latex_escapes",
    "repair_tool_arguments",
]
