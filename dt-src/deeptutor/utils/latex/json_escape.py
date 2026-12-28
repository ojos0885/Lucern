"""Repair single TeX backslashes in model-generated JSON string tokens."""

import re

from .spec_loader import academic_spec

_WORD = re.compile(r"[A-Za-z]+")
_RELATION = re.compile(r'[ \t]*(?:[=<>~\\{"]|$)')
_HEX = re.compile(r"^[0-9a-fA-F]{4}")
# These legal JSON escape prefixes also begin common TeX control words.
_AMBIGUOUS = frozenset(
    """
alpha beta begin bar boldsymbol bf binom big bigl bigr bigg biggl biggr box boxed
bmod bot bowtie breve backslash blacktriangle bullet bigcap bigcup bigoplus bigotimes bigvee bigwedge
frac fbox flat flatfrac forall footnote footnotesize frown
nabla neq neg nexists norm natural newcommand newline nmid notin notag nonumber nleq ngeq nless ngtr ncong nsim
rho right rightarrow rightleftharpoons rangle rbrace rceil rfloor rm roman ref renewcommand rule raisebox
times text textrm textbf textit textsf texttt textnormal textstyle tfrac theta tau therefore
tilde top tag tan tanh triangle triangleq triangleleft triangleright tiny tt tbinom
underbrace underline underset uparrow updownarrow usepackage unicode
""".split()
)


def sanitize_latex_json_escapes(text: str) -> str:
    spec = academic_spec()
    out: list[str] = []
    quoted = False
    in_inline_math = False
    start = 0
    previous_string = ""
    after_key = False
    math_field = False
    pos = 0
    while pos < len(text):
        char = text[pos]
        if char == '"':
            if quoted:
                previous_string = text[start:pos]
                after_key = False
                in_inline_math = False
            else:
                math_field = after_key and previous_string in {
                    "transcription_latex",
                    "tex",
                    "latex",
                    "conditionLatex",
                    "clozeMaskLatex",
                    "keyResultLatex",
                }
                start = pos + 1
                in_inline_math = False
            quoted = not quoted
        elif not quoted and not char.isspace():
            after_key = char == ":"
        elif quoted and char == "$":
            # Toggle inline/display math context inside any JSON string so `\to`, `\ne`, `\nu`, `\ni`, `\not`
            # inside `$...$` or `$$...$$` are protected across ALL fields (question, explanation, answer, etc.).
            if pos + 1 < len(text) and text[pos + 1] == "$":
                out.append("$$")
                pos += 2
                in_inline_math = not in_inline_math
                continue
            in_inline_math = not in_inline_math
        if not quoted or char != "\\" or pos + 1 == len(text):
            out.append(char)
            pos += 1
            continue
        esc = text[pos + 1]
        if esc in '"\\/':
            out.append(text[pos : pos + 2])
            pos += 2
            continue
        word = _WORD.match(text, pos + 1)
        command = word[0] if word else ""
        short_command = command in {"ne", "nu", "ni", "to", "not"}
        short_tex = (
            (math_field or in_inline_math)
            and short_command
            and (command != "not" or _RELATION.match(text, pos + 4))
        )
        if esc == "u" and _HEX.match(text[pos + 2 : pos + 6]):
            valid = True
        elif short_command:
            # At a math opener, JSON newline + e^x cannot be an infix "not equal".
            exp_on_new_line = (
                in_inline_math
                and command == "ne"
                and text[pos - 1] == "$"
                and text.startswith("^", pos + 3)
            )
            valid = not short_tex or exp_on_new_line
        else:
            valid = (
                esc in "bfnrt"
                and command not in _AMBIGUOUS
                and "\\" + command not in spec["katex_macros"]
                and "\\" + command not in spec["extended_macros"]
            )
        out.append("\\" if valid else "\\\\")
        pos += 1
    return "".join(out)
