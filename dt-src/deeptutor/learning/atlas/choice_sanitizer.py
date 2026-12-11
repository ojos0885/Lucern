"""Pure-stdlib choice text sanitization, spaced inline math normalization, and spoiler leak detection.

Consumed by all 4 STEM outbound exits:
1. ``deeptutor.learning.atlas.diagnostic_templates``
2. ``deeptutor.services.practice.step_scaffold_runtime``
3. ``deeptutor.learning.stem_placement``
4. ``deeptutor.learning.atlas.kc_templates`` & ``deeptutor.services.practice.stem_checkpoint_bank``
"""

from __future__ import annotations

import re

# ---------------------------------------------------------------------------
# 1. Spaced Inline Math Normalization (`$ \alpha $` -> `$\alpha$`)
# ---------------------------------------------------------------------------

_LATEX_CMD_RE = re.compile(r"\\(?:[A-Za-z]+|[%{}.,;:!|\s])")
_SUB_SUPER_RE = re.compile(r"[\^_]")
_MATH_OP_RE = re.compile(r"[=<>≤≥≠±×÷·+\-*/|()\[\]:]")
_CJK_SENTENCE_PUNCT_RE = re.compile(r"[。！？；]")
_SHORT_IDENT_RE = re.compile(r"^[A-Za-z](?:[A-Za-z0-9']{0,5})!*$")
_SHORT_NUMBER_RE = re.compile(r"^-?\d+(?:\.\d+)?(?:[A-Za-zΩ°']+|[A-Za-z][A-Za-z0-9']*|[!]+)?$")
_UNIT_QUANTITY_RE = re.compile(
    r"^-?\d+(?:\.\d+)?\s+(?:cm|mm|km|m|kg|g|mg|s|ms|h|min|K|N|J|W|V|A|Pa|kPa|Hz|mol|L|mL|bp|Ω)$"
)
_NUMERIC_TUPLE_RE = re.compile(r"^-?\d+(?:\.\d+)?(?:\s*,\s*-?\d+(?:\.\d+)?)+$")
_PERCENT_RE = re.compile(r"^-?\d+(?:\.\d+)?\s*%$")
_RATIO_RE = re.compile(r"^[A-Za-z0-9.\\{}%+\-]+(?:\s*:\s*[A-Za-z0-9.\\{}%+\-]+)+$")
_IDENT_LIST_RE = re.compile(
    r"^[A-Za-z](?:[A-Za-z0-9']{0,2})(?:(?:\s*,\s*|\s+)[A-Za-z](?:[A-Za-z0-9']{0,2}))+$"
)
_PAREN_NUM_RE = re.compile(r"^[（(]\s*-?\d+(?:\.\d+)?\s*[）)]$")
_SAFE_MATH_PROSE_WORDS: frozenset[str] = frozenset({
    "sin", "cos", "tan", "cot", "sec", "csc", "log", "ln", "exp", "det", "rank",
    "mod", "lim", "min", "max", "sup", "inf", "var", "cov", "std", "bp", "cm",
    "mm", "km", "kg", "mg", "ms", "mol", "kpa", "hz", "ml", "pa",
})
_PROSE_STOPWORDS: frozenset[str] = frozenset({
    "and", "or", "is", "of", "in", "on", "to", "vs", "for", "as", "at",
    "by", "if", "an", "the", "not", "are", "was", "has", "can", "but",
    "from", "with",
})
_CURRENCY_PUNCT_OR_SPACE_RE = re.compile(r"[\s\u4e00-\u9fff]")
_TIGHT_CURRENCY_RE = re.compile(r"[,;\s\u4e00-\u9fff]")
_CURRENCY_MATH_OPS_RE = re.compile(r"[\\^_{}=<>|()\[\]:±×÷·+\-*/%]")


def _looks_like_currency_span(inner: str) -> bool:
    """Return True when ``inner`` looks like currency prose such as '$800 到 $199' or '$100 and '."""
    s = inner.strip()
    if not s or not s[0].isdigit():
        return False
    if _CURRENCY_MATH_OPS_RE.search(s):
        return False
    # Comma-separated numeric lists like `$2, 6, 12$` are math tuples/eigenvalues, not currency
    if _NUMERIC_TUPLE_RE.fullmatch(s):
        return False
    # Numeric values followed by SI unit or pure monomial like `$ 30 cm $`, `$ 200bp $` are math/physics
    if _UNIT_QUANTITY_RE.fullmatch(s) or _SHORT_NUMBER_RE.fullmatch(s):
        return False
    return bool(_CURRENCY_PUNCT_OR_SPACE_RE.search(s))


def _is_safe_spaced_math(trimmed: str) -> bool:
    """Return True iff trimmed inner text is a safe mathematical expression for tightening."""
    if not trimmed:
        return False
    if trimmed.lower() in _PROSE_STOPWORDS:
        return False
    if _LATEX_CMD_RE.search(trimmed) or _SUB_SUPER_RE.search(trimmed):
        return not _CJK_SENTENCE_PUNCT_RE.search(trimmed)
    if _SHORT_IDENT_RE.fullmatch(trimmed):
        return True
    if _SHORT_NUMBER_RE.fullmatch(trimmed):
        return True
    if _UNIT_QUANTITY_RE.fullmatch(trimmed):
        return True
    if _NUMERIC_TUPLE_RE.fullmatch(trimmed):
        return True
    if _PERCENT_RE.fullmatch(trimmed):
        return True
    if _RATIO_RE.fullmatch(trimmed):
        return True
    if _IDENT_LIST_RE.fullmatch(trimmed):
        words = re.findall(r"[A-Za-z]+", trimmed)
        return not any(w.lower() in _PROSE_STOPWORDS for w in words)
    if _PAREN_NUM_RE.fullmatch(trimmed):
        return True
    if _MATH_OP_RE.search(trimmed) and not _CJK_SENTENCE_PUNCT_RE.search(trimmed):
        if re.search(r"[\u4e00-\u9fff]", trimmed) and not re.search(r"[=<>≤≥≠±×÷+\-*/]", trimmed):
            return False
        # Reject multi-word English prose containing punctuation like `[some prose]`
        words = re.findall(r"[A-Za-z]{3,}", trimmed)
        prose = [w for w in words if w.lower() not in _SAFE_MATH_PROSE_WORDS]
        if len(prose) >= 2:
            return False
        return True
    return False


def normalize_spaced_inline_math(text: str) -> str:
    """Tighten spaced inline math like ``$ \\alpha $``, ``$ ABCD $``, ``$f'(x) = $``, ``$ 0 $``.

    Strictly preserves:
    - Display math ``$$...$$``
    - Escaped dollars ``\\$``
    - Fenced (```` ```...``` ````) and inline (`` `...` ``) code spans
    - Currency spans (with 1-char backtrack on rejected single-``$`` so odd currencies never
      swallow a subsequent valid ``$ ... $`` formula).
    """
    raw = str(text or "")
    if not raw or "$" not in raw:
        return raw

    out: list[str] = []
    i = 0
    n = len(raw)

    while i < n:
        # 1. Fenced code block ```...```
        if raw.startswith("```", i):
            end = raw.find("```", i + 3)
            if end != -1:
                out.append(raw[i : end + 3])
                i = end + 3
                continue
            out.append("```")
            i += 3
            continue

        # 2. Inline code span `...`
        if raw[i] == "`":
            k = 1
            while i + k < n and raw[i + k] == "`":
                k += 1
            fence = "`" * k
            end = raw.find(fence, i + k)
            if end != -1 and "\n" not in raw[i + k : end]:
                out.append(raw[i : end + k])
                i = end + k
                continue
            out.append(fence)
            i += k
            continue

        # 3. Backslash escape (`\$`, `\\`, etc.) outside math
        if raw[i] == "\\" and i + 1 < n:
            out.append(raw[i : i + 2])
            i += 2
            continue

        # 4. Display math $$...$$ (preserve verbatim)
        if raw.startswith("$$", i):
            j = i + 2
            found_end = -1
            while j < n:
                if raw[j] == "\\" and j + 1 < n:
                    j += 2
                    continue
                if raw.startswith("$$", j):
                    found_end = j
                    break
                j += 1
            if found_end != -1:
                out.append(raw[i : found_end + 2])
                i = found_end + 2
                continue
            out.append("$$")
            i += 2
            continue

        # 5. Single `$` candidate
        if raw[i] == "$":
            j = i + 1
            closed = -1
            while j < n and raw[j] != "\n":
                if raw[j] == "\\" and j + 1 < n:
                    j += 2
                    continue
                if raw[j] == "`":
                    break
                if raw[j] == "$":
                    if j + 1 < n and raw[j + 1] == "$":
                        break
                    closed = j
                    break
                j += 1

            if closed == -1:
                out.append("$")
                i += 1
                continue

            inner = raw[i + 1 : closed]
            trimmed = inner.strip()
            next_char = raw[closed + 1] if closed + 1 < n else ""
            currency_after_digit = (
                bool(next_char.isdigit())
                and not (_LATEX_CMD_RE.search(trimmed) or _SUB_SUPER_RE.search(trimmed))
            )

            if not trimmed or currency_after_digit or _looks_like_currency_span(inner):
                # 1-char backtrack so odd currency `$100` never swallows later `$ x = 5 $`
                out.append("$")
                i += 1
                continue

            if inner != trimmed:
                if _is_safe_spaced_math(trimmed):
                    out.append(f"${trimmed}$")
                    i = closed + 1
                    continue
                # Rejected spaced match -> 1-char backtrack
                out.append("$")
                i += 1
                continue

            # Already tight `$...$`: still guard against accidental `$100,$x$` or unpaired-`$` prose/punct like `$，$ \theta $`
            if (
                (
                    trimmed[0].isdigit()
                    and not _CURRENCY_MATH_OPS_RE.search(trimmed)
                    and not _UNIT_QUANTITY_RE.fullmatch(trimmed)
                    and not _NUMERIC_TUPLE_RE.fullmatch(trimmed)
                    and not _SHORT_NUMBER_RE.fullmatch(trimmed)
                    and _TIGHT_CURRENCY_RE.search(trimmed)
                )
                or (
                    trimmed.lower() in _PROSE_STOPWORDS
                )
                or (
                    not re.search(r"[A-Za-z0-9\\=<>≤≥≠±×÷·+\-*/|]", trimmed)
                )
                or (
                    re.search(r"[\u4e00-\u9fff，。！？；：]", trimmed)
                    and not _LATEX_CMD_RE.search(trimmed)
                )
            ):
                out.append("$")
                i += 1
                continue

            out.append(raw[i : closed + 1])
            i = closed + 1
            continue

        out.append(raw[i])
        i += 1

    return "".join(out)


# ---------------------------------------------------------------------------
# 2. Eedi Tag & Choice Parenthetical Sanitization
# ---------------------------------------------------------------------------

_EEDI_ANNOTATION_START_RE = re.compile(
    r"\s*\[(?:Eedi|误区|干扰项?|错因|解析|TODO)\s*[:：]",
    re.IGNORECASE,
)

# Explicit spoilers / apologies that must ALWAYS be stripped even if partial match looks benign
_EXPLICIT_SPOILER_BLACKLIST_RE = re.compile(
    r"(?:"
    r"HCl\s*限量|按过量\s*Zn\s*计算|投影仪原理|生成白色\s*BaSO4↓?\s*沉淀|白色沉淀|"
    r"costs?\s+distance|拆写为|不可用\s*NaOH\s*固体|"
    r"抱歉|此处为保持语句完整|sorry|apolog(?:y|ize|ies)|"
    r"^(?:注|提示|解析|误区|错因)\s*[:：]|"
    r"^(?:错误|误|错|漏|忘|未(?!开花)|忽略|忽视|混淆|混用|颠倒|搞反|反写|错取|错乘|错位|少算|多算|多估读|算反|判反|只按|只算|只乘|仅凭|仅看|仅等于|仅计算|直接代用|按.*计算|按.*估算|把.*当|将.*误)|"
    r"误[按得取用算代把将当成]|错[取乘位写反]|漏[乘除加减掉算]|忘[记定取]|未[超判乘除扣取定将更略同步单位化]|"
    r"忽略了?|忽视了?|混淆了?|颠倒|搞反|不成立|不可能|无法排除|最可能解|唯一确定解|"
    r"common\s+trap|wrong(?:ly)?|forgot|omitted|misappl|confus|mismatched|hadamard|dot\s+product|"
    r"without\s+(?:taking|dividing|multiplying|checking)|instead\s+of|not\s+applicable|"
    r"because\b|since\b|so\s+it\b|only\s+if\s+wrong"
    r")",
    re.IGNORECASE,
)

# Scientific whitelist for parenthetical content (applied ONLY when blacklist does NOT match)
_CHEM_STATE_SET: frozenset[str] = frozenset({"aq", "g", "l", "s", "cr"})

_WHITELIST_UNIT_TOKENS: frozenset[str] = frozenset({
    "m", "kg", "s", "n", "j", "v", "a", "k", "mol", "l", "g", "cm", "mm", "km",
    "m/s", "km/h", "n/kg", "kg/m^3", "mol/l", "g/mol", "pa", "kpa", "w", "kw",
    "hz", "khz", "mhz", "ev", "c", "ω", "Ω", "bp",
    "米", "千克", "秒", "牛顿", "牛", "焦耳", "焦", "安培", "安", "开尔文", "伏特", "伏",
    "摩尔", "克", "厘米", "毫米", "千米", "帕斯卡", "瓦特", "瓦", "赫兹", "欧姆",
})

_WHITELIST_DIRECTION_RE = re.compile(
    r"^(?:向右|向左|向上|向下|向东|向西|向南|向北|顺时针|逆时针|"
    r"clockwise|counterclockwise|anti-?clockwise|left|right|up|down)$",
    re.IGNORECASE,
)

_WHITELIST_CONGRUENCE_RE = re.compile(
    r"^(?:三边对应相等|两角和它们的夹边对应相等|两边和它们的夹角对应相等|"
    r"两边和其中一边的对角对应相等|斜边和一条直角边对应相等|两角及其中一角的对边对应相等)$"
)

_WHITELIST_BIO_QUALIFIER_RE = re.compile(
    r"^(?:未开花前|(?:红眼|白眼)[♀♂]|或石灰石|氢氧化钙|水|或杂合自交性状分离|或相互独立)$"
)

_WHITELIST_UNIT_PHRASE_RE = re.compile(
    r"^(?:米|千克|秒|牛顿|焦耳|安培|开尔文|伏特|克|厘米|毫米|千米|摩尔|瓦特|帕斯卡|速度|质量|时间|长度|力|能量)?\s*"
    r"\$?(?:\\text\{)?[A-Za-zΩ°]+(?:/[A-Za-z0-9^]+)?\}?\$?$"
)

# Pure `$...$` math/chemical-formula/domain expression inside parens, e.g. `（$\text{O}_2$）`, `（$k \in \mathbb{R}$）`, `（$k \neq 0$）`
_WHITELIST_PURE_DOLLAR_RE = re.compile(r"^\$[^$\n]+\$$")

# Domain / parameter constraint prose + math: `（其中 $k \neq 0$，$k \in \mathbb{R}$）`, `（对所有 $n \ge 1$）`, `（当 $1 < y < 3$ 时）`, `（区间 $x < y < 1$）`, `（左闭右开）`, `（非 $90^\circ$）`, `（mod n）`
_WHITELIST_DOMAIN_CONSTRAINT_RE = re.compile(
    r"^(?:"
    r"其中\s*\$[^$\n]+(?:\$[^$\n]*)*\$|"
    r"对所有\s*\$[^$\n]+\$|"
    r"当\s*\$[^$\n]+\$\s*时|"
    r"区间\s*\$[^$\n]+\$|"
    r"左闭右开|左开右闭|开区间|闭区间|"
    r"非\s*\$[^$\n]+\$|"
    r"mod\s+[A-Za-z0-9]+|"
    r"且\s*\$[^$\n]+\$|"
    r"或\s*\$[^$\n]+\$"
    r")$",
    re.IGNORECASE,
)

# Symmetric reaction products in chemistry (excluding BaSO4↓ spoiler caught by blacklist)
_WHITELIST_CHEM_PRODUCT_RE = re.compile(
    r"^生成\s+[A-Z][A-Za-z0-9()₀-₉]*(?:\s*(?:和|与)\s*[A-Z][A-Za-z0-9()₀-₉]*)*$"
)

# Pure math / formula token without CJK prose (e.g. `\text{N}^{3-}`, `\lambda`, `0, 1`, `X^BX^b`, `√2/4`, `ρ·N_A`)
_MATH_TOKEN_CHARS = r"A-Za-z0-9\\^_{}|,.;:=<>+\-*/·∞πθλμσ√α-ωΑ-ΩΔΣΦΠ°′"
_WHITELIST_ASCII_MATH_RE = re.compile(
    rf"^(?:\\[A-Za-z]+(?:\{{[^}}]*\}}|\^\{{[^}}]*\}}|_\{{[^}}]*\}}|[^{{}}\s])*|"
    rf"[{_MATH_TOKEN_CHARS}]+\s*(?:,\s*[{_MATH_TOKEN_CHARS}]+)*)$"
)


def _strip_eedi_brackets(text: str) -> str:
    raw = str(text or "")
    if not raw or "[" not in raw:
        return raw
    out: list[str] = []
    pos = 0
    n = len(raw)
    while pos < n:
        match = _EEDI_ANNOTATION_START_RE.search(raw, pos)
        if match is None:
            out.append(raw[pos:])
            break
        out.append(raw[pos : match.start()])
        depth = 1
        idx = match.end()
        while idx < n and depth > 0:
            if raw[idx] == "[":
                depth += 1
            elif raw[idx] == "]":
                depth -= 1
            idx += 1
        if depth == 0:
            pos = idx
        else:
            out.append(raw[match.start() : match.end()])
            pos = match.end()
    return "".join(out)


def _is_whitelisted_paren(
    inner: str,
    *,
    is_fullwidth: bool,
    preceded_by_ident: bool,
    prefix_before_paren: str,
) -> bool:
    s = inner.strip()
    if not s:
        return False
    # Blacklist always takes precedence
    if _EXPLICIT_SPOILER_BLACKLIST_RE.search(s):
        return False

    # Attached half-width scientific/math call or chem formula: Ca(OH)2, Al2(SO4)3, f(x), P(A|B), E(X^2)
    if not is_fullwidth and preceded_by_ident:
        return True

    # State symbols: (aq), (g), (l), (s), (cr)
    if s in _CHEM_STATE_SET:
        return True

    # Symmetric theorem translations only when immediately preceded by congruence/similarity abbreviation
    if is_fullwidth and _WHITELIST_CONGRUENCE_RE.fullmatch(s):
        if re.search(r"(?:SSS|SAS|ASA|AAS|SSA|HL)\s*$", prefix_before_paren):
            return True

    # Standard units / directions / biology necessary qualifiers
    if s.lower() in _WHITELIST_UNIT_TOKENS or _WHITELIST_UNIT_PHRASE_RE.fullmatch(s):
        return True
    if _WHITELIST_DIRECTION_RE.fullmatch(s):
        return True
    if _WHITELIST_BIO_QUALIFIER_RE.fullmatch(s):
        return True

    # Pure `$...$` expression without CJK prose (e.g. `（$\text{O}_2$）`, `（$k \in \mathbb{R}$）`, `（$k \neq 0$）`)
    if _WHITELIST_PURE_DOLLAR_RE.fullmatch(s):
        math_inner = s[1:-1].strip()
        # Allow pure symbols/formulas/relations; reject if it contains Chinese prose inside \text{} explanations
        if not re.search(r"[\u4e00-\u9fff]{3,}", math_inner):
            return True

    # Multi-clause pure dollar constraint like `（其中 $k \neq 0$，$k \in \mathbb{R}$）`
    if _WHITELIST_DOMAIN_CONSTRAINT_RE.fullmatch(s):
        return True

    # Symmetric chemical products `（生成 FeSO4 和 Cu）`
    if _WHITELIST_CHEM_PRODUCT_RE.fullmatch(s):
        return True

    # Pure ASCII/LaTeX math inside parens without English prose words (>=3 letters separated by spaces)
    if _WHITELIST_ASCII_MATH_RE.fullmatch(s):
        return True

    # Interval / coordinate / math expression with spaces like `(0, 1]`, `(-\infty, 0)`, `(√2/4)`, `(ρ·N_A)`
    if not is_fullwidth and re.fullmatch(rf"[{_MATH_TOKEN_CHARS}\s]+", s):
        # Reject multi-word English prose like `(vertical height...)` or `(wrong sign)`
        words = re.findall(r"[A-Za-z]{3,}", s)
        prose_words = [w for w in words if w.lower() not in _SAFE_MATH_PROSE_WORDS]
        if len(prose_words) == 0:
            return True

    return False


def _scan_and_clean_parentheticals(text: str) -> str:
    """Strip non-whitelisted parenthetical annotations outside ``$...$`` math spans."""
    if not text or ("（" not in text and "(" not in text):
        return text

    out: list[str] = []
    i = 0
    n = len(text)

    while i < n:
        # Preserve `$$...$$` verbatim
        if text.startswith("$$", i):
            j = i + 2
            end = -1
            while j < n:
                if text[j] == "\\" and j + 1 < n:
                    j += 2
                    continue
                if text.startswith("$$", j):
                    end = j
                    break
                j += 1
            if end != -1:
                out.append(text[i : end + 2])
                i = end + 2
                continue

        # Preserve `$...$` inline math verbatim
        if text[i] == "$" and (i == 0 or text[i - 1] != "\\"):
            j = i + 1
            end = -1
            while j < n and text[j] != "\n":
                if text[j] == "\\" and j + 1 < n:
                    j += 2
                    continue
                if text[j] == "$":
                    if j + 1 < n and text[j + 1] == "$":
                        break
                    end = j
                    break
                j += 1
            if end != -1:
                inner = text[i + 1 : end]
                if not _looks_like_currency_span(inner):
                    out.append(text[i : end + 1])
                    i = end + 1
                    continue

        # Full-width parenthetical `（...）`
        if text[i] == "（":
            depth = 1
            j = i + 1
            while j < n and depth > 0:
                if text[j] == "（":
                    depth += 1
                elif text[j] == "）":
                    depth -= 1
                j += 1
            if depth == 0:
                inner = text[i + 1 : j - 1]
                prefix = "".join(out)
                if _is_whitelisted_paren(
                    inner,
                    is_fullwidth=True,
                    preceded_by_ident=False,
                    prefix_before_paren=prefix,
                ):
                    out.append(text[i:j])
                else:
                    # Strip trailing space before removed paren if present
                    while out and out[-1] in (" ", "\t"):
                        out.pop()
                i = j
                continue

        # Half-width parenthetical `(...)`
        if text[i] == "(":
            prev_ch = text[i - 1] if i > 0 else ""
            preceded_by_ident = bool(prev_ch) and (prev_ch.isalnum() or prev_ch in "_}")
            # Scan balanced `(...)`, allowing `$...$` inside
            depth = 1
            j = i + 1
            while j < n and depth > 0:
                if text[j] == "\\" and j + 1 < n:
                    j += 2
                    continue
                if text[j] == "(":
                    depth += 1
                elif text[j] == ")":
                    depth -= 1
                elif text[j] in "[]" and depth == 1:
                    # Intervals like `(0, 1]` are NOT balanced `(...)` parentheticals
                    depth = -1
                    break
                j += 1
            if depth == 0:
                inner = text[i + 1 : j - 1]
                prefix = "".join(out)
                if _is_whitelisted_paren(
                    inner,
                    is_fullwidth=False,
                    preceded_by_ident=preceded_by_ident,
                    prefix_before_paren=prefix,
                ):
                    out.append(text[i:j])
                else:
                    while out and out[-1] in (" ", "\t"):
                        out.pop()
                i = j
                continue

        out.append(text[i])
        i += 1

    return "".join(out)


def sanitize_student_choice_text(text: str, lang: str = "zh") -> str:
    """Clean Eedi tags, LLM apologies, and spoiler/derivation parentheticals from a student option.

    Preserves 100% of the scientific parenthetical whitelist (chemical formulas, state symbols,
    math functions/intervals/parameter domains, units, directions, symmetric theorem translations,
    and necessary biology qualifiers) and normalizes spaced inline math.
    """
    _ = lang  # Signature parity; rules handle both ZH and EN cleanly
    raw = str(text or "").strip()
    if not raw:
        return ""
    cleaned = _strip_eedi_brackets(raw)
    cleaned = _scan_and_clean_parentheticals(cleaned)
    cleaned = normalize_spaced_inline_math(cleaned)
    cleaned = re.sub(r"[ \t]{2,}", " ", cleaned).strip()
    # Clean dangling punctuation left when trailing parenthetical was stripped
    cleaned = re.sub(r"\s+([,，。；;])", r"\1", cleaned)
    return cleaned


# ---------------------------------------------------------------------------
# 3. Spoiler Leak Detector (`detect_option_spoiler_leak`)
# ---------------------------------------------------------------------------

_NON_PAREN_MISCONCEPTION_ZH_RE = re.compile(
    r"(?:"
    r"忘定|误得|错取|漏除|漏乘|忘乘|忘除|误按|误把|错把|误将|错将|忘加|漏加|"
    r"忽略了.*定义域|混淆了.*与|颠倒了.*顺序"
    r")"
)
_NON_PAREN_MISCONCEPTION_EN_RE = re.compile(
    r"\b(?:forgot\s+to|wrongly\s+assumed|mistakenly\s+(?:used|added|multiplied|divided)|"
    r"omitted\s+the\s+(?:sign|domain|denominator|factor))\b",
    re.IGNORECASE,
)

# Bare technical tokens excluded when checking asymmetric correct-only parentheticals
_BARE_TECHNICAL_PAREN_RE = re.compile(
    r"^\$?(?:aq|g|l|s|cr|x|y|t|k|n|m|kg|N|J|V|A|K|W|Pa|m/s|km/h|"
    r"[A-Z][a-z]?(?:[0-9₀-₉]+)?(?:OH|NO3|SO4|CO3|NH4|PO4|Cl|Br|I|CN|O|H)?|"
    rf"[{_MATH_TOKEN_CHARS}\s]+)\$?$"
)


def _has_explanatory_paren(choice: str) -> list[str]:
    """Return non-bare-technical parentheticals outside ``$...$`` for asymmetry checks."""
    found: list[str] = []
    if not choice or ("（" not in choice and "(" not in choice):
        return found
    i = 0
    n = len(choice)
    while i < n:
        if choice.startswith("$$", i):
            end = choice.find("$$", i + 2)
            i = (end + 2) if end != -1 else (i + 2)
            continue
        if choice[i] == "$" and (i == 0 or choice[i - 1] != "\\"):
            j = i + 1
            while j < n and choice[j] != "\n":
                if choice[j] == "\\" and j + 1 < n:
                    j += 2
                    continue
                if choice[j] == "$":
                    break
                j += 1
            if j < n and choice[j] == "$":
                inner = choice[i + 1 : j]
                if not _looks_like_currency_span(inner):
                    i = j + 1
                    continue
        if choice[i] == "（":
            depth = 1
            j = i + 1
            while j < n and depth > 0:
                if choice[j] == "（":
                    depth += 1
                elif choice[j] == "）":
                    depth -= 1
                j += 1
            if depth == 0:
                inner = choice[i + 1 : j - 1].strip()
                # Exclude pure formula/unit/state/domain math parens
                if inner and not _BARE_TECHNICAL_PAREN_RE.fullmatch(inner):
                    if _EXPLICIT_SPOILER_BLACKLIST_RE.search(inner) or not (
                        _WHITELIST_PURE_DOLLAR_RE.fullmatch(inner)
                        or _WHITELIST_DOMAIN_CONSTRAINT_RE.fullmatch(inner)
                        or _WHITELIST_UNIT_PHRASE_RE.fullmatch(inner)
                        or _WHITELIST_DIRECTION_RE.fullmatch(inner)
                        or _WHITELIST_BIO_QUALIFIER_RE.fullmatch(inner)
                    ):
                        found.append(choice[i:j])
                i = j
                continue
        if choice[i] == "(":
            prev_ch = choice[i - 1] if i > 0 else ""
            preceded_by_ident = bool(prev_ch) and (prev_ch.isalnum() or prev_ch in "_}")
            depth = 1
            j = i + 1
            while j < n and depth > 0:
                if choice[j] == "(":
                    depth += 1
                elif choice[j] == ")":
                    depth -= 1
                elif choice[j] in "[]" and depth == 1:
                    depth = -1
                    break
                j += 1
            if depth == 0:
                inner = choice[i + 1 : j - 1].strip()
                if not preceded_by_ident and inner and inner not in _CHEM_STATE_SET:
                    if not _BARE_TECHNICAL_PAREN_RE.fullmatch(inner):
                        if not (
                            _WHITELIST_PURE_DOLLAR_RE.fullmatch(inner)
                            or _WHITELIST_DIRECTION_RE.fullmatch(inner)
                        ):
                            found.append(choice[i:j])
                i = j
                continue
        i += 1
    return found


def detect_option_spoiler_leak(
    choices: list[str],
    correct_idx: int,
    lang: str = "zh",
) -> list[str]:
    """Detect spoiler parentheticals, plaintext misconception leaks, asymmetry, or collisions."""
    violations: list[str] = []
    if not choices:
        return ["empty_choices_list"]

    seen_norm: dict[str, int] = {}
    paren_counts: list[list[str]] = []

    for idx, raw_choice in enumerate(choices):
        c = str(raw_choice or "")
        stripped = c.strip()
        if not stripped:
            violations.append(f"empty_option[{idx}]")
            paren_counts.append([])
            continue
        if stripped.endswith(" *"):
            violations.append(f"star_collision_marker[{idx}]: {stripped!r}")
        if "干扰选项" in stripped:
            violations.append(f"placeholder_fallback[{idx}]: {stripped!r}")

        norm = normalize_spaced_inline_math(stripped)
        sanitized = sanitize_student_choice_text(stripped, lang=lang)
        if sanitized != norm:
            violations.append(f"spoiler_or_tag_leak[{idx}]: {stripped!r} -> {sanitized!r}")

        if _NON_PAREN_MISCONCEPTION_ZH_RE.search(stripped) or _NON_PAREN_MISCONCEPTION_EN_RE.search(stripped):
            violations.append(f"plaintext_misconception_leak[{idx}]: {stripped!r}")

        key = norm.casefold()
        if key in seen_norm:
            violations.append(f"duplicate_option[{idx}=={seen_norm[key]}]: {norm!r}")
        else:
            seen_norm[key] = idx

        paren_counts.append(_has_explanatory_paren(norm))

    # Asymmetric correct-only explanatory parenthetical check
    if 0 <= correct_idx < len(choices):
        corr_parens = paren_counts[correct_idx]
        dist_has_paren = any(
            bool(paren_counts[i]) for i in range(len(choices)) if i != correct_idx
        )
        if corr_parens and not dist_has_paren:
            violations.append(
                f"asymmetric_correct_only_paren[{correct_idx}]: {corr_parens!r} in {choices[correct_idx]!r}"
            )

    return violations


__all__ = [
    "detect_option_spoiler_leak",
    "normalize_spaced_inline_math",
    "sanitize_student_choice_text",
]
