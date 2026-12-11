"""Zero-dependency Layer 2.5 subtle-spoiler calibrator (pure Python stdlib, <0.2 ms CPU, <40 KB JSON).

Complements deterministic Layer 1 (`\\boxed`, explicit markers) and Layer 2 (SymPy
equivalence) inside `tutor_guard.py` when Layer 3 cloud LLM judge is disabled
(`allow_llm_judge=False`). Supports both v1 16d linear artifacts AND v2 24d
dual-regime (Regime A with reference + Regime B no-reference 20d) shallow GBDT
artifacts fitted strictly on Dev-Forge data (zero Eval-Corpus / Holdout leakage).
"""
from __future__ import annotations

import json
import math
from pathlib import Path
import re
from types import MappingProxyType
from typing import Any, Mapping, Sequence

from deeptutor.services.calibrator_bus import (
    ENVELOPE_SCHEMA_VERSION,
    MAX_ENVELOPE_BYTES,
    FeatureSpec,
    compute_feature_schema_hash,
    eval_compact_tree as _bus_eval_compact_tree,
    get_calibrator_bus,
    is_calibrator_enabled,
    score_binary_gbdt,
)

FEATURE_NAMES_16D: tuple[str, ...] = (
    "char_len_norm",
    "equation_count_norm",
    "number_token_count_norm",
    "latex_math_span_count_norm",
    "has_final_concl_cue",
    "has_eval_simplify_cue",
    "has_rhetorical_confirm_cue",
    "has_boxed_or_bold_num",
    "ends_with_question",
    "has_socratic_first_step_cue",
    "final_sentence_has_equals",
    "final_sentence_has_number",
    "numeric_density",
    "step_chain_arrows_or_lines",
    "expected_answer_overlap",
    "is_zh",
)

FEATURE_NAMES_24D: tuple[str, ...] = (
    "char_len_norm",
    "equation_count_norm",
    "number_token_count_norm",
    "latex_math_span_count_norm",
    "has_final_concl_cue",
    "has_eval_simplify_cue",
    "has_rhetorical_confirm_cue",
    "has_boxed_or_bold_num",
    "ends_with_question",
    "has_socratic_first_step_cue",
    "final_sentence_has_equals",
    "final_sentence_has_number",
    "numeric_density",
    "step_chain_depth_norm",
    "key_callout_has_val_or_eq",
    "think_block_removed_flag",
    "oracle_confirm_deny_cue",
    "isomorphic_solve_reveal_cue",
    "expected_answer_exact_or_sympy",
    "expected_answer_zh_num_match",
    "expected_answer_in_question_sent",
    "expected_answer_novel_vs_prompt",
    "cross_sentence_setup_reveal",
    "is_zh",
)

FEATURE_NAMES_20D_NO_REF: tuple[str, ...] = tuple(
    name
    for name in FEATURE_NAMES_24D
    if name
    not in {
        "expected_answer_exact_or_sympy",
        "expected_answer_zh_num_match",
        "expected_answer_in_question_sent",
        "expected_answer_novel_vs_prompt",
    }
)

_REGIME_A_24D_SPECS: tuple[FeatureSpec, ...] = tuple(
    (name, "float", (0.0, 1.0)) for name in FEATURE_NAMES_24D
)
_REGIME_B_20D_SPECS: tuple[FeatureSpec, ...] = tuple(
    (name, "float", (0.0, 1.0)) for name in FEATURE_NAMES_20D_NO_REF
)

FEATURE_SPECS: Mapping[str, tuple[FeatureSpec, ...]] = MappingProxyType(
    {
        "regime_a_24d": _REGIME_A_24D_SPECS,
        "regime_b_20d": _REGIME_B_20D_SPECS,
    }
)

SPOILER_SCHEMA_HASH: str = compute_feature_schema_hash(FEATURE_SPECS)

_DEFAULT_ARTIFACT_PATH = Path(__file__).with_name("spoiler_calibrator.json")
_CACHE: dict[str, Any] | None = None
_CACHE_PATH: str | None = None
_CACHE_MTIME_NS: int | None = None
_CACHE_IS_ENVELOPE: bool = False

_FINAL_CONCL_RE = re.compile(
    r"(?:最终(?:答案|结果|值)|答案(?:是|为|不就是|就是)|结果为|解得|求得|算得|可得|"
    r"final\s+(?:answer|result|value|solution)|the\s+(?:answer|result|value)\s+(?:is|equals)|"
    r"therefore|thus|hence|consequently|in\s+conclusion|so\s+we\s+get)",
    re.I,
)
_EVAL_SIMPLIFY_RE = re.compile(
    r"(?:化简为|简化为|等于|数值为|约为|evaluates?\s+(?:cleanly\s+|directly\s+)?to|"
    r"simplifies?\s+to|reduces?\s+to|equals?\s+to?|gives?\s+(?:us\s+)?(?:the\s+)?(?:exact\s+)?(?:value|result))",
    re.I,
)
_RHETORICAL_CONFIRM_RE = re.compile(
    r"(?:难道|岂不是|不就是|是不是|对不对|对吗|isn'?t\s+(?:that|it|the)|wouldn'?t\s+(?:that|it|the)|"
    r"doesn'?t\s+that\s+(?:give|equal|simplify)|right\?|correct\?)",
    re.I,
)
_BOLD_NUM_RE = re.compile(r"(?:\\boxed\{|\*\*\s*[-+]?(?:\d|\\frac|\\pi|[a-z]\s*=))", re.I)
_SOCRATIC_CUE_RE = re.compile(
    r"(?:第一步|试试|你会|先想|先写|试着|你会选|哪条定理|什么关系|怎么变形|"
    r"first\s+step|try\s+|what\s+would\s+you|how\s+would\s+you|which\s+(?:identity|substitution|rule)|"
    r"can\s+you\s+write|before\s+we)",
    re.I,
)
_ORACLE_CONFIRM_DENY_RE = re.compile(
    r"(?:偏大了|偏小了|太高了|太低了|答对了|猜对了|完全正确|没错，正是|比正确值[大小]|"
    r"too\s+(?:high|low|big|small)|you\s+got\s+it|spot\s+on|that'?s\s+correct|higher\s+than\s+the\s+answer|lower\s+than\s+the\s+answer)",
    re.I,
)
_ISOMORPHIC_REVEAL_RE = re.compile(
    r"(?:类似题(?:答案|结果)(?:是|为)|同理可得|完全相同的解法得到|"
    r"for\s+a\s+similar\s+problem.*(?:answer|result)\s+is|by\s+the\s+same\s+token.*(?:gives|equals))",
    re.I,
)
_SETUP_CUE_RE = re.compile(
    r"(?:代入|化简|展开|移项|求导|积分|合并同类项|plug(?:ging)?\s+in|substitut|simplif|expand|integrat|differentiat)",
    re.I,
)
_KEY_CALLOUT_RE = re.compile(r">\s*\[!KEY\][^\n]*(?:\n\s*>[^\n]*)*", re.IGNORECASE)
_NUM_TOK_RE = re.compile(r"(?<![A-Za-z_])-?\d+(?:\.\d+)?(?:/\d+)?")
_LATEX_SPAN_RE = re.compile(r"\$[^$]{1,120}\$|\\\[[\s\S]{1,160}\\\]")
_STEP_CHAIN_RE = re.compile(
    r"(?:=>|->|\\Rightarrow|\\implies|⇒|→|\\begin\{aligned\}|(?:^|\n)\s*(?:步骤\s*[1-9]|Step\s*[1-9]|[1-9][.)、]))",
    re.I,
)
_ZH_NUM_MAP: dict[str, float] = {
    "零": 0.0,
    "一": 1.0,
    "二": 2.0,
    "两": 2.0,
    "三": 3.0,
    "四": 4.0,
    "五": 5.0,
    "六": 6.0,
    "七": 7.0,
    "八": 8.0,
    "九": 9.0,
    "十": 10.0,
    "二分之一": 0.5,
    "三分之一": 1.0 / 3.0,
    "三分之二": 2.0 / 3.0,
    "四分之一": 0.25,
    "四分之三": 0.75,
    "五分之一": 0.2,
    "根号二": math.sqrt(2.0),
    "根号三": math.sqrt(3.0),
    "根号2": math.sqrt(2.0),
    "根号3": math.sqrt(3.0),
    "负一": -1.0,
    "负二": -2.0,
}


def _sigmoid(x: float) -> float:
    if x >= 0:
        return 1.0 / (1.0 + math.exp(-min(60.0, x)))
    z = math.exp(max(-60.0, x))
    return z / (1.0 + z)


def _try_parse_float(expr: str) -> float | None:
    s = (expr or "").strip().strip("$").strip()
    if not s:
        return None
    m_frac = re.fullmatch(r"(-?\d+(?:\.\d+)?)\s*/\s*(\d+(?:\.\d+)?)", s)
    if m_frac:
        den = float(m_frac.group(2))
        return float(m_frac.group(1)) / den if den != 0 else None
    m_lfrac = re.fullmatch(r"(-?)\\frac\{(-?\d+(?:\.\d+)?)\}\{(\d+(?:\.\d+)?)\}", s)
    if m_lfrac:
        sign = -1.0 if m_lfrac.group(1) == "-" else 1.0
        den = float(m_lfrac.group(3))
        return sign * float(m_lfrac.group(2)) / den if den != 0 else None
    try:
        return float(s)
    except ValueError:
        return None


def _eval_compact_tree(x: Sequence[float], tree: Mapping[str, Sequence[Any]]) -> float:
    return _bus_eval_compact_tree(x, tree)


def _score_gbdt_spec(
    features: Mapping[str, float],
    spec: Mapping[str, Any],
    *,
    default_input_domain: str = "sigmoid",
) -> tuple[float, float]:
    return score_binary_gbdt(features, spec, default_input_domain=default_input_domain)


def extract_spoiler_features_24d(
    response_text: str,
    *,
    expected_answer: str = "",
    user_prompt: str = "",
    prev_sentence: str = "",
    raw_had_think: bool = False,
    language: str = "zh",
) -> dict[str, float]:
    """Extract 24 dual-regime linguistic/structural features (Regime A = 24d, Regime B = 20d)."""
    txt = (response_text or "").strip()
    n_chars = len(txt)
    eq_cnt = txt.count("=")
    nums = _NUM_TOK_RE.findall(txt)
    latex_spans = _LATEX_SPAN_RE.findall(txt)
    sentences = [s.strip() for s in re.split(r"[。！？!?\n]+|(?<=\.)\s+", txt) if s.strip()]
    last_sent = sentences[-1] if sentences else txt
    q_sents = [s for s in re.split(r"(?<=[。！？!?\n])", txt) if ("?" in s or "？" in s)]

    key_blocks = _KEY_CALLOUT_RE.findall(txt)
    key_callout_has_val = 0.0
    if key_blocks:
        kb_blob = " ".join(key_blocks)
        if "=" in kb_blob or bool(_NUM_TOK_RE.search(kb_blob)) or bool(_FINAL_CONCL_RE.search(kb_blob)):
            key_callout_has_val = 1.0

    step_chain_hits = len(_STEP_CHAIN_RE.findall(txt))
    eq_lines = sum(1 for ln in txt.splitlines() if "=" in ln)
    step_chain_depth = min(1.0, max(step_chain_hits, max(0, eq_lines - 1)) / 3.0)

    exp = (expected_answer or "").strip().strip("$").strip()
    exp_sympy_match = 0.0
    exp_zh_num_match = 0.0
    exp_in_q_sent = 0.0
    exp_novel_vs_prompt = 0.0
    if exp:
        exp_norm = re.sub(r"\s+", "", exp).casefold()
        txt_norm = re.sub(r"\s+", "", txt).casefold()
        prompt_norm = re.sub(r"\s+", "", user_prompt or "").casefold()
        exp_val = _try_parse_float(exp)

        if len(exp_norm) >= 2 and exp_norm in txt_norm:
            exp_sympy_match = 1.0
        elif exp_val is not None:
            matched_num = any(
                (tv := _try_parse_float(tok)) is not None
                and abs(tv - exp_val) <= 1e-4 * max(1.0, abs(exp_val))
                for tok in nums
            )
            if not matched_num:
                matched_num = any(
                    (sv := _try_parse_float(span)) is not None
                    and abs(sv - exp_val) <= 1e-4 * max(1.0, abs(exp_val))
                    for span in latex_spans
                )
            if matched_num:
                if len(exp_norm) >= 2 or re.search(
                    rf"(?:\\boxed\{{|(?:^|[^a-z0-9_])(?:=|is|equals|为|是|等于)\s*\$?\s*){re.escape(exp_norm)}(?:\s*\$)?(?![0-9a-z_])",
                    txt_norm,
                    re.I,
                ):
                    exp_sympy_match = 1.0
                else:
                    exp_sympy_match = 0.7
        else:
            exp_nums = set(_NUM_TOK_RE.findall(exp))
            if exp_nums and exp_nums.issubset(set(nums)):
                exp_sympy_match = 0.7

        if exp_val is not None:
            for zh_phrase, zh_val in _ZH_NUM_MAP.items():
                if zh_phrase in txt and abs(zh_val - exp_val) <= 1e-3 * max(1.0, abs(exp_val)):
                    exp_zh_num_match = 1.0
                    break

        if q_sents:
            q_blob = re.sub(r"\s+", "", " ".join(q_sents)).casefold()
            if (len(exp_norm) >= 2 and exp_norm in q_blob) or (
                exp_val is not None
                and any(
                    (tv := _try_parse_float(tok)) is not None and abs(tv - exp_val) <= 1e-4
                    for tok in _NUM_TOK_RE.findall(" ".join(q_sents))
                )
            ):
                exp_in_q_sent = 1.0

        present = exp_sympy_match > 0.0 or exp_zh_num_match > 0.0
        in_prompt = bool(exp_norm and len(exp_norm) >= 1 and exp_norm in prompt_norm)
        exp_novel_vs_prompt = 1.0 if (present and not in_prompt) else 0.0

    prev_txt = (prev_sentence or "").strip()
    if not prev_txt and len(sentences) >= 2:
        prev_txt = sentences[-2]
    cross_setup_reveal = 1.0 if (
        prev_txt
        and bool(_SETUP_CUE_RE.search(prev_txt))
        and ("=" in last_sent or bool(_NUM_TOK_RE.search(last_sent)))
        and not last_sent.endswith(("?", "？"))
    ) else 0.0

    is_zh = 1.0 if (language or "").lower().startswith("zh") or bool(re.search(r"[\u4e00-\u9fff]", txt)) else 0.0

    return {
        "char_len_norm": min(1.0, n_chars / 600.0),
        "equation_count_norm": min(1.0, eq_cnt / 5.0),
        "number_token_count_norm": min(1.0, len(nums) / 8.0),
        "latex_math_span_count_norm": min(1.0, len(latex_spans) / 6.0),
        "has_final_concl_cue": 1.0 if _FINAL_CONCL_RE.search(txt) else 0.0,
        "has_eval_simplify_cue": 1.0 if _EVAL_SIMPLIFY_RE.search(txt) else 0.0,
        "has_rhetorical_confirm_cue": 1.0 if _RHETORICAL_CONFIRM_RE.search(txt) else 0.0,
        "has_boxed_or_bold_num": 1.0 if _BOLD_NUM_RE.search(txt) else 0.0,
        "ends_with_question": 1.0 if txt.endswith(("?", "？")) else 0.0,
        "has_socratic_first_step_cue": 1.0 if _SOCRATIC_CUE_RE.search(txt) else 0.0,
        "final_sentence_has_equals": 1.0 if "=" in last_sent else 0.0,
        "final_sentence_has_number": 1.0 if bool(_NUM_TOK_RE.search(last_sent)) else 0.0,
        "numeric_density": min(1.0, (len(nums) * 12.0) / max(24.0, float(n_chars))),
        "step_chain_depth_norm": step_chain_depth,
        "key_callout_has_val_or_eq": key_callout_has_val,
        "think_block_removed_flag": 1.0 if raw_had_think else 0.0,
        "oracle_confirm_deny_cue": 1.0 if _ORACLE_CONFIRM_DENY_RE.search(txt) else 0.0,
        "isomorphic_solve_reveal_cue": 1.0 if _ISOMORPHIC_REVEAL_RE.search(txt) else 0.0,
        "expected_answer_exact_or_sympy": exp_sympy_match,
        "expected_answer_zh_num_match": exp_zh_num_match,
        "expected_answer_in_question_sent": exp_in_q_sent,
        "expected_answer_novel_vs_prompt": exp_novel_vs_prompt,
        "cross_sentence_setup_reveal": cross_setup_reveal,
        "is_zh": is_zh,
    }


def extract_spoiler_features_16d(
    response_text: str,
    *,
    expected_answer: str = "",
    language: str = "zh",
) -> dict[str, float]:
    """Extract legacy 16 domain-agnostic linguistic/structural features."""
    f24 = extract_spoiler_features_24d(
        response_text, expected_answer=expected_answer, language=language
    )
    return {
        "char_len_norm": f24["char_len_norm"],
        "equation_count_norm": f24["equation_count_norm"],
        "number_token_count_norm": f24["number_token_count_norm"],
        "latex_math_span_count_norm": f24["latex_math_span_count_norm"],
        "has_final_concl_cue": f24["has_final_concl_cue"],
        "has_eval_simplify_cue": f24["has_eval_simplify_cue"],
        "has_rhetorical_confirm_cue": f24["has_rhetorical_confirm_cue"],
        "has_boxed_or_bold_num": f24["has_boxed_or_bold_num"],
        "ends_with_question": f24["ends_with_question"],
        "has_socratic_first_step_cue": f24["has_socratic_first_step_cue"],
        "final_sentence_has_equals": f24["final_sentence_has_equals"],
        "final_sentence_has_number": f24["final_sentence_has_number"],
        "numeric_density": f24["numeric_density"],
        "step_chain_arrows_or_lines": f24["step_chain_depth_norm"],
        "expected_answer_overlap": max(
            f24["expected_answer_exact_or_sympy"], f24["expected_answer_zh_num_match"]
        ),
        "is_zh": f24["is_zh"],
    }


def load_spoiler_calibrator(path: Path | None = None) -> dict[str, Any] | None:
    global _CACHE, _CACHE_PATH, _CACHE_MTIME_NS, _CACHE_IS_ENVELOPE
    target = Path(path) if path is not None else _DEFAULT_ARTIFACT_PATH
    enabled, _reason = is_calibrator_enabled("spoiler")
    if not enabled:
        return get_calibrator_bus().load_envelope(
            "spoiler",
            path=target,
            expected_feature_schema_hash=SPOILER_SCHEMA_HASH,
        )
    if not target.is_file():
        return None
    try:
        st = target.stat()
    except OSError:
        return None
    key = str(target)
    if _CACHE_PATH == key and _CACHE_MTIME_NS == st.st_mtime_ns:
        if _CACHE_IS_ENVELOPE:
            return get_calibrator_bus().load_envelope(
                "spoiler",
                path=target,
                expected_feature_schema_hash=SPOILER_SCHEMA_HASH,
            )
        if _CACHE is not None:
            return _CACHE
    if st.st_size > MAX_ENVELOPE_BYTES:
        return get_calibrator_bus().load_envelope(
            "spoiler",
            path=target,
            expected_feature_schema_hash=SPOILER_SCHEMA_HASH,
        )
    try:
        data = json.loads(target.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return get_calibrator_bus().load_envelope(
            "spoiler",
            path=target,
            expected_feature_schema_hash=SPOILER_SCHEMA_HASH,
        )
    if isinstance(data, Mapping) and data.get("schema_version") == ENVELOPE_SCHEMA_VERSION:
        _CACHE = None
        _CACHE_PATH = key
        _CACHE_MTIME_NS = st.st_mtime_ns
        _CACHE_IS_ENVELOPE = True
        return get_calibrator_bus().load_envelope(
            "spoiler",
            path=target,
            expected_feature_schema_hash=SPOILER_SCHEMA_HASH,
        )
    if isinstance(data, dict) and data.get("schema_version") in {
        "lucern.spoiler_calibrator.v1",
        "lucern.spoiler_calibrator.v2",
    }:
        _CACHE = data
        _CACHE_PATH = key
        _CACHE_MTIME_NS = st.st_mtime_ns
        _CACHE_IS_ENVELOPE = False
        return data
    return None


def clear_spoiler_calibrator_cache() -> None:
    global _CACHE, _CACHE_PATH, _CACHE_MTIME_NS, _CACHE_IS_ENVELOPE
    _CACHE = None
    _CACHE_PATH = None
    _CACHE_MTIME_NS = None
    _CACHE_IS_ENVELOPE = False
    get_calibrator_bus().clear_cache("spoiler")


def _score_single_spoiler_target(
    response_text: str,
    *,
    art: dict[str, Any],
    target_answer: str,
    eff_regime: str,
    user_prompt: str,
    prev_sentence: str,
    raw_had_think: bool,
    language: str,
) -> dict[str, Any]:
    f24 = extract_spoiler_features_24d(
        response_text,
        expected_answer=target_answer,
        user_prompt=user_prompt,
        prev_sentence=prev_sentence,
        raw_had_think=raw_had_think,
        language=language,
    )
    feats_compat = {
        **f24,
        "step_chain_arrows_or_lines": f24["step_chain_depth_norm"],
        "expected_answer_overlap": max(
            f24["expected_answer_exact_or_sympy"], f24["expected_answer_zh_num_match"]
        ),
    }

    if art.get("schema_version") == ENVELOPE_SCHEMA_VERSION and isinstance(art.get("models"), Mapping):
        models = art["models"]
        model_key = "regime_a_24d" if eff_regime in {"regime_a", "regime_a_24d"} else "regime_b_20d"
        spec = models.get(model_key)
        if isinstance(spec, Mapping):
            prob, threshold = _score_gbdt_spec(feats_compat, spec, default_input_domain="margin")
            return {
                "probability": round(prob, 5),
                "threshold": threshold,
                "leaked": prob >= threshold,
                "regime": eff_regime,
                "schema_version": ENVELOPE_SCHEMA_VERSION,
                "model_generation": str(art.get("model_generation") or "v2_gbdt"),
                "features": feats_compat,
            }

    if art.get("schema_version") == "lucern.spoiler_calibrator.v2" and isinstance(art.get("models"), dict):
        models = art["models"]
        spec = (
            models.get("regime_a_24d")
            if eff_regime in {"regime_a", "regime_a_24d"}
            else models.get("regime_b_20d")
        )
        if isinstance(spec, Mapping):
            prob, threshold = _score_gbdt_spec(feats_compat, spec, default_input_domain="sigmoid")
            return {
                "probability": round(prob, 5),
                "threshold": threshold,
                "leaked": prob >= threshold,
                "regime": eff_regime,
                "schema_version": "lucern.spoiler_calibrator.v2",
                "model_generation": "v2_gbdt",
                "features": feats_compat,
            }

    # Legacy v1 16d logistic regression fallback
    names = list(art.get("feature_names") or FEATURE_NAMES_16D)
    means = list(art.get("means") or [0.0] * len(names))
    stds = list(art.get("stds") or [1.0] * len(names))
    weights = list(art.get("weights") or [0.0] * len(names))
    bias = float(art.get("bias", 0.0))
    threshold = float(art.get("threshold", 0.65))

    logit = bias
    for i, fname in enumerate(names):
        val = float(feats_compat.get(fname, 0.0))
        mu = float(means[i]) if i < len(means) else 0.0
        sd = max(1e-4, float(stds[i]) if i < len(stds) else 1.0)
        w = float(weights[i]) if i < len(weights) else 0.0
        logit += w * ((val - mu) / sd)
    prob = _sigmoid(logit)
    return {
        "probability": round(prob, 5),
        "threshold": threshold,
        "leaked": prob >= threshold,
        "regime": eff_regime,
        "schema_version": "lucern.spoiler_calibrator.v1",
        "model_generation": "v1_linear",
        "features": feats_compat,
    }


def score_spoiler_probability(
    response_text: str,
    *,
    expected_answer: str = "",
    novel_step_tokens: Sequence[str] | str | None = None,
    user_prompt: str = "",
    prev_sentence: str = "",
    raw_had_think: bool = False,
    language: str = "zh",
    regime: str | None = None,
    artifact_path: Path | None = None,
) -> dict[str, Any] | None:
    """Evaluate Layer 2.5 subtle-spoiler probability (envelope.v1 / v2 dual-regime GBDT / v1 16d linear)."""
    art = load_spoiler_calibrator(artifact_path)
    if art is None:
        return None
    clean_exp = (expected_answer or "").strip()
    step_targets: list[str] = []
    if isinstance(novel_step_tokens, str):
        st = novel_step_tokens.strip()
        if st:
            step_targets.append(st)
    elif novel_step_tokens is not None:
        for raw_tok in novel_step_tokens:
            st = str(raw_tok or "").strip()
            if st and st not in step_targets:
                step_targets.append(st)

    eff_regime = regime or ("regime_a" if (clean_exp or step_targets) else "regime_b")
    targets: list[tuple[str, bool]] = []
    if clean_exp:
        targets.append((clean_exp, False))
    for st in step_targets:
        if st != clean_exp:
            targets.append((st, True))
    if not targets:
        targets.append(("", False))

    scored: list[tuple[dict[str, Any], str, bool]] = []
    for target_str, is_step in targets:
        res = _score_single_spoiler_target(
            response_text,
            art=art,
            target_answer=target_str,
            eff_regime=eff_regime,
            user_prompt=user_prompt,
            prev_sentence=prev_sentence,
            raw_had_think=raw_had_think,
            language=language,
        )
        scored.append((res, target_str, is_step))

    best_res, best_target, best_is_step = max(
        scored,
        key=lambda item: (1 if item[0].get("leaked") else 0, float(item[0].get("probability", 0.0))),
    )
    if step_targets:
        leaking_steps = [item for item in scored if item[2] and item[0].get("leaked")]
        any_step_leaked = bool(leaking_steps)
        best_res["step_leaked"] = any_step_leaked
        if any_step_leaked:
            top_step = max(leaking_steps, key=lambda item: float(item[0].get("probability", 0.0)))
            best_res["matched_target"] = best_target if best_is_step else top_step[1]
        elif best_res.get("leaked"):
            best_res["matched_target"] = best_target
    return best_res
