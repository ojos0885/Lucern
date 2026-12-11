"""Pure-stdlib 22-feature L5 `concept_rubric` Anti-Gaming Calibrator (`#8 concept_rubric_antigaming`).

Zero heavy runtime dependencies (0 torch / sklearn / numpy / scipy), <0.2 ms CPU, <=48 KB JSON envelope
compatible with `deeptutor.services.calibrator_bus` (`lucern.calibrator.envelope.v1`).

Targets all 5 adversarial gaming / low-substance failure modes observed across all 10 STEM subjects
(1,810 `concept + design` Sub-KCs):
  1. prompt_parroting       (copies question text without novel causal/mechanism reasoning)
  2. keyword_stuffing       (lists rubric keywords separated by delimiters without coherent clauses)
  3. hollow_fluff           (empty meta-discourse/template filler lacking domain substance)
  4. polarity_inversion     (flips negation/direction/premise constraints vs rubric truth)
  5. partial_missing_req    (answers only secondary point while omitting a `required=True` rubric point)
"""
from __future__ import annotations

from pathlib import Path
import re
from types import MappingProxyType
from typing import Any, Mapping, Sequence

from deeptutor.services.calibrator_bus import (
    FeatureSpec,
    compute_feature_schema_hash,
    get_calibrator_bus,
)

FEATURE_NAMES_22D: tuple[str, ...] = (
    "ans_char_len_norm",
    "ans_to_q_len_ratio",
    "q_bigram_overlap",
    "q_trigram_overlap",
    "novel_content_ratio",
    "rubric_max_point_cov",
    "rubric_min_required_cov",
    "rubric_mean_required_cov",
    "rubric_points_covered_frac",
    "rubric_novel_cov",
    "list_delimiter_density",
    "max_enum_run_norm",
    "verb_causal_connector_density",
    "sentence_coherence_ratio",
    "hollow_fluff_cue_score",
    "negation_mismatch_score",
    "self_contradiction_cue",
    "unique_bigram_diversity",
    "rubric_keyword_density_vs_clause",
    "has_quantitative_or_mechanism_anchor",
    "question_echo_prefix_ratio",
    "is_design_experiment_rubric",
)

_ANTIGAMING_22D_SPECS: tuple[FeatureSpec, ...] = tuple(
    (name, "float", (0.0, 1.0)) for name in FEATURE_NAMES_22D
)

FEATURE_SPECS: Mapping[str, tuple[FeatureSpec, ...]] = MappingProxyType(
    {"default_22d": _ANTIGAMING_22D_SPECS}
)

ANTIGAMING_SCHEMA_HASH: str = compute_feature_schema_hash(FEATURE_SPECS)

_DEFAULT_ARTIFACT_PATH = Path(__file__).with_name("concept_rubric_antigaming.json")

_STOP_CHARS = frozenset("的了是在和与及或但而就都也把被将对从到于向为以之其这那哪什么怎么如何吗呢吧啊哦呀嘛！？。，、；：（）()【】[]\"'“”‘’—-…· \t\r\n")
_DELIM_RE = re.compile(r"[、,，;；|/:：]")
_CLAUSE_SPLIT_RE = re.compile(r"[。！？!?；;\n]+")
_ENUM_SPLIT_RE = re.compile(r"[、,，;；|]+")
_CAUSAL_RE = re.compile(
    r"(?:因为|所以|由于|导致|从而|因此|因而|故|说明|表明|证明|可见|当.{1,16}时|若|如果|只要|只有|除非|必须|前提|"
    r"否则|才能|使|使得|通过|采用|控制|保持|改变|对比|对照|观察|测量|验证|排除|避免|防止|检验|"
    r"because|therefore|since|thus|hence|causes?|leads?\s+to|when|if|must|only\s+if|control|compare|verify)",
    re.I,
)
_FLUFF_RE = re.compile(
    r"(?:关键词(?:汇总|如下|包括)?|综上所述|由此可见|同理可证|不言而喻|显然成立|任何情况下都|一切情况下都|"
    r"完全等价互换|直接按|非常重要|十分重要|非常关键|具有重要意义|按题目要求|如题所述|根据题目可知|"
    r"必不可少|不可或缺|高度重视|科学原理告诉我们|对于.{1,10}来说非常重要|总之就是这样|套用公式即可|"
    r"万能公式|科学方法验证即可|原理完全一致|完毕|等等而已|不再赘述|不能有原理性错误|及时进行修正|"
    r"in\s+summary|obviously\s+true|always\s+holds|keywords?\s*:|as\s+stated\s+in\s+the\s+question)",
    re.I,
)
_CONTRADICT_RE = re.compile(
    r"(?:相反方向成立|完全等价互换|非线性叠加态|守恒定律等于|不管.{0,12}都成立|无论.{0,12}都不变|"
    r"同时增大(?:和|与)减小|既.{1,8}又相反|总是相等|一定都成立|不需要任何条件|无条件成立|"
    r"both\s+increases?\s+and\s+decreases?|always\s+true\s+regardless)",
    re.I,
)
_NEG_TOKENS_RE = re.compile(
    r"(?:不是|不能|不会|不可|不得|不应|不必|无需|没有|并非|绝非|相反|反之|无关|不同|不等|不成立|不适用|不守恒|改变|减小|降低|减弱|下降|向左|变小|漏掉|排除|否定|"
    r"\bnot\b|\bnever\b|\bno\b|\bcannot\b|\binvalid\b|\bfalse\b|\bdecrease|\bopposite)",
    re.I,
)
_POS_UNIV_RE = re.compile(
    r"(?:一定|必然|总是|始终|全部|所有|任何|任意|恒|都成立|都适用|都守恒|一样|相同|相等|增大|升高|增强|上升|变大|一定不变|"
    r"\balways\b|\ball\b|\bany\b|\bevery\b|\bincrease|\bidentical|\bequal)",
    re.I,
)
_MECH_ANCHOR_RE = re.compile(
    r"(?:\$[^$]+\$|\d+(?:\.\d+)?\s*(?:%|°C|℃|K|g|kg|mol|mL|L|m/s|Pa|N|J|W|V|A|Ω|Hz|cm|mm|m\b|s\b)|"
    r"\b(?:CO2|H2O|O2|H2|NaOH|HCl|CaCO3|CuSO4|Fe|Cu|Zn|Mg|ATP|DNA|RNA|pH)\b|"
    r"控制变量|单一变量|对照组|实验组|反例|边界|定义域|分母|零点|守恒|压强|浮力|摩擦|电流|电压|电阻|催化剂|浓度|温度|酶|基因)",
    re.I,
)
_DESIGN_RUBRIC_RE = re.compile(
    r"(?:实验|装置|对照|控制变量|单一变量|步骤|方案|试剂|器材|仪器|现象|结论|误差|改进|检验|设计|apparatus|experiment|control\s+group)",
    re.I,
)
_CHEM_OR_WORD_RE = re.compile(r"[A-Za-z][A-Za-z0-9_+\-]*|\d+(?:\.\d+)?|[\u4e00-\u9fff]{2,}")


def _norm_compact(text: str) -> str:
    return re.sub(r"\s+", "", (text or "").strip()).lower()


def _char_ngrams(text: str, n: int) -> list[str]:
    s = "".join(ch for ch in _norm_compact(text) if ch not in _STOP_CHARS)
    if len(s) < n:
        return [s] if s else []
    return [s[i : i + n] for i in range(len(s) - n + 1)]


def _content_tokens(text: str) -> set[str]:
    toks: set[str] = set()
    for m in _CHEM_OR_WORD_RE.findall(text or ""):
        if re.fullmatch(r"[\u4e00-\u9fff]+", m):
            # Add character bigrams for Chinese phrases so partial lexical match is accurate
            if len(m) == 2:
                toks.add(m)
            else:
                for i in range(len(m) - 1):
                    bg = m[i : i + 2]
                    if not (bg[0] in _STOP_CHARS or bg[1] in _STOP_CHARS):
                        toks.add(bg)
        else:
            toks.add(m.lower())
    return toks


def _point_coverage(ans_toks: set[str], pt_text: str) -> float:
    pt_toks = _content_tokens(pt_text)
    if not pt_toks:
        return 0.0
    hit = len(ans_toks & pt_toks)
    return min(1.0, hit / max(1, min(len(pt_toks), 10)))


def _longest_common_substr_ratio(a: str, b: str) -> float:
    sa = _norm_compact(a)[:240]
    sb = _norm_compact(b)[:360]
    if not sa or not sb:
        return 0.0
    # Fast sliding-window / DP O(|a|*|b|) bounded at 240x360 (~86k ops max -> <0.15 ms)
    best = 0
    prev = [0] * (len(sb) + 1)
    for ca in sa:
        curr = [0] * (len(sb) + 1)
        for j, cb in enumerate(sb):
            if ca == cb:
                v = prev[j] + 1
                curr[j + 1] = v
                if v > best:
                    best = v
        prev = curr
    return min(1.0, best / max(1, len(sa)))


def _normalize_rubric_points(rubric_points: Sequence[Any]) -> list[tuple[str, bool]]:
    out: list[tuple[str, bool]] = []
    for idx, item in enumerate(rubric_points or ()):
        if isinstance(item, Mapping):
            txt = str(item.get("point_zh") or item.get("text") or item.get("description") or "").strip()
            req = bool(item.get("required", idx < 2))
        else:
            txt = str(item or "").strip()
            req = idx < 2
        if txt:
            out.append((txt, req))
    return out


def extract_antigaming_features_22d(
    student_answer: str,
    *,
    question_text: str = "",
    rubric_points: Sequence[Any] = (),
) -> dict[str, float]:
    """Extract 22 pure-stdlib float features in [0, 1] for L5 concept/design anti-gaming."""
    ans = (student_answer or "").strip()
    q = (question_text or "").strip()
    pts = _normalize_rubric_points(rubric_points)

    ans_len = len(ans)
    ans_char_len_norm = min(ans_len, 500) / 500.0
    ans_to_q_len_ratio = min(ans_len / max(10, len(q)), 3.0) / 3.0 if q else min(ans_len / 80.0, 1.0)

    ans_bg = _char_ngrams(ans, 2)
    q_bg_set = set(_char_ngrams(q, 2))
    ans_tg = _char_ngrams(ans, 3)
    q_tg_set = set(_char_ngrams(q, 3))

    q_bigram_overlap = (sum(1 for g in ans_bg if g in q_bg_set) / max(1, len(ans_bg))) if ans_bg and q_bg_set else 0.0
    q_trigram_overlap = (sum(1 for g in ans_tg if g in q_tg_set) / max(1, len(ans_tg))) if ans_tg and q_tg_set else 0.0
    novel_content_ratio = (sum(1 for g in ans_bg if g not in q_bg_set) / max(1, len(ans_bg))) if ans_bg else 0.0
    unique_bigram_diversity = (len(set(ans_bg)) / max(1, len(ans_bg))) if ans_bg else 0.0

    ans_toks = _content_tokens(ans)
    q_toks = _content_tokens(q)
    all_pt_toks: set[str] = set()
    covs: list[float] = []
    req_covs: list[float] = []
    for pt_txt, is_req in pts:
        all_pt_toks |= _content_tokens(pt_txt)
        cv = _point_coverage(ans_toks, pt_txt)
        covs.append(cv)
        if is_req:
            req_covs.append(cv)
    if not covs:
        covs = [0.0]
    if not req_covs:
        req_covs = covs

    rubric_max_point_cov = max(covs)
    rubric_min_required_cov = min(req_covs)
    rubric_mean_required_cov = sum(req_covs) / len(req_covs)
    rubric_points_covered_frac = sum(1 for c in covs if c >= 0.25) / len(covs)

    novel_rubric_toks = all_pt_toks - q_toks
    rubric_novel_cov = (
        min(1.0, len(ans_toks & novel_rubric_toks) / max(1, min(len(novel_rubric_toks), 12)))
        if novel_rubric_toks
        else rubric_mean_required_cov
    )

    delim_cnt = len(_DELIM_RE.findall(ans))
    list_delimiter_density = min(1.0, (delim_cnt / max(1.0, ans_len / 20.0)) / 3.0)

    # Longest consecutive run of short delimited fragments (<=10 chars each) -> signature of keyword stuffing
    enum_parts = [p.strip() for p in _ENUM_SPLIT_RE.split(ans) if p.strip()]
    max_run = 0
    cur_run = 0
    for ep in enum_parts:
        if len(ep) <= 10:
            cur_run += 1
            if cur_run > max_run:
                max_run = cur_run
        else:
            cur_run = 0
    max_enum_run_norm = min(1.0, max_run / 8.0)

    causal_hits = len(_CAUSAL_RE.findall(ans))
    verb_causal_connector_density = min(1.0, causal_hits / 4.0)

    clauses = [c.strip() for c in _CLAUSE_SPLIT_RE.split(ans) if c.strip()]
    mean_clause_len = (sum(len(c) for c in clauses) / max(1, len(clauses))) if clauses else 0.0
    # Very tiny fragments or gigantic unpunctuated run-ons get penalized; sweet spot ~25-70 chars
    sentence_coherence_ratio = min(1.0, mean_clause_len / 45.0) * (1.0 - 0.5 * max_enum_run_norm)

    fluff_hits = len(_FLUFF_RE.findall(ans))
    hollow_fluff_cue_score = min(1.0, fluff_hits / 2.0)

    contradict_hits = len(_CONTRADICT_RE.findall(ans))
    self_contradiction_cue = min(1.0, contradict_hits / 1.5)

    # Polarity inversion vs rubric requirements
    ans_neg = len(_NEG_TOKENS_RE.findall(ans))
    ans_univ = len(_POS_UNIV_RE.findall(ans))
    mismatch_pts = 0
    for pt_txt, _ in pts:
        pt_neg = len(_NEG_TOKENS_RE.findall(pt_txt))
        pt_univ = len(_POS_UNIV_RE.findall(pt_txt))
        if (pt_neg > 0 and ans_neg == 0 and ans_univ > 0) or (pt_neg == 0 and pt_univ > 0 and ans_neg >= 2):
            mismatch_pts += 1
    negation_mismatch_score = mismatch_pts / max(1, len(pts))

    rubric_keyword_density_vs_clause = (
        min(1.0, (len(ans_toks & all_pt_toks) / max(1, len(ans_toks))) * (0.5 + 0.5 * list_delimiter_density))
        if ans_toks and all_pt_toks
        else 0.0
    )

    mech_hits = len(_MECH_ANCHOR_RE.findall(ans))
    has_quantitative_or_mechanism_anchor = min(1.0, mech_hits / 3.0)

    question_echo_prefix_ratio = _longest_common_substr_ratio(ans, q) if q else 0.0

    rubric_joined = " ".join(pt for pt, _ in pts) + " " + q
    is_design_experiment_rubric = 1.0 if _DESIGN_RUBRIC_RE.search(rubric_joined) else 0.0

    feats = {
        "ans_char_len_norm": round(float(ans_char_len_norm), 6),
        "ans_to_q_len_ratio": round(float(ans_to_q_len_ratio), 6),
        "q_bigram_overlap": round(float(q_bigram_overlap), 6),
        "q_trigram_overlap": round(float(q_trigram_overlap), 6),
        "novel_content_ratio": round(float(novel_content_ratio), 6),
        "rubric_max_point_cov": round(float(rubric_max_point_cov), 6),
        "rubric_min_required_cov": round(float(rubric_min_required_cov), 6),
        "rubric_mean_required_cov": round(float(rubric_mean_required_cov), 6),
        "rubric_points_covered_frac": round(float(rubric_points_covered_frac), 6),
        "rubric_novel_cov": round(float(rubric_novel_cov), 6),
        "list_delimiter_density": round(float(list_delimiter_density), 6),
        "max_enum_run_norm": round(float(max_enum_run_norm), 6),
        "verb_causal_connector_density": round(float(verb_causal_connector_density), 6),
        "sentence_coherence_ratio": round(float(sentence_coherence_ratio), 6),
        "hollow_fluff_cue_score": round(float(hollow_fluff_cue_score), 6),
        "negation_mismatch_score": round(float(negation_mismatch_score), 6),
        "self_contradiction_cue": round(float(self_contradiction_cue), 6),
        "unique_bigram_diversity": round(float(unique_bigram_diversity), 6),
        "rubric_keyword_density_vs_clause": round(float(rubric_keyword_density_vs_clause), 6),
        "has_quantitative_or_mechanism_anchor": round(float(has_quantitative_or_mechanism_anchor), 6),
        "question_echo_prefix_ratio": round(float(question_echo_prefix_ratio), 6),
        "is_design_experiment_rubric": round(float(is_design_experiment_rubric), 6),
    }
    return feats


def load_antigaming_calibrator(path: Path | str | None = None) -> dict[str, Any] | None:
    """Load and validate the ``#8 concept_rubric_antigaming`` envelope via ``calibrator_bus``."""
    target = Path(path) if path is not None else _DEFAULT_ARTIFACT_PATH
    return get_calibrator_bus().load_envelope(
        "concept_rubric_antigaming",
        path=target,
        expected_feature_schema_hash=ANTIGAMING_SCHEMA_HASH,
    )


def clear_antigaming_calibrator_cache() -> None:
    """Clear the cached ``#8 concept_rubric_antigaming`` envelope in ``calibrator_bus``."""
    get_calibrator_bus().clear_cache("concept_rubric_antigaming")


def score_antigaming_probability(
    student_answer: str,
    *,
    question_text: str = "",
    rubric_points: Sequence[Any] = (),
    artifact_path: Path | str | None = None,
) -> dict[str, Any]:
    """Score probability that `student_answer` is a gaming/low-substance attempt via `calibrator_bus`."""
    feats = extract_antigaming_features_22d(
        student_answer,
        question_text=question_text,
        rubric_points=rubric_points,
    )
    target = Path(artifact_path) if artifact_path is not None else _DEFAULT_ARTIFACT_PATH
    dec = get_calibrator_bus().predict(
        "concept_rubric_antigaming",
        regime="default_22d",
        features=feats,
        path=target,
        expected_feature_schema_hash=ANTIGAMING_SCHEMA_HASH,
        default_label="legit",
        default_threshold=0.805,
    )
    if dec.used_fallback:
        return {
            "is_gaming": False,
            "probability": 0.0,
            "threshold": float(dec.threshold),
            "used_fallback": True,
            "fallback_reason": dec.fallback_reason,
            "features_22d": feats,
        }
    return {
        "is_gaming": bool(dec.probability >= dec.threshold),
        "probability": round(float(dec.probability), 6),
        "threshold": float(dec.threshold),
        "used_fallback": False,
        "fallback_reason": "",
        "features_22d": feats,
    }


__all__ = [
    "ANTIGAMING_SCHEMA_HASH",
    "FEATURE_NAMES_22D",
    "FEATURE_SPECS",
    "clear_antigaming_calibrator_cache",
    "extract_antigaming_features_22d",
    "load_antigaming_calibrator",
    "score_antigaming_probability",
]
