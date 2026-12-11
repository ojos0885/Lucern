"""Zero-token deterministic normalizer for colloquial Chinese/English STEM input."""

from __future__ import annotations

import re
import unicodedata

_FUNC_NAMES = (
    "asin", "acos", "atan", "sinh", "cosh", "tanh",
    "sin", "cos", "tan", "exp", "log10", "ln", "log", "sqrt", "abs",
)
_FUNC_SET = frozenset(_FUNC_NAMES)
_FUNC_ALT = "|".join(_FUNC_NAMES)
_PREFIX_FN_ALT = "asin|acos|atan|sinh|cosh|tanh|log10|sin|cos|tan|ln|lg|log|exp|sqrt|abs"
_GREEK_CMD_MAP = {
    "varphi": "phi", "lambda": "lam", "theta": "theta", "alpha": "alpha",
    "beta": "beta", "gamma": "gamma", "delta": "delta", "phi": "phi",
    "psi": "psi", "omega": "omega", "mu": "mu", "sigma": "sigma",
    "tau": "tau", "rho": "rho", "eta": "eta", "xi": "xi", "pi": "pi",
}
_GREEK_NAMES = frozenset(v for k, v in _GREEK_CMD_MAP.items() if k != "pi")
_GREEK_ALT = "|".join(sorted(_GREEK_NAMES, key=len, reverse=True))
_GREEK_CMD_ALT = "|".join(sorted(_GREEK_CMD_MAP, key=len, reverse=True))

_SUP_MAP: dict[str, str] = {
    "⁰": "0", "¹": "1", "²": "2", "³": "3", "⁴": "4",
    "⁵": "5", "⁶": "6", "⁷": "7", "⁸": "8", "⁹": "9",
    "⁺": "+", "⁻": "-", "⁼": "=", "⁽": "(", "⁾": ")",
    # Full Unicode modifier superscript letters (excluding ª/º and °)
    "ᵃ": "a", "ᵇ": "b", "ᶜ": "c", "ᵈ": "d", "ᵉ": "e", "ᶠ": "f", "ᵍ": "g",
    "ʰ": "h", "ⁱ": "i", "ʲ": "j", "ᵏ": "k", "ˡ": "l", "ᵐ": "m", "ⁿ": "n",
    "ᵒ": "o", "ᵖ": "p", "𐞥": "q", "ʳ": "r", "ˢ": "s", "ᵗ": "t",
    "ᵘ": "u", "ᵛ": "v", "ʷ": "w", "ˣ": "x", "ʸ": "y", "ᶻ": "z",
    "ᴬ": "A", "ᴮ": "B", "ꟲ": "C", "ᴰ": "D", "ᴱ": "E", "ꟳ": "F",
    "ᴳ": "G", "ᴴ": "H", "ᴵ": "I", "ᴶ": "J", "ᴷ": "K", "ᴸ": "L", "ᴹ": "M",
    "ᴺ": "N", "ᴼ": "O", "ᴾ": "P", "ꟴ": "Q", "ᴿ": "R", "ᵀ": "T",
    "ᵁ": "U", "ⱽ": "V", "ᵂ": "W",
}
_SUB_MAP: dict[str, str] = {
    "₀": "0", "₁": "1", "₂": "2", "₃": "3", "₄": "4",
    "₅": "5", "₆": "6", "₇": "7", "₈": "8", "₉": "9",
    "₊": "+", "₋": "-", "₌": "=", "₍": "(", "₎": ")",
    "ₐ": "a", "ₑ": "e", "ₕ": "h", "ᵢ": "i", "ⱼ": "j", "ₖ": "k", "ₗ": "l",
    "ₘ": "m", "ₙ": "n", "ₒ": "o", "ₚ": "p", "ᵣ": "r", "ₛ": "s", "ₜ": "t",
    "ᵤ": "u", "ᵥ": "v", "ₓ": "x",
}
_VULGAR_FRAC_MAP: dict[str, str] = {
    "½": "(1/2)", "⅓": "(1/3)", "⅔": "(2/3)", "¼": "(1/4)", "¾": "(3/4)",
    "⅕": "(1/5)", "⅖": "(2/5)", "⅗": "(3/5)", "⅘": "(4/5)", "⅙": "(1/6)",
    "⅚": "(5/6)", "⅐": "(1/7)", "⅛": "(1/8)", "⅜": "(3/8)", "⅝": "(5/8)",
    "⅞": "(7/8)", "⅑": "(1/9)", "⅒": "(1/10)",
}
_SUP_SEQ_RE = re.compile("[" + "".join(re.escape(k) for k in _SUP_MAP) + "]+")
_SUB_SEQ_RE = re.compile("[" + "".join(re.escape(k) for k in _SUB_MAP) + "]+")
_VULGAR_FRAC_RE = re.compile("[" + "".join(re.escape(k) for k in _VULGAR_FRAC_MAP) + "]")


def _preprocess_math_scripts(raw: str) -> str:
    """Convert Unicode superscripts/subscripts/vulgar fractions before NFKC when math_scripts=True."""
    s = _SUP_SEQ_RE.sub(lambda m: "^{" + "".join(_SUP_MAP[ch] for ch in m.group(0)) + "}", raw)
    s = _SUB_SEQ_RE.sub(
        lambda m: (
            "_" + _SUB_MAP[m.group(0)]
            if len(m.group(0)) == 1
            else "_{" + "".join(_SUB_MAP[ch] for ch in m.group(0)) + "}"
        ),
        s,
    )
    return _VULGAR_FRAC_RE.sub(lambda m: _VULGAR_FRAC_MAP[m.group(0)], s)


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


_CJK_DIGITS: dict[str, int] = {
    "零": 0,
    "〇": 0,
    "一": 1,
    "二": 2,
    "两": 2,
    "三": 3,
    "四": 4,
    "五": 5,
    "六": 6,
    "七": 7,
    "八": 8,
    "九": 9,
}

_CN_FRAC_RE = re.compile(
    r"(负|-)?\s*([零〇一二两三四五六七八九十百千\d]+)\s*分之\s*([零〇一二两三四五六七八九十百千\d]+)"
)
_CN_PERCENT_RE = re.compile(
    r"(负|-)?\s*百分之\s*([零〇一二两三四五六七八九十百千\d]+(?:\.\d+)?)"
)
_STRAND_DIR_RE = re.compile(r"([35])\s*(?:撇|'|′)\s*(?:到|->|→)\s*([35])\s*(?:撇|'|′)")
_CN_POW_SUFFIX_RE = re.compile(
    r"\s*的\s*(?:(平方|二次方|2次方)|(立方|三次方|3次方)|(-?[a-zA-Z\d]+(?:\s*[+\-]\s*[a-zA-Z\d]+)*)\s*次方)"
)
_CN_POW_FN_LEAD_RE = re.compile(
    rf"(?:\\|(?<![A-Za-z_\\]))(?:"
    rf"log_(?:\{{[^{{}}]+\}}|[A-Za-z0-9_]+)"
    rf"|arcsin|arccos|arctan|{_PREFIX_FN_ALT}|[fghpqFGH]"
    rf")(?:\s*\^\s*(?:\{{[^{{}}]+\}}|-?[a-zA-Z0-9]+))?\s*$"
)
_CN_POW_ATOM_TAIL_RE = re.compile(
    rf"(?:(?:(?<![A-Za-z0-9_)\]}}])-)?\d+/\d+"
    rf"|(?:{_GREEK_ALT}|pi)(?:_(?:\{{[^{{}}]+\}}|[a-zA-Z0-9]+)|[0-9]{{1,4}})?"
    rf"|\\(?:{_GREEK_CMD_ALT})(?:_(?:\{{[^{{}}]+\}}|[a-zA-Z0-9]+)|[0-9]{{1,4}})?"
    rf"|[a-zA-Z](?:_(?:\{{[^{{}}]+\}}|[a-zA-Z0-9]+)|[0-9]{{1,4}})?"
    rf"|\d+(?:\.\d+)?)$"
)
_CN_PREFIX_TRIGGER_RE = re.compile(r"(根号下|二次根号下|根号|(?<!的)绝对值)\s*")
_CN_PREFIX_STOP_RE = re.compile(
    r"(?:根号下|二次根号下|根号|(?<!的)绝对值"
    r"|\s*的\s*(?:绝对值|平方|二次方|2次方|立方|三次方|3次方|-?[a-zA-Z\d]+(?:\s*[+\-]\s*[a-zA-Z\d]+)*\s*次方))"
)
_CN_RAD_ATOM_RE = re.compile(
    rf"(?:\d+(?:\.\d+)?"
    rf"|\\(?:{_GREEK_CMD_ALT})(?:_(?:\{{[^{{}}]+\}}|[a-zA-Z0-9]+)|[0-9]{{1,4}})?"
    rf"|(?:{_GREEK_ALT}|pi|[a-zA-Z])(?:_(?:\{{[^{{}}]+\}}|[a-zA-Z0-9]+)|[0-9]{{1,4}})?)"
    rf"(?:\s*\^\s*(?:\{{[^{{}}]+\}}|-?[a-zA-Z0-9]+))?"
)


def _cn_to_int(token: str) -> int | None:
    s = (token or "").strip()
    if not s:
        return None
    if s.isdigit():
        return int(s)
    if s in _CJK_DIGITS:
        return _CJK_DIGITS[s]
    if "千" in s or "百" in s or "十" in s:
        total = 0
        cur = 0
        for ch in s:
            if ch in _CJK_DIGITS:
                cur = _CJK_DIGITS[ch]
            elif ch == "十":
                total += (cur or 1) * 10
                cur = 0
            elif ch == "百":
                total += (cur or 1) * 100
                cur = 0
            elif ch == "千":
                total += (cur or 1) * 1000
                cur = 0
            else:
                return None
        return total + cur
    out = 0
    for ch in s:
        if ch not in _CJK_DIGITS:
            return None
        out = out * 10 + _CJK_DIGITS[ch]
    return out


def _replace_inner_cn_ops(expr: str) -> str:
    s = expr.replace("加上", "+").replace("加", "+").replace("减去", "-").replace("减", "-")
    s = s.replace("乘以", "*").replace("乘", "*").replace("除以", "/").replace("除", "/")
    for k, v in _CJK_DIGITS.items():
        if k in s:
            s = s.replace(k, str(v))
    return s


def _replace_unicode_radicals(s: str) -> str:
    if "√" not in s:
        return s
    out: list[str] = []
    i, n = 0, len(s)
    while i < n:
        if s[i] == "√":
            j = i + 1
            while j < n and s[j].isspace():
                j += 1
            inner, end_pos = None, None
            if j < n and s[j] in "({":
                bal = _scan_balanced(s, j, s[j], ")" if s[j] == "(" else "}")
                if bal:
                    inner, end_pos = _replace_unicode_radicals(bal[0]), bal[1]
            elif j < n and s[j] == "√":
                sub_res = _replace_unicode_radicals(s[j:])
                m_sub = re.match(r"sqrt\(", sub_res)
                if m_sub:
                    bal = _scan_balanced(sub_res, m_sub.end() - 1, "(", ")")
                    if bal:
                        prev = "".join(out).rstrip()
                        if prev and prev[-1] in "0123456789)}":
                            out.append("*")
                        elif _ends_with_fn_or_log(prev) and (not out or not out[-1].endswith(" ")):
                            out.append(" ")
                        out.append(f"sqrt(sqrt({bal[0]}))")
                        out.append(sub_res[bal[1] :])
                        break
            else:
                am = _CN_RAD_ATOM_RE.match(s, j)
                if am and am.group(0):
                    inner, end_pos = am.group(0), am.end()
            if inner is not None and end_pos is not None:
                prev = "".join(out).rstrip()
                if prev and prev[-1] in "0123456789)}":
                    out.append("*")
                elif _ends_with_fn_or_log(prev) and (not out or not out[-1].endswith(" ")):
                    out.append(" ")
                out.append(f"sqrt({inner})")
                i = end_pos
                continue
        out.append(s[i])
        i += 1
    return "".join(out)


def _extract_cn_pow_base_start(text: str, end: int) -> int | None:
    if end <= 0:
        return None
    pos = end
    if text[pos - 1] == "}":
        open_b = _rscan_balanced(text, pos - 1, "{", "}")
        if open_b is not None:
            m_hat = re.search(r"\s*\^\s*$", text[:open_b])
            if m_hat:
                pos = m_hat.start()
    elif text[pos - 1] == ")":
        open_p = _rscan_balanced(text, pos - 1, "(", ")")
        if open_p is not None:
            m_hat = re.search(r"\s*\^\s*$", text[:open_p])
            if m_hat:
                pos = m_hat.start()
    else:
        m_uexp = re.search(r"\s*\^\s*-?[a-zA-Z0-9]+$", text[:pos])
        if m_uexp:
            pos = m_uexp.start()
    if pos <= 0:
        return None
    ch = text[pos - 1]
    if ch == ")":
        p_start = _rscan_balanced(text, pos - 1, "(", ")")
        if p_start is None:
            return pos - 1
        fn_m = _CN_POW_FN_LEAD_RE.search(text[:p_start])
        if fn_m:
            return fn_m.start()
        pre = text[:p_start].rstrip()
        if pre:
            if pre[-1] == "}":
                o_e = _rscan_balanced(pre, len(pre) - 1, "{", "}")
                if o_e is not None:
                    mh = re.search(r"\s*\^\s*$", pre[:o_e])
                    if mh:
                        pre = pre[: mh.start()].rstrip()
            else:
                mh = re.search(r"\s*\^\s*-?[a-zA-Z0-9]+$", pre)
                if mh:
                    pre = pre[: mh.start()].rstrip()
            if pre.endswith("}"):
                o_b = _rscan_balanced(pre, len(pre) - 1, "{", "}")
                if o_b is not None:
                    ml = re.search(r"(?:\\|(?<![A-Za-z_\\]))log_$", pre[:o_b])
                    if ml:
                        return ml.start()
        return p_start
    if ch == "]":
        b_start = _rscan_balanced(text, pos - 1, "[", "]")
        return b_start if b_start is not None else pos - 1
    if ch == "}":
        m_sub = _CN_POW_ATOM_TAIL_RE.search(text[:pos])
        return m_sub.start() if m_sub else pos - 1
    if ch.isascii() and ch.isalnum():
        m_atom = _CN_POW_ATOM_TAIL_RE.search(text[:pos])
        return m_atom.start() if m_atom else pos - 1
    return None


def _inside_unparen_prefix_after_binop(text: str, b_start: int) -> bool:
    p_depth, b_depth = 0, 0
    seg_start = 0
    for i in range(b_start - 1, -1, -1):
        ch = text[i]
        if ch == ")":
            p_depth += 1
        elif ch == "(":
            if p_depth == 0:
                seg_start = i + 1
                break
            p_depth -= 1
        elif ch == "}":
            b_depth += 1
        elif ch == "{":
            if b_depth == 0:
                seg_start = i + 1
                break
            b_depth -= 1
        elif p_depth == 0 and b_depth == 0 and ch in ",;=:<>":
            seg_start = i + 1
            break
    seg = text[seg_start:b_start]
    last_trig = None
    for m in _CN_PREFIX_TRIGGER_RE.finditer(seg):
        sub = seg[: m.start()]
        if sub.count("(") == sub.count(")") and sub.count("{") == sub.count("}"):
            last_trig = m
    if last_trig is None:
        return False
    between = seg[last_trig.end() :]
    between_stripped = between.strip()
    if not between_stripped or between_stripped in {"+", "-"}:
        return False
    return bool(re.search(r"(?:[+\-*/]|加上|加|减去|减|乘以|乘|除以|除)", between))


def _replace_cn_powers(s: str, *, pre_prefix: bool = False) -> str:
    for _ in range(16):
        changed = False
        for m in _CN_POW_SUFFIX_RE.finditer(s):
            b_start = _extract_cn_pow_base_start(s, m.start())
            if b_start is None:
                continue
            if pre_prefix and _inside_unparen_prefix_after_binop(s, b_start):
                continue
            base = s[b_start : m.start()]
            exp = "2" if m.group(1) else ("3" if m.group(2) else re.sub(r"\s+", "", m.group(3)))
            exp_s = exp if (len(exp) == 1 and exp.isdigit()) else f"{{{exp}}}"
            need_wrap = "^" in base or "/" in base or base.startswith("-")
            if need_wrap and base.startswith("("):
                bal = _scan_balanced(base, 0, "(", ")")
                if bal and bal[1] == len(base):
                    need_wrap = False
            wrapped = f"({base})^{exp_s}" if need_wrap else f"{base}^{exp_s}"
            s = s[:b_start] + wrapped + s[m.end() :]
            changed = True
            break
        if not changed:
            break
    return s


def _replace_cn_prefix_sqrt_abs(s: str) -> str:
    for _ in range(16):
        m = _CN_PREFIX_TRIGGER_RE.search(s)
        if not m:
            break
        kw = m.group(1)
        fn = "abs" if kw == "绝对值" else "sqrt"
        start = m.end()
        n = len(s)
        if start < n and s[start] == "(":
            bal = _scan_balanced(s, start, "(", ")")
            if bal:
                body = _replace_cn_prefix_sqrt_abs(bal[0].strip())
                if fn == "sqrt":
                    body = _replace_inner_cn_ops(body)
                s = s[: m.start()] + f"{fn}({body})" + s[bal[1] :]
                continue
        i, p_depth, b_depth = start, 0, 0
        while i < n:
            ch = s[i]
            if ch == "(":
                p_depth += 1
                i += 1
                continue
            if ch == ")":
                if p_depth == 0:
                    break
                p_depth -= 1
                i += 1
                continue
            if ch == "{":
                b_depth += 1
                i += 1
                continue
            if ch == "}":
                if b_depth == 0:
                    break
                b_depth -= 1
                i += 1
                continue
            if p_depth == 0 and b_depth == 0:
                if ch in ",;=:<>\n":
                    break
                if _CN_PREFIX_STOP_RE.match(s, i):
                    break
                if fn == "abs":
                    if not (ch in " +-*/.^_\\" or (ch.isascii() and ch.isalnum())):
                        break
                else:
                    if not (
                        ch in " +-*/.^_\\"
                        or (ch.isascii() and ch.isalnum())
                        or ch in _CJK_DIGITS
                        or ch in "加上减去乘以除以"
                    ):
                        break
            i += 1
        raw_body = s[start:i]
        if fn == "sqrt":
            m_tail = re.search(r"(?:\s*(?:[+\-*/]|加上|加|减去|减|乘以|乘|除以|除))+\s*$", raw_body)
        else:
            m_tail = re.search(r"(?:\s*[+\-*/])+\s*$", raw_body)
        if m_tail:
            cut = m_tail.start()
            body = raw_body[:cut].strip()
            tail_ops = raw_body[cut:]
        else:
            body = raw_body.strip()
            tail_ops = ""
        if not body:
            break
        if body.startswith("("):
            bal = _scan_balanced(body, 0, "(", ")")
            if bal and bal[1] == len(body):
                body = bal[0].strip()
        body = _replace_cn_prefix_sqrt_abs(body)
        if fn == "sqrt":
            body = _replace_inner_cn_ops(body)
        s = s[: m.start()] + f"{fn}({body})" + tail_ops + s[i:]
    return s


def _replace_cn_abs_suffix(s: str) -> str:
    _SENTINEL = "\x02ABS"
    for _ in range(16):
        m = re.search(r"\s*的绝对值", s)
        if not m:
            break
        end = m.start()
        while end > 0 and s[end - 1].isspace():
            end -= 1
        if end == 0:
            break
        p_depth, b_depth = 0, 0
        start = 0
        i = end - 1
        while i >= 0:
            ch = s[i]
            if ch == ")":
                p_depth += 1
            elif ch == "(":
                if p_depth == 0:
                    start = i + 1
                    break
                p_depth -= 1
            elif ch == "}":
                b_depth += 1
            elif ch == "{":
                if b_depth == 0:
                    start = i + 1
                    break
                b_depth -= 1
            elif p_depth == 0 and b_depth == 0:
                if ch in ",;=:<>\n" or ("\u4e00" <= ch <= "\u9fff"):
                    start = i + 1
                    break
                if ch in "+-*/":
                    left_pre = s[:i].rstrip()
                    if left_pre.endswith(")"):
                        o_p = _rscan_balanced(left_pre, len(left_pre) - 1, "(", ")")
                        if o_p is not None and left_pre[:o_p].endswith(_SENTINEL):
                            start = i + 1
                            break
            i -= 1
        raw_seg = s[start:end]
        body = raw_seg.strip()
        if not body:
            break
        if body.startswith("("):
            bal = _scan_balanced(body, 0, "(", ")")
            if bal and bal[1] == len(body):
                body = bal[0].strip()
        lead_ws = raw_seg[: len(raw_seg) - len(raw_seg.lstrip())]
        s = s[:start] + lead_ws + f"{_SENTINEL}({body})" + s[m.end() :]
    return s.replace(_SENTINEL, "abs")


def _is_protected_script_char(ch: str) -> bool:
    if ch in _SUP_MAP or ch in _SUB_MAP or ch in _VULGAR_FRAC_MAP:
        return True
    return unicodedata.decomposition(ch).startswith(("<super>", "<sub>", "<fraction>"))


def _nfkc_preserve_scripts(text: str) -> str:
    """Apply NFKC normalization to non-script text while preserving Unicode scripts/fractions."""
    out: list[str] = []
    buf: list[str] = []
    for ch in text:
        if _is_protected_script_char(ch):
            if buf:
                out.append(unicodedata.normalize("NFKC", "".join(buf)))
                buf.clear()
            out.append(ch)
        else:
            buf.append(ch)
    if buf:
        out.append(unicodedata.normalize("NFKC", "".join(buf)))
    return "".join(out)


def _normalize_colloquial_math_v2(text: str, *, math_scripts: bool = False) -> tuple[str, bool]:
    raw = str(text or "")
    if not raw.strip():
        return raw, False
    if math_scripts:
        pre = _preprocess_math_scripts(raw)
        s = unicodedata.normalize("NFKC", pre).strip()
    else:
        s = _nfkc_preserve_scripts(raw).strip()
    s = s.replace("−", "-").replace("×", "*").replace("÷", "/").replace("·", "*")
    s = s.replace("，", ",").replace("。", ".").replace("；", ";").replace("：", ":")
    # Normalize LaTeX connector wrappers (`\text{和}`, `\mathrm{或}`) and inequality operators
    s = re.sub(
        r"\\(?:text|mathrm|operatorname)\s*\{\s*(或者|以及|或|和|与|及|且|or|and)\s*\}",
        r" \1 ",
        s,
        flags=re.IGNORECASE,
    )
    s = re.sub(r"\\(?:geqslant|geq|ge)(?![A-Za-z])", ">=", s)
    s = re.sub(r"\\(?:leqslant|leq|le)(?![A-Za-z])", "<=", s)
    s = re.sub(r"\\(?:neq|ne)(?![A-Za-z])", "!=", s)
    s = s.replace("≥", ">=").replace("≧", ">=").replace("≤", "<=").replace("≦", "<=").replace("≠", "!=")
    if re.search(r"[a-zA-Z0-9\)\}]", s):
        s = re.sub(r"(?<=[a-zA-Z0-9\)\}])\s*(?:大于等于|不小于)\s*(?=[a-zA-Z0-9\(\{\+\-\\])", " >= ", s)
        s = re.sub(r"(?<=[a-zA-Z0-9\)\}])\s*(?:小于等于|不大于)\s*(?=[a-zA-Z0-9\(\{\+\-\\])", " <= ", s)
        s = re.sub(r"(?<=[a-zA-Z0-9\)\}])\s*不等于\s*(?=[a-zA-Z0-9\(\{\+\-\\])", " != ", s)
        s = re.sub(r"(?<=[a-zA-Z0-9\)\}])\s*大于\s*(?=[a-zA-Z0-9\(\{\+\-\\])", " > ", s)
        s = re.sub(r"(?<=[a-zA-Z0-9\)\}])\s*小于\s*(?=[a-zA-Z0-9\(\{\+\-\\])", " < ", s)

    # Strand polarity: "3撇到5撇" -> "3'->5'"
    s = _STRAND_DIR_RE.sub(lambda m: f"{m.group(1)}'->{m.group(2)}'", s)

    # Percentages: "百分之五十" -> "50%"
    def _pct_sub(m: re.Match[str]) -> str:
        neg = "-" if m.group(1) else ""
        num_s = m.group(2)
        if re.fullmatch(r"\d+(?:\.\d+)?", num_s):
            return f"{neg}{num_s}%"
        val = _cn_to_int(num_s)
        return f"{neg}{val}%" if val is not None else m.group(0)

    s = _CN_PERCENT_RE.sub(_pct_sub, s)

    # Fractions: "三分之二" -> "2/3", "负二分之一" -> "-1/2"
    def _frac_sub(m: re.Match[str]) -> str:
        neg = "-" if m.group(1) else ""
        den = _cn_to_int(m.group(2))
        num = _cn_to_int(m.group(3))
        if den is None or num is None or den == 0:
            return m.group(0)
        return f"{neg}{num}/{den}"

    s = _CN_FRAC_RE.sub(_frac_sub, s)

    # 5-stage radical / power / absolute-value pipeline
    s = _replace_unicode_radicals(s)
    s = _replace_cn_powers(s, pre_prefix=True)
    s = _replace_cn_prefix_sqrt_abs(s)
    s = _replace_cn_powers(s)
    s = _replace_cn_abs_suffix(s)
    s = _replace_cn_powers(s)

    # Remaining arithmetic connectors inside numeric/symbolic clauses
    if re.search(r"[a-zA-Z0-9\)\}]", s):
        s = re.sub(r"(?<=[a-zA-Z0-9\)\}])\s*(?:乘以|乘)\s*(?=[a-zA-Z0-9\(\{\\])", "*", s)
        s = re.sub(r"(?<=[a-zA-Z0-9\)\}])\s*(?:除以|除)\s*(?=[a-zA-Z0-9\(\{\\])", "/", s)

    s = re.sub(r"\s+", " ", s).strip()
    return s, (s != raw.strip())


def normalize_colloquial_math(text: str, *, math_scripts: bool = False) -> tuple[str, bool]:
    """Deterministically normalize colloquial math/bio phrasing without an LLM.

    Returns ``(normalized_text, changed)``.
    """
    return _normalize_colloquial_math_v2(text, math_scripts=math_scripts)


__all__ = ["normalize_colloquial_math"]
