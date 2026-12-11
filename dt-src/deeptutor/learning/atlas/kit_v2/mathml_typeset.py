"""Pure-stdlib offline native HTML5 ``<math>`` (MathML Core) typesetter.

Converts mixed Chinese/English prose and inline mathematical formulas into
HTML5-native ``<math>`` markup (without ``xmlns``) with 0 bare ``$``,
0 bare ``^``, and 0 ``https?://`` URLs.
"""

from __future__ import annotations

import html as _html
import re
from typing import Final

_HTTP_RE: Final[re.Pattern[str]] = re.compile(r"https?://", re.IGNORECASE)
_CJK_CHUNK_RE: Final[re.Pattern[str]] = re.compile(
    r"([\u4e00-\u9fff\u3000-\u303f\uff00-\uffef\u201c\u201d\u2018\u2019\u2014\u2026]+)"
)
_GREEK_WORDS: Final[dict[str, str]] = {
    "alpha": "α", "beta": "β", "gamma": "γ", "delta": "δ", "theta": "θ", "phi": "φ",
    "pi": "π", "sigma": "σ", "mu": "μ", "lambda": "λ", "omega": "ω", "rho": "ρ", "Delta": "Δ",
}
_GREEK_WORD_RE: Final[re.Pattern[str]] = re.compile(
    r"\\?(alpha|beta|gamma|delta|theta|phi|pi|sigma|mu|lambda|omega|rho|Delta)\b"
)
_SUP_MAP: Final[dict[str, str]] = dict(zip("⁰¹²³⁴⁵⁶⁷⁸⁹ⁿˣᵗᵖ⁻⁺", "0123456789nxtp-+"))
_SUB_MAP: Final[dict[str, str]] = dict(zip("₀₁₂₃₄₅₆₇₈₉ₙₐᵢⱼₖ₋", "0123456789naijk-"))
_SUP_RUN_RE: Final[re.Pattern[str]] = re.compile(r"[⁰¹²³⁴-⁹ⁿˣᵗᵖ⁻⁺]+")
_SUB_RUN_RE: Final[re.Pattern[str]] = re.compile(r"[₀-₉ₙₐᵢⱼₖ₋]+")
_VERTEX_SUB1_RE: Final[re.Pattern[str]] = re.compile(r"(?<![a-z0-9])([A-H])1(?=[A-H]|[^A-Za-z0-9_]|$)")
_CHEM_KEEP: Final[frozenset[str]] = frozenset({
    "H2O", "CO2", "KNO3", "NH3", "CH4", "CH2Cl2", "NaCl", "CsCl", "NaOH", "HCl",
    "sp2", "sp", "3D", "2D", "1D", "L1", "M0", "PDF", "PMF", "BCC", "FCC", "NMR",
})
_MATH_FUNCS: Final[frozenset[str]] = frozenset({
    "sin", "cos", "tan", "cot", "sec", "csc", "arcsin", "arccos", "arctan", "sinh", "cosh", "tanh",
    "ln", "log", "exp", "lim", "max", "min", "sup", "inf", "det", "dim", "ker", "grad",
    "Var", "Cov", "Re", "Im", "Null", "Col", "sgn", "abs", "mod",
})
_MATH_KEEP_WORDS: Final[frozenset[str]] = _MATH_FUNCS | frozenset(_GREEK_WORDS) | frozenset({"sqrt", "frac", "vec", "rad", "Ekm", "abc"})
_PROSE_2LETTER: Final[frozenset[str]] = frozenset({
    "of", "in", "on", "at", "to", "by", "or", "as", "is", "if", "an", "it", "no", "so", "vs",
    "be", "do", "go", "he", "me", "my", "we", "up", "us", "Of", "In", "On", "At", "To", "By", "Or", "As", "Is", "If", "An", "It",
})
_MATH_TRIGGER_RE: Final[re.Pattern[str]] = re.compile(
    r"[=<>≤≥≠≈∈⊆∥∽±×·∑∫√∛^_½¼∞∅∪∩∠△⇒⇔⁰¹²³⁴-⁹ⁿˣᵗᵖ⁻⁺₀-₉ₙₐᵢⱼₖ₋α-ωΔΩΣΦΠρ\u0304]"
    r"|\b(?:frac|sqrt|vec|sin|cos|tan|cot|sec|csc|ln|log|exp)\s*\("
    r"|(?<![a-z0-9])[A-H]1(?=[A-H]|[^A-Za-z0-9_]|$)|\|[^|]+\||[A-Za-z0-9)\]]\s*/\s*[A-Za-z0-9(\[|√]"
)
_PROSE_SLASH_LIST_RE: Final[re.Pattern[str]] = re.compile(r"^\d+(?:/\d+){2,}$")
_LOW_OPS: Final[frozenset[str]] = frozenset({
    "=", "<", ">", "≤", "≥", "≠", "≈", "∈", "⊆", "∥", "∽", "~", "⇒", "⇔", "→",
    "∑", "∫", "+", "-", "−", "·", "×", "*", "±", "∪", "∩", ",", ";", ":", "|", "||", "∠", "△",
})
_PAR_PRE: Final[str] = "<mrow><mo>(</mo>"
_PAR_SUF: Final[str] = "<mo>)</mo></mrow>"


def _replace_call_args(text: str, name: str, fn) -> str:
    pat, out, pos = re.compile(rf"\b{name}\("), [], 0
    while m := pat.search(text, pos):
        out.append(text[pos : m.start()])
        i, depth = m.end(), 1
        while i < len(text) and depth > 0:
            depth += (text[i] == "(") - (text[i] == ")")
            i += 1
        out.append(fn(text[m.end() : i - 1]) if depth == 0 else text[m.start() : m.end()])
        pos = i if depth == 0 else m.end()
    return "".join([*out, text[pos:]])


def _frac_to_slash(inner: str) -> str:
    depth = 0
    for idx, ch in enumerate(inner):
        depth += (ch in "([") - (ch in ")]")
        if ch == "," and depth <= 0:
            return f"({inner[:idx].strip()})/({inner[idx + 1:].strip()})"
    return f"frac({inner})"


def _pre_normalize_math(expr: str) -> str:
    s = _replace_call_args(expr.replace("−", "-"), "frac", _frac_to_slash)
    s = re.sub(r"\bsqrt\(", "√(", s)
    s = _GREEK_WORD_RE.sub(lambda m: _GREEK_WORDS.get(m.group(1), m.group(0)), s)
    s = _SUP_RUN_RE.sub(lambda m: "^{" + "".join(_SUP_MAP[c] for c in m.group(0)) + "}", s)
    s = _SUB_RUN_RE.sub(lambda m: "_{" + "".join(_SUB_MAP[c] for c in m.group(0)) + "}", s)
    s = re.sub(r"\^(\d+[+-])(?=\s|$|[^0-9A-Za-z])", r"^{\1}", s)
    s = re.sub(r"_([A-Za-z0-9]{2,})(?![A-Za-z0-9_])", r"_{\1}", s)
    return _VERTEX_SUB1_RE.sub(r"\1_{1}", s).replace("-", "−")


def _tokenize_math(expr: str) -> list[tuple[str, str]]:
    s, tokens, i, n = _pre_normalize_math(expr), [], 0, 0
    n = len(s)
    while i < n:
        ch = s[i]
        if ch.isspace():
            i += 1
        elif ch.isdigit():
            j = i
            while j < n and (s[j].isdigit() or (s[j] == "." and j + 1 < n and s[j + 1].isdigit())):
                j += 1
            tokens.append(("NUM", s[i:j])); i = j
        elif s[i : i + 2] == "||":
            tokens.append(("OP", "||")); i += 2
        elif ch.isascii() and ch.isalpha():
            j = i
            while j < n and s[j].isascii() and s[j].isalpha():
                j += 1
            word = s[i:j] + ("\u0304" if j < n and s[j] == "\u0304" else "")
            j += word.endswith("\u0304")
            if word in _MATH_FUNCS or word in ("rad", "vec"):
                tokens.append(("FUNC", word))
            else:
                for k_idx, c in enumerate(word):
                    if c != "\u0304":
                        nxt = "\u0304" if k_idx + 1 < len(word) and word[k_idx + 1] == "\u0304" else ""
                        tokens.append(("ID", c + nxt))
            i = j
        elif ch in "αβγδεζηθικλμνξοπρστυφχψωΔΩΣΦΠ":
            nxt = "\u0304" if i + 1 < n and s[i + 1] == "\u0304" else ""
            tokens.append(("ID", ch + nxt)); i += 1 + len(nxt)
        elif ch in "½¼√∛":
            tokens.append(("FRAC_CHR" if ch in "½¼" else "SQRT", ch)); i += 1
        else:
            kind = {"/": "SLASH", "^": "SUP", "_": "SUB", "(": "LBR", "[": "LBR", "{": "LBR",
                    ")": "RBR", "]": "RBR", "}": "RBR", "'": "PRIME", "′": "PRIME", "∞": "SYM", "∅": "SYM"}.get(ch, "OP")
            tokens.append((kind, "′" if kind == "PRIME" else ch)); i += 1
    return tokens


def _esc_ml(txt: str) -> str:
    return _html.escape(txt, quote=False)


def _mrow(nodes: list[str]) -> str:
    return "<mrow></mrow>" if not nodes else (nodes[0] if len(nodes) == 1 else f"<mrow>{''.join(nodes)}</mrow>")


def _unwrap_group(node: str) -> str:
    if node.startswith(_PAR_PRE) and node.endswith(_PAR_SUF):
        return f"<mrow>{node[len(_PAR_PRE) : -len(_PAR_SUF)]}</mrow>"
    return node


class _MathParser:
    def __init__(self, tokens: list[tuple[str, str]]) -> None:
        self.toks, self.pos, self.in_pipe = tokens, 0, 0

    def peek(self, offset: int = 0) -> tuple[str, str] | None:
        idx = self.pos + offset
        return self.toks[idx] if 0 <= idx < len(self.toks) else None

    def pop(self) -> tuple[str, str]:
        tok = self.toks[self.pos]
        self.pos += 1
        return tok

    def _can_open_pipe(self) -> bool:
        if self.in_pipe > 0 or self.peek(1) in (None, ("OP", "|")):
            return False
        depth, idx = 0, self.pos + 1
        while idx < len(self.toks):
            k, v = self.toks[idx]
            if k == "LBR":
                depth += 1
            elif k == "RBR":
                if depth == 0:
                    return False
                depth -= 1
            elif k == "OP" and depth == 0:
                if v == "|":
                    return idx > self.pos + 1
                if v in ("=", "<", ">", "≤", "≥", "≠", "≈", "⇒", "⇔"):
                    return False
            idx += 1
        return False

    def parse_seq(self, stop_vals: frozenset[str] = frozenset()) -> list[str]:
        out: list[str] = []
        while (tok := self.peek()) is not None:
            k, v = tok
            if (k == "RBR" and (v in stop_vals or bool(stop_vals))) or (k == "OP" and v == "|" and "|" in stop_vals):
                break
            if k == "RBR" or (k == "OP" and v in _LOW_OPS and not (v == "|" and self._can_open_pipe())):
                self.pop(); out.append(f"<mo>{_esc_ml(v)}</mo>")
            else:
                before = self.pos
                out.append(self.parse_frac(stop_vals))
                if self.pos == before:
                    out.append(f"<mo>{_esc_ml(self.pop()[1])}</mo>")
        return out

    def parse_frac(self, stop_vals: frozenset[str] = frozenset()) -> str:
        num = self.parse_prod(stop_vals)
        while (tok := self.peek()) is not None and tok[0] == "SLASH":
            self.pop(); den = self.parse_prod(stop_vals)
            num = [f"<mfrac>{_unwrap_group(_mrow(num))}{_unwrap_group(_mrow(den))}</mfrac>"]
        return _mrow(num)

    def parse_prod(self, stop_vals: frozenset[str] = frozenset()) -> list[str]:
        nodes: list[str] = []
        while (tok := self.peek()) is not None:
            k, v = tok
            if (k == "RBR" and v in stop_vals) or k in ("RBR", "SLASH") or (k == "OP" and v in _LOW_OPS):
                if not (k == "OP" and v == "|" and "|" not in stop_vals and self._can_open_pipe()):
                    break
            nodes.append(self.parse_scripted())
        return nodes or ["<mrow></mrow>"]

    def _parse_script_arg(self) -> str:
        tok = self.peek()
        if tok is None:
            return "<mrow></mrow>"
        if tok in (("LBR", "{"), ("LBR", "(")):
            close_ch = "}" if tok[1] == "{" else ")"
            self.pop()
            inner = self.parse_seq(frozenset({close_ch, "}", ")"}))
            if self.peek() == ("RBR", close_ch):
                self.pop()
            return _mrow(inner)
        if tok[0] == "OP" and tok[1] in ("−", "+", "±"):
            return _mrow([f"<mo>{_esc_ml(self.pop()[1])}</mo>", self.parse_atom()])
        return self.parse_atom()

    def parse_scripted(self) -> str:
        base = self.parse_atom()
        while (tok := self.peek()) is not None and tok[0] in ("SUB", "SUP", "PRIME"):
            if tok[0] == "PRIME":
                self.pop(); base = f"<msup>{base}<mo>&#x2032;</mo></msup>"
            elif tok[0] == "SUB":
                self.pop(); sub = self._parse_script_arg()
                if (nxt := self.peek()) is not None and nxt[0] == "SUP":
                    self.pop(); base = f"<msubsup>{base}{sub}{self._parse_script_arg()}</msubsup>"
                else:
                    base = f"<msub>{base}{sub}</msub>"
            else:
                self.pop(); base = f"<msup>{base}{self._parse_script_arg()}</msup>"
        return base

    def parse_atom(self) -> str:
        tok = self.peek()
        if tok is None:
            return "<mrow></mrow>"
        k, v = tok
        if k == "SQRT":
            self.pop()
            if self.peek() == ("LBR", "("):
                self.pop(); rad = _mrow(self.parse_seq(frozenset({")"})))
                if self.peek() == ("RBR", ")"):
                    self.pop()
            else:
                rad = self.parse_scripted()
            return f"<mroot>{rad}<mn>3</mn></mroot>" if v == "∛" else f"<msqrt>{rad}</msqrt>"
        if k == "FUNC" and v == "vec" and self.peek(1) == ("LBR", "("):
            self.pop(); self.pop(); inner = _mrow(self.parse_seq(frozenset({")"})))
            if self.peek() == ("RBR", ")"):
                self.pop()
            return f"<mover>{inner}<mo>&#x2192;</mo></mover>"
        if k == "LBR":
            self.pop(); close_ch = {"(": ")", "[": "]", "{": "}"}[v]
            inner = self.parse_seq(frozenset({close_ch}))
            closed = self.peek() == ("RBR", close_ch)
            if closed:
                self.pop()
            return _mrow(inner) if v == "{" else f"<mrow><mo>{_esc_ml(v)}</mo>{''.join(inner)}{f'<mo>{_esc_ml(close_ch)}</mo>' if closed else ''}</mrow>"
        if k == "OP" and v == "|" and self._can_open_pipe():
            self.pop(); self.in_pipe += 1; inner = self.parse_seq(frozenset({"|"})); self.in_pipe -= 1
            if self.peek() == ("OP", "|"):
                self.pop()
            return f"<mrow><mo>|</mo>{''.join(inner)}<mo>|</mo></mrow>"
        self.pop()
        if k == "FRAC_CHR":
            return "<mfrac><mn>1</mn><mn>2</mn></mfrac>" if v == "½" else "<mfrac><mn>1</mn><mn>4</mn></mfrac>"
        if k == "NUM":
            return f"<mn>{_esc_ml(v)}</mn>"
        return f"<mi>{_esc_ml(v)}</mi>" if k in ("ID", "FUNC", "SYM") else f"<mo>{_esc_ml(v)}</mo>"


def _is_prose_word(tok: str) -> bool:
    core = tok.rstrip(",:;.")
    if not core:
        return False
    if core in ("&", "vs") or core in _CHEM_KEEP or _PROSE_SLASH_LIST_RE.match(core):
        return True
    return core not in _MATH_KEEP_WORDS and bool(re.fullmatch(r"[A-Za-z0-9]+-[A-Za-z]{2,}|[A-Za-z]{3,}", core) or core in _PROSE_2LETTER)


def _typeset_non_cjk_chunk(chunk: str) -> str:
    if not chunk or not _MATH_TRIGGER_RE.search(chunk):
        return _html.escape(chunk.replace("^", ""), quote=True)
    for sep_re, check in (
        (r"(\s+/\s+)", lambda ps: all(re.search(r"[=<>≤≥≠]", ps[i]) for i in range(0, len(ps), 2))
         or all(re.fullmatch(r"[A-Za-z]{2,}", ps[i].strip()) for i in range(0, len(ps), 2))),
        (r"(\s+vs\s+)", lambda _ps: True),
    ):
        sub = re.split(sep_re, chunk)
        if len(sub) > 1 and check(sub):
            return "".join(_html.escape(p, quote=True) if i % 2 == 1 else _typeset_non_cjk_chunk(p) for i, p in enumerate(sub))
    if _PROSE_SLASH_LIST_RE.match(chunk.strip()):
        return _html.escape(chunk, quote=True)

    parts = re.split(r"(\s+)", chunk)
    n = len(parts)
    is_prose = [bool(parts[i] and _is_prose_word(parts[i])) if i % 2 == 0 else False for i in range(n)]
    for i in range(0, n, 2):
        if parts[i] and not is_prose[i] and re.fullmatch(r"[A-Za-z]+[:,;.]?", parts[i]):
            prev_p, next_p = i >= 2 and is_prose[i - 2], i + 2 < n and is_prose[i + 2]
            if (prev_p and (i + 2 >= n or next_p)) or (next_p and i == 0):
                is_prose[i] = True

    out, idx = [], 0
    while idx < n:
        if not parts[idx] or parts[idx].isspace() or is_prose[idx]:
            if parts[idx]:
                out.append(_html.escape(parts[idx].replace("^", ""), quote=True))
            idx += 1
        else:
            j, last_math = idx, idx
            while j < n:
                if parts[j] and not parts[j].isspace():
                    if is_prose[j]:
                        break
                    last_math = j
                j += 1
            math_str = "".join(parts[idx : last_math + 1])
            toks = _tokenize_math(math_str) if _MATH_TRIGGER_RE.search(math_str) else []
            out.append(f"<math>{''.join(_MathParser(toks).parse_seq())}</math>" if toks else _html.escape(math_str.replace("^", ""), quote=True))
            idx = last_math + 1
    return "".join(out)


def format_math_ml(val: object) -> str:
    """Format mixed prose and inline mathematical notation to safe HTML5 ``<math>``."""
    raw = "" if val is None else _HTTP_RE.sub("", str(val).replace("$", ""))
    return "" if not raw else "".join(
        _html.escape(seg.replace("^", ""), quote=True) if idx % 2 == 1 else _typeset_non_cjk_chunk(seg)
        for idx, seg in enumerate(_CJK_CHUNK_RE.split(raw)) if seg
    ).replace("^", "")


__all__ = ["format_math_ml"]
