"""Shared bilingual MathSpeak for tutoring, playback and exported narration."""

from __future__ import annotations

from collections.abc import Callable
from functools import lru_cache
import json
from pathlib import Path
import re
from xml.etree import ElementTree as ET

_LEXICON_PATH = Path(__file__).resolve().with_name("mathspeak_lexicon.json")


@lru_cache(maxsize=1)
def _load_shared_lexicon() -> dict:
    return json.loads(_LEXICON_PATH.read_text(encoding="utf-8"))


def normalize_mathspeak_language(language: str | None) -> str:
    """Normalize BCP-47 / human language tags to ``'zh'``, ``'en'``, or ``'auto'``."""
    if language is None:
        return "auto"
    raw = str(language).strip().lower().replace("_", "-")
    if not raw or raw == "auto":
        return "auto"
    if raw == "zh" or raw.startswith("zh-") or raw in {"chinese", "mandarin", "cmn", "yue"}:
        return "zh"
    if raw == "en" or raw.startswith("en-") or raw == "english":
        return "en"
    raise ValueError(f"Unknown MathSpeak language: {language!r}")

# ── lexicons ──────────────────────────────────────────────────────────────

_GREEK = {
    "alpha": "alpha",
    "beta": "beta",
    "gamma": "gamma",
    "delta": "delta",
    "epsilon": "epsilon",
    "varepsilon": "epsilon",
    "zeta": "zeta",
    "eta": "eta",
    "theta": "theta",
    "vartheta": "theta",
    "iota": "iota",
    "kappa": "kappa",
    "lambda": "lambda",
    "mu": "mu",
    "nu": "nu",
    "xi": "xi",
    "pi": "pi",
    "varpi": "pi",
    "rho": "rho",
    "sigma": "sigma",
    "varsigma": "sigma",
    "tau": "tau",
    "upsilon": "upsilon",
    "phi": "phi",
    "varphi": "phi",
    "chi": "chi",
    "psi": "psi",
    "omega": "omega",
    "Alpha": "capital alpha",
    "Beta": "capital beta",
    "Gamma": "capital gamma",
    "Delta": "capital delta",
    "Theta": "capital theta",
    "Lambda": "capital lambda",
    "Xi": "capital xi",
    "Pi": "capital pi",
    "Sigma": "capital sigma",
    "Phi": "capital phi",
    "Psi": "capital psi",
    "Omega": "capital omega",
}

_FUNCTIONS = {
    "arcsin": "arcsine",
    "arccos": "arccosine",
    "arctan": "arctangent",
    "sinh": "hyperbolic sine",
    "cosh": "hyperbolic cosine",
    "tanh": "hyperbolic tangent",
    "sin": "sine",
    "cos": "cosine",
    "tan": "tangent",
    "cot": "cotangent",
    "sec": "secant",
    "csc": "cosecant",
    "log": "log",
    "ln": "natural log",
    "lg": "log",
    "exp": "exponential",
    "min": "min",
    "max": "max",
    "inf": "infimum",
    "sup": "supremum",
    "det": "determinant",
    "dim": "dimension",
    "ker": "kernel",
    "deg": "degree",
    "gcd": "GCD",
    "lcm": "LCM",
    "arg": "arg",
    "Pr": "probability",
}

_OPERATORS = {
    "leqslant": "less than or equal to",
    "geqslant": "greater than or equal to",
    "subseteq": "subset of or equal to",
    "supseteq": "superset of or equal to",
    "leftrightarrow": "if and only if",
    "Leftrightarrow": "if and only if",
    "rightarrow": "to",
    "Rightarrow": "implies",
    "leftarrow": "from",
    "Leftarrow": "implied by",
    "longrightarrow": "to",
    "infty": "infinity",
    "emptyset": "empty set",
    "varnothing": "empty set",
    "partial": "partial",
    "nabla": "del",
    "cdots": "dot dot dot",
    "ldots": "dot dot dot",
    "dots": "dot dot dot",
    "cdot": "times",
    "times": "times",
    "star": "star",
    "ast": "times",
    "div": "divided by",
    "pm": "plus or minus",
    "mp": "minus or plus",
    "leq": "less than or equal to",
    "geq": "greater than or equal to",
    "neq": "not equal to",
    "ne": "not equal to",
    "approx": "approximately",
    "equiv": "equivalent to",
    "sim": "similar to",
    "propto": "proportional to",
    "cong": "congruent to",
    "forall": "for all",
    "exists": "there exists",
    "notin": "not in",
    "subset": "subset of",
    "supset": "superset of",
    "cup": "union",
    "cap": "intersection",
    "vee": "or",
    "wedge": "and",
    "oplus": "plus",
    "otimes": "tensor",
    "land": "and",
    "lor": "or",
    "lnot": "not",
    "neg": "not",
    "to": "to",
    "gets": "from",
    "implies": "implies",
    "iff": "if and only if",
    "in": "in",
    "ni": "contains",
    "le": "less than or equal to",
    "ge": "greater than or equal to",
    "ll": "much less than",
    "gg": "much greater than",
    "mid": "given",
    "parallel": "parallel to",
    "perp": "perpendicular to",
    "degree": "degrees",
    "circ": "compose",
    "bullet": "times",
    "prime": "prime",
    "ell": "l",
    "hbar": "h bar",
    "Re": "real part",
    "Im": "imaginary part",
}

_SPACING_DROP = {
    "qquad": " ",
    "quad": " ",
    "hspace": "",
    "vspace": "",
    "phantom": "",
    "mathstrut": "",
    "displaystyle": "",
    "textstyle": "",
    "scriptstyle": "",
    "left": "",
    "right": "",
    "bigl": "",
    "bigr": "",
    "Bigl": "",
    "Bigr": "",
    "biggl": "",
    "biggr": "",
    "Biggl": "",
    "Biggr": "",
    "big": "",
    "Big": "",
    "bigg": "",
    "Bigg": "",
    "nolimits": "",
    "limits": "",
    "notag": "",
    "tag": "",
    "label": "",
}

_BLACKBOARD = {
    "R": "the reals",
    "N": "the naturals",
    "Z": "the integers",
    "Q": "the rationals",
    "C": "the complexes",
}


_UNICODE_MATH = {
    "≤": " less than or equal to ",
    "≥": " greater than or equal to ",
    "≠": " not equal to ",
    "≈": " approximately ",
    "≡": " equivalent to ",
    "∞": " infinity ",
    "×": " times ",
    "÷": " divided by ",
    "±": " plus or minus ",
    "→": " to ",
    "←": " from ",
    "⇒": " implies ",
    "⇔": " if and only if ",
    "∈": " in ",
    "∉": " not in ",
    "⊂": " subset of ",
    "⊆": " subset of or equal to ",
    "∪": " union ",
    "∩": " intersection ",
    "∀": " for all ",
    "∃": " there exists ",
    "∂": " partial ",
    "∇": " del ",
    "√": " square root of ",
    "∑": " sum ",
    "∏": " product ",
    "∫": " integral ",
    "°": " degrees ",
    "·": " times ",
    "⋅": " times ",
}

_STYLE_NAMES = (
    "operatorname",
    "boldsymbol",
    "mathbf",
    "mathbb",
    "mathcal",
    "mathit",
    "mathsf",
    "mathtt",
    "textrm",
    "textbf",
    "textit",
    "mathrm",
    "text",
    "mbox",
    "overline",
    "underline",
    "widehat",
    "widetilde",
    "hat",
    "bar",
    "vec",
    "dot",
    "tilde",
    "check",
    "acute",
    "grave",
    "breve",
)

_ACCENT_SPEAK = {
    "overline": "{inner} bar",
    "underline": "{inner} underline",
    "widehat": "{inner} hat",
    "widetilde": "{inner} tilde",
    "hat": "{inner} hat",
    "bar": "{inner} bar",
    "vec": "{inner} vector",
    "dot": "{inner} dot",
    "tilde": "{inner} tilde",
    "check": "{inner} check",
}

_UNICODE_MATH_ZH = {
    sym: f" {pair[1]} "
    for sym, pair in _load_shared_lexicon().get("unicode_operators", {}).items()
    if sym not in {"=", "+", "-", "−", "<", ">"} and len(pair) >= 2
}
for _g_sym, _g_pair in _load_shared_lexicon().get("greek", {}).items():
    if len(_g_pair) >= 2:
        _UNICODE_MATH_ZH[_g_sym] = f" {_g_pair[1]} "

_GREEK_ZH = {
    "alpha": "阿尔法",
    "beta": "贝塔",
    "gamma": "伽马",
    "delta": "德尔塔",
    "epsilon": "艾普西龙",
    "varepsilon": "艾普西龙",
    "zeta": "泽塔",
    "eta": "伊塔",
    "theta": "西塔",
    "vartheta": "西塔",
    "iota": "约塔",
    "kappa": "卡帕",
    "lambda": "拉姆达",
    "mu": "缪",
    "nu": "纽",
    "xi": "克西",
    "pi": "派",
    "varpi": "派",
    "rho": "柔",
    "sigma": "西格玛",
    "varsigma": "西格玛",
    "tau": "陶",
    "upsilon": "宇普西龙",
    "phi": "斐",
    "varphi": "斐",
    "chi": "凯",
    "psi": "普西",
    "omega": "欧米伽",
    "Alpha": "大写阿尔法",
    "Beta": "大写贝塔",
    "Gamma": "大写伽马",
    "Delta": "大写德尔塔",
    "Theta": "大写西塔",
    "Lambda": "大写拉姆达",
    "Xi": "大写克西",
    "Pi": "大写派",
    "Sigma": "大写西格玛",
    "Phi": "大写斐",
    "Psi": "大写普西",
    "Omega": "大写欧米伽",
}

_FUNCTIONS_ZH = {
    "arcsin": "反正弦",
    "arccos": "反余弦",
    "arctan": "反正切",
    "sinh": "双曲正弦",
    "cosh": "双曲余弦",
    "tanh": "双曲正切",
    "sin": "正弦",
    "cos": "余弦",
    "tan": "正切",
    "cot": "余切",
    "sec": "正割",
    "csc": "余割",
    "log": "对数",
    "ln": "自然对数",
    "lg": "常用对数",
    "exp": "指数",
    "min": "最小值",
    "max": "最大值",
    "inf": "下确界",
    "sup": "上确界",
    "det": "行列式",
    "rank": "秩",
    "tr": "迹",
    "dim": "维数",
    "ker": "核",
    "argmax": "最大值点",
    "argmin": "最小值点",
    "deg": "次数",
    "gcd": "最大公约数",
    "lcm": "最小公倍数",
    "arg": "辐角",
    "Pr": "概率",
}

_OPERATORS_ZH = {
    "leqslant": "小于等于",
    "geqslant": "大于等于",
    "subseteq": "包含于或等于",
    "supseteq": "包含或等于",
    "leftrightarrow": "当且仅当",
    "Leftrightarrow": "当且仅当",
    "rightarrow": "趋于",
    "Rightarrow": "推出",
    "leftarrow": "来自",
    "Leftarrow": "被推出",
    "longrightarrow": "趋于",
    "mapsto": "映射到",
    "infty": "无穷大",
    "emptyset": "空集",
    "varnothing": "空集",
    "partial": "偏微分",
    "nabla": "梯度",
    "cdots": "等等",
    "ldots": "等等",
    "dots": "等等",
    "cdot": "乘以",
    "times": "乘以",
    "star": "星号",
    "ast": "乘以",
    "div": "除以",
    "pm": "正负",
    "mp": "负正",
    "leq": "小于等于",
    "geq": "大于等于",
    "neq": "不等于",
    "ne": "不等于",
    "approx": "约等于",
    "equiv": "恒等于",
    "sim": "相似于",
    "propto": "正比于",
    "cong": "全等于",
    "forall": "对任意",
    "exists": "存在",
    "notin": "不属于",
    "subset": "包含于",
    "supset": "包含",
    "cup": "并",
    "cap": "交",
    "vee": "或",
    "wedge": "且",
    "oplus": "直和",
    "otimes": "张量积",
    "land": "且",
    "lor": "或",
    "lnot": "非",
    "neg": "非",
    "to": "趋于",
    "gets": "来自",
    "implies": "推出",
    "iff": "当且仅当",
    "in": "属于",
    "ni": "包含",
    "le": "小于等于",
    "ge": "大于等于",
    "ll": "远小于",
    "gg": "远大于",
    "mid": "在条件下",
    "parallel": "平行于",
    "perp": "垂直于",
    "degree": "度",
    "circ": "复合",
    "bullet": "乘以",
    "prime": "一阶导数",
    "ell": "l",
    "hbar": "约化普朗克常数",
    "Re": "实部",
    "Im": "虚部",
}

_BLACKBOARD_ZH = {
    "R": "实数集",
    "N": "自然数集",
    "Z": "整数集",
    "Q": "有理数集",
    "C": "复数集",
}

_ACCENT_SPEAK_ZH = {
    "overline": "{inner} 均值",
    "underline": "{inner} 下划线",
    "widehat": "{inner} 尖帽",
    "widetilde": "{inner} 波浪",
    "hat": "{inner} 尖帽",
    "bar": "{inner} 均值",
    "vec": "向量 {inner}",
    "dot": "{inner} 时间导数",
    "tilde": "{inner} 波浪",
    "check": "{inner} 反尖帽",
}

_LIMIT_HEAD = {
    "oiint": "closed surface integral",
    "iiint": "triple integral",
    "iint": "double integral",
    "oint": "contour integral",
    "int": "integral",
    "sum": "sum",
    "prod": "product",
    "lim": "limit",
}

_LIMIT_HEAD_ZH = {
    "oiint": "闭合面积分",
    "iiint": "三重积分",
    "iint": "二重积分",
    "oint": "闭合积分",
    "int": "积分",
    "sum": "求和",
    "prod": "连乘",
    "lim": "极限",
}

_FRAC_NAMES = ("dfrac", "tfrac", "cfrac", "frac")
_SIMPLE_OPERAND = re.compile(r"^[\w.]+$", re.UNICODE)
_COMMAND = re.compile(r"\\(?:[a-zA-Z]+|.)")
_PAD_PLUS_EQ = re.compile(r"\s*([+=])\s*")
_MULTI_SPACE = re.compile(r"[ \t]{2,}")
_LOOSE_TEX = re.compile(
    r"\\(?:"
    + "|".join(
        re.escape(name)
        for name in sorted(
            {
                *_GREEK,
                *_OPERATORS,
                *_FUNCTIONS,
                *_SPACING_DROP,
                *_FRAC_NAMES,
                *_STYLE_NAMES,
                *_LIMIT_HEAD,
                "sqrt",
                "binom",
                "mathbb",
            },
            key=len,
            reverse=True,
        )
    )
    + r")(?![a-zA-Z])"
)
_WINDOWS_PATH = re.compile(r"(?<![A-Za-z0-9])(?:[A-Za-z]:\\|\\\\)[^\s]*")


def _skip_ws(s: str, i: int) -> int:
    n = len(s)
    while i < n and s[i].isspace():
        i += 1
    return i


def _is_escaped(s: str, i: int) -> bool:
    bs = 0
    j = i - 1
    while j >= 0 and s[j] == "\\":
        bs += 1
        j -= 1
    return bs % 2 == 1


def _read_group(s: str, i: int) -> tuple[str, int] | None:
    """Read a ``{…}`` group starting at ``i``. Returns ``(inner, after)``."""
    if i >= len(s) or s[i] != "{":
        return None
    depth = 0
    j = i
    n = len(s)
    while j < n:
        ch = s[j]
        if ch == "\\" and j + 1 < n:
            j += 2
            continue
        if ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                return s[i + 1 : j], j + 1
        j += 1
    return None


def _read_tex_token(s: str, i: int) -> tuple[str | None, int]:
    """Read one TeX token: a ``{group}``, a ``\\command``, or one character."""
    i = _skip_ws(s, i)
    if i >= len(s):
        return None, i
    if s[i] == "{":
        grp = _read_group(s, i)
        if grp is None:
            return s[i], i + 1
        inner, end = grp
        return inner, end
    match = _COMMAND.match(s, i)
    if match:
        return match.group(0), match.end()
    return s[i], i + 1


def _until_stable(fn, text: str, *, limit: int = 8) -> str:
    for _ in range(limit):
        nxt = fn(text)
        if nxt == text:
            return nxt
        text = nxt
    return text


def _speak_operand(piece: str) -> str:
    piece = piece.strip()
    if not piece:
        return ""
    if _SIMPLE_OPERAND.fullmatch(piece):
        return piece
    return f"({piece})"


def _replace_named_commands(text: str, mapping: dict[str, str]) -> str:
    if not mapping:
        return text
    keys = sorted(mapping, key=len, reverse=True)
    pattern = re.compile(r"\\(" + "|".join(re.escape(k) for k in keys) + r")(?![a-zA-Z])")
    return pattern.sub(lambda m: f" {mapping[m.group(1)]} ", text)


def _unwrap_style_once(text: str, *, language: str = "en") -> str:
    out: list[str] = []
    i = 0
    n = len(text)
    names = "|".join(re.escape(name) for name in _STYLE_NAMES)
    opener = re.compile(r"\\(" + names + r")(?![a-zA-Z])")
    accents = _ACCENT_SPEAK_ZH if language == "zh" else _ACCENT_SPEAK
    while i < n:
        match = opener.search(text, i)
        if not match:
            out.append(text[i:])
            break
        out.append(text[i : match.start()])
        i = _skip_ws(text, match.end())
        inner, end = _read_tex_token(text, i)
        name = match.group(1)
        if inner is None:
            i = match.end()
            continue
        spoken = accents.get(name)
        if spoken:
            out.append(" " + spoken.format(inner=inner.strip()) + " ")
        else:
            out.append(inner)
        i = end
    return "".join(out)


def _replace_blackboard_sets(text: str, *, language: str = "en") -> str:
    table = _BLACKBOARD_ZH if language == "zh" else _BLACKBOARD

    def repl(match: re.Match[str]) -> str:
        letter = match.group(1)
        return f" {table.get(letter, letter)} "

    return re.sub(r"\\mathbb\s*\{([RNZQC])\}", repl, text)


def _replace_frac_once(text: str) -> str:
    out: list[str] = []
    i = 0
    n = len(text)
    opener = re.compile(r"\\(?:" + "|".join(_FRAC_NAMES) + r")(?![a-zA-Z])")
    while i < n:
        match = opener.search(text, i)
        if not match:
            out.append(text[i:])
            break
        out.append(text[i : match.start()])
        i = match.end()
        num, i = _read_tex_token(text, i)
        den, i = _read_tex_token(text, i)
        if num is None or den is None:
            continue
        num_s = _speak_operand(_verbalize_math(num))
        den_s = _speak_operand(_verbalize_math(den))
        out.append(f" {num_s} over {den_s} ")
    return "".join(out)


def _replace_sqrt_once(text: str) -> str:
    out: list[str] = []
    i = 0
    n = len(text)
    while i < n:
        j = text.find(r"\sqrt", i)
        if j == -1 or (j + 5 < n and text[j + 5].isalpha()):
            if j == -1:
                out.append(text[i:])
                break
            out.append(text[i : j + 5])
            i = j + 5
            continue
        out.append(text[i:j])
        i = j + 5
        i = _skip_ws(text, i)
        root: str | None = None
        if i < n and text[i] == "[":
            close = text.find("]", i + 1)
            if close != -1:
                root = text[i + 1 : close]
                i = close + 1
                i = _skip_ws(text, i)
        inner, i = _read_tex_token(text, i)
        if inner is None:
            continue
        spoken = _speak_operand(_verbalize_math(inner))
        if root is None or root.strip() in {"", "2"}:
            out.append(f" square root of {spoken} ")
        elif root.strip() == "3":
            out.append(f" cube root of {spoken} ")
        else:
            root_s = _speak_operand(_verbalize_math(root))
            out.append(f" {root_s} root of {spoken} ")
    return "".join(out)


def _replace_binom_once(text: str) -> str:
    out: list[str] = []
    i = 0
    n = len(text)
    opener = re.compile(r"\\binom(?![a-zA-Z])")
    while i < n:
        match = opener.search(text, i)
        if not match:
            out.append(text[i:])
            break
        out.append(text[i : match.start()])
        i = match.end()
        top, i = _read_tex_token(text, i)
        bot, i = _read_tex_token(text, i)
        if top is None or bot is None:
            continue
        out.append(
            f" {_speak_operand(_verbalize_math(top))} choose "
            f"{_speak_operand(_verbalize_math(bot))} "
        )
    return "".join(out)


def _replace_limits_once(text: str) -> str:
    out: list[str] = []
    i = 0
    n = len(text)
    opener = re.compile(r"\\(" + "|".join(_LIMIT_HEAD) + r")(?![a-zA-Z])")
    while i < n:
        match = opener.search(text, i)
        if not match:
            out.append(text[i:])
            break
        out.append(text[i : match.start()])
        i = match.end()
        i = _skip_ws(text, i)
        placement = _COMMAND.match(text, i)
        while placement and placement.group(0) in {r"\limits", r"\nolimits", r"\displaylimits"}:
            i = _skip_ws(text, placement.end())
            placement = _COMMAND.match(text, i)
        sub = None
        sup = None
        for _ in range(2):
            if i >= n or text[i] not in "_^":
                break
            kind = text[i]
            if (kind == "_" and sub is not None) or (kind == "^" and sup is not None):
                break
            value, i = _read_tex_token(text, i + 1)
            if kind == "_":
                sub = value
            else:
                sup = value
            i = _skip_ws(text, i)
        head = _LIMIT_HEAD[match.group(1)]
        parts = [head]
        if match.group(1) == "lim":
            if sub:
                parts.append("as")
                parts.append(_verbalize_math(sub).strip())
            if sup:
                parts.append("to")
                parts.append(_verbalize_math(sup).strip())
        else:
            if sub:
                parts.append("from")
                parts.append(_verbalize_math(sub).strip())
            if sup:
                parts.append("to")
                parts.append(_verbalize_math(sup).strip())
        out.append(" " + " ".join(p for p in parts if p) + " ")
    return "".join(out)


def _speak_sup(inner: str) -> str:
    token = inner.strip()
    token = _replace_named_commands(token, {**_GREEK, **_OPERATORS, **_FUNCTIONS})
    token = token.strip()
    if token in {"2"}:
        return " squared "
    if token in {"3"}:
        return " cubed "
    if token in {"-1"}:
        return " inverse "
    if token in {"T", "t", "top", "intercal"}:
        return " transpose "
    if token in {"prime", "'"}:
        return " prime "
    if token in {"circ", "o", "\\circ"}:
        return " degrees "
    if token in {"*"}:
        return " star "
    return f" to the {token} "


def _verbalize_scripts(text: str) -> str:
    out: list[str] = []
    i = 0
    n = len(text)
    while i < n:
        ch = text[i]
        if ch in "^_" and not _is_escaped(text, i):
            kind = ch
            token, nxt = _read_tex_token(text, i + 1)
            if token is None:
                i += 1
                continue
            i = nxt
            if kind == "^":
                out.append(_speak_sup(token))
            else:
                spoken = _verbalize_math(token).strip() if "\\" in token else token.strip()
                out.append(f" sub {spoken} ")
            continue
        out.append(ch)
        i += 1
    return "".join(out)


def _drop_unknown_commands(text: str) -> str:
    out: list[str] = []
    i = 0
    n = len(text)
    while i < n:
        if text[i] == "\\" and i + 1 < n:
            match = re.match(r"\\[a-zA-Z]+", text[i:])
            if match:
                i += match.end()
                i = _skip_ws(text, i)
                if i < n and text[i] == "{":
                    grp = _read_group(text, i)
                    if grp is not None:
                        inner, i = grp
                        out.append(inner)
                continue
            nxt = text[i + 1]
            if nxt == "%":
                # ``\%`` is the escaped literal percent (a bare ``%`` starts a
                # TeX comment), so it carries numeric meaning and must be read,
                # not dropped like the structural escapes below.
                out.append(" percent ")
                i += 2
                continue
            if nxt in "{}":
                i += 2
                continue
            # Spacing commands (\, \; \! \: \ ) MUST precede punctuation preservation
            # so \,dx becomes " dx" rather than literal ",dx".
            if nxt in ",;! :\\":
                out.append(" ")
                i += 2
                continue
            if nxt in "[]()|.":
                out.append(nxt)
                i += 2
                continue
            i += 2
            continue
        out.append(text[i])
        i += 1
    return "".join(out)


def _drop_braces(text: str) -> str:
    return text.replace("{", " ").replace("}", " ")


#: ``\circ`` as a superscript is the degree sign (``90^\circ``); everywhere
#: else it is function composition. The superscript form is rewritten here,
#: before ``\circ`` is mapped to "compose" by ``_replace_named_commands``, so a
#: composition operand (``f \circ g``) still speaks as "compose".
_DEGREE_SUPERSCRIPT = re.compile(r"\^\s*(?:\{\s*\\circ\s*\}|\\circ(?![a-zA-Z]))")

_MATRIX_ENV = re.compile(
    r"\\begin\{(pmatrix|bmatrix|vmatrix|Bmatrix|Vmatrix|matrix|smallmatrix)\}([\s\S]*?)\\end\{\1\}"
)
_CASES_ENV = re.compile(r"\\begin\{cases\}([\s\S]*?)\\end\{cases\}")
_ALIGN_ENV = re.compile(r"\\(?:begin|end)\{(?:aligned|align|gather|gathered|split)\*?\}")
_NORM_EXPR = re.compile(
    r"(?:\\left)?\\\|([\s\S]+?)(?:\\right)?\\\|(?:\s*_\s*(?:\{([^{}]+)\}|([A-Za-z0-9∞])))?"
)
_INNER_PROD_EXPR = re.compile(
    r"(?:\\left)?\\langle\s*([\s\S]+?)\s*,\s*([\s\S]+?)\s*(?:\\right)?\\rangle"
)


def _replace_norms_and_inner_products(text: str, *, language: str = "en") -> str:
    def _speak_inner(expr: str) -> str:
        return _verbalize_math_zh(expr) if language == "zh" else _verbalize_math(expr)

    def _norm_repl(match: re.Match[str]) -> str:
        body = _speak_inner(match.group(1))
        sub = match.group(2) or match.group(3)
        if sub:
            sub_s = _speak_inner(sub)
            if language == "zh":
                return f" {body} 的 {sub_s} 范数 "
            return f" {sub_s}-norm of {body} "
        if language == "zh":
            return f" {body} 的范数 "
        return f" norm of {body} "

    def _ip_repl(match: re.Match[str]) -> str:
        left = _speak_inner(match.group(1))
        right = _speak_inner(match.group(2))
        if language == "zh":
            return f" {left} 与 {right} 的内积 "
        return f" inner product of {left} and {right} "

    out = _NORM_EXPR.sub(_norm_repl, text)
    out = _INNER_PROD_EXPR.sub(_ip_repl, out)
    return out


def _replace_environments(text: str, *, language: str = "en") -> str:
    def _speak_cell(expr: str) -> str:
        return _verbalize_math_zh(expr) if language == "zh" else _verbalize_math(expr)

    def _matrix_repl(match: re.Match[str]) -> str:
        env = match.group(1)
        body = match.group(2)
        raw_rows = [r.strip() for r in re.split(r"\\\\", body) if r.strip()]
        spoken_rows: list[str] = []
        for idx, row in enumerate(raw_rows, start=1):
            cols = [_speak_cell(c.strip()) for c in row.split("&") if c.strip()]
            if language == "zh":
                spoken_rows.append(f"第 {idx} 行：{'，'.join(cols)}")
            else:
                spoken_rows.append(f"row {idx}: {', '.join(cols)}")
        if language == "zh":
            head = "行列式" if env == "vmatrix" else "矩阵"
            return f" {head}，{'；'.join(spoken_rows)}，{head}结束 "
        head = "determinant" if env == "vmatrix" else "matrix"
        return f" {head}, {'; '.join(spoken_rows)}, end {head} "

    def _cases_repl(match: re.Match[str]) -> str:
        body = match.group(1)
        raw_rows = [r.strip() for r in re.split(r"\\\\", body) if r.strip()]
        branches: list[str] = []
        for row in raw_rows:
            parts = [p.strip() for p in row.split("&", 1)]
            val = _speak_cell(parts[0])
            if len(parts) == 2 and parts[1]:
                cond = _speak_cell(parts[1])
                if language == "zh":
                    branches.append(f"当 {cond} 时为 {val}")
                else:
                    branches.append(f"{val} if {cond}")
            else:
                branches.append(val)
        if language == "zh":
            return f" 分段函数：{'；'.join(branches)} "
        return f" piecewise: {'; '.join(branches)} "

    out = _MATRIX_ENV.sub(_matrix_repl, text)
    out = _CASES_ENV.sub(_cases_repl, out)
    out = _ALIGN_ENV.sub(" ", out)
    return out


def _verbalize_math(text: str) -> str:
    """Turn one math island's inner TeX into speakable English words."""
    if not text:
        return ""
    out = _replace_environments(text, language="en")
    out = _replace_norms_and_inner_products(out, language="en")
    out = out.replace("&", " ")
    out = out.replace(r"\\", ", ")
    out = _DEGREE_SUPERSCRIPT.sub(" degrees ", out)
    out = _replace_blackboard_sets(out, language="en")
    out = _until_stable(lambda s: _unwrap_style_once(s, language="en"), out)
    out = _until_stable(_replace_frac_once, out)
    out = _until_stable(_replace_sqrt_once, out)
    out = _until_stable(_replace_binom_once, out)
    out = _until_stable(_replace_limits_once, out)
    out = _verbalize_scripts(out)
    out = _replace_named_commands(out, {**_GREEK, **_OPERATORS, **_FUNCTIONS, **_SPACING_DROP})
    out = _drop_unknown_commands(out)
    out = _drop_braces(out)
    out = _PAD_PLUS_EQ.sub(r" \1 ", out)
    out = _MULTI_SPACE.sub(" ", out)
    return out.strip()


def _replace_frac_zh_once(text: str) -> str:
    out: list[str] = []
    i = 0
    n = len(text)
    opener = re.compile(r"\\(?:" + "|".join(_FRAC_NAMES) + r")(?![a-zA-Z])")
    while i < n:
        match = opener.search(text, i)
        if not match:
            out.append(text[i:])
            break
        out.append(text[i : match.start()])
        i = match.end()
        num, i = _read_tex_token(text, i)
        den, i = _read_tex_token(text, i)
        if num is None or den is None:
            continue
        # Recognize \frac{\partial f}{\partial x}, \frac{\partial^2 u}{\partial x^2}, \frac{dy}{dx}
        m_p_num = re.fullmatch(r"\s*\\partial(?:\s*\^\s*\{?([0-9n]+)\}?)?\s*(.*)", num.strip())
        m_p_den = re.fullmatch(r"\s*\\partial\s*([A-Za-z\\]+)(?:\s*\^\s*\{?([0-9n]+)\}?)?\s*", den.strip())
        if m_p_num and m_p_den:
            order = m_p_num.group(1) or m_p_den.group(2) or ""
            target = _verbalize_math_zh(m_p_num.group(2)) if m_p_num.group(2).strip() else ""
            var = _verbalize_math_zh(m_p_den.group(1))
            ord_s = {"2": "二阶", "3": "三阶"}.get(order, f"{order} 阶") if order else ""
            out.append(f" {target} 对 {var} 的{ord_s}偏导数 " if target else f" 对 {var} 的{ord_s}偏导数 ")
            continue
        m_d_num = re.fullmatch(r"\s*d(?:\s*\^\s*\{?([0-9n]+)\}?)?\s*([A-Za-z]?)\s*", num.strip())
        m_d_den = re.fullmatch(r"\s*d\s*([A-Za-z])(?:\s*\^\s*\{?([0-9n]+)\}?)?\s*", den.strip())
        if m_d_num and m_d_den:
            order = m_d_num.group(1) or m_d_den.group(2) or ""
            target = m_d_num.group(2)
            var = m_d_den.group(1)
            ord_s = {"2": "二阶", "3": "三阶"}.get(order, f"{order} 阶") if order else ""
            out.append(f" {target} 对 {var} 的{ord_s}导数 " if target else f" 对 {var} 的{ord_s}导数 ")
            continue
        num_s = _verbalize_math_zh(num)
        den_s = _verbalize_math_zh(den)
        out.append(f" {den_s} 分之 {num_s} ")
    return "".join(out)


def _replace_sqrt_zh_once(text: str) -> str:
    out: list[str] = []
    i = 0
    n = len(text)
    while i < n:
        j = text.find(r"\sqrt", i)
        if j == -1 or (j + 5 < n and text[j + 5].isalpha()):
            if j == -1:
                out.append(text[i:])
                break
            out.append(text[i : j + 5])
            i = j + 5
            continue
        out.append(text[i:j])
        i = _skip_ws(text, j + 5)
        root: str | None = None
        if i < n and text[i] == "[":
            close = text.find("]", i + 1)
            if close != -1:
                root = text[i + 1 : close]
                i = _skip_ws(text, close + 1)
        inner, i = _read_tex_token(text, i)
        if inner is None:
            continue
        spoken = _verbalize_math_zh(inner)
        if root is None or root.strip() in {"", "2"}:
            if _SIMPLE_OPERAND.fullmatch(inner.strip()):
                out.append(f" 根号 {spoken} ")
            else:
                out.append(f" 根号 {spoken} 根号结束 ")
        elif root.strip() == "3":
            out.append(f" 立方根 {spoken} ")
        else:
            out.append(f" {spoken} 的 {_verbalize_math_zh(root)} 次方根 ")
    return "".join(out)


def _replace_limits_zh_once(text: str) -> str:
    out: list[str] = []
    i = 0
    n = len(text)
    opener = re.compile(r"\\(" + "|".join(_LIMIT_HEAD_ZH) + r")(?![a-zA-Z])")
    while i < n:
        match = opener.search(text, i)
        if not match:
            out.append(text[i:])
            break
        out.append(text[i : match.start()])
        i = _skip_ws(text, match.end())
        placement = _COMMAND.match(text, i)
        while placement and placement.group(0) in {r"\limits", r"\nolimits", r"\displaylimits"}:
            i = _skip_ws(text, placement.end())
            placement = _COMMAND.match(text, i)
        sub = None
        sup = None
        for _ in range(2):
            if i >= n or text[i] not in "_^":
                break
            kind = text[i]
            if (kind == "_" and sub is not None) or (kind == "^" and sup is not None):
                break
            value, i = _read_tex_token(text, i + 1)
            if kind == "_":
                sub = value
            else:
                sup = value
            i = _skip_ws(text, i)
        cmd = match.group(1)
        head = _LIMIT_HEAD_ZH[cmd]
        if cmd == "lim" and sub:
            out.append(f" 当 {_verbalize_math_zh(sub)} 时的极限 ")
        elif sub and sup:
            out.append(f" 从 {_verbalize_math_zh(sub)} 到 {_verbalize_math_zh(sup)} 的 {head} ")
        elif sub:
            out.append(f" 下限 {_verbalize_math_zh(sub)} 的 {head} ")
        elif sup:
            out.append(f" 上限 {_verbalize_math_zh(sup)} 的 {head} ")
        else:
            out.append(f" {head} ")
    return "".join(out)


def _speak_sup_zh(inner: str) -> str:
    raw = inner.strip()
    if raw in {"2"}:
        return " 的平方 "
    if raw in {"3"}:
        return " 的立方 "
    if raw in {"-1", "−1"}:
        return " 的逆 "
    if raw in {"T", "t", "⊤", r"\top", r"\intercal"}:
        return " 的转置 "
    if raw in {"*", r"\ast", r"\dagger", "†"}:
        return " 的共轭转置 "
    if raw in {"'", r"\prime"}:
        return " 一阶导数 "
    if raw in {"''"}:
        return " 二阶导数 "
    if raw in {r"\circ", "°"}:
        return " 度 "
    spoken = _verbalize_math_zh(raw)
    return f" 的 {spoken} 次方 "


def _verbalize_scripts_zh(text: str) -> str:
    out: list[str] = []
    i = 0
    n = len(text)
    while i < n:
        ch = text[i]
        if ch in "^_" and not _is_escaped(text, i):
            token, nxt = _read_tex_token(text, i + 1)
            if token is None:
                i += 1
                continue
            i = nxt
            if ch == "^":
                out.append(_speak_sup_zh(token))
            else:
                spoken = _verbalize_math_zh(token)
                out.append(f" 下标 {spoken} ")
            continue
        out.append(ch)
        i += 1
    return "".join(out)


def _verbalize_math_zh(text: str) -> str:
    """Pure Chinese rule-based fallback renderer (never leaks English words on MathML error)."""
    if not text:
        return ""
    out = _replace_environments(text, language="zh")
    out = _replace_norms_and_inner_products(out, language="zh")
    out = out.replace("&", " ")
    out = out.replace(r"\\", "，")
    out = _DEGREE_SUPERSCRIPT.sub(" 度 ", out)
    out = _replace_blackboard_sets(out, language="zh")
    out = _until_stable(lambda s: _unwrap_style_once(s, language="zh"), out)
    out = _until_stable(_replace_frac_zh_once, out)
    out = _until_stable(_replace_sqrt_zh_once, out)
    out = _until_stable(_replace_limits_zh_once, out)
    out = _verbalize_scripts_zh(out)
    out = _replace_named_commands(
        out, {**_GREEK_ZH, **_OPERATORS_ZH, **_FUNCTIONS_ZH, **_SPACING_DROP}
    )
    out = _drop_unknown_commands(out)
    out = _drop_braces(out)
    out = out.replace("=", " 等于 ").replace("+", " 加 ").replace("≤", " 小于等于 ").replace("≥", " 大于等于 ")
    out = _replace_unicode(out, language="zh")
    out = _MULTI_SPACE.sub(" ", out)
    return out.strip()


def _replace_unicode(text: str, *, language: str = "en") -> str:
    if not text:
        return text
    table = _UNICODE_MATH_ZH if language == "zh" else _UNICODE_MATH
    out = text
    for src, spoken in table.items():
        if src in out:
            out = out.replace(src, spoken)
    return out


def _verbalize_loose_commands(text: str, *, language: str = "en") -> str:
    """Convert leftover TeX commands in prose; never touch bare ``_`` / ``^``.

    Windows paths are passed through even when nearby prose contains TeX.
    """
    if "\\" not in text or not _LOOSE_TEX.search(text):
        return text

    is_zh = language == "zh"
    cmd_map = (
        {**_GREEK_ZH, **_OPERATORS_ZH, **_FUNCTIONS_ZH, **_SPACING_DROP}
        if is_zh
        else {**_GREEK, **_OPERATORS, **_FUNCTIONS, **_SPACING_DROP}
    )

    def speak(segment: str) -> str:
        out = _replace_blackboard_sets(segment, language=language)
        out = _until_stable(lambda s: _unwrap_style_once(s, language=language), out)
        out = _until_stable(_replace_frac_zh_once if is_zh else _replace_frac_once, out)
        out = _until_stable(_replace_sqrt_zh_once if is_zh else _replace_sqrt_once, out)
        if not is_zh:
            out = _until_stable(_replace_binom_once, out)
        out = _until_stable(_replace_limits_zh_once if is_zh else _replace_limits_once, out)
        # Unknown commands in prose may be path segments or product names.
        # Only an explicit math island is safe to clean up destructively.
        return _replace_named_commands(out, cmd_map)

    parts: list[str] = []
    offset = 0
    for match in _WINDOWS_PATH.finditer(text):
        parts.append(speak(text[offset : match.start()]))
        parts.append(match.group())
        offset = match.end()
    parts.append(speak(text[offset:]))
    return "".join(parts)


_CONSECUTIVE_CJK = re.compile(r"[\u3400-\u9fff]{2,}")


def verbalize_latex_for_speech(
    text: str,
    *,
    language: str = "auto",
    math_speak: bool = True,
    prose_transform: Callable[[str], str] | None = None,
) -> str:
    """Read formula islands with the language of the surrounding prose, preserving code boundaries."""
    from .macros import expand_macros
    from .mhchem import expand_mhchem
    from .refs import resolve_equation_refs
    from .scanner import scan_spans

    if not text:
        return ""
    text = resolve_equation_refs(text)
    spans = list(scan_spans(text))
    prose = "".join(span.body for span in spans if span.kind == "prose")
    language = normalize_mathspeak_language(language)
    if language == "auto":
        letters = [c for c in prose if not c.isspace()]
        chinese = sum("\u3400" <= c <= "\u9fff" for c in letters)
        ratio = (chinese / len(letters)) if letters else 0.0
        has_zh_run = bool(_CONSECUTIVE_CJK.search(prose))
        language = "zh" if (ratio >= 0.15 or (has_zh_run and ratio >= 0.08)) else "en"
    out = []
    for span in spans:
        if span.kind == "code":
            raw = span.body
            out.append(" " if "\n" in raw else raw.strip(chr(96)))
            continue
        if span.kind == "prose":
            segment = re.sub(r"(?<!\\)\$(?!\d)", "", span.body)
            if math_speak:
                ref_word = "公式 " if language == "zh" else "equation "
                segment = re.sub(
                    r"\[\(?([^\]]+?)\)?\]\(#dt-eq-[^)]+\)", lambda m: ref_word + m[1], segment
                )
                segment = re.sub(r"\\(?:eqref|ref)\{[^{}]+\}", ref_word, segment)
                segment = _replace_unicode(
                    _verbalize_loose_commands(segment, language=language),
                    language=language,
                )
            out.append(prose_transform(segment) if prose_transform else segment)
            continue
        raw = span.body
        if not math_speak:
            raw = re.sub(
                r"\\(?:begin|end)\{(?:equation|align|gather|multline|flalign|eqnarray)\*?\}",
                "",
                raw,
            )
            out.append(" " + raw + " ")
            continue
        number = re.search(r"\\tag\*?\{([^{}]+)\}", raw)
        raw = re.sub(r"\\(?:label|tag\*?)\{[^{}]*\}", "", raw)
        raw = re.sub(r"\\(?:begin|end)\{equation\*?\}", "", raw)
        from .speech_chemistry import speech_chemistry

        original = speech_chemistry(raw, language)
        raw = original
        raw = expand_mhchem(expand_macros(raw))
        if language == "zh":
            # Pre-handle norms, inner products, and matrix/cases environments cleanly
            if (
                _MATRIX_ENV.search(raw)
                or _CASES_ENV.search(raw)
                or _NORM_EXPR.search(raw)
                or _INNER_PROD_EXPR.search(raw)
            ):
                body = _verbalize_math_zh(raw)
            else:
                from defusedxml.ElementTree import fromstring

                from .mathml import to_mathml
                from .speech_zh import speak

                try:
                    body = speak(fromstring(to_mathml(original)))
                except (ValueError, TypeError, IndexError, RuntimeError, SyntaxError, ET.ParseError):
                    body = _verbalize_math_zh(raw)
        else:
            body = _replace_unicode(_verbalize_math(raw), language="en")
        # Unknown commands may carry human-readable names. Preserve their names without TeX syntax.
        body = re.sub(r"\\([A-Za-z]+)", r" \1 ", body).replace("\\", " ")
        if number:
            body += ("，公式 " if language == "zh" else ", equation ") + number[1]
        out.extend((" ", body, " "))
    return "".join(out)
