"""Conservative spoken-math normalizer and non-destructive LaTeX draft extractor.

Design invariants:
- Strictly headless: zero imports of ``fastapi``, ``starlette``, ``deeptutor.api``,
  or ``electron``.
- Zero top-level heavy imports (``onnxruntime``, ``PIL``, ``numpy``, ``torch``,
  ``sympy``, ``mpmath``, ``pypdfium2``, ``jsonschema``).
- Conservative course/KG hotword correction applies ONLY to domain terms with
  ``len >= 4`` so short tokens are never over-corrected into false homophones.
- Non-destructive: ``raw_text`` is always preserved verbatim; spoken math
  detections are emitted in ``formula_drafts`` with ``status = "draft"``.
"""

from __future__ import annotations

from collections.abc import Sequence
import difflib
import hashlib
import re
from typing import Any

MIN_HOTWORD_LEN = 4

# Conservative built-in homophone pairs (all canonical terms have len >= 4).
_CONSERVATIVE_ASR_REPAIRS: dict[str, str] = {
    "马尔科夫": "马尔可夫",
    "贝叶思定理": "贝叶斯定理",
    "贝页斯定理": "贝叶斯定理",
    "海森举证": "海森矩阵",
    "雅可比举证": "雅可比矩阵",
    "拉格朗日城市": "拉格朗日乘数",
    "梯度下酱": "梯度下降",
    "拉普拉斯变化": "拉普拉斯变换",
    "傅立叶变换": "傅里叶变换",
    "泰勒展开是": "泰勒展开式",
    "柯西施瓦茨": "柯西-施瓦茨",
    "奇异直分解": "奇异值分解",
    "偏微分方城": "偏微分方程",
    "线性回归方程组": "线性回归方程",
    "gradient decent": "gradient descent",
    "eigen value": "eigenvalue",
    "eigen vector": "eigenvector",
    "markov changed": "Markov chain",
    "bays theorem": "Bayes' theorem",
    "for year transform": "Fourier transform",
    "laplace transformed": "Laplace transform",
    "taylor serious": "Taylor series",
    "jacobian metrics": "Jacobian matrix",
    "hessian metrics": "Hessian matrix",
    "cauchy schwarz": "Cauchy-Schwarz",
}

_CJK_SPAN_RE = re.compile(r"[\u4e00-\u9fff]+")
_EN_WORD_RE = re.compile(r"\b[A-Za-z][A-Za-z0-9'-]{3,}\b")

# Simple Chinese numeral mapping for spoken math draft extraction.
_ZH_DIGIT_MAP: dict[str, str] = {
    "零": "0",
    "一": "1",
    "二": "2",
    "两": "2",
    "三": "3",
    "四": "4",
    "五": "5",
    "六": "6",
    "七": "7",
    "八": "8",
    "九": "9",
    "十": "10",
}

_GREEK_SPOKEN_MAP: dict[str, str] = {
    "阿尔法": r"\alpha",
    "alpha": r"\alpha",
    "贝塔": r"\beta",
    "beta": r"\beta",
    "伽马": r"\gamma",
    "gamma": r"\gamma",
    "德尔塔": r"\delta",
    "delta": r"\delta",
    "艾普西隆": r"\varepsilon",
    "epsilon": r"\varepsilon",
    "西塔": r"\theta",
    "theta": r"\theta",
    "拉姆达": r"\lambda",
    "lambda": r"\lambda",
    "西格玛": r"\sigma",
    "sigma": r"\sigma",
    "欧米伽": r"\omega",
    "omega": r"\omega",
    "派": r"\pi",
    "无穷大": r"\infty",
    "infinity": r"\infty",
}


def _clean_math_token(raw: str) -> str:
    tok = str(raw or "").strip()
    if tok in _ZH_DIGIT_MAP:
        return _ZH_DIGIT_MAP[tok]
    low = tok.lower()
    if low in _GREEK_SPOKEN_MAP:
        return _GREEK_SPOKEN_MAP[low]
    if tok in _GREEK_SPOKEN_MAP:
        return _GREEK_SPOKEN_MAP[tok]
    return tok


def collect_conservative_hotwords(
    *,
    hotwords: Sequence[str] | None = None,
    symbol_glossary_entries: Sequence[dict[str, Any]] | None = None,
    textbook_headings: Sequence[str] | None = None,
) -> list[str]:
    """Collect deduplicated domain hotwords strictly enforcing ``len >= 4``."""
    collected: list[str] = []
    seen: set[str] = set()

    def _add(term: str) -> None:
        clean = str(term or "").strip()
        if len(clean) < MIN_HOTWORD_LEN:
            return
        key = clean.casefold()
        if key not in seen:
            seen.add(key)
            collected.append(clean)

    for hw in hotwords or ():
        _add(hw)

    for entry in symbol_glossary_entries or ():
        if not isinstance(entry, dict):
            continue
        for field in ("meaning", "symbol", "term", "name"):
            val = str(entry.get(field) or "").strip()
            if len(val) >= MIN_HOTWORD_LEN:
                _add(val)

    for heading in textbook_headings or ():
        text = str(heading or "").strip()
        for tok in re.findall(r"[A-Za-z][A-Za-z0-9'-]{3,}|[\u4e00-\u9fff]{4,12}", text):
            _add(tok)

    return collected


def _cjk_one_char_typo_match(cand: str, target: str) -> bool:
    if len(cand) != len(target) or len(target) < MIN_HOTWORD_LEN:
        return False
    diffs = sum(1 for a, b in zip(cand, target, strict=False) if a != b)
    return diffs == 1


def _make_draft(span_text: str, latex: str, confidence: float, idx: int) -> dict[str, Any]:
    digest = hashlib.sha256(f"{idx}:{span_text}:{latex}".encode("utf-8")).hexdigest()[:10]
    return {
        "draft_id": f"fd_{digest}",
        "span_text": span_text,
        "latex": latex,
        "confidence": round(max(0.0, min(1.0, float(confidence))), 3),
        "status": "draft",
    }


def extract_spoken_formula_drafts(text: str) -> list[dict[str, Any]]:
    """Extract non-destructive spoken-math ``formula_drafts`` without mutating input text."""
    source = str(text or "").strip()
    if not source:
        return []

    drafts: list[dict[str, Any]] = []
    seen_spans: set[tuple[str, str]] = set()

    def _push(span: str, latex: str, conf: float) -> None:
        clean_span = span.strip()
        clean_latex = latex.strip()
        if not clean_span or not clean_latex:
            return
        key = (clean_span, clean_latex)
        if key in seen_spans:
            return
        seen_spans.add(key)
        drafts.append(_make_draft(clean_span, clean_latex, conf, len(drafts)))

    # 1. Limits: "当 x 趋近于 0", "limit as x approaches 0"
    for m in re.finditer(
        r"当\s*([A-Za-z\u4e00-\u9fff0-9]+)\s*趋近于\s*([^\s，。；,.;]+)",
        source,
    ):
        var = _clean_math_token(m.group(1))
        lim = _clean_math_token(m.group(2))
        _push(m.group(0), rf"\lim_{{{var} \to {lim}}}", 0.88)

    for m in re.finditer(
        r"\blimit\s+as\s+([A-Za-z][A-Za-z0-9_]*)\s+approaches\s+([A-Za-z0-9_+-]+|infinity)\b",
        source,
        re.IGNORECASE,
    ):
        var = _clean_math_token(m.group(1))
        lim = _clean_math_token(m.group(2))
        _push(m.group(0), rf"\lim_{{{var} \to {lim}}}", 0.88)

    # 2. Definite integrals: "从 a 到 b ... 积分" / "integral from a to b"
    for m in re.finditer(
        r"从\s*([^\s，。到]+)\s*到\s*([^\s，。的]+)\s*(?:对\s*([A-Za-z0-9()]+)\s*)?(?:求)?积分",
        source,
    ):
        lo = _clean_math_token(m.group(1))
        hi = _clean_math_token(m.group(2))
        expr = (m.group(3) or "f(x)").strip()
        _push(m.group(0), rf"\int_{{{lo}}}^{{{hi}}} {expr}\,dx", 0.85)

    for m in re.finditer(
        r"\bintegral\s+from\s+([A-Za-z0-9_+-]+)\s+to\s+([A-Za-z0-9_+-]+|infinity)\b",
        source,
        re.IGNORECASE,
    ):
        lo = _clean_math_token(m.group(1))
        hi = _clean_math_token(m.group(2))
        _push(m.group(0), rf"\int_{{{lo}}}^{{{hi}}} f(x)\,dx", 0.84)

    # 3. Summations: "求和 i 从 1 到 n" / "sum from i equals 1 to n"
    for m in re.finditer(
        r"求和\s*([A-Za-z])\s*从\s*([^\s，。到]+)\s*到\s*([^\s，。]+)",
        source,
    ):
        idx_v = m.group(1)
        lo = _clean_math_token(m.group(2))
        hi = _clean_math_token(m.group(3))
        _push(m.group(0), rf"\sum_{{{idx_v}={lo}}}^{{{hi}}}", 0.86)

    for m in re.finditer(
        r"\bsum\s+from\s+([A-Za-z])\s+equals\s+([A-Za-z0-9_+-]+)\s+to\s+([A-Za-z0-9_+-]+|infinity)\b",
        source,
        re.IGNORECASE,
    ):
        idx_v = m.group(1)
        lo = _clean_math_token(m.group(2))
        hi = _clean_math_token(m.group(3))
        _push(m.group(0), rf"\sum_{{{idx_v}={lo}}}^{{{hi}}}", 0.86)

    # 4. Derivatives: "dy/dx", "d y d x", "对 x 求导"
    for m in re.finditer(
        r"\bd\s*([A-Za-z])\s*(?:/|over)\s*d\s*([A-Za-z])\b",
        source,
        re.IGNORECASE,
    ):
        _push(m.group(0), rf"\frac{{d{m.group(1)}}}{{d{m.group(2)}}}", 0.90)

    for m in re.finditer(r"对\s*([A-Za-z])\s*求偏?导", source):
        op = r"\partial" if "偏" in m.group(0) else "d"
        _push(m.group(0), rf"\frac{{{op}}}{{{op}{m.group(1)}}}", 0.82)

    # 5. Fractions: "X 除以 Y" / "X over Y" / "X divided by Y" / "N 分之 M"
    for m in re.finditer(
        r"([A-Za-z0-9()]+)\s*(?:除以|over|divided by)\s*([A-Za-z0-9()]+)",
        source,
        re.IGNORECASE,
    ):
        num = _clean_math_token(m.group(1))
        den = _clean_math_token(m.group(2))
        _push(m.group(0), rf"\frac{{{num}}}{{{den}}}", 0.82)

    for m in re.finditer(
        r"([一二两三四五六七八九十\dA-Za-z]+)\s*分之\s*([一二两三四五六七八九十\dA-Za-z]+)",
        source,
    ):
        den = _clean_math_token(m.group(1))
        num = _clean_math_token(m.group(2))
        _push(m.group(0), rf"\frac{{{num}}}{{{den}}}", 0.80)

    # 6. Square roots: "根号 x" / "square root of x"
    for m in re.finditer(r"根号下?\s*([A-Za-z0-9()+\-]+)", source):
        _push(m.group(0), rf"\sqrt{{{m.group(1)}}}", 0.84)

    for m in re.finditer(
        r"\bsquare\s+root\s+of\s+([A-Za-z0-9()]+)\b",
        source,
        re.IGNORECASE,
    ):
        _push(m.group(0), rf"\sqrt{{{m.group(1)}}}", 0.84)

    # 7. Powers: "x 的平方", "x squared", "x 的 n 次方", "x to the n"
    for m in re.finditer(r"\b([A-Za-z0-9()]+)\s*的?\s*(平方|立方)", source):
        exp = "2" if m.group(2) == "平方" else "3"
        _push(m.group(0), f"{m.group(1)}^{exp}", 0.85)

    for m in re.finditer(r"\b([A-Za-z0-9()]+)\s*(squared|cubed)\b", source, re.IGNORECASE):
        exp = "2" if m.group(2).lower() == "squared" else "3"
        _push(m.group(0), f"{m.group(1)}^{exp}", 0.85)

    for m in re.finditer(r"\b([A-Za-z0-9()]+)\s*的\s*([A-Za-z0-9]+)\s*次方", source):
        exp = _clean_math_token(m.group(2))
        _push(m.group(0), f"{m.group(1)}^{{{exp}}}", 0.83)

    return drafts


def normalize_lecture_segment(
    segment: dict[str, Any] | str,
    *,
    hotwords: Sequence[str] | None = None,
    symbol_glossary_entries: Sequence[dict[str, Any]] | None = None,
    textbook_headings: Sequence[str] | None = None,
    custom_replacements: dict[str, str] | None = None,
) -> dict[str, Any]:
    """Conservatively normalize a lecture ASR segment (``len >= 4`` hotwords) non-destructively.

    The returned dict always preserves ``raw_text`` untouched, sets
    ``normalized_text`` with conservative domain-term fixes, and attaches
    non-destructive ``formula_drafts``.
    """
    if isinstance(segment, str):
        base: dict[str, Any] = {}
        raw_text = segment
    else:
        base = dict(segment)
        raw_text = str(base.get("raw_text") or base.get("text") or "")

    fixed = raw_text
    corrections: list[dict[str, str]] = []

    rep_map: dict[str, str] = {}
    for wrong, right in _CONSERVATIVE_ASR_REPAIRS.items():
        if len(wrong.strip()) >= MIN_HOTWORD_LEN and len(right.strip()) >= MIN_HOTWORD_LEN:
            rep_map[wrong] = right
    for wrong, right in (custom_replacements or {}).items():
        w = str(wrong or "").strip()
        r = str(right or "").strip()
        if len(w) >= MIN_HOTWORD_LEN and len(r) >= MIN_HOTWORD_LEN:
            rep_map[w] = r

    for wrong, right in rep_map.items():
        escaped = re.escape(wrong)
        pat_str = (
            rf"\b{escaped}\b"
            if wrong.isascii() and wrong[0].isalnum() and wrong[-1].isalnum()
            else escaped
        )
        pattern = re.compile(pat_str, re.IGNORECASE)
        if pattern.search(fixed):
            fixed = pattern.sub(right, fixed)
            corrections.append({"before": wrong, "after": right, "rule": "dictionary"})

    domain_hotwords = collect_conservative_hotwords(
        hotwords=hotwords,
        symbol_glossary_entries=symbol_glossary_entries,
        textbook_headings=textbook_headings,
    )

    en_hotwords = [w for w in domain_hotwords if w.isascii() and len(w) >= MIN_HOTWORD_LEN]
    if en_hotwords:
        en_lower_set = {w.casefold() for w in en_hotwords}
        for tok in set(_EN_WORD_RE.findall(fixed)):
            if len(tok) < MIN_HOTWORD_LEN or tok.casefold() in en_lower_set:
                continue
            cutoff = 0.85 if len(tok) >= 6 else 0.80
            same_initial = [w for w in en_hotwords if w[0].casefold() == tok[0].casefold()]
            if not same_initial:
                continue
            close = difflib.get_close_matches(
                tok.casefold(),
                [w.casefold() for w in same_initial],
                n=1,
                cutoff=cutoff,
            )
            if close:
                canonical = next(w for w in same_initial if w.casefold() == close[0])
                if canonical.casefold() != tok.casefold() and abs(len(canonical) - len(tok)) <= 2:
                    fixed = re.sub(rf"\b{re.escape(tok)}\b", canonical, fixed)
                    corrections.append({"before": tok, "after": canonical, "rule": "hotword_en"})

    zh_hotwords = [
        w
        for w in domain_hotwords
        if not w.isascii() and MIN_HOTWORD_LEN <= len(w) <= 10 and _CJK_SPAN_RE.fullmatch(w)
    ]
    if zh_hotwords:
        for hw in zh_hotwords:
            if hw in fixed:
                continue
            span_len = len(hw)
            replaced = False
            for run in _CJK_SPAN_RE.findall(fixed):
                if len(run) < span_len:
                    continue
                for start_i in range(0, len(run) - span_len + 1):
                    sub = run[start_i : start_i + span_len]
                    if sub not in domain_hotwords and _cjk_one_char_typo_match(sub, hw):
                        fixed = fixed.replace(sub, hw, 1)
                        corrections.append({"before": sub, "after": hw, "rule": "hotword_zh"})
                        replaced = True
                        break
                if replaced:
                    break

    formula_drafts = extract_spoken_formula_drafts(fixed)

    return {
        **base,
        "raw_text": raw_text,
        "normalized_text": fixed,
        "text": base.get("text") if base.get("text") is not None else raw_text,
        "changed": fixed != raw_text,
        "corrections": corrections,
        "formula_drafts": formula_drafts,
    }


def normalize_lecture_segments(
    segments: Sequence[dict[str, Any] | str],
    *,
    hotwords: Sequence[str] | None = None,
    symbol_glossary_entries: Sequence[dict[str, Any]] | None = None,
    textbook_headings: Sequence[str] | None = None,
    custom_replacements: dict[str, str] | None = None,
) -> dict[str, Any]:
    """Normalize a sequence of lecture segments conservatively and non-destructively."""
    out: list[dict[str, Any]] = []
    correction_count = 0
    draft_count = 0
    for seg in segments:
        item = normalize_lecture_segment(
            seg,
            hotwords=hotwords,
            symbol_glossary_entries=symbol_glossary_entries,
            textbook_headings=textbook_headings,
            custom_replacements=custom_replacements,
        )
        correction_count += len(item["corrections"])
        draft_count += len(item["formula_drafts"])
        out.append(item)
    return {
        "segments": out,
        "correction_count": correction_count,
        "formula_draft_count": draft_count,
    }


__all__ = [
    "MIN_HOTWORD_LEN",
    "collect_conservative_hotwords",
    "extract_spoken_formula_drafts",
    "normalize_lecture_segment",
    "normalize_lecture_segments",
]
