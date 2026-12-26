"""Deterministic STEM Math Verifier & PDF Formula Vision Helper (Round 61 — P1 Guardrail).

Eliminates single-pass LLM mental-math hallucinations in question harvesting,
micro-checks, and tutoring by combining:
1. Safe AST-whitelisted LaTeX/math expression evaluation (zero `eval()`).
2. Pure-Python numerical calculus verification (composite Simpson's quadrature for
   definite integrals `\\int_a^b f(x) dx` and two-sided probing for `\\lim_{x->c} f(x)`).
3. Multi-point functional identity testing for algebraic/symbolic answers.
4. PDF formula-garble detection (`pymupdf` Type1/PUA/fragmented math) + rendered
   page PNG data-URL loading so AI & learners see intact formulas.
"""

from __future__ import annotations

import ast
import base64
from collections.abc import Mapping, Sequence
from decimal import Decimal
from fractions import Fraction
import logging
import math
import operator
import re
from typing import Any

logger = logging.getLogger(__name__)

_ALLOWED_BINOPS: dict[type[ast.operator], Any] = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
    ast.Pow: operator.pow,
}
_ALLOWED_UNARYOPS: dict[type[ast.unaryop], Any] = {
    ast.UAdd: operator.pos,
    ast.USub: operator.neg,
}
_SAFE_FUNCS: dict[str, Any] = {
    "sin": math.sin,
    "cos": math.cos,
    "tan": math.tan,
    "asin": math.asin,
    "acos": math.acos,
    "atan": math.atan,
    "sinh": math.sinh,
    "cosh": math.cosh,
    "tanh": math.tanh,
    "exp": math.exp,
    "ln": math.log,
    "log": math.log,
    "log10": math.log10,
    "sqrt": math.sqrt,
    "abs": abs,
}
_SAFE_CONSTS: dict[str, float] = {
    "pi": math.pi,
    "e": math.e,
}
_FUNC_NAMES = (
    "asin", "acos", "atan", "sinh", "cosh", "tanh",
    "sin", "cos", "tan", "exp", "log10", "ln", "log", "sqrt", "abs",
)
_FUNC_SET = frozenset(_FUNC_NAMES)
_FUNC_ALT = "|".join(_FUNC_NAMES)
_PREFIX_FN_ALT = "asin|acos|atan|sinh|cosh|tanh|log10|sin|cos|tan|ln|lg|log|exp|sqrt|abs"
_NO_LOG10_ALT = "|".join(f for f in _FUNC_NAMES if f != "log10")
_GREEK_CMD_MAP: dict[str, str] = {
    "varphi": "phi",
    "lambda": "lam",
    "theta": "theta",
    "alpha": "alpha",
    "beta": "beta",
    "gamma": "gamma",
    "delta": "delta",
    "phi": "phi",
    "psi": "psi",
    "omega": "omega",
    "mu": "mu",
    "sigma": "sigma",
    "tau": "tau",
    "rho": "rho",
    "eta": "eta",
    "xi": "xi",
    "pi": "pi",
}
_GREEK_NAMES = frozenset(v for k, v in _GREEK_CMD_MAP.items() if k != "pi")
_GREEK_ALT = "|".join(sorted(_GREEK_NAMES, key=len, reverse=True))
_GREEK_CMD_ALT = "|".join(sorted(_GREEK_CMD_MAP, key=len, reverse=True))
_IDENT_RE = rf"(?:(?:{_GREEK_ALT})(?:_[a-zA-Z0-9]{{1,6}}|[0-9]{{1,4}})?|[a-zA-Z](?:_[a-zA-Z0-9]{{1,6}}|[0-9]{{1,4}})?)"
_SYM_WHITELIST_RE = re.compile(rf"^(?:{_GREEK_ALT}|[a-zA-Z])(?:_[a-zA-Z0-9]{{1,6}}|[0-9]{{1,4}})?$")
_RESERVED_2 = frozenset({"pi", "ln", "oo", "mu", "xi"})
_KNOWN_WORDS = _FUNC_SET | _GREEK_NAMES | {"pi", "oo", "ln", "lg", "lam", "binomial", "comb", "gcd"}
_SCI_LITERAL_RE = re.compile(r"(?<![A-Za-z0-9_.])(?:\d+\.?\d*|\.\d+)[eE][+-]?\d+")
_MAX_SCI_ABS_EXP = 300
_EXP_TERM_CAP = 64
_MUL_TERM_CAP = 64
_EQ_TERM_CAP = 24


def _has_oversized_sci_exp(text: str) -> bool:
    for m in _SCI_LITERAL_RE.finditer(text or ""):
        _, exp_s = re.split(r"[eE]", m.group(0), maxsplit=1)
        try:
            if abs(int(exp_s)) > _MAX_SCI_ABS_EXP:
                return True
        except ValueError:
            return True
    return False


def _scan_balanced(s: str, pos: int, open_ch: str, close_ch: str) -> tuple[str, int] | None:
    if pos >= len(s) or s[pos] != open_ch:
        return None
    depth = 0
    for i in range(pos, len(s)):
        if s[i] == open_ch:
            depth += 1
        elif s[i] == close_ch:
            depth -= 1
            if depth == 0:
                return s[pos + 1 : i], i + 1
    return None


def _rscan_balanced(text: str, close_pos: int, open_ch: str, close_ch: str) -> int | None:
    if close_pos < 0 or close_pos >= len(text) or text[close_pos] != close_ch:
        return None
    depth = 0
    for i in range(close_pos, -1, -1):
        if text[i] == close_ch:
            depth += 1
        elif text[i] == open_ch:
            depth -= 1
            if depth == 0:
                return i
    return None


def _ends_with_fn_or_log(before: str) -> bool:
    pos = len(before.rstrip())
    if pos == 0:
        return False
    if before[pos - 1] in "})":
        open_ch, close_ch = ("{", "}") if before[pos - 1] == "}" else ("(", ")")
        o = _rscan_balanced(before, pos - 1, open_ch, close_ch)
        if o is not None:
            m_pow = re.search(r"(?:\^|\*\*)\s*$", before[:o])
            if m_pow:
                pos = len(before[: m_pow.start()].rstrip())
    else:
        m_bare_exp = re.search(r"(?:\^|\*\*)\s*(?:-?\d+|-?[a-zA-Z])$", before[:pos])
        if m_bare_exp:
            pos = len(before[: m_bare_exp.start()].rstrip())
    if pos == 0:
        return False
    head = before[:pos]
    if head.endswith("}"):
        o = _rscan_balanced(head, len(head) - 1, "{", "}")
        if o is not None and re.search(r"(?<![A-Za-z_])\\?log_$", head[:o]):
            return True
    return bool(
        re.search(rf"(?<![A-Za-z_])(?:\\?log_[A-Za-z0-9_]+|\\?(?:{_FUNC_ALT}))$", head)
    )


def _preprocess_abs(s: str) -> str:
    for _ in range(6):
        ns = re.sub(r"\\left\s*\|((?:(?!\\left\s*\||\\right\s*\||\|).)+?)\\right\s*\|", r" abs(\1) ", s)
        ns = re.sub(r"\\lvert((?:(?!\\lvert|\\rvert).)+?)\\rvert", r" abs(\1) ", ns)
        if ns != s:
            s = ns
            continue
        bars = [i for i, ch in enumerate(s) if ch == "|" and not re.search(r"\\(?:left|right)\s*$", s[:i])]
        if len(bars) < 2:
            break
        parts: list[str] = []
        last, k, changed = 0, 0, False
        while k + 1 < len(bars):
            a, b = bars[k], bars[k + 1]
            inner = s[a + 1 : b].strip()
            if (
                inner
                and inner.count("(") == inner.count(")")
                and inner.count("{") == inner.count("}")
                and not re.match(r"^[*\/^)\}=,]", inner)
                and not re.search(r"(?:[+\-*\/^(\{=,]|\\(?:cdot|times))\s*$", inner)
            ):
                parts.append(s[last:a])
                parts.append(f" abs({inner}) ")
                last = b + 1
                k += 2
                changed = True
            else:
                k += 1
        if not changed:
            break
        parts.append(s[last:])
        s = "".join(parts)
    return s


def _rewrite_fn_powers(s: str) -> str:
    head_re = re.compile(rf"(?:\\|(?<![A-Za-z_]))({_FUNC_ALT})\s*(?:\^|\*\*)\s*")
    bare_exp_re = re.compile(r"(-?\d+(?=\s*[\(\{\\]|\s+)|-?\d|-?[a-zA-Z](?![a-zA-Z0-9_]))")
    bare_re = re.compile(
        rf"(?:(?:[0-9]+(?:\.[0-9]+)?\s*)?(?!(?:{_FUNC_ALT})\b)(?:(?:{_GREEK_ALT})(?:_[a-zA-Z0-9]{{1,6}}|[0-9]{{1,4}})?|pi|[a-zA-Z]{{2,3}}(?![A-Za-z0-9_])|{_IDENT_RE})"
        rf"(?:\s+(?!(?:{_FUNC_ALT})\b)(?:{_IDENT_RE}|pi)(?!\s*\())*|[0-9]+(?:\.[0-9]+)?)"
    )
    out: list[str] = []
    i, n = 0, len(s)
    while i < n:
        m = head_re.match(s, i)
        if not m:
            out.append(s[i])
            i += 1
            continue
        fn, pj = m.group(1), m.end()
        p, j = None, pj
        if pj < n and s[pj] in "({":
            pbal = _scan_balanced(s, pj, s[pj], ")" if s[pj] == "(" else "}")
            if pbal:
                p, j = _rewrite_fn_powers(pbal[0]), pbal[1]
        else:
            em = bare_exp_re.match(s, pj)
            if em:
                p, j = em.group(1), em.end()
        if p is None or (fn in {"sin", "cos", "tan"} and re.sub(r"\s+", "", p) == "-1"):
            out.append(s[i])
            i += 1
            continue
        while j < n and s[j].isspace():
            j += 1
        if j < n and s[j] in "({":
            bal = _scan_balanced(s, j, s[j], ")" if s[j] == "(" else "}")
            if bal:
                out.append(f"({fn}({_rewrite_fn_powers(bal[0])})**({p}))")
                i = bal[1]
                continue
        else:
            fm = re.match(rf"\\?({_FUNC_ALT})\s*\(", s[j:])
            if fm:
                bal = _scan_balanced(s, j + fm.end() - 1, "(", ")")
                if bal:
                    out.append(f"({fn}({fm.group(1)}({_rewrite_fn_powers(bal[0])}))**({p}))")
                    i = bal[1]
                    continue
            fb = re.match(rf"(?:\\?(?!log10(?![0-9]))({_NO_LOG10_ALT})(?=[0-9])|\\?({_FUNC_ALT})\s+)", s[j:])
            if fb:
                bm2 = bare_re.match(s, j + fb.end())
                if bm2 and bm2.group(0):
                    fn2 = fb.group(1) or fb.group(2)
                    out.append(f"({fn}({fn2}({bm2.group(0).strip()}))**({p}))")
                    i = bm2.end()
                    continue
            bm = bare_re.match(s, j)
            if bm and bm.group(0):
                out.append(f"({fn}({bm.group(0).strip()})**({p}))")
                i = bm.end()
                continue
        out.append(s[i])
        i += 1
    return "".join(out)


def _rewrite_log_base(s: str) -> str:
    _EXP_OPT = r"(?:\*\*\s*(?:\([^()]+\)|-?[A-Za-z0-9_]+)|\^\s*(?:\{[^{}]+\}|-?[A-Za-z0-9_]+))?"
    _NON_FN = rf"(?!(?:{_FUNC_ALT})\b)(?:(?:{_GREEK_ALT})(?:_[a-zA-Z0-9]{{1,6}}|[0-9]{{1,4}})?|pi|[a-zA-Z]{{2,3}}(?![A-Za-z0-9_])|{_IDENT_RE})"
    _ATOM_RE = re.compile(rf"(?:(?:[0-9]+(?:\.[0-9]+)?\s*)?{_NON_FN}(?:\s+{_NON_FN}(?!\s*\())*|[0-9]+(?:\.[0-9]+)?){_EXP_OPT}")

    def _parse_log_at(text: str, pos: int):
        n = len(text)
        m = re.match(r"\\?log_", text[pos:])
        if not m:
            return None
        j = pos + m.end()
        if j < n and text[j] == "{":
            bal = _scan_balanced(text, j, "{", "}")
            if not bal:
                return None
            base, j = _rewrite_log_base(bal[0]), bal[1]
        else:
            bm = re.match(rf"(\d+|(?:{_GREEK_ALT}|pi)(?![A-Za-z0-9_])|[a-zA-Z])", text[j:])
            if not bm:
                return None
            base, j = bm.group(1), j + bm.end()
        pow_exp = None
        pm = re.match(r"\s*(?:\*\*|\^)\s*", text[j:])
        if pm:
            pj = j + pm.end()
            if pj < n and text[pj] in "({":
                pbal = _scan_balanced(text, pj, text[pj], ")" if text[pj] == "(" else "}")
                if pbal:
                    pow_exp, j = _rewrite_log_base(pbal[0]), pbal[1]
            else:
                pnum = re.match(r"(-?\d+(?=\s*[\(\{\\]|\s+)|-?\d|-?[a-zA-Z](?![a-zA-Z0-9_]))", text[pj:])
                if pnum:
                    pow_exp, j = pnum.group(1), pj + pnum.end()
        parsed = _parse_arg(text, j)
        if not parsed:
            return None
        arg, end_pos = parsed
        core = f"(ln({arg})/ln({base}))"
        return (f"({core}**({pow_exp}))" if pow_exp is not None else core), end_pos

    def _parse_arg(text: str, pos: int):
        n = len(text)
        while pos < n and text[pos].isspace():
            pos += 1
        if pos >= n:
            return None
        if text[pos] in "({":
            bal = _scan_balanced(text, pos, text[pos], ")" if text[pos] == "(" else "}")
            return (_rewrite_log_base(bal[0]), bal[1]) if bal else None
        if re.match(r"\\?log_", text[pos:]):
            return _parse_log_at(text, pos)
        fm_call = re.match(rf"\\?({_FUNC_ALT})\s*\(", text[pos:])
        if fm_call:
            bal = _scan_balanced(text, pos + fm_call.end() - 1, "(", ")")
            return (f"{fm_call.group(1)}({_rewrite_log_base(bal[0])})", bal[1]) if bal else None
        fm_bare = re.match(rf"(?:\\?(?!log10(?![0-9]))({_NO_LOG10_ALT})(?=[0-9])|\\?({_FUNC_ALT})(?:\s+|(?=\\)))", text[pos:])
        if fm_bare:
            sub = _parse_arg(text, pos + fm_bare.end())
            fn_name = fm_bare.group(1) or fm_bare.group(2)
            return (f"{fn_name}({sub[0]})", sub[1]) if sub else None
        am = _ATOM_RE.match(text, pos)
        if am and am.group(0):
            return am.group(0).strip(), am.end()
        return None

    out: list[str] = []
    i, n = 0, len(s)
    while i < n:
        res = _parse_log_at(s, i)
        if res:
            out.append(res[0])
            i = res[1]
        else:
            out.append(s[i])
            i += 1
    return "".join(out)


def _wrap_fn_call_args(s: str) -> str:
    pat = re.compile(rf"(?<![A-Za-z0-9_])\\?({_FUNC_ALT})\s+({_FUNC_ALT})\s*\(")
    for _ in range(6):
        m = pat.search(s)
        if not m:
            break
        bal = _scan_balanced(s, m.end() - 1, "(", ")")
        if not bal:
            break
        s = s[: m.start()] + f"{m.group(1)}({m.group(2)}({bal[0]}))" + s[bal[1] :]
    return s


def latex_to_python_v2(raw: str) -> str:
    """Convert inline LaTeX / textbook math notation into a safe Python AST expression."""
    s = (raw or "").strip().strip("$").strip()
    s = re.sub(r"\\(?:mathbf|boldsymbol|mathrm)\{([^{}]+)\}", r"\1", s)
    s = _preprocess_abs(s)
    s = re.sub(r"\\(?:left|right|,|;|!|quad|qquad|displaystyle)\b", " ", s)
    s = s.replace("−", "-").replace("×", "*").replace("÷", "/").replace("·", "*")
    s = s.replace("\\cdot", "*").replace("\\times", "*").replace("\\infty", "oo")

    def _greek_sub(m: re.Match[str]) -> str:
        name = _GREEK_CMD_MAP[m.group(1)]
        prev = s[m.start() - 1] if m.start() > 0 else ""
        return (" " + name) if (prev and re.match(r"[A-Za-z0-9)\}]", prev)) else name

    s = re.sub(rf"\\({_GREEK_CMD_ALT})(?![A-Za-z])", _greek_sub, s)
    s = re.sub(r"(?<![A-Za-z_\\])lambda(?![A-Za-z])", "lam", s)
    s = re.sub(r"(\\)?arc(sin|cos|tan)(?![A-Za-z])", lambda m: (m.group(1) or "") + "a" + m.group(2), s)

    _SUB_BASE = rf"(?:{_GREEK_ALT}|[a-zA-Z])"
    s = re.sub(rf"({_SUB_BASE})(?<!log)_\{{([0-9]{{1,4}})\}}(?=[a-zA-Z])", r"\1\2*", s)
    s = re.sub(rf"({_SUB_BASE})(?<!log)_\{{([0-9]{{1,4}})\}}", r"\1\2", s)
    s = re.sub(rf"({_SUB_BASE})(?<!log)_([0-9]{{1,4}})(?=[a-zA-Z])", r"\1\2*", s)
    s = re.sub(rf"({_SUB_BASE})(?<!log)_([0-9]{{1,4}})(?![0-9_])", r"\1\2", s)
    s = re.sub(rf"({_SUB_BASE})(?<!log)_\{{([a-zA-Z][a-zA-Z0-9]{{0,5}})\}}(?=[a-zA-Z])", r"\1_\2*", s)
    s = re.sub(rf"({_SUB_BASE})(?<!log)_\{{([a-zA-Z][a-zA-Z0-9]{{0,5}})\}}", r"\1_\2", s)

    _PREFIX_FN_RE = re.compile(
        rf"(?<![A-Za-z_\\])([a-zA-Z]{{1,2}}?)({_PREFIX_FN_ALT})(?=\s*\(|\s*(?:\^|\*\*)|\s+[A-Za-z0-9\\]|[0-9]|_)"
    )
    s = _PREFIX_FN_RE.sub(
        lambda m: m.group(0) if (m.group(1) + m.group(2)).lower() in _KNOWN_WORDS else f"{m.group(1)}*{m.group(2)}",
        s,
    )
    s = re.sub(
        r"(?:\\|(?<![A-Za-z_]))lg",
        lambda m: r"\log10 " if (m.end() < len(s) and s[m.end()].isalnum()) else r"\log10",
        s,
    )

    def _lead_sep(text: str, start: int) -> str:
        before = text[:start].rstrip()
        if not before or before[-1] not in "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789_)}":
            return ""
        return " " if _ends_with_fn_or_log(before) else "*"

    def _rewrite_e_pow(text: str) -> str:
        out: list[str] = []
        i, n = 0, len(text)
        while i < n:
            if (
                text[i] == "e"
                and (i == 0 or text[i - 1] not in ("\\", "_"))
                and not re.search(r"_[A-Za-z0-9]*$", text[:i])
            ):
                m = re.match(r"\s*\^\s*", text[i + 1 :])
                if m:
                    j = i + 1 + m.end()
                    arg, end_pos = None, None
                    if j < n and text[j] in "{(":
                        bal = _scan_balanced(text, j, text[j], "}" if text[j] == "{" else ")")
                        if bal:
                            arg, end_pos = _rewrite_e_pow(bal[0]), bal[1]
                    else:
                        am = re.match(r"-?[a-zA-Z0-9_]+", text[j:])
                        if am:
                            arg, end_pos = am.group(0), j + am.end()
                    if arg is not None and end_pos is not None:
                        prefix = "".join(out)
                        sep = _lead_sep(prefix, len(prefix))
                        if sep == "*":
                            out.append("*")
                        elif sep == " " and (not prefix or not prefix[-1].isspace()):
                            out.append(" ")
                        out.append(f"exp({arg})")
                        i = end_pos
                        continue
            out.append(text[i])
            i += 1
        return "".join(out)

    for _ in range(4):
        ns = _rewrite_e_pow(s)
        ns = re.sub(r"(?<!e)\^\s*\{([^{}]+)\}", r"**(\1)", ns)
        if ns == s:
            break
        s = ns
    s = re.sub(r"\^\s*\{([^{}]+)\}", r"**(\1)", s)
    _GLUED_FN_TOK_RE = re.compile(
        rf"(?<![A-Za-z_])(\\)?(asin|acos|atan|sinh|cosh|tanh|log10|sin|cos|tan|ln|log)([a-zA-Z][a-zA-Z0-9_]*)"
    )

    def _split_glued_fn(m: re.Match[str]) -> str:
        bs, fn, rest = m.group(1) or "", m.group(2), m.group(3)
        if fn in {"sin", "cos", "tan"} and rest.startswith("h"):
            return m.group(0)
        if re.fullmatch(rf"(?:{_GREEK_ALT}|pi|[a-zA-Z])(?:_[a-zA-Z0-9]{{1,6}}|[0-9]{{1,4}})?", rest):
            return f"{bs}{fn} {rest}"
        return m.group(0)

    s = _GLUED_FN_TOK_RE.sub(_split_glued_fn, s)
    s = _rewrite_fn_powers(s)
    _FRAC_RE = re.compile(
        r"\\(?:d|t)?frac(?:\s*\{([^{}]+)\}|\s*([0-9])|\s+([A-Za-z])(?![A-Za-z0-9_]))"
        r"(?:\s*\{([^{}]+)\}|\s*([0-9])|(?:(?<=[\}0-9])\s*|\s+)([A-Za-z])(?![A-Za-z0-9_]))"
    )
    _NROOT_RE = re.compile(r"\\sqrt\s*\[([^\[\]]+)\]\s*(?:\{([^{}]+)\}|([0-9])|([A-Za-z])(?![A-Za-z0-9_]))")
    _SQRT_RE = re.compile(r"\\sqrt(?:\s*\{([^{}]+)\}|\s*([0-9])|\s+([A-Za-z])(?![A-Za-z0-9_]))")
    for _ in range(6):
        ns = _FRAC_RE.sub(
            lambda m: f"{_lead_sep(s, m.start())}(({m.group(1) or m.group(2) or m.group(3)})/({m.group(4) or m.group(5) or m.group(6)}))",
            s,
        )
        ns = _NROOT_RE.sub(
            lambda m: f"{_lead_sep(ns, m.start())}(({m.group(2) or m.group(3) or m.group(4)})**(1/({m.group(1)}))) ",
            ns,
        )
        ns = _SQRT_RE.sub(
            lambda m: f" sqrt({m.group(1) or m.group(2) or m.group(3)}) ",
            ns,
        )
        if ns == s:
            break
        s = ns
    s = _rewrite_fn_powers(s)
    s = _rewrite_e_pow(s)
    s = _rewrite_log_base(s)

    def _split_before_latex_fn(m: re.Match[str]) -> str:
        tok = m.group(1)
        bare = tok[1:] if tok.startswith("\\") else tok
        return (tok + " ") if bare in _FUNC_SET else (tok + "*")

    s = re.sub(rf"(\\[A-Za-z0-9]+|[A-Za-z0-9_]+|\))\s*(?=\\(?:{_FUNC_ALT})(?![A-Za-z_]))", _split_before_latex_fn, s)
    s = re.sub(rf"(?<![A-Za-z0-9_])(\d+)\s*(?=(?:{_FUNC_ALT})(?![A-Za-z_]))", r"\1*", s)

    _EXP_OPT = r"(?:\*\*\s*(?:\([^()]+\)|-?[A-Za-z0-9_]+)|\^\s*(?:\{[^{}]+\}|-?[A-Za-z0-9_]+))?"
    _NON_FN_TOK = rf"(?!(?:{_FUNC_ALT})\b)(?:(?:{_GREEK_ALT})(?:_[a-zA-Z0-9]{{1,6}}|[0-9]{{1,4}})?|pi|[a-zA-Z]{{2,3}}(?![A-Za-z0-9_])|{_IDENT_RE})"
    _ARG_PAT = rf"(?:(?:[0-9]+(?:\.[0-9]+)?\s*)?{_NON_FN_TOK}(?:\s+{_NON_FN_TOK}(?!\s*\())*|[0-9]+(?:\.[0-9]+)?){_EXP_OPT}"
    for fn in _FUNC_NAMES:
        s = re.sub(rf"\\{fn}\s*\{{", f"{fn}(", s)
        s = re.sub(rf"\\{fn}\s*\(", f"{fn}(", s)

    def _bare_fn_sub(m: re.Match[str]) -> str:
        fn = m.group(1) or m.group(2)
        arg = m.group(3).strip()
        head = arg.split()[0].split("^")[0].split("*")[0]
        return m.group(0) if head in _FUNC_SET else f"{fn}({arg})"

    _BARE_FN_RE = re.compile(
        rf"(?<![A-Za-z0-9_])(?:\\?(?!log10(?![0-9]))({_NO_LOG10_ALT})(?=[0-9])|\\?({_FUNC_ALT})\s+)({_ARG_PAT})(?![A-Za-z0-9_\^]|\*\*|\s*\()"
    )
    for _ in range(6):
        ns = _BARE_FN_RE.sub(_bare_fn_sub, s)
        ns = _wrap_fn_call_args(ns)
        if ns == s:
            break
        s = ns

    s = s.replace("^", "**").replace("{", "(").replace("}", ")")

    sci_literals: list[str] = []

    def _protect_sci(match: re.Match[str]) -> str:
        tok = match.group(0)
        mantissa, exp_s = re.split(r"[eE]", tok, maxsplit=1)
        try:
            exp_i = int(exp_s)
        except ValueError:
            return tok
        repl = f"({mantissa}*10**({exp_i}))" if abs(exp_i) > _MAX_SCI_ABS_EXP else tok
        idx = len(sci_literals)
        sci_literals.append(repl)
        return f"0\x01SCI{idx}\x010"

    s = _SCI_LITERAL_RE.sub(_protect_sci, s)
    s = re.sub(r"(?<![A-Za-z0-9_])(\d+(?:\.\d+)?)\s*(?=[A-Za-z])", r"\1*", s)
    s = re.sub(
        rf"\b({_IDENT_RE}|pi)\s+(?=(?:{_FUNC_ALT}|{_IDENT_RE}|pi|[a-zA-Z]{{2,3}}\b))",
        lambda m: m.group(0) if m.group(1) in _FUNC_SET else f"{m.group(1)}*",
        s,
    )
    s = re.sub(
        rf"(?<![A-Za-z_])([a-zA-Z]{{1,2}}?)({_PREFIX_FN_ALT})(?=\s*\()",
        lambda m: m.group(0) if (m.group(1) + m.group(2)).lower() in _KNOWN_WORDS else f"{m.group(1)}*{m.group(2)}",
        s,
    )
    s = re.sub(
        r"\b([a-zA-Z]{2,3})\s*\(",
        lambda m: m.group(0) if m.group(1).lower() in _KNOWN_WORDS else f"{'*'.join(m.group(1))}*(",
        s,
    )
    s = re.sub(
        r"\b([a-zA-Z]{2,3})\b(?!\s*\()",
        lambda m: m.group(0) if m.group(0).lower() in _KNOWN_WORDS else "*".join(m.group(1)),
        s,
    )
    s = re.sub(
        r"\b([a-zA-Z])([a-zA-Z][0-9]{1,4})\b",
        lambda m: m.group(0) if (m.group(0) in _KNOWN_WORDS or _SYM_WHITELIST_RE.fullmatch(m.group(0))) else f"{m.group(1)}*{m.group(2)}",
        s,
    )
    s = re.sub(
        r"\b([a-zA-Z])([a-zA-Z]_[a-zA-Z0-9]{1,6})\b",
        lambda m: m.group(0) if (m.group(0) in _KNOWN_WORDS or _SYM_WHITELIST_RE.fullmatch(m.group(0))) else f"{m.group(1)}*{m.group(2)}",
        s,
    )
    s = re.sub(r"(?<![A-Za-z0-9_])(\d+(?:\.\d+)?)\s*\(", r"\1*(", s)
    s = re.sub(
        rf"\b({_IDENT_RE}|pi)\s*\(",
        lambda m: m.group(0) if (m.group(1) in _KNOWN_WORDS or re.fullmatch(r"[fghpqFGH]", m.group(1))) else f"{m.group(1)}*(",
        s,
    )
    s = re.sub(r"\)\s*([a-zA-Z0-9(])", r")*\1", s)
    if sci_literals:
        s = re.sub(r"0\x01SCI(\d+)\x010", lambda m: sci_literals[int(m.group(1))], s)
    return s.strip()


def latex_to_python_expr(raw: str) -> str:
    """Convert common inline LaTeX / textbook math notation into a safe Python AST string."""
    from deeptutor.utils.latex.macros import expand_macros

    s = expand_macros((raw or "").strip()).strip("$").strip()
    s = re.sub(r"\\(?:label|tag)\*?\{[^{}]{1,120}\}|\\(?:nonumber|notag)\b", "", s)
    return latex_to_python_v2(s)


_LEIBNIZ_FRAC_RE = re.compile(
    r"^\\(?:d|t)?frac\s*\{\s*d(?:\^\{?(\d+)\}?)?\s*([A-Za-z])\s*\}\s*\{\s*d\s*([A-Za-z])(?:\^\{?(\d+)\}?)?\s*\}$"
)
_LEIBNIZ_SLASH_RE = re.compile(
    r"^d(?:\^\{?(\d+)\}?)?\s*([A-Za-z])\s*/\s*d\s*([A-Za-z]|\\[A-Za-z]+)(?:\^\{?(\d+)\}?)?$"
)
_LEIBNIZ_OP_RE = re.compile(
    r"^(?:\\(?:d|t)?frac\s*\{\s*d(?:\^\{?(\d+)\}?)?\s*\}\s*\{\s*d\s*([A-Za-z])(?:\^\{?(\d+)\}?)?\s*\}"
    r"|d(?:\^\{?(\d+)\}?)?\s*/\s*d\s*([A-Za-z])(?:\^\{?(\d+)\}?)?)\s*(?:\(\s*([A-Za-z])\s*\)|([A-Za-z]))$"
)
_PARTIAL_FRAC_RE = re.compile(
    r"^\\(?:d|t)?frac\s*\{\s*\\partial(?:\^\{?(\d+)\}?)?\s*([A-Za-z])\s*\}\s*\{\s*\\partial\s*([A-Za-z])(?:\^\{?(\d+)\}?)?\s*\}$"
)
_PARTIAL_SLASH_RE = re.compile(
    r"^\\partial(?:\^\{?(\d+)\}?)?\s*([A-Za-z])\s*/\s*\\partial\s*([A-Za-z])(?:\^\{?(\d+)\}?)?$"
)
_PARTIAL_OP_RE = re.compile(
    r"^(?:\\(?:d|t)?frac\s*\{\s*\\partial(?:\^\{?(\d+)\}?)?\s*\}\s*\{\s*\\partial\s*([A-Za-z])(?:\^\{?(\d+)\}?)?\s*\}"
    r"|\\partial(?:\^\{?(\d+)\}?)?\s*/\s*\\partial\s*([A-Za-z])(?:\^\{?(\d+)\}?)?)\s*(?:\(\s*([A-Za-z])\s*\)|([A-Za-z]))$"
)
_FN_PRIME_LHS_RE = re.compile(
    rf"^([fghpqFGH])('+?)\(\s*([A-Za-z]|\\(?:{_GREEK_CMD_ALT}))\s*\)$"
)
_DERIV_LHS_RE = re.compile(
    r"^(?:\\(?:d|t)?frac\s*\{\s*d(?:\^\{?\d+\}?)?\s*[A-Za-z]\s*\}\s*\{\s*d\s*[A-Za-z](?:\^\{?\d+\}?)?\s*\}"
    r"|\\(?:d|t)?frac\s*\{\s*d(?:\^\{?\d+\}?)?\s*\}\s*\{\s*d\s*[A-Za-z](?:\^\{?\d+\}?)?\s*\}\s*(?:\(\s*[A-Za-z]\s*\)|[A-Za-z])"
    r"|d(?:\^\{?\d+\}?)?\s*/\s*d\s*[A-Za-z](?:\^\{?\d+\}?)?\s*(?:\(\s*[A-Za-z]\s*\)|[A-Za-z])"
    r"|d(?:\^\{?\d+\}?)?\s*[A-Za-z]\s*/\s*d\s*[A-Za-z](?:\^\{?\d+\}?)?"
    r"|\\(?:d|t)?frac\s*\{\s*\\partial(?:\^\{?\d+\}?)?\s*[A-Za-z]\s*\}\s*\{\s*\\partial\s*[A-Za-z](?:\^\{?\d+\}?)?\s*\}"
    r"|\\(?:d|t)?frac\s*\{\s*\\partial(?:\^\{?\d+\}?)?\s*\}\s*\{\s*\\partial\s*[A-Za-z](?:\^\{?\d+\}?)?\s*\}\s*(?:\(\s*[A-Za-z]\s*\)|[A-Za-z])"
    r"|\\partial(?:\^\{?\d+\}?)?\s*[A-Za-z]\s*/\s*\\partial\s*[A-Za-z](?:\^\{?\d+\}?)?"
    r"|\\partial(?:\^\{?\d+\}?)?\s*/\s*\\partial\s*[A-Za-z](?:\^\{?\d+\}?)?\s*(?:\(\s*[A-Za-z]\s*\)|[A-Za-z]))$"
)
_SIMPLE_VAR_LHS_RE = re.compile(
    rf"^(?:\\(?:{_GREEK_CMD_ALT})(?:_[A-Za-z0-9]{{1,4}}|_\{{\s*[A-Za-z0-9]{{1,4}}\s*\}}|[0-9]{{1,2}})?'*"
    rf"|[A-Za-z](?:_[A-Za-z0-9]{{1,4}}|_\{{\s*[A-Za-z0-9]{{1,4}}\s*\}}|[0-9]{{1,2}})?'*"
    rf"|[fghpqFGH]'*\(\s*[A-Za-z](?:\s*,\s*[A-Za-z]){{0,3}}\s*\))$"
)
_CHEM_FORMULA_LIKE_RE = re.compile(r"[A-Z][a-z]|\([A-Z]|^(?:\d+)?[A-Z][A-Za-z0-9]*[A-Z][A-Za-z0-9]*$")


def _canonicalize_deriv_lhs(lhs_s: str) -> str | None:
    """Canonicalize equivalent Leibniz/partial/prime derivative LHS notations."""
    for pat in (_LEIBNIZ_FRAC_RE, _LEIBNIZ_SLASH_RE):
        m = pat.fullmatch(lhs_s)
        if m:
            o1, dep, indep, o2 = m.group(1) or "", m.group(2), m.group(3), m.group(4) or ""
            if o1 != o2:
                return None
            return f"d^{o1}{dep}/d{indep}^{o1}" if o1 else f"d{dep}/d{indep}"
    m_op = _LEIBNIZ_OP_RE.fullmatch(lhs_s)
    if m_op:
        o1 = m_op.group(1) or m_op.group(4) or ""
        indep = m_op.group(2) or m_op.group(5)
        o2 = m_op.group(3) or m_op.group(6) or ""
        dep = m_op.group(7) or m_op.group(8)
        if o1 != o2:
            return None
        return f"d^{o1}{dep}/d{indep}^{o1}" if o1 else f"d{dep}/d{indep}"
    for pat in (_PARTIAL_FRAC_RE, _PARTIAL_SLASH_RE):
        m = pat.fullmatch(lhs_s)
        if m:
            o1, dep, indep, o2 = m.group(1) or "", m.group(2), m.group(3), m.group(4) or ""
            if o1 != o2:
                return None
            return f"\\partial^{o1}{dep}/\\partial{indep}^{o1}" if o1 else f"\\partial{dep}/\\partial{indep}"
    m_pop = _PARTIAL_OP_RE.fullmatch(lhs_s)
    if m_pop:
        o1 = m_pop.group(1) or m_pop.group(4) or ""
        indep = m_pop.group(2) or m_pop.group(5)
        o2 = m_pop.group(3) or m_pop.group(6) or ""
        dep = m_pop.group(7) or m_pop.group(8)
        if o1 != o2:
            return None
        return f"\\partial^{o1}{dep}/\\partial{indep}^{o1}" if o1 else f"\\partial{dep}/\\partial{indep}"
    m_fp = _FN_PRIME_LHS_RE.fullmatch(lhs_s)
    if m_fp:
        dep, primes, indep = m_fp.group(1), m_fp.group(2), m_fp.group(3)
        order = len(primes)
        return f"d{dep}/d{indep}" if order == 1 else f"d^{order}{dep}/d{indep}^{order}"
    return None


def _is_deriv_lhs(lhs_s: str) -> bool:
    if not lhs_s:
        return False
    return bool(_DERIV_LHS_RE.fullmatch(lhs_s) or _canonicalize_deriv_lhs(lhs_s) is not None or "'" in lhs_s)


def _split_math_lhs(raw: str, *, strip_lhs: bool = True) -> tuple[str, str]:
    """Separate a simple assignment label from its expression while guarding equations."""
    s = (raw or "").strip()
    s = re.sub(r"^(?:答案|结果|解|答|ans(?:wer)?)\s*[:：=]\s*", "", s, flags=re.IGNORECASE)
    s = s.strip().strip("$").strip()
    if not strip_lhs:
        return "", s
    if "=" in s and not re.search(r"[<>!=]=|==", s):
        lhs, rhs = s.split("=", 1)
        lhs_s = lhs.strip()
        rhs_s = rhs.strip()
        if "=" not in rhs_s and lhs_s:
            canon_deriv = _canonicalize_deriv_lhs(lhs_s)
            if canon_deriv is not None:
                return canon_deriv, rhs_s
            if _DERIV_LHS_RE.fullmatch(lhs_s):
                return re.sub(r"\s+", "", lhs_s), rhs_s
            if _SIMPLE_VAR_LHS_RE.fullmatch(lhs_s) and not _CHEM_FORMULA_LIKE_RE.search(lhs_s):
                # Guard single-reactant decomposition equations like C = CO or H2 = ... when RHS has multi-atom formulas
                if not (
                    lhs_s.isupper()
                    and re.search(r"(?:^|[^A-Za-z])(?:\d+)?[A-Z][a-z]?\d*(?:[A-Z][a-z]?\d*)+", rhs_s)
                ):
                    lhs_norm = re.sub(r"\s+", "", lhs_s)
                    lhs_norm = re.sub(r"_\{([A-Za-z0-9]+)\}", r"_\1", lhs_norm)
                    return lhs_norm, rhs_s
    return "", s


def _comb_capped(n: int, k: int, cap: int) -> int:
    if k < 0 or k > n:
        return 0
    k = min(k, n - k)
    res = 1
    for i in range(1, k + 1):
        res = res * (n - k + i) // i
        if res > cap:
            return cap + 1
    return res


def _est_terms(expr: Any, cap: int = _MUL_TERM_CAP) -> int:
    import sympy as sp

    if isinstance(expr, sp.Add):
        tot = 0
        rat_terms: list[tuple[int, Any, int]] = []
        const_den_nums: list[int] = []
        for a in expr.args:
            ta = _est_terms(a, cap)
            tot += ta
            if tot > cap:
                return cap + 1
            num_a, den_a = sp.fraction(a)
            if den_a.free_symbols:
                nt = _est_terms(num_a, cap)
                dt = _est_terms(den_a, cap)
                rat_terms.append((nt, den_a, dt))
            else:
                const_den_nums.append(ta)
        if len(rat_terms) >= 2:
            unique_dens: dict[Any, int] = {}
            for _, den_a, dt in rat_terms:
                if den_a not in unique_dens:
                    unique_dens[den_a] = dt
            if len(unique_dens) >= 2:
                common_den_terms = 1
                for dt in unique_dens.values():
                    common_den_terms *= dt
                    if common_den_terms > cap:
                        return cap + 1
                cross_num_terms = 0
                for nt, _, dt in rat_terms:
                    cross_num_terms += nt * max(1, common_den_terms // max(1, dt))
                    if cross_num_terms > cap:
                        return cap + 1
                for ct in const_den_nums:
                    cross_num_terms += ct * common_den_terms
                    if cross_num_terms > cap:
                        return cap + 1
                return max(1, tot, common_den_terms, cross_num_terms)
        return max(1, tot)
    if isinstance(expr, sp.Mul):
        prod = 1
        for a in expr.args:
            prod *= _est_terms(a, cap)
            if prod > cap:
                return cap + 1
        return prod
    if isinstance(expr, sp.Pow):
        tb = _est_terms(expr.base, cap)
        if tb <= 1:
            return 1
        if expr.exp.is_number:
            try:
                ev = abs(float(expr.exp))
            except (TypeError, ValueError, OverflowError):
                return cap + 1
            if not math.isfinite(ev):
                return cap + 1
            k = max(1, math.ceil(ev))
            return _comb_capped(k + tb - 1, tb - 1, cap)
        return tb
    if getattr(expr, "args", ()):
        return max((_est_terms(a, cap) for a in expr.args), default=1)
    return 1


def _ast_eval_const(node: ast.AST) -> Fraction | None:
    if isinstance(node, ast.Expression):
        return _ast_eval_const(node.body)
    if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)) and not isinstance(node.value, bool):
        if isinstance(node.value, int):
            if abs(node.value) > 10**12:
                return None
            return Fraction(node.value)
        if not math.isfinite(node.value):
            return None
        try:
            return Fraction(str(node.value))
        except (ValueError, OverflowError):
            return None
    if isinstance(node, ast.UnaryOp) and type(node.op) in _ALLOWED_UNARYOPS:
        val = _ast_eval_const(node.operand)
        if val is None:
            return None
        return val if isinstance(node.op, ast.UAdd) else -val
    if isinstance(node, ast.BinOp) and type(node.op) in _ALLOWED_BINOPS:
        left = _ast_eval_const(node.left)
        right = _ast_eval_const(node.right)
        if left is None or right is None:
            return None
        if isinstance(node.op, ast.Add):
            return left + right
        if isinstance(node.op, ast.Sub):
            return left - right
        if isinstance(node.op, ast.Mult):
            res = left * right
            if max(abs(res.numerator).bit_length(), res.denominator.bit_length()) > 2048:
                return None
            return res
        if isinstance(node.op, ast.Div):
            if right == 0:
                return None
            res = left / right
            if max(abs(res.numerator).bit_length(), res.denominator.bit_length()) > 2048:
                return None
            return res
        if isinstance(node.op, ast.Pow):
            if right.denominator != 1:
                return None
            exp_i = int(right.numerator)
            if abs(exp_i) > 100:
                if left in (-1, 0, 1) and abs(exp_i) <= 10**6 and not (left == 0 and exp_i < 0):
                    return left**exp_i
                return None
            if left == 0 and exp_i < 0:
                return None
            if max(abs(left.numerator).bit_length(), left.denominator.bit_length()) * max(1, abs(exp_i)) > 1024:
                return None
            return left**exp_i
    return None


def _ast_has_sym(node: ast.AST) -> bool:
    for n in ast.walk(node):
        if isinstance(n, ast.Name) and n.id not in {"pi", "e", "oo"}:
            return True
    return False


def _ast_var_names(node: ast.AST) -> set[str]:
    names: set[str] = set()

    def _walk(n: ast.AST) -> None:
        if isinstance(n, ast.Name):
            if n.id not in {"pi", "e", "oo"}:
                names.add(n.id)
            return
        if isinstance(n, ast.Call):
            for a in n.args:
                _walk(a)
            return
        for c in ast.iter_child_nodes(n):
            _walk(c)

    _walk(node)
    return names


def _ast_has_add(node: ast.AST) -> bool:
    if _ast_eval_const(node) is not None:
        return False
    return any(isinstance(n, (ast.Add, ast.Sub)) for n in ast.walk(node))


def _ast_max_eff_pow(node: ast.AST) -> float:
    if isinstance(node, ast.Expression):
        return _ast_max_eff_pow(node.body)
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Pow):
        exp_v = _ast_eval_const(node.right)
        if exp_v is not None and _ast_eval_const(node.left) not in (-1, 0, 1):
            return max(1.0, abs(float(exp_v))) * _ast_max_eff_pow(node.left)
        return max(_ast_max_eff_pow(node.left), _ast_max_eff_pow(node.right))
    return max((_ast_max_eff_pow(c) for c in ast.iter_child_nodes(node)), default=1.0)


def _ast_flatten_add_terms(node: ast.AST) -> list[ast.AST]:
    if isinstance(node, ast.Expression):
        return _ast_flatten_add_terms(node.body)
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.UAdd, ast.USub)):
        return _ast_flatten_add_terms(node.operand)
    if isinstance(node, ast.BinOp) and isinstance(node.op, (ast.Add, ast.Sub)):
        if _ast_eval_const(node) is not None:
            return [node]
        return _ast_flatten_add_terms(node.left) + _ast_flatten_add_terms(node.right)
    return [node]


def _ast_est_terms(node: ast.AST, cap: int = _MUL_TERM_CAP) -> int:
    if isinstance(node, ast.Expression):
        return _ast_est_terms(node.body, cap)
    if _ast_eval_const(node) is not None:
        return 1
    if isinstance(node, ast.UnaryOp):
        return _ast_est_terms(node.operand, cap)
    if isinstance(node, ast.BinOp):
        if isinstance(node.op, (ast.Add, ast.Sub)):
            terms = _ast_flatten_add_terms(node)
            tot = 0
            rat_terms: list[tuple[int, str, int]] = []
            const_den_nums: list[int] = []
            for t in terms:
                ta = _ast_est_terms(t, cap)
                tot += ta
                if tot > cap:
                    return cap + 1
                inner = t
                while isinstance(inner, ast.UnaryOp) and isinstance(inner.op, (ast.UAdd, ast.USub)):
                    inner = inner.operand
                if isinstance(inner, ast.BinOp) and isinstance(inner.op, ast.Div) and _ast_has_sym(inner.right):
                    nt = _ast_est_terms(inner.left, cap)
                    dt = _ast_est_terms(inner.right, cap)
                    rat_terms.append((nt, ast.dump(inner.right), dt))
                else:
                    const_den_nums.append(ta)
            if len(rat_terms) >= 2:
                unique_dens: dict[str, int] = {}
                for _, den_key, dt in rat_terms:
                    if den_key not in unique_dens:
                        unique_dens[den_key] = dt
                if len(unique_dens) >= 2:
                    common_den_terms = 1
                    for dt in unique_dens.values():
                        common_den_terms *= dt
                        if common_den_terms > cap:
                            return cap + 1
                    cross_num_terms = 0
                    for nt, _, dt in rat_terms:
                        cross_num_terms += nt * max(1, common_den_terms // max(1, dt))
                        if cross_num_terms > cap:
                            return cap + 1
                    for ct in const_den_nums:
                        cross_num_terms += ct * common_den_terms
                        if cross_num_terms > cap:
                            return cap + 1
                    return max(1, tot, common_den_terms, cross_num_terms)
            return max(1, tot)
        if isinstance(node.op, (ast.Mult, ast.Div)):
            lt = _ast_est_terms(node.left, cap)
            if lt > cap:
                return cap + 1
            rt = _ast_est_terms(node.right, cap)
            if rt > cap:
                return cap + 1
            prod = lt * rt
            return cap + 1 if prod > cap else prod
        if isinstance(node.op, ast.Pow):
            tb = _ast_est_terms(node.left, cap)
            if tb <= 1:
                return 1
            exp_v = _ast_eval_const(node.right)
            if exp_v is not None:
                try:
                    ev = abs(float(exp_v))
                except OverflowError:
                    return cap + 1
                if not math.isfinite(ev):
                    return cap + 1
                k = max(1, math.ceil(ev))
                return _comb_capped(k + tb - 1, tb - 1, cap)
            return tb
    if isinstance(node, ast.Call) and node.args:
        return max((_ast_est_terms(a, cap) for a in node.args), default=1)
    return 1


def _ast_exceeds_build_caps(node: ast.AST) -> bool:
    if isinstance(node, ast.Expression):
        return _ast_exceeds_build_caps(node.body)
    if isinstance(node, ast.UnaryOp):
        return _ast_exceeds_build_caps(node.operand)
    if isinstance(node, ast.BinOp):
        if _ast_exceeds_build_caps(node.left) or _ast_exceeds_build_caps(node.right):
            return True
        if isinstance(node.op, (ast.Mult, ast.Div)) and (_ast_has_add(node.left) or _ast_has_add(node.right)):
            lt = _ast_est_terms(node.left, _MUL_TERM_CAP)
            rt = _ast_est_terms(node.right, _MUL_TERM_CAP)
            if lt > _EXP_TERM_CAP or rt > _EXP_TERM_CAP or lt * rt > _MUL_TERM_CAP:
                return True
        if isinstance(node.op, (ast.Add, ast.Sub)) and (_ast_has_add(node.left) or _ast_has_add(node.right)):
            if _ast_est_terms(node.left, _MUL_TERM_CAP) + _ast_est_terms(node.right, _MUL_TERM_CAP) > _MUL_TERM_CAP:
                return True
        if isinstance(node.op, ast.Pow):
            exp_v = _ast_eval_const(node.right)
            if exp_v is not None:
                try:
                    exponent = float(exp_v)
                except OverflowError:
                    return True
                if not math.isfinite(exponent):
                    return True
                inner_pow = _ast_max_eff_pow(node.left)
                if inner_pow > 1.0:
                    eff_exp = inner_pow * abs(exponent)
                    if not math.isfinite(eff_exp) or eff_exp > 100.0:
                        return True
                base_const = _ast_eval_const(node.left)
                if base_const is not None:
                    try:
                        base = abs(float(base_const))
                    except OverflowError:
                        return True
                    if not math.isfinite(base):
                        return True
                    if abs(exponent) > 100:
                        is_int_exp = exp_v.denominator == 1
                        if not (is_int_exp and abs(exponent) <= 10**6):
                            return True
                        if base_const in (-1, 0, 1):
                            if base_const == 0 and exponent < 0:
                                return True
                        elif (
                            base < 1.0
                            and exponent > 0
                            and max(abs(base_const.numerator).bit_length(), base_const.denominator.bit_length())
                            * abs(int(exp_v.numerator))
                            <= 1024
                        ):
                            pass
                        else:
                            return True
                    if base and abs(exponent * math.log2(base)) > 1024:
                        return True
                elif abs(exponent) > 100:
                    return True
                if _ast_has_add(node.left) and abs(exponent) > 1.0:
                    tb = _ast_est_terms(node.left, _EXP_TERM_CAP)
                    if tb > 1 and _comb_capped(math.ceil(abs(exponent)) + tb - 1, tb - 1, _EXP_TERM_CAP) > _EXP_TERM_CAP:
                        return True
        return False
    if isinstance(node, ast.Call):
        if any(_ast_exceeds_build_caps(a) for a in node.args):
            return True
        if isinstance(node.func, ast.Name) and node.func.id in {"binomial", "comb"} and len(node.args) == 2:
            a0 = _ast_eval_const(node.args[0])
            a1 = _ast_eval_const(node.args[1])
            if a0 is not None and a1 is not None and a0.denominator == 1 and a1.denominator == 1:
                if abs(int(a0.numerator)) > 1000 or abs(int(a1.numerator)) > 1000:
                    return True
        return False
    return False


def _ast_to_sympy_v2(node: ast.AST, sym_cache: dict[str, Any], sp: Any = None) -> Any:
    """Safely convert a validated Python math AST into a SymPy expression with anti-DoS caps."""
    if sp is None:
        if _ast_exceeds_build_caps(node):
            raise ValueError("Expression expansion too large")
        import sympy as sp

    if isinstance(node, ast.Expression):
        return _ast_to_sympy_v2(node.body, sym_cache, sp=sp)
    if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)) and not isinstance(node.value, bool):
        if isinstance(node.value, int):
            return sp.Integer(node.value)
        if not math.isfinite(node.value):
            raise ValueError("Non-finite float constant")
        s_val = str(node.value)
        return sp.Rational(s_val) if ("e" in s_val.lower() or len(s_val) <= 12) else sp.Float(node.value)
    if isinstance(node, ast.Name):
        if node.id == "pi":
            return sp.pi
        if node.id == "e":
            return sp.E
        if node.id == "oo":
            return sp.oo
        if _SYM_WHITELIST_RE.fullmatch(node.id):
            sym_name = (
                "lambda" + node.id[3:]
                if re.fullmatch(r"lam(?:_[a-zA-Z0-9]{1,6}|[0-9]{1,4})?", node.id)
                else node.id
            )
            return sym_cache.setdefault(sym_name, sp.Symbol(sym_name, real=True))
        raise ValueError(f"Unsupported symbol: {node.id}")
    if isinstance(node, ast.BinOp) and type(node.op) in _ALLOWED_BINOPS:
        left = _ast_to_sympy_v2(node.left, sym_cache, sp=sp)
        right = _ast_to_sympy_v2(node.right, sym_cache, sp=sp)
        if isinstance(node.op, (ast.Mult, ast.Div)) and (left.has(sp.Add) or right.has(sp.Add)):
            lt = _est_terms(left, _MUL_TERM_CAP)
            rt = _est_terms(right, _MUL_TERM_CAP)
            if lt > _EXP_TERM_CAP or rt > _EXP_TERM_CAP or lt * rt > _MUL_TERM_CAP:
                raise ValueError("Expression expansion too large")
        if isinstance(node.op, (ast.Add, ast.Sub)) and (left.has(sp.Add) or right.has(sp.Add)):
            if _est_terms(left, _MUL_TERM_CAP) + _est_terms(right, _MUL_TERM_CAP) > _MUL_TERM_CAP:
                raise ValueError("Expression expansion too large")
        if isinstance(node.op, ast.Pow) and right.is_number:
            _UNIT_BASES = (sp.Integer(0), sp.Integer(1), sp.Integer(-1), sp.I, -sp.I)
            try:
                exponent = float(right)
            except (TypeError, ValueError, OverflowError) as exc:
                raise ValueError("Exponent must be finite and real") from exc
            if not math.isfinite(exponent):
                raise ValueError("Exponent must be finite and real")

            def _max_eff_pow(expr: Any) -> float:
                if isinstance(expr, sp.Pow) and expr.exp.is_number and expr.base not in _UNIT_BASES:
                    try:
                        e_val = abs(float(expr.exp))
                    except (TypeError, ValueError, OverflowError) as exc:
                        raise ValueError("Exponent must be finite and real") from exc
                    if not math.isfinite(e_val):
                        raise ValueError("Exponent must be finite and real")
                    return max(1.0, e_val) * _max_eff_pow(expr.base)
                if getattr(expr, "args", ()):
                    return max((_max_eff_pow(a) for a in expr.args), default=1.0)
                return 1.0

            inner_pow = _max_eff_pow(left)
            if inner_pow > 1.0:
                eff_exp = inner_pow * abs(exponent)
                if not math.isfinite(eff_exp) or eff_exp > 100.0:
                    raise ValueError("Exponent too large")
            if left.is_number:
                try:
                    base = float(abs(left))
                except (TypeError, ValueError, OverflowError) as exc:
                    raise ValueError("Base must be finite") from exc
                if not math.isfinite(base):
                    raise ValueError("Base must be finite")
                if abs(exponent) > 100:
                    if not (right.is_integer and abs(exponent) <= 10**6):
                        raise ValueError("Exponent too large")
                    if not left.has(sp.Float) and left in _UNIT_BASES:
                        if left == 0 and exponent < 0:
                            raise ValueError("Exponent too large")
                    elif (
                        isinstance(left, sp.Rational)
                        and base < 1.0
                        and exponent > 0
                        and max(abs(int(left.p)).bit_length(), int(left.q).bit_length()) * abs(int(right)) <= 1024
                    ):
                        pass
                    else:
                        raise ValueError("Exponent too large")
                if base and abs(exponent * math.log2(base)) > 1024:
                    raise ValueError("Exponent yields an oversized result")
            elif abs(exponent) > 100:
                raise ValueError("Exponent too large")
            if left.has(sp.Add) and abs(exponent) > 1.0:
                tb = _est_terms(left, _EXP_TERM_CAP)
                if tb > 1 and _comb_capped(math.ceil(abs(exponent)) + tb - 1, tb - 1, _EXP_TERM_CAP) > _EXP_TERM_CAP:
                    raise ValueError("Exponent too large")
            if abs(exponent) >= 1 and (left.has(sp.Float) or left not in _UNIT_BASES):
                rat_atoms = left.atoms(sp.Rational)
                if rat_atoms:
                    max_atom_bits = max(
                        max(abs(int(r.p)).bit_length(), int(r.q).bit_length()) for r in rat_atoms
                    )
                    if max_atom_bits * math.ceil(abs(exponent)) > 1024:
                        raise ValueError("Exponent yields an oversized result")
        return _ALLOWED_BINOPS[type(node.op)](left, right)
    if isinstance(node, ast.UnaryOp) and type(node.op) in _ALLOWED_UNARYOPS:
        return _ALLOWED_UNARYOPS[type(node.op)](_ast_to_sympy_v2(node.operand, sym_cache, sp=sp))
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and not node.keywords:
        if len(node.args) == 1:
            sp_funcs = {
                "sin": sp.sin,
                "cos": sp.cos,
                "tan": sp.tan,
                "asin": sp.asin,
                "acos": sp.acos,
                "atan": sp.atan,
                "sinh": sp.sinh,
                "cosh": sp.cosh,
                "tanh": sp.tanh,
                "exp": sp.exp,
                "ln": sp.log,
                "log": sp.log,
                "log10": lambda v: sp.log(v, 10),
                "sqrt": sp.sqrt,
                "abs": sp.Abs,
            }
            if node.func.id in sp_funcs:
                return sp_funcs[node.func.id](_ast_to_sympy_v2(node.args[0], sym_cache, sp=sp))
            if re.fullmatch(r"[fghpqFGH]", node.func.id):
                return sp.Function(node.func.id)(_ast_to_sympy_v2(node.args[0], sym_cache, sp=sp))
        if len(node.args) == 2:
            arg0 = _ast_to_sympy_v2(node.args[0], sym_cache, sp=sp)
            arg1 = _ast_to_sympy_v2(node.args[1], sym_cache, sp=sp)
            if node.func.id in {"binomial", "comb"}:
                if arg0.is_integer and arg1.is_integer and (abs(int(arg0)) > 1000 or abs(int(arg1)) > 1000):
                    raise ValueError("Binomial arguments too large")
                return sp.binomial(arg0, arg1)
            if node.func.id == "log":
                return sp.log(arg0, arg1)
            if node.func.id == "max":
                return sp.Max(arg0, arg1)
            if node.func.id == "min":
                return sp.Min(arg0, arg1)
            if node.func.id == "gcd":
                return sp.gcd(arg0, arg1)
    raise ValueError("Unsupported AST node for SymPy")


def _ast_to_sympy(node: ast.AST, sp: Any, sym_cache: dict[str, Any]) -> Any:
    """Safely convert a validated Python math AST into a SymPy expression (zero `eval`)."""
    return _ast_to_sympy_v2(node, sym_cache, sp=sp)


def _is_entire_param_exp(fac: Any, params: set[Any]) -> bool:
    import sympy as sp

    if isinstance(fac, sp.exp):
        arg = fac.args[0]
    elif (
        fac.is_Pow
        and not fac.base.free_symbols
        and not fac.base.has(sp.oo, -sp.oo, sp.zoo, sp.nan)
        and fac.base.is_real
    ):
        try:
            if not bool(fac.base > 0):
                return False
        except TypeError:
            return False
        arg = fac.exp
    else:
        return False
    if not (arg.free_symbols <= params):
        return False
    return not sp.fraction(sp.together(arg))[1].free_symbols and (
        not arg.free_symbols or bool(arg.is_polynomial(*params))
    )


def _is_param_monomial(expr: Any, params: set[Any]) -> bool:
    import sympy as sp

    e = sp.expand(expr)
    if not e.free_symbols:
        return True
    if not (e.free_symbols <= params):
        return False
    for fac in sp.Mul.make_args(e):
        if not fac.free_symbols or fac.is_Symbol:
            continue
        if fac.is_Pow and fac.base.is_Symbol and fac.exp.is_integer and fac.exp > 0:
            continue
        if _is_entire_param_exp(fac, params):
            continue
        return False
    return True


def _is_nonzero_param_unit(expr: Any, params: set[Any]) -> bool:
    import sympy as sp

    e = sp.simplify(expr)
    if e == 0 or e.has(sp.oo, -sp.oo, sp.zoo, sp.nan):
        return False
    if not e.free_symbols:
        return True
    if not (e.free_symbols <= params):
        return False
    for fac in sp.Mul.make_args(e):
        if not fac.free_symbols:
            if fac == 0 or fac.has(sp.oo, -sp.oo, sp.zoo, sp.nan):
                return False
            continue
        if _is_entire_param_exp(fac, params):
            continue
        return False
    return True


def _cancel_ratio(num: Any, den: Any) -> Any:
    import sympy as sp

    def _norm_sym_pows(expr: Any) -> Any:
        pows = [p for p in expr.atoms(sp.Pow) if p.exp.free_symbols]
        return sp.powsimp(sp.collect(expr, pows) if pows else expr, deep=True)

    q = _norm_sym_pows(num) / _norm_sym_pows(den)
    try:
        q = sp.cancel(q, extension=True)
    except Exception:  # noqa: BLE001
        q = sp.cancel(q)
    return sp.simplify(sp.radsimp(q))


def _strip_pos_const(expr: Any) -> Any:
    import sympy as sp

    e = sp.factor_terms(sp.expand(expr))
    if not e.free_symbols:
        return e
    sign = sp.Integer(1)
    kept = []
    for fac in sp.Mul.make_args(e):
        if not fac.free_symbols and fac.is_real and not fac.has(sp.oo, -sp.oo, sp.zoo, sp.nan):
            try:
                if bool(fac > 0):
                    continue
                if bool(fac < 0):
                    sign = -sign
                    continue
            except TypeError:
                pass
        kept.append(fac)
    return sp.expand(sign * sp.Mul(*kept)) if kept else sign


def _norm_pos_scaled(expr: Any) -> Any:
    import sympy as sp

    num, den = sp.fraction(sp.together(expr))
    n_norm = _strip_pos_const(num)
    if not den.free_symbols:
        if den.is_real and not den.has(sp.oo, -sp.oo, sp.zoo, sp.nan):
            try:
                if bool(den < 0):
                    n_norm = sp.expand(-n_norm)
            except TypeError:
                pass
        return n_norm
    d_norm = _strip_pos_const(den)
    return sp.cancel(n_norm / d_norm)


def _rad_sig(p: Any) -> tuple[Any, int] | None:
    import sympy as sp

    if not p.base.free_symbols:
        return None
    if isinstance(p.exp, sp.Rational) and not p.exp.is_integer:
        q_par = int(p.exp.q) % 2
        if q_par == 0 and p.base.is_nonnegative is True:
            return None
        return (_norm_pos_scaled(p.base), q_par)
    if isinstance(p.exp, sp.Float) and not p.exp.is_integer:
        return (_norm_pos_scaled(p.base), -1)
    return None


def _dom_fn_sigs(expr: Any) -> set[Any]:
    import sympy as sp

    dom_fn_map = (
        (sp.log, "log", True),
        (sp.tan, "tan_sec", False),
        (sp.sec, "tan_sec", False),
        (sp.cot, "cot_csc", False),
        (sp.csc, "cot_csc", False),
        (sp.asin, "asin_acos", False),
        (sp.acos, "asin_acos", False),
        (sp.acosh, "acosh", False),
        (sp.atanh, "atanh", False),
        (sp.asec, "asec_acsc", False),
        (sp.acsc, "asec_acsc", False),
    )
    sigs: set[Any] = set()
    for fn_cls, tag, pos_scale in dom_fn_map:
        for atom in expr.atoms(fn_cls):
            arg = atom.args[0]
            if not arg.free_symbols:
                continue
            if tag == "log" and arg.is_positive is True:
                continue
            sigs.add((tag, _norm_pos_scaled(arg) if pos_scale else sp.expand(arg)))
    return sigs


def _extract_pole_factors(expr: Any) -> list[Any]:
    import sympy as sp

    out: list[Any] = []
    if not expr.free_symbols:
        return out
    for fac in sp.Mul.make_args(expr):
        if not fac.free_symbols:
            continue
        cur = fac
        while True:
            if cur.is_Pow and cur.exp.is_number and cur.exp.is_real:
                try:
                    if bool(cur.exp > 0):
                        cur = cur.base
                        continue
                except TypeError:
                    pass
            if isinstance(cur, sp.Abs):
                cur = cur.args[0]
                continue
            break
        if isinstance(cur, sp.Mul):
            out.extend(_extract_pole_factors(cur))
            continue
        if cur.is_positive is True or cur.is_negative is True or cur.is_nonzero is True:
            continue
        out.append(cur)
    return out


def _pole_covered_by(ap: Any, e_pole_pool: list[Any], params: set[Any]) -> bool:
    import sympy as sp

    if not ap.free_symbols or _is_param_monomial(ap, params):
        return True
    rem = ap
    for ep in e_pole_pool:
        if not ep.free_symbols:
            continue
        try:
            g = sp.gcd(rem, ep)
            guard = 0
            while g.free_symbols and guard < 8:
                rem = sp.cancel(rem / g)
                if not rem.free_symbols or _is_param_monomial(rem, params):
                    return True
                g = sp.gcd(rem, ep)
                guard += 1
        except Exception:  # noqa: BLE001
            pass
        try:
            if not sp.fraction(sp.cancel(ep / rem))[1].free_symbols:
                return True
        except Exception:  # noqa: BLE001
            pass
    return (not rem.free_symbols) or _is_param_monomial(rem, params)


def _divides_expr(divisor: Any, dividend: Any) -> bool:
    import sympy as sp

    if not divisor.free_symbols:
        return True
    if not dividend.free_symbols:
        return False
    try:
        return not sp.fraction(sp.cancel(dividend / divisor))[1].free_symbols
    except Exception:  # noqa: BLE001
        return False


def _eq_equiv(F_e: Any, F_a: Any, coord_vars: Any = None) -> bool:
    import sympy as sp

    if (
        _est_terms(F_e, _EQ_TERM_CAP) > _EQ_TERM_CAP
        or _est_terms(F_a, _EQ_TERM_CAP) > _EQ_TERM_CAP
        or _est_terms(F_e, _EQ_TERM_CAP) + _est_terms(F_a, _EQ_TERM_CAP) > _EQ_TERM_CAP
    ):
        return False
    raw_F_a = F_a
    canon = {s.name: sp.Symbol(s.name, real=True) for s in (F_e.free_symbols | F_a.free_symbols)}
    canon_a = {s: canon[s.name] for s in raw_F_a.free_symbols}
    F_e = F_e.subs({s: canon[s.name] for s in F_e.free_symbols})
    F_a = raw_F_a.subs(canon_a)
    if sp.simplify(F_e) == 0 or sp.simplify(F_a) == 0:
        return False
    if not (F_a.free_symbols <= F_e.free_symbols):
        return False
    if coord_vars is None:
        coord_vars = {s for s in F_e.free_symbols if s.name in {"x", "y", "z"}} or set(F_e.free_symbols)
    else:
        cnames = {c.name if isinstance(c, sp.Symbol) else str(c) for c in coord_vars}
        coord_vars = {s for s in F_e.free_symbols if s.name in cnames} or set(F_e.free_symbols)
    params = F_e.free_symbols - coord_vars
    ratio = _cancel_ratio(F_a, F_e)
    if sp.simplify(ratio) == 0 or ratio.has(sp.oo, -sp.oo, sp.zoo, sp.nan):
        return False
    if not (ratio.free_symbols <= params):
        return False
    if not (_dom_fn_sigs(F_a) <= _dom_fn_sigs(F_e)):
        return False
    _, D_e = sp.fraction(sp.together(F_e))
    N_e = sp.fraction(sp.together(F_e))[0]
    e_pows = F_e.atoms(sp.Pow)
    e_rad_sigs = {sig for q in e_pows if (sig := _rad_sig(q)) is not None}
    e_neg_pow_bases = {(_norm_pos_scaled(q.base), bool(q.exp.is_integer)) for q in e_pows if q.exp.is_negative}
    e_sym_pow_bases = {_norm_pos_scaled(q.base) for q in e_pows if q.exp.free_symbols and not q.exp.is_nonnegative}
    for p in F_a.atoms(sp.Pow):
        sig = _rad_sig(p)
        if sig is not None and sig not in e_rad_sigs:
            return False
        if not p.exp.is_nonnegative and p.base.free_symbols and p not in e_pows:
            if p.exp.is_negative:
                if (_norm_pos_scaled(p.base), bool(p.exp.is_integer)) in e_neg_pow_bases:
                    continue
            elif _norm_pos_scaled(p.base) in e_sym_pow_bases:
                continue
            raw_d = (
                p.base
                if (p.exp.is_integer or not p.exp.is_Number)
                else p.base ** (-p.exp if p.exp.is_negative else p.exp)
            )
            if not _pole_covered_by(raw_d, [D_e], params):
                return False
    try:
        N_a, D_a = sp.fraction(sp.cancel(sp.together(F_a)))
    except Exception:  # noqa: BLE001
        N_a, D_a = sp.fraction(sp.together(F_a))
    if raw_F_a.has(sp.Abs):
        for p in raw_F_a.atoms(sp.Pow):
            if not p.exp.is_nonnegative and p.base.free_symbols:
                p_base_c = p.base.subs({s: canon[s.name] for s in p.base.free_symbols})
                if _divides_expr(p_base_c, D_a) or _divides_expr(p_base_c, D_e):
                    continue
                u = (p.base.args[0] if isinstance(p.base, sp.Abs) else p.base).subs(
                    {s: canon[s.name] for s in p.base.free_symbols}
                )
                while u.is_Pow and u.exp.is_integer and u.exp > 0:
                    u = u.base
                if u.is_positive is True or u.is_negative is True:
                    continue
                if _is_param_monomial(u, params) or _divides_expr(u, D_a) or _divides_expr(u, D_e):
                    continue
                return False
    de_da_num, extra_den = sp.fraction(sp.cancel(D_e / D_a))
    if not _pole_covered_by(extra_den, [D_e], params):
        return False
    d_e_rad_sigs = {sig for q in D_e.atoms(sp.Pow) if (sig := _rad_sig(q)) is not None}
    if any((sig := _rad_sig(p)) is not None and sig not in d_e_rad_sigs for p in de_da_num.atoms(sp.Pow)):
        return False
    num_ratio = _cancel_ratio(N_a, N_e)
    return _is_nonzero_param_unit(num_ratio, params)


def _ast_domain_sigs(node: ast.AST, sym_cache: dict[str, Any]) -> tuple[set[Any], set[Any], list[Any]]:
    import sympy as sp

    rads: set[Any] = set()
    fns: set[Any] = set()
    poles: list[Any] = []

    def _walk(n: ast.AST) -> None:
        if isinstance(n, ast.Expression):
            _walk(n.body)
            return
        if isinstance(n, ast.UnaryOp):
            _walk(n.operand)
            return
        if isinstance(n, ast.BinOp):
            _walk(n.left)
            _walk(n.right)
            if isinstance(n.op, ast.Div):
                den = _ast_to_sympy_v2(n.right, sym_cache, sp=sp)
                poles.extend(_extract_pole_factors(den))
            elif isinstance(n.op, ast.Pow):
                base = _ast_to_sympy_v2(n.left, sym_cache, sp=sp)
                exp = _ast_to_sympy_v2(n.right, sym_cache, sp=sp)
                if base.free_symbols:
                    if isinstance(exp, sp.Rational) and not exp.is_integer:
                        q_par = int(exp.q) % 2
                        if not (q_par == 0 and base.is_nonnegative is True):
                            rads.add((_norm_pos_scaled(base), q_par))
                    elif isinstance(exp, sp.Float) and not exp.is_integer:
                        rads.add((_norm_pos_scaled(base), -1))
                    if exp.is_negative or exp == 0 or (exp.free_symbols and not exp.is_nonnegative):
                        poles.extend(_extract_pole_factors(base))
            return
        if isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and len(n.args) == 1:
            _walk(n.args[0])
            fname = n.func.id
            arg = _ast_to_sympy_v2(n.args[0], sym_cache, sp=sp)
            if not arg.free_symbols:
                return
            if fname == "sqrt":
                if arg.is_nonnegative is not True:
                    rads.add((_norm_pos_scaled(arg), 0))
            elif fname in {"ln", "log", "log10"}:
                if arg.is_positive is not True:
                    fns.add(("log", _norm_pos_scaled(arg)))
            elif fname == "tan":
                fns.add(("tan_sec", sp.expand(arg)))
            elif fname in {"asin", "acos"}:
                fns.add(("asin_acos", sp.expand(arg)))

    _walk(node)
    return rads, fns, poles


def _parse_eq_ast(raw: str) -> ast.AST:
    s = (raw or "").strip().strip("$").strip()
    if _has_oversized_sci_exp(s):
        raise ValueError("Oversized scientific exponent")
    if "=" in s and not re.search(r"[<>!=]=|==", s):
        lhs, rhs = s.split("=", 1)
        py_s = f"({latex_to_python_v2(lhs)}) - ({latex_to_python_v2(rhs)})"
    else:
        py_s = latex_to_python_v2(s)
    return ast.parse(py_s, mode="eval")


def _eq_equiv_parsed(raw_e: str, raw_a: str, coord_vars: Any = None) -> bool:
    import sympy as sp

    try:
        tree_e = _parse_eq_ast(raw_e)
        tree_a = _parse_eq_ast(raw_a)
        sym_cache: dict[str, Any] = {}
        F_e = _ast_to_sympy_v2(tree_e, sym_cache, sp=sp)
        F_a = _ast_to_sympy_v2(tree_a, sym_cache, sp=sp)
    except Exception:  # noqa: BLE001
        return False
    if not _eq_equiv(F_e, F_a, coord_vars=coord_vars):
        return False
    if coord_vars is None:
        c_syms = {s for s in F_e.free_symbols if s.name in {"x", "y", "z"}} or set(F_e.free_symbols)
    else:
        cnames = {c.name if isinstance(c, sp.Symbol) else str(c) for c in coord_vars}
        c_syms = {s for s in F_e.free_symbols if s.name in cnames} or set(F_e.free_symbols)
    params = F_e.free_symbols - c_syms
    e_rads, e_fns, e_poles = _ast_domain_sigs(tree_e, sym_cache)
    a_rads, a_fns, a_poles = _ast_domain_sigs(tree_a, sym_cache)
    if not (a_rads <= e_rads) or not (a_fns <= e_fns):
        return False
    _, D_e = sp.fraction(sp.together(F_e))
    e_pole_pool = list(e_poles) + _extract_pole_factors(D_e)
    for ap in a_poles:
        if not _pole_covered_by(ap, e_pole_pool, params):
            return False
    return True


def _ast_differs_only_by_numeric_const(tree_a: ast.AST, tree_b: ast.AST) -> bool:
    """Return True if two AST expressions have identical non-constant additive terms and differ only by a nonzero numeric constant."""
    from collections import Counter
    from fractions import Fraction

    def _split_additive(node: ast.AST) -> tuple[Counter[tuple[int, str]], Fraction]:
        terms: Counter[tuple[int, str]] = Counter()
        const = Fraction(0)

        def _walk(n: ast.AST, sign: int) -> None:
            nonlocal const
            if isinstance(n, ast.Expression):
                _walk(n.body, sign)
                return
            if isinstance(n, ast.UnaryOp) and isinstance(n.op, ast.UAdd):
                _walk(n.operand, sign)
                return
            if isinstance(n, ast.UnaryOp) and isinstance(n.op, ast.USub):
                _walk(n.operand, -sign)
                return
            if isinstance(n, ast.BinOp) and isinstance(n.op, ast.Add):
                _walk(n.left, sign)
                _walk(n.right, sign)
                return
            if isinstance(n, ast.BinOp) and isinstance(n.op, ast.Sub):
                _walk(n.left, sign)
                _walk(n.right, -sign)
                return
            if isinstance(n, ast.Constant) and isinstance(n.value, (int, float)) and not isinstance(n.value, bool):
                val = Fraction(str(n.value))
                const += sign * val
                return
            terms[(sign, ast.dump(n))] += 1

        _walk(node, 1)
        return terms, const

    try:
        terms_a, const_a = _split_additive(tree_a)
        terms_b, const_b = _split_additive(tree_b)
    except Exception:  # noqa: BLE001
        return False
    return bool(terms_a) and terms_a == terms_b and const_a != const_b


def _identical_eq_with_matching_domain(
    tree_e: ast.AST,
    tree_a: ast.AST,
    F_e: Any,
    F_a: Any,
    sym_cache: dict[str, Any],
) -> bool:
    """Short-circuit identical nonzero equations whose AST domain signatures match."""
    if F_e != F_a or F_e == 0 or not F_e.free_symbols:
        return False
    try:
        e_rads, e_fns, e_poles = _ast_domain_sigs(tree_e, sym_cache)
        a_rads, a_fns, a_poles = _ast_domain_sigs(tree_a, sym_cache)
        if a_rads != e_rads or a_fns != e_fns or set(a_poles) != set(e_poles):
            return False
        ordered_syms = sorted(F_e.free_symbols, key=lambda s: s.name)
        for base_val, step_val in ((1.13, 0.17), (1.73, 0.23)):
            subs = {sym: base_val + step_val * idx for idx, sym in enumerate(ordered_syms)}
            val = complex(F_e.subs(subs).evalf())
            if math.isfinite(val.real) and math.isfinite(val.imag) and abs(val) > 1e-8:
                return True
    except Exception:  # noqa: BLE001
        return False
    return False


def check_symbolic_equivalence(
    student_raw: str,
    expected_raw: str,
    *,
    strip_lhs: bool = True,
    coord_vars: Any = None,
) -> tuple[bool | None, str]:
    """Deterministic PrairieLearn / Math-Verify style symbolic & multi-point equivalence grader.

    Returns `(verdict, reason)` where `verdict` is:
      - `True`: exact algebraic or numerical constant equivalence
      - `False`: both sides parsed as valid mathematical expressions and are demonstrably unequal
                 (returns reason `"constant_offset"` when derivatives match — e.g. missing `+C`!)
      - `None`: unsupported input or inconclusive comparison (fall back to AI rubric grading)
    """
    from .answers import _parse_numeric_equivalent, invalid_numeric_literal, normalize_digit_groups

    a_lhs, a_clean = _split_math_lhs(student_raw, strip_lhs=strip_lhs)
    b_lhs, b_clean = _split_math_lhs(expected_raw, strip_lhs=strip_lhs)
    if invalid_numeric_literal(a_clean) or invalid_numeric_literal(b_clean):
        return None, ""
    a_clean, b_clean = normalize_digit_groups(a_clean), normalize_digit_groups(b_clean)
    if not a_clean or not b_clean:
        return None, ""
    if a_lhs and b_lhs and a_lhs != b_lhs:
        return False, "symbolic_mismatch"
    if (
        re.search(r"[\u4e00-\u9fff]|\\pm|±", a_clean)
        or re.search(r"[\u4e00-\u9fff]|\\pm|±", b_clean)
        or _has_oversized_sci_exp(a_clean)
        or _has_oversized_sci_exp(b_clean)
    ):
        return None, ""

    # Fractions and finite decimal literals have an exact comparison even offline.
    a_num, b_num = _parse_numeric_equivalent(a_clean), _parse_numeric_equivalent(b_clean)
    if a_num is not None and b_num is not None:
        return (True, "exact_symbolic") if a_num == b_num else (False, "symbolic_mismatch")

    a_has_eq = "=" in a_clean and not re.search(r"[<>!=]=|==", a_clean)
    b_has_eq = "=" in b_clean and not re.search(r"[<>!=]=|==", b_clean)
    if a_has_eq and b_has_eq:
        try:
            tree_e = _parse_eq_ast(b_clean)
            tree_a = _parse_eq_ast(a_clean)
        except Exception:  # noqa: BLE001
            return None, ""
        if _ast_exceeds_build_caps(tree_e) or _ast_exceeds_build_caps(tree_a):
            return None, ""
        est_e_ast = _ast_est_terms(tree_e, _EQ_TERM_CAP)
        est_a_ast = _ast_est_terms(tree_a, _EQ_TERM_CAP)
        if est_e_ast > _EQ_TERM_CAP or est_a_ast > _EQ_TERM_CAP or est_e_ast + est_a_ast > _EQ_TERM_CAP:
            if _ast_differs_only_by_numeric_const(tree_e, tree_a) or _ast_var_names(tree_e) != _ast_var_names(tree_a):
                return None, ""
        try:
            import sympy as sp

            sym_cache: dict[str, Any] = {}
            F_e = _ast_to_sympy_v2(tree_e, sym_cache, sp=sp)
            F_a = _ast_to_sympy_v2(tree_a, sym_cache, sp=sp)
        except Exception:  # noqa: BLE001
            return None, ""
        if _identical_eq_with_matching_domain(tree_e, tree_a, F_e, F_a, sym_cache):
            return True, "exact_symbolic"
        est_e = _est_terms(F_e, _EQ_TERM_CAP)
        est_a = _est_terms(F_a, _EQ_TERM_CAP)
        if est_e > _EQ_TERM_CAP or est_a > _EQ_TERM_CAP or est_e + est_a > _EQ_TERM_CAP:
            return None, ""
        if _eq_equiv_parsed(b_clean, a_clean, coord_vars=coord_vars):
            return True, "exact_symbolic"
        return False, "symbolic_mismatch"
    if a_has_eq or b_has_eq:
        # Handle asymmetric equation rearrangement when one side stripped a non-derivative
        # simple variable LHS (e.g. "y = x + 1" vs "y - x = 1") while the other kept "=".
        a_eq_s = (
            a_clean
            if a_has_eq
            else (f"{a_lhs} = {a_clean}" if (a_lhs and not _is_deriv_lhs(a_lhs)) else "")
        )
        b_eq_s = (
            b_clean
            if b_has_eq
            else (f"{b_lhs} = {b_clean}" if (b_lhs and not _is_deriv_lhs(b_lhs)) else "")
        )
        if a_eq_s and b_eq_s:
            try:
                tree_e = _parse_eq_ast(b_eq_s)
                tree_a = _parse_eq_ast(a_eq_s)
            except Exception:  # noqa: BLE001
                return None, ""
            if _ast_exceeds_build_caps(tree_e) or _ast_exceeds_build_caps(tree_a):
                return None, ""
            est_e_ast = _ast_est_terms(tree_e, _EQ_TERM_CAP)
            est_a_ast = _ast_est_terms(tree_a, _EQ_TERM_CAP)
            if est_e_ast > _EQ_TERM_CAP or est_a_ast > _EQ_TERM_CAP or est_e_ast + est_a_ast > _EQ_TERM_CAP:
                if _ast_differs_only_by_numeric_const(tree_e, tree_a) or _ast_var_names(tree_e) != _ast_var_names(tree_a):
                    return None, ""
            try:
                import sympy as sp

                sym_cache_eq: dict[str, Any] = {}
                F_e = _ast_to_sympy_v2(tree_e, sym_cache_eq, sp=sp)
                F_a = _ast_to_sympy_v2(tree_a, sym_cache_eq, sp=sp)
            except Exception:  # noqa: BLE001
                return None, ""
            if _identical_eq_with_matching_domain(tree_e, tree_a, F_e, F_a, sym_cache_eq):
                return True, "exact_symbolic"
            est_e = _est_terms(F_e, _EQ_TERM_CAP)
            est_a = _est_terms(F_a, _EQ_TERM_CAP)
            if est_e > _EQ_TERM_CAP or est_a > _EQ_TERM_CAP or est_e + est_a > _EQ_TERM_CAP:
                return None, ""
            if _eq_equiv_parsed(b_eq_s, a_eq_s, coord_vars=coord_vars):
                return True, "exact_symbolic"
            return False, "symbolic_mismatch"
        return None, ""

    py_a = latex_to_python_expr(a_clean)
    py_b = latex_to_python_expr(b_clean)
    if not py_a or not py_b or len(py_a) > 220 or len(py_b) > 220:
        return None, ""

    try:
        tree_a = ast.parse(py_a, mode="eval")
        tree_b = ast.parse(py_b, mode="eval")
    except SyntaxError:
        return None, ""

    if _ast_exceeds_build_caps(tree_a) or _ast_exceeds_build_caps(tree_b):
        if _ast_differs_only_by_numeric_const(tree_a, tree_b):
            return False, "symbolic_mismatch"
        return None, ""
    if (
        ast.dump(tree_a) != ast.dump(tree_b)
        and _ast_est_terms(tree_a, _MUL_TERM_CAP) + _ast_est_terms(tree_b, _MUL_TERM_CAP) > _MUL_TERM_CAP
    ):
        if _ast_differs_only_by_numeric_const(tree_a, tree_b):
            return False, "symbolic_mismatch"
        return None, ""

    # Tier 1: SymPy exact algebraic simplification + antiderivative constant-offset check
    try:
        import sympy as sp

        sym_cache = {}
        expr_a = _ast_to_sympy_v2(tree_a, sym_cache, sp=sp)
        expr_b = _ast_to_sympy_v2(tree_b, sym_cache, sp=sp)

        if expr_a == expr_b:
            return True, "exact_symbolic"
        if _est_terms(expr_a, _MUL_TERM_CAP) + _est_terms(expr_b, _MUL_TERM_CAP) > _MUL_TERM_CAP:
            if _ast_differs_only_by_numeric_const(tree_a, tree_b):
                return False, "symbolic_mismatch"
            return None, ""

        diff_expr = sp.simplify(expr_a - expr_b)
        if diff_expr == 0:
            return True, "exact_symbolic"
        if expr_a.has(sp.log) or expr_b.has(sp.log):
            try:
                if sp.simplify(sp.expand_log(expr_a - expr_b, force=True)) == 0:
                    return True, "exact_symbolic"
            except Exception:  # noqa: BLE001
                pass

        free_syms = sorted(list((expr_a.free_symbols | expr_b.free_symbols)), key=lambda s: s.name)
        if not free_syms:
            if (
                expr_a.is_Rational
                and expr_b.is_Rational
                and (
                    expr_a == 0
                    or expr_b == 0
                    or abs(expr_a) < sp.Rational(1, 1000)
                    or abs(expr_b) < sp.Rational(1, 1000)
                )
            ):
                return False, "symbolic_mismatch"
            val_a = complex(expr_a.evalf())
            val_b = complex(expr_b.evalf())
            if abs(val_a.imag) < 1e-8 and abs(val_b.imag) < 1e-8:
                tol = max(1e-5, abs(val_b.real) * 1e-4)
                if abs(val_a.real - val_b.real) <= tol:
                    return True, "numeric_equivalence"
                return False, "symbolic_mismatch"
        else:
            if len(free_syms) == 1:
                v = free_syms[0]
                try:
                    deriv_diff = sp.simplify(sp.diff(expr_a - expr_b, v))
                    if deriv_diff == 0:
                        return False, "constant_offset"
                except Exception as exc:  # noqa: BLE001
                    logger.debug("math_verifier:L253 fallback skipped: %s", exc)
            has_upper_c = any(s.name == "C" for s in free_syms)
            if has_upper_c:
                a_names = {s.name for s in expr_a.free_symbols}
                b_names = {s.name for s in expr_b.free_symbols}
                exclusive_lower_c_upper_C = (
                    ("c" in a_names and "C" not in a_names and "C" in b_names and "c" not in b_names)
                    or ("C" in a_names and "c" not in a_names and "c" in b_names and "C" not in b_names)
                )
                const_names = {"C", "c"} if exclusive_lower_c_upper_C else {"C"}
            else:
                const_names = {"c"}
            c_syms = [s for s in free_syms if s.name in const_names]
            non_c_syms = [s for s in free_syms if s.name not in const_names]
            if non_c_syms and c_syms:
                c_in_a = {s for s in expr_a.free_symbols if s.name in const_names}
                c_in_b = {s for s in expr_b.free_symbols if s.name in const_names}
                shared_lower_c = (
                    not has_upper_c
                    and any(s.name == "c" for s in c_in_a)
                    and any(s.name == "c" for s in c_in_b)
                )
                c_is_purely_additive = all(
                    not sp.diff(expr_a, cs).free_symbols and not sp.diff(expr_b, cs).free_symbols
                    for cs in c_syms
                )
                if (
                    c_in_b
                    and not shared_lower_c
                    and c_is_purely_additive
                    and all(sp.simplify(sp.diff(expr_a - expr_b, v)) == 0 for v in non_c_syms)
                ):
                    if c_in_a:
                        return True, "exact_symbolic"
                    return False, "constant_offset"

            for base_val in (-2.47, -0.83, 0.0, 0.37, 1.29, 2.47):
                subs = {sym: base_val + 0.13 * s_idx for s_idx, sym in enumerate(free_syms)}
                try:
                    va = complex(expr_a.subs(subs).evalf())
                    vb = complex(expr_b.subs(subs).evalf())
                    if not (math.isfinite(va.real) and math.isfinite(vb.real)):
                        continue
                    if abs(va.imag) > 1e-6 or abs(vb.imag) > 1e-6:
                        continue
                    tol = max(1e-4, abs(vb.real) * 1e-3)
                    if abs(va.real - vb.real) > tol:
                        return False, "symbolic_mismatch"
                except Exception:  # noqa: BLE001
                    continue
    except Exception as exc:  # noqa: BLE001
        logger.debug("math_verifier:L277 fallback skipped: %s", exc)
        if _ast_differs_only_by_numeric_const(tree_a, tree_b):
            return False, "symbolic_mismatch"

    # Tier 2: Pure-Python AST numeric fallback (no SymPy required)
    va = safe_eval_math(a_clean)
    vb = safe_eval_math(b_clean)
    if va is not None and vb is not None:
        tol = max(1e-4, abs(vb) * 1e-3)
        return (True, "numeric_equivalence") if abs(va - vb) <= tol else (False, "symbolic_mismatch")
    return None, ""


def safe_eval_math(expr_str: str, variables: dict[str, float] | None = None) -> float | None:
    """Safely evaluate a mathematical expression via AST whitelist."""
    py_expr = latex_to_python_expr(expr_str)
    if not py_expr or len(py_expr) > 240:
        return None
    if py_expr.endswith("%") and re.fullmatch(r"[-+]?\d+(?:\.\d+)?%", py_expr):
        return float(py_expr[:-1]) / 100.0

    env = {**_SAFE_CONSTS, **(variables or {})}

    try:
        tree = ast.parse(py_expr, mode="eval")
    except SyntaxError:
        return None

    def _eval(node: ast.AST) -> float:
        if isinstance(node, ast.Expression):
            return _eval(node.body)
        if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)):
            return float(node.value)
        if isinstance(node, ast.Name):
            if node.id in env:
                return float(env[node.id])
            raise ValueError(f"Unknown symbol: {node.id}")
        if isinstance(node, ast.BinOp) and type(node.op) in _ALLOWED_BINOPS:
            left = _eval(node.left)
            right = _eval(node.right)
            if isinstance(node.op, ast.Pow) and abs(right) > 200:
                raise ValueError("Exponent too large")
            return float(_ALLOWED_BINOPS[type(node.op)](left, right))
        if isinstance(node, ast.UnaryOp) and type(node.op) in _ALLOWED_UNARYOPS:
            return float(_ALLOWED_UNARYOPS[type(node.op)](_eval(node.operand)))
        if (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Name)
            and node.func.id in _SAFE_FUNCS
            and len(node.args) == 1
            and not node.keywords
        ):
            return float(_SAFE_FUNCS[node.func.id](_eval(node.args[0])))
        raise ValueError("Unsupported AST node")

    try:
        val = _eval(tree)
        return val if math.isfinite(val) else None
    except Exception:  # noqa: BLE001
        return None


def _simpson_integrate(integrand: str, var: str, a: float, b: float, n: int = 200) -> float | None:
    if not (math.isfinite(a) and math.isfinite(b)):
        return None
    if abs(b - a) < 1e-12:
        return 0.0
    steps = n if n % 2 == 0 else n + 1
    h = (b - a) / steps
    total = 0.0
    for i in range(steps + 1):
        x_val = a + i * h
        fx = safe_eval_math(integrand, {var: x_val})
        if fx is None:
            # Nudge slightly inside endpoints for removable endpoint singularities
            eps = h * 1e-4 if i == 0 else (-h * 1e-4 if i == steps else 0.0)
            fx = safe_eval_math(integrand, {var: x_val + eps}) if eps else None
            if fx is None:
                return None
        weight = 1 if (i == 0 or i == steps) else (4 if i % 2 == 1 else 2)
        total += weight * fx
    return (h / 3.0) * total


def compute_stem_numerical_answer(question: str) -> float | None:
    """Attempt to deterministically solve definite integrals, limits, or direct arithmetic in `question`."""
    q = (question or "").strip()

    def covers_entire_task(match: re.Match[str]) -> bool:
        # Searching for an integral within a question does not prove the whole
        # question asks for that integral: e.g. 2 + integral must not become 4.
        prefix = q[:match.start()].strip().rstrip("$ ").strip()
        suffix = q[match.end():].strip().lstrip("$ ").strip()
        return bool(
            re.fullmatch(
                r"(?:(?:请)?(?:计算|求出?|求解)(?:下列)?(?:定积分|积分|极限)?|(?:calculate|compute|evaluate)(?:\s+the\s+(?:integral|limit))?)?\s*[:：]?",
                prefix,
                re.IGNORECASE,
            )
            and re.fullmatch(r"(?:的值)?[。？?！!.\s]*", suffix)
        )

    # 1. Definite integral: `\int_0^2 2x dx` or `∫_0^2 2x dx`
    int_match = re.search(
        r"(?:\\int|∫)\s*_\s*\{?([^{}\s^]+)\}?\s*\^\s*\{?([^{}\s]+)\}?\s*(.+?)\s*d([a-zA-Z])\b",
        q,
    )
    if int_match and covers_entire_task(int_match):
        low = safe_eval_math(int_match.group(1))
        high = safe_eval_math(int_match.group(2))
        integrand = int_match.group(3).strip().rstrip("\\,;")
        var = int_match.group(4)
        if low is not None and high is not None and integrand:
            val = _simpson_integrate(integrand, var, low, high)
            if val is not None:
                return val

    # 2. Limit: `\lim_{x \to 0} \frac{\sin 3x}{x}` or `lim_{x->0} sin(2x)/x`
    lim_match = re.search(
        r"(?:\\lim|\blim)\s*_\s*\{\s*([a-zA-Z])\s*(?:\\to|->|→)\s*([^{}]+)\}\s*([^$，。？?：:\u4e00-\u9fff]+)",
        q,
    )
    if lim_match and covers_entire_task(lim_match):
        var = lim_match.group(1)
        target = safe_eval_math(lim_match.group(2))
        body = lim_match.group(3).strip().strip("$")
        if target is not None and body:
            probes = [
                safe_eval_math(body, {var: target + delta})
                for delta in (1e-5, -1e-5, 2e-6, -2e-6)
            ]
            valid = [p for p in probes if p is not None]
            if len(valid) == len(probes) and max(valid) - min(valid) < 1e-3:
                return sum(valid) / len(valid)

    return None


def verify_question_answer_deterministically(
    question: str,
    *,
    options: dict[str, str] | None,
    proposed_answer: str,
) -> tuple[str, bool, str]:
    """Deterministically check/correct `proposed_answer` when `question` is numerically solvable.

    Returns `(resolved_answer, verified, note)`.
    """
    solved_val = compute_stem_numerical_answer(question)
    if solved_val is None:
        return proposed_answer, False, ""

    opts = options or {}
    if opts:
        matching_keys = []
        tol = max(1e-3, abs(solved_val) * 1e-3)
        for key, opt_text in opts.items():
            cand_val = safe_eval_math(opt_text)
            if cand_val is not None and abs(cand_val - solved_val) <= tol:
                matching_keys.append(key)
        if len(matching_keys) == 1:
            best_key = matching_keys[0]
            corrected = best_key != proposed_answer.strip().upper()
            note = (
                f"Python 数值验算自动纠偏为 {best_key}（精确值≈{solved_val:.6g}）"
                if corrected
                else f"Python 数值验算通过（精确值≈{solved_val:.6g}）"
            )
            return best_key, True, note
        return proposed_answer, False, ""

    prop_val = safe_eval_math(proposed_answer)
    tol = max(1e-3, abs(solved_val) * 1e-3)
    if prop_val is not None and abs(prop_val - solved_val) <= tol:
        return proposed_answer, True, f"Python 数值验算通过（≈{solved_val:.6g}）"

    # Format clean integer or 4-sig-fig correction!
    nearest_int = round(solved_val)
    clean_str = str(nearest_int) if abs(solved_val - nearest_int) < 1e-4 else f"{solved_val:.4g}"
    return clean_str, True, f"Python 数值验算自动纠偏为 {clean_str}"


def detect_pdf_formula_corruption(text: str) -> bool:
    """Use the reader's OCR classification for a captured formula excerpt."""
    from deeptutor.reading.formula_repair import classify_page_visual_need

    return not (text or "").strip() or classify_page_visual_need(text) != "clean"


def load_pdf_page_data_url(material_id: str, locator: int) -> str:
    """Render physical PDF page PNG as a base64 data URL so multimodal LLMs read intact formulas."""
    mid = (material_id or "").strip()
    if not mid or locator <= 0:
        return ""
    try:
        from deeptutor.multi_user.learning_access import assert_learning_material
        from deeptutor.reading.page_repair import render_page
        from deeptutor.reading.store import ReadingStore

        assert_learning_material(mid)
        png_bytes = render_page(ReadingStore(), mid, int(locator))
        if png_bytes:
            b64 = base64.b64encode(png_bytes).decode("ascii")
            return f"data:image/png;base64,{b64}"
    except Exception as exc:  # noqa: BLE001
        logger.debug("PDF page image render skipped for %s p.%s: %s", mid, locator, exc)
    return ""


_MONIC_TRINOMIAL = re.compile(
    r"(?P<variable>[a-zA-Z])\s*(?:²|\^\s*(?:2|\{2\}))\s*"
    r"(?P<b_sign>[+-])\s*(?P<b>[0-9]{0,6})\s*(?P=variable)\s*"
    r"(?P<c_sign>[+-])\s*(?P<c>[0-9]{1,6})\s*=\s*0"
)


def factor_sign_check(user_text: str) -> str:
    """Check coefficients for one unambiguous monic trinomial. Never compute the roots."""
    text = user_text.replace("−", "-")
    matches = list(_MONIC_TRINOMIAL.finditer(text))
    if len(matches) != 1:
        return ""
    m = matches[0]
    before = text[: m.start()].rstrip()
    after = text[m.end() :].lstrip()
    if re.search(r"[\d+\-*/.=^×÷)]$", before) or re.match(r"[0-9+\-*/=^×÷(]|\.\d", after):
        return ""
    if m.start() and re.match("[A-Za-z_]", text[m.start() - 1]):
        return ""
    b = int(m["b_sign"] + (m["b"] or "1"))
    c = int(m["c_sign"] + m["c"])
    var = m["variable"]
    return (
        f"Check signs privately: in ({var}+u)({var}+v), u+v={b}, uv={c}. "
        "Bracket constants have opposite signs to the corresponding roots. Do not reveal the roots."
    )


_INEQUALITY_HINT = re.compile(
    r"不等式|不等号|\binequalit(?:y|ies)\b|[≤≥]|\\(?:leq?|geq?)\b|"
    r"(?:(?<![a-z])[a-z]|[0-9)])\s*[<>]=?\s*(?=[+−\-(0-9a-z])",
    re.I,
)


_ASKS_TEST_VALUE = re.compile(
    r"代入|取值法|试值|测试点|验点|"
    r"\b(?:substitut(?:e|ing|ion)|test (?:a )?(?:value|point)s?|plug(?:ging)? (?:\w+ )?in)\b",
    re.I,
)
_DECLINES_TEST_VALUE = re.compile(
    r"(?:不用|别|不要|不想|不许|无需|不靠|除了|避免|不通过|不使用).{0,8}(?:代入|取值|试值|测试点|验点)|"
    r"\b(?:no|without|avoid|skip|don['’]t|do not|other than)\s+(?:(?:use|using|a|any)\s+){0,2}(?:substitut|test |plug)",
    re.I,
)


def inequality_hint_note(text: str, language: str) -> str:
    """Keep an unrequested second method out of the hint, including its instructions."""
    if not _INEQUALITY_HINT.search(text):
        return ""
    if _ASKS_TEST_VALUE.search(text) and not _DECLINES_TEST_VALUE.search(text):
        if language.startswith("zh"):
            return "学生问代入法时，检验哪一侧成立，要选分界点以外的值。代入端点只能检查是否包含它，不能判断方向。"
        return "For a substitution check, choose a non-boundary point. Equality tests inclusion, never direction."
    why = bool(re.search(r"为什么|为啥|原因|\bwhy\b", text, re.I))
    if language.startswith("zh"):
        if why:
            return "讲负因子时，把运算拆成两步。按其绝对值乘除保持大小顺序，负号表示取相反数，这才会交换左右。只谈顺序，不泛称数值都缩小。"
        return "只提示学生从乘数或除数的正负思考大小顺序。需要说方向时用“不等号”，别复述尚待核对的式子。"
    if why:
        return "Split the operation: scaling by the positive magnitude preserves relative order. The minus sign swaps left and right. Explain order alone, with no claim that size always decreases."
    return "Focus on the sign of the factor or divisor and relative order. Leave the inequality sign and the result for the learner."


_DECIMAL_SIGNS = str.maketrans({"−": "-", "﹣": "-", "－": "-", "＋": "+"})
_DECIMAL_LEFT_EXPR = re.compile(
    r"[\d.()\[\]{}+*/×÷·⋅^%％√±|_<>≤≥=₀-₉⁰¹²³⁴⁵⁶⁷⁸⁹-]$|"
    r"(?:正|负|根号|乘以?|除以?|减去?|加上?|的倒数|百分之|\b(?:minus|negative|plus|times|over|sqrt|log|sin|cos))$",
    re.I,
)
_DECIMAL_END = re.compile(
    r"$|\.(?!\d)|[，,。；;？！?!：:“”\"'、\n]|(?:哪|比较|谁|孰|是否|是不是|为什么|为何|怎么|谁的|"
    r"也一样|还是|都是|一样|相同|相反|更[大小高低]|较[大小高低]|[大小高低](?=[，,。；;？！?!呢吗些]|$)|比|的大小)|"
    r"in (?:a|one) (?:real[- ]life|everyday) example\b|"
    r"(?:is|are|was|which|what|why|who|how|bigger|smaller|larger|greater|less|the\s+same)\b",
    re.I,
)
_DECIMAL_PAIR = re.compile(
    r"(?<![\w.+\-])([+-]?\d{1,14}\.\d{1,14})\s*"
    r"(?:和|与|跟|(?:为什么|为何)?比|versus|vs\.?|and|or)\s*"
    r"([+-]?\d{1,14}\.\d{1,14})(?![0-9a-z%]|\.\d)",
    re.I | re.ASCII,
)
_COMPARE_CUE = re.compile(
    r"大|小|比较|一样|相同|相反|哪个|较|更|高|低|\b(?:bigger|larger|smaller|compare|greater|less|same)\b",
    re.I,
)


def decimal_comparison_note(text: str, history: Sequence[Mapping], language: str = "zh") -> str:
    """Check simple comparisons in the learner's own examples, including a follow-up."""

    def relation(query: str) -> str:
        if not _COMPARE_CUE.search(query):
            return ""
        normalized = query.translate(_DECIMAL_SIGNS)
        pairs = list(_DECIMAL_PAIR.finditer(normalized))
        if len(pairs) != 1:
            return ""
        match = pairs[0]
        prefix = normalized[: match.start()].rstrip()
        suffix = normalized[match.end() :].lstrip()
        # This evidence is only valid for two complete dimensionless operands.
        # Leave compound expressions and unit conversions to the full solver.
        if _DECIMAL_LEFT_EXPR.search(prefix) or not _DECIMAL_END.match(suffix):
            return ""
        left, right = match.groups()
        a, b = Decimal(left), Decimal(right)
        sign = ">" if a > b else "<" if a < b else "="
        return f"{left} {sign} {right}"

    current = relation(text)
    if not current:
        return ""
    previous = ""
    for message in reversed(history[-4:]):
        if not isinstance(message, Mapping) or message.get("role") != "user":
            continue
        before = message.get("content")
        if isinstance(before, str) and before.strip() != text.strip():
            previous = relation(before)
            break
    left, _, right = current.split()
    digits = max(len(term.partition(".")[2]) for term in (left, right))

    # Scale using decimal strings, independent of the caller's Decimal precision.
    def expand(term: str) -> tuple[str, int]:
        whole, _, frac = term.partition(".")
        tail = frac.ljust(digits, "0")
        return f"{whole}.{tail}", int(whole + tail)

    a, a_count = expand(left)
    b, b_count = expand(right)
    checked = f"{previous} → {current}" if previous else current
    zh = language.startswith("zh")
    context = ""
    if left != a or right != b:
        term, aligned = (left, a) if left != a else (right, b)
        context = (
            f"把 {term} 写成 {aligned}，新增的末尾零只用于对齐。"
            if zh
            else f"Write {term} as {aligned}. Only the padded number has the added zero. "
        )
    everyday = re.search(
        r"生活(?:中|里)?的?(?:例子|场景)|(?:real[- ]life|everyday) example", text, re.I
    )
    if everyday and not re.search(
        r"(?:不要|不用|不必|无需|别|不想).{0,8}生活|\b(?:no|without|avoid|skip)\b.{0,12}\b(?:everyday|real[- ]life)",
        text,
        re.I,
    ):
        context += (
            "用一个生活例子，两个量换算成同一单位。保持每份一样大，只比较份数。"
            if zh
            else "Use one everyday example. Keep the same unit size and compare the counts. "
        )
        # A length model makes both conversions explicit. Never overwrite a
        # requested context or turn negative numbers into physical lengths.
        if digits in (2, 3) and min(a_count, b_count) >= 0 and max(a_count, b_count) <= 10**digits:
            small = ("厘米" if digits == 2 else "毫米") if zh else ("cm" if digits == 2 else "mm")
            if not re.search(
                r"钱|币|元|分[钱币]|价格|重量|温度|水|糖|蛋糕|巧克力|\$|"
                r"\b(?:money|coins?|price|cents?|dollars?|weight|degrees?|water|candy|cake|chocolate)\b",
                text,
                re.I,
            ):
                context += (
                    f"如果学生未指定场景，可比较两段绳子，{left} 米是 {a_count} {small}，{right} 米是 {b_count} {small}。"
                    if zh
                    else f"Unless a different setting was requested, compare two ribbons: "
                    f"{left} m is {a_count} {small}, and {right} m is {b_count} {small}. "
                )
    if language.startswith("zh"):
        unit = {1: "十分之一", 2: "百分之一", 3: "千分之一", 4: "万分之一"}.get(
            digits, f"1/{10**digits}"
        )
        return (
            f"本题已核对 {checked}。{context}对齐后 {a} 是 {a_count} 个{unit}，{b} 是 {b_count} 个{unit}。"
            "用这个单位解释大小。除非另有要求，两句话内讲完，只用一种方法，"
            "无需调用工具、列小标题、讲前例或补充推导。"
        )
    unit = {1: "tenths", 2: "hundredths", 3: "thousandths", 4: "ten-thousandths"}.get(
        digits, f"units of 1/{10**digits}"
    )
    return (
        f"Checked decimals: {checked}. {context}At the same precision, {a} is {a_count} {unit} "
        f"and {b} is {b_count} {unit}. Use exactly that scale for both counts. "
        "Unless the learner asked for more, answer in at most two sentences with that single "
        "comparison. No tool, heading, second method, or derivation."
    )


_POSITION = re.compile(
    r"有向位置|位置(?:坐标)?|位移|路程|\b(?:position|displacement|distance)\b", re.I
)
_MOTION = re.compile(r"瞬时速度|速度|速率|斜率|导数|\b(?:velocity|speed|slope|derivative)\b", re.I)


def motion_quantity_note(user_text: str, language: str = "zh") -> str:
    """Preserve axis semantics for motion questions without forcing a calculation."""
    if not (_POSITION.search(user_text) and _MOTION.search(user_text)):
        return ""
    # A spatial axis alone does not make a gradient a velocity. Require
    # evidence that time, speed or velocity is part of the question.
    if not re.search(
        r"速度|速率|时间|时刻|用时|秒|\b(?:velocity|speed|time|seconds|minutes|hours)\b|"
        r"\b(?:per|each|every)\s+(?:second|minute|hour)\b",
        user_text,
        re.I,
    ):
        return ""
    if language.lower().startswith("zh"):
        return (
            "沿用题设的坐标和正方向。平均速度用有符号的位移除以用时，位置对时间的导数是速度。"
            "不要把位置换成离原点的距离或累计路程。反向运动时注意符号，转折点可能瞬时静止。"
        )
    return (
        "Keep the given axis and positive direction. Average velocity uses signed displacement "
        "over elapsed time. Differentiate position for velocity. Distinguish distance from the "
        "origin and accumulated distance. Check signs and possible rest at a turn."
    )


def build_stem_accuracy_guardrail(user_text: str, language: str = "zh") -> str:
    """Runtime guardrail injected into TurnExecutor when a learner asks a quantitative STEM question."""
    sample = (user_text or "").strip()
    if not sample:
        return ""
    stem_signals = (
        "$",
        "\\",
        "∫",
        "∑",
        "极限",
        "导数",
        "偏导",
        "积分",
        "行列式",
        "特征值",
        "矩阵",
        "概率",
        "方差",
        "期望",
        "微分方程",
        "级数",
        "复杂度",
        "加速度",
        "合力",
        "欧姆",
        "电阻",
        "电动势",
        "洛伦兹",
        "法拉第",
        "摩尔",
        "配平",
        "离子方程",
        "氧化还原",
        "平衡常数",
        "遗传",
        "基因型",
        "自交",
        "自由交配",
        "半保留",
        "动作电位",
        "光合",
        "质量守恒",
        "化学方程式",
        "化学式",
        "化合价",
        "相对分子质量",
        "溶解度",
        "溶质质量分数",
        "析晶",
        "稀释",
        "纯度",
        "石灰石",
        "碳酸钙",
        "大理石",
        "生石灰",
        "熟石灰",
        "纯碱",
        "小苏打",
        "烧碱",
        "锌粒",
        "铜粉",
        "铁粉",
        "铁锈",
        "磁铁矿",
        "精盐",
        "食醋",
        "氯化钠",
        "硝酸钾",
        "氯化铜",
        "碳酸氢钠",
        "碱式碳酸铜",
        "托盘天平",
        "左码右物",
        "量筒",
        "俯视",
        "滤渣",
        "滤液",
        "金属活动性",
        "置换反应",
        "复分解",
        "氯酸钾",
        "高锰酸钾",
        "双氧水",
        "过氧化氢",
        "二氧化锰",
        "赤铁矿",
        "氧化铁",
        "氢氧化钠",
        "盐酸",
        "硫酸",
        "integral",
        "derivative",
        "eigenvalue",
        "matrix",
        "probability",
        "velocity",
        "acceleration",
        "resistance",
        "voltage",
        "molar",
        "redox",
        "equilibrium",
        "genotype",
        "allele",
        "punnett",
        "hardy-weinberg",
    )
    folded = sample.casefold()
    cleaned_for_actions = re.sub(
        r"要求|求解释|求教|寻求|追求|需求|请求|力求|祈求|求助|求问|求科普|求通俗|"
        r"泰勒展开|傅里叶展开|级数展开|麦克劳林展开|二项式展开",
        " ",
        folded,
    )
    has_math_op = bool(
        re.search(
            r"\d+\s*[+\-*/^=]\s*\d+|[a-zA-Z]\([^)\n]{1,24}\)\s*=|(?:^|[\s$(])[a-zA-Z]\s*\^\s*(?:\d+|\{[^}]+\})",
            sample,
        )
    )
    has_concrete_expr = has_math_op or bool(
        re.search(r"(?:=|->|→|\[\[|\d+\s*[+\-*/^<>≤≥])", sample)
    )
    has_stem_domain = any(tok in folded for tok in stem_signals) or bool(
        re.search(
            r"\b(?:theorem|lemma|equation|inequality|polynomial|function|limit|series|vector|matrix|"
            r"calculus|algebra|geometry|trigonometry|physics|chemistry|stoichiometry|thermodynamics|"
            r"kinematics|genetics|probability|variance|statistics|formula|irrational|rational|prime|"
            r"triangle|angle|gradient|bayes)\b"
            r"|定理|引理|方程|不等式|多项式|函数|数列|向量|几何|三角|微积分|代数|物理|化学|"
            r"热力学|动力学|概率|统计|公式|梯度",
            folded,
        )
    )
    direct_compute_signals = (
        "求导",
        "求偏导",
        "求极限",
        "求积分",
        "积分值",
        "解方程",
        "解不等式",
        "解方程组",
        "配平",
        "因式分解",
        "化简",
        "验算",
    )
    zh_action_signals = (
        "计算",
        "算一算",
        "算一下",
        "算出",
        "求",
        "求解",
        "解出",
        "展开",
        "证明",
        "求证",
        "推导",
        "导出",
        "验证",
        "校验",
        "核对",
        "比例",
        "多少",
        "极值",
        "最值",
        "最大值",
        "最小值",
        "通解",
        "特解",
        "解集",
        "收敛",
        "发散",
    )
    has_en_action = bool(
        re.search(
            r"\b(?:calculate|compute|solve|evaluate|simplify|factor|expand|prove|derive|"
            r"differentiate|integrate|balance|verify|find)\b|"
            r"\bdetermine\s+(?!when\b|why\b|whether\b|how\b)",
            cleaned_for_actions,
        )
    )
    has_direct_compute = any(tok in cleaned_for_actions for tok in direct_compute_signals)
    has_action = (
        has_direct_compute
        or any(tok in cleaned_for_actions for tok in zh_action_signals)
        or has_en_action
    )
    has_explicit_compute_or_prove = bool(
        re.search(
            r"证明|求证|推导|求导|求偏导|求积分|解方程|解不等式|配平|因式分解|化简|验算|"
            r"计算.*(?:的值|结果|多少|概率|积分|导数|特征值|行列式)|"
            r"\b(?:calculate|compute|solve|evaluate|simplify|factor|prove|derive|"
            r"differentiate|integrate|balance|verify)\b",
            cleaned_for_actions,
        )
    )
    is_conceptual_question = bool(
        re.search(
            r"是什么[？?]?$|定义是什么|几何直觉|物理意义|几何意义|有什么直觉|直觉是什么|为什么|为何|"
            r"有什么区别|有什么联系|有什么关系|什么时候用|何时使用|怎么理解|如何理解|"
            r"\b(?:what\s+is|why\s+is|why\s+do|when\s+to\s+use|intuition|explain\s+the\s+concept|"
            r"compare\s+.+\s+(?:vs|and|with)|difference\s+between|meaning\s+of|definition\s+of)\b",
            folded,
        )
    )

    if is_conceptual_question and not has_concrete_expr and not has_explicit_compute_or_prove:
        return ""

    # Pure conceptual / intuition / definition / comparison queries (without math ops or
    # calculation / equation-solving / proof / derivation targets) should not force exec Python.
    if not (has_math_op or has_direct_compute or (has_stem_domain and has_action)):
        return ""

    if language.lower().startswith("zh"):
        return (
            "【理工科零幻觉验算护栏】给出数值或符号结论前，用代回、逆运算、量纲或边界条件核对。"
            "简单算术、数位比较、基本求导和二阶行列式可直接核对，无需调用工具。"
            "多步数值计算或易错的符号变换才在可用时用 Python（`exec`）复核。只呈现有助理解的关键依据。"
        )
    return (
        "[STEM verification] Check results by substitution, inversion, units, or boundary conditions. "
        "Check simple arithmetic, place values, elementary derivatives and 2-by-2 determinants directly. "
        "Reserve Python (`exec`), when available, for multi-step calculations or error-prone symbolic work. "
        "Show the key reason the learner needs."
    )
