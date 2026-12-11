"""Zero-dependency statistical abstention calibrator (V2 28d/22d shallow GBDT + V1 18d/14d compat).

Replaces brittle single-chunk regex vetoes with a domain-agnostic, pure-stdlib
(<0.4 ms CPU, <50 KB JSON) shallow monotone GBDT + Platt/Isotonic (v2) or
L2 Logistic + Platt Scaling (v1) model calibrated strictly on Dev-Forge
Leave-Book-Out splits (zero Eval-Corpus / Holdout leakage).
"""
from __future__ import annotations

import hashlib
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
    get_calibrator_bus,
    is_calibrator_enabled,
    score_binary_gbdt,
)

FEATURE_NAMES_18D: tuple[str, ...] = (
    # Neural ranking distribution features (6d, logit & model-family Z-score space)
    "ce_top1_logit_z",
    "ce_logit_margin_1_2",
    "ce_top3_logit_mean",
    "ce_top5_logit_std",
    "dense_top1_z",
    "dense_margin_1_5",
    # Dual-channel consistency & document concentration (3d)
    "rrf_top1",
    "dense_lex_jaccard_top5",
    "top1_doc_concentration",
    # Cross-chunk union lexical & IDF features (5d, replaces single-chunk veto)
    "union_top3_idf_coverage",
    "max_single_chunk_idf_coverage",
    "distinctive_stem_union_ratio",
    "cjk_trigram_union_ratio",
    "is_cross_lingual",
    # Grafted-entity & source-framing structure features (4d)
    "has_source_frame",
    "framed_source_hit",
    "target_clause_after_frame_idf_cov",
    "quoted_literal_hit_ratio",
)

# Mode H (v1 hybrid-only without cross-encoder) uses the 14 non-CE features.
FEATURE_NAMES_14D: tuple[str, ...] = FEATURE_NAMES_18D[4:]

# V2 28-feature schema (ADR-FLYWHEEL-V2 §3.2): Mode R = all 28, Mode H = 22 non-CE (#7..#28).
FEATURE_NAMES_28D: tuple[str, ...] = (
    # 1..6: Cross-encoder raw-logit distribution (Mode R only)
    "ce_top1_logit_z",
    "ce_logit_margin_1_2",
    "ce_logit_margin_1_5",
    "ce_top3_logit_mean_z",
    "ce_top5_logit_std",
    "ce_prob_entropy_top5",
    # 7..11: Model-family Z-normalized dense cosine distribution
    "dense_top1_z",
    "dense_top3_mean_z",
    "dense_margin_1_2_z",
    "dense_margin_1_5_z",
    "dense_rr_top1_cosine_z",
    # 12..15: Dual-channel fusion, BM25 & document concentration
    "rrf_top1_norm",
    "dense_lex_jaccard_top5",
    "lex_bm25_top1_norm",
    "top1_doc_concentration",
    # 16..22: Cross-chunk IDF coverage & OOV grafted-entity detectors
    "union_top3_idf_coverage",
    "max_single_chunk_idf_coverage",
    "union_top5_idf_coverage",
    "oov_query_term_ratio",
    "max_missing_term_idf_norm",
    "distinctive_stem_union_ratio",
    "cjk_trigram_union_ratio",
    # 23..28: Cross-lingual, frame-stripped target, literals, numeric/symbol & multi-hop
    "is_cross_lingual",
    "target_clause_after_frame_idf_cov",
    "quoted_literal_hit_ratio",
    "num_symbol_preservation_ratio",
    "multi_hop_chunk_gain",
    "query_term_count_log",
)

FEATURE_NAMES_22D: tuple[str, ...] = FEATURE_NAMES_28D[6:]

_ABSTENTION_28D_SPECS: tuple[FeatureSpec, ...] = (
    ("ce_top1_logit_z", "float", None),
    ("ce_logit_margin_1_2", "float", None),
    ("ce_logit_margin_1_5", "float", None),
    ("ce_top3_logit_mean_z", "float", None),
    ("ce_top5_logit_std", "float", (0.0, None)),
    ("ce_prob_entropy_top5", "float", (0.0, 1.0)),
    ("dense_top1_z", "float", None),
    ("dense_top3_mean_z", "float", None),
    ("dense_margin_1_2_z", "float", None),
    ("dense_margin_1_5_z", "float", None),
    ("dense_rr_top1_cosine_z", "float", None),
    ("rrf_top1_norm", "float", (0.0, 1.0)),
    ("dense_lex_jaccard_top5", "float", (0.0, 1.0)),
    ("lex_bm25_top1_norm", "float", (0.0, 1.0)),
    ("top1_doc_concentration", "float", (0.0, 1.0)),
    ("union_top3_idf_coverage", "float", (0.0, 1.0)),
    ("max_single_chunk_idf_coverage", "float", (0.0, 1.0)),
    ("union_top5_idf_coverage", "float", (0.0, 1.0)),
    ("oov_query_term_ratio", "float", (0.0, 1.0)),
    ("max_missing_term_idf_norm", "float", (0.0, 1.0)),
    ("distinctive_stem_union_ratio", "float", (0.0, 1.0)),
    ("cjk_trigram_union_ratio", "float", (0.0, 1.0)),
    ("is_cross_lingual", "float", (0.0, 1.0)),
    ("target_clause_after_frame_idf_cov", "float", (0.0, 1.0)),
    ("quoted_literal_hit_ratio", "float", (0.0, 1.0)),
    ("num_symbol_preservation_ratio", "float", (0.0, 1.0)),
    ("multi_hop_chunk_gain", "float", (0.0, 1.0)),
    ("query_term_count_log", "float", (0.0, 5.0)),
)

FEATURE_SPECS: Mapping[str, tuple[FeatureSpec, ...]] = MappingProxyType(
    {
        "rerank_28d": _ABSTENTION_28D_SPECS,
        "hybrid_22d": _ABSTENTION_28D_SPECS[6:],
    }
)

ABSTENTION_SCHEMA_HASH: str = compute_feature_schema_hash(FEATURE_SPECS)

# Default per-model-family score distributions (overridden by calibrated JSON artifact).
DEFAULT_RERANKER_STATS: dict[str, tuple[float, float]] = {
    "bge-reranker-v2-m3": (0.0, 4.0),
    "bge-reranker-base": (0.0, 4.0),
    "bge-reranker-large": (0.0, 4.0),
    "qwen3-reranker": (0.0, 4.0),
    "default": (0.0, 4.0),
}

DEFAULT_EMBEDDER_STATS: dict[str, tuple[float, float]] = {
    "bge-m3": (0.59026, 0.04890),
    "bge-small-zh": (0.65641, 0.04391),
    "e5-small": (0.86316, 0.01862),
    "qwen3-embedding": (0.61145, 0.08146),
    "snowflake-arctic-embed-m": (0.58000, 0.06000),
    "snowflake-arctic-embed-l": (0.58000, 0.06000),
    "gte-multilingual": (0.62000, 0.05500),
    "nomic-embed-text": (0.62000, 0.05500),
    "default": (0.59026, 0.04890),
}

_FTS_PREFIXES: dict[str, str] = {
    "word": "w",
    "math": "m",
    "sym": "s",
    "num": "n",
    "c1": "c1",
    "c2": "c2",
    "c3": "c3",
}
_FTS_REFERENCES: dict[str, str] = {"exercise": "ex", "章": "ch", "节": "sec"}

_QUOTED_SPAN_RE = re.compile(r'["“「『《]([^"”」』》]{2,80})["”」』》]')
_HAN_RE = re.compile(r"[\u3400-\u9fff]")
_LATIN_RE = re.compile(r"[A-Za-z]")
_NUM_SYM_RE = re.compile(
    r"(?:(?<![A-Za-z0-9_])[-+]?\d+(?:\.\d+)?%?(?![A-Za-z0-9_])|"
    r"[∀∃≤≥≠≈∈∉⊂⊆∪∩∞±×÷∑∏∫∂∇]|"
    r"\\(?:forall|exists|leq|geq|neq|approx|in|notin|subset|infty|sum|prod|int|partial|nabla)\b)"
)
_EN_FRAME_RE = re.compile(
    r"^\s*(?:using\s+only|from|in|according\s+to|based\s+on|per)\s+"
    r"(?P<source_ref>[^,:;?!\n]{2,110}?)\s*[,:]\s*(?P<target>.+)$",
    re.IGNORECASE,
)
_ZH_FRAME_RE = re.compile(
    r"^\s*(?:仅?依据|根据|在|从)\s*《(?P<source_ref>[^》]{2,90})》[，,：:\s]*(?P<target>.+)$"
)
_DEFAULT_ARTIFACT_PATH = Path(__file__).with_name("abstention_calibrator.json")

_CALIBRATOR_CACHE: dict[str, Any] | None = None
_CALIBRATOR_CACHE_PATH: str | None = None
_CALIBRATOR_CACHE_MTIME_NS: int | None = None
_CALIBRATOR_CACHE_IS_ENVELOPE: bool = False


def raw_token_to_fts_term(token: str) -> str | None:
    """1:1 mirror of ``fts_tokens.encode_fts_tokens`` for zero-drift FTS5 vocab lookup."""
    if not token:
        return None
    if ":" not in token:
        return token
    category, _, value = token.partition(":")
    if category == "expr":
        digest = hashlib.sha1(value.encode("utf8"), usedforsecurity=False).hexdigest()[:10]
        return "e_" + digest
    if category == "reference":
        kind, _, number = value.partition(":")
        if kind in _FTS_REFERENCES:
            return f"r_{_FTS_REFERENCES[kind]}_{number.replace('.', '_')}"
        return None
    prefix = _FTS_PREFIXES.get(category)
    if prefix is not None:
        norm_val = value.lower() if category in {"word", "math", "sym"} else value
        return f"{prefix}_{norm_val.replace('.', '_')}"
    return None


def compute_smoothed_idf(df: int, total_docs: int) -> float:
    """Smoothed IDF ``log((N+1)/(df+1)) + 1``; OOV (``df=0``) receives maximum weight ``log(N+1) + 1``."""
    n = max(1, int(total_docs))
    d = max(0, int(df))
    return math.log((n + 1.0) / (d + 1.0)) + 1.0


def safe_logit(prob: float) -> float:
    """Convert a sigmoid probability in [0, 1] into unbounded logit space."""
    p = min(1.0 - 1e-6, max(1e-6, float(prob)))
    return math.log(p / (1.0 - p))


def safe_sigmoid(value: float) -> float:
    if value >= 0:
        z = math.exp(-min(60.0, value))
        return 1.0 / (1.0 + z)
    z = math.exp(max(-60.0, value))
    return z / (1.0 + z)


def _match_model_stats(model_name: str, table: Mapping[str, Sequence[float]]) -> tuple[float, float]:
    low = (model_name or "").strip().lower()
    for key, pair in table.items():
        if key != "default" and key in low:
            mu = float(pair[0])
            sigma = max(1e-4, float(pair[1]))
            return mu, sigma
    default = table.get("default", (0.0, 1.0))
    return float(default[0]), max(1e-4, float(default[1]))


def _dominant_lang(text: str) -> str:
    han = len(_HAN_RE.findall(text))
    latin = len(_LATIN_RE.findall(text))
    if han >= 3 and han >= latin / 4:
        return "zh"
    if latin >= 3:
        return "en"
    return "other"


def _node_text_and_meta(item: Any) -> tuple[str, dict[str, Any], float | None, float | None]:
    if isinstance(item, Mapping):
        text = str(item.get("text") or item.get("content") or "")
        meta = item.get("metadata") if isinstance(item.get("metadata"), dict) else {}
        raw_score = item.get("score")
        score = float(raw_score) if isinstance(raw_score, (int, float)) and math.isfinite(raw_score) else None
        raw_logit_val = item.get("raw_logit")
        raw_logit = (
            float(raw_logit_val)
            if isinstance(raw_logit_val, (int, float)) and math.isfinite(raw_logit_val)
            else None
        )
        return text, dict(meta), score, raw_logit
    node = getattr(item, "node", item)
    get_content = getattr(node, "get_content", None)
    if callable(get_content):
        try:
            text = str(get_content(metadata_mode="none"))
        except Exception:
            text = str(get_content())
    else:
        text = str(getattr(node, "text", None) or node)
    meta = getattr(node, "metadata", None)
    meta_dict = dict(meta) if isinstance(meta, Mapping) else {}
    raw_score = getattr(item, "score", None)
    score = float(raw_score) if isinstance(raw_score, (int, float)) and math.isfinite(raw_score) else None
    raw_logit_val = getattr(item, "raw_logit", None)
    raw_logit = (
        float(raw_logit_val)
        if isinstance(raw_logit_val, (int, float)) and math.isfinite(raw_logit_val)
        else None
    )
    return text, meta_dict, score, raw_logit


def _node_doc_id(meta: Mapping[str, Any], fallback_idx: int) -> str:
    for key in ("document_key", "material_id", "doc_id", "source_id", "file_name", "source", "title"):
        val = meta.get(key)
        if val is not None and str(val).strip():
            return str(val).strip()
    return f"doc_{fallback_idx}"


def _resolve_oov_idf(idf_weights: Mapping[str, float] | None, *, default_oov_idf: float | None = None) -> float:
    if default_oov_idf is not None and math.isfinite(default_oov_idf) and default_oov_idf > 0:
        return float(default_oov_idf)
    if idf_weights:
        explicit = idf_weights.get("__oov_idf__")
        if isinstance(explicit, (int, float)) and math.isfinite(explicit) and explicit > 0:
            return float(explicit)
        total_docs = idf_weights.get("__total_docs__")
        if isinstance(total_docs, (int, float)) and total_docs >= 1:
            return compute_smoothed_idf(0, int(total_docs))
        vals = [
            float(v)
            for k, v in idf_weights.items()
            if not str(k).startswith("__") and isinstance(v, (int, float)) and math.isfinite(v)
        ]
        if vals:
            return max(max(vals), 4.5)
    return 4.5


def _lookup_term_idf(
    tok: str,
    idf_weights: Mapping[str, float] | None,
    oov_idf: float,
) -> tuple[float, bool]:
    """Return ``(weight, is_oov)`` checking raw token first, then FTS5 encoded key; OOV gets ``oov_idf``."""
    if not idf_weights:
        return 1.0, False
    val = idf_weights.get(tok)
    if val is None:
        fts_key = raw_token_to_fts_term(tok)
        if fts_key is not None:
            val = idf_weights.get(fts_key)
    if val is None or not isinstance(val, (int, float)) or not math.isfinite(val):
        return oov_idf, True
    w = max(0.1, float(val))
    # Explicit oov_idf entry (df=0) is treated as OOV for ratio calculation.
    is_oov = w >= (oov_idf - 1e-6) and oov_idf > 1.05
    return w, is_oov


def _weighted_coverage(
    query_terms: set[str],
    passage_terms: set[str],
    idf_weights: Mapping[str, float] | None,
    *,
    default_oov_idf: float | None = None,
) -> float:
    if not query_terms:
        return 1.0
    if not idf_weights:
        return len(query_terms & passage_terms) / len(query_terms)
    oov_idf = _resolve_oov_idf(idf_weights, default_oov_idf=default_oov_idf)
    total_w = 0.0
    hit_w = 0.0
    for tok in query_terms:
        w, _ = _lookup_term_idf(tok, idf_weights, oov_idf)
        total_w += w
        if tok in passage_terms:
            hit_w += w
    return hit_w / total_w if total_w > 0 else 1.0


def _ce_logits_from_inputs(
    parsed: Sequence[tuple[str, dict[str, Any], float | None, float | None]],
    ce_logits: Sequence[float] | None,
    ce_scores: Sequence[float] | None,
) -> list[float]:
    if ce_logits is not None and len(ce_logits) > 0:
        return [float(x) for x in ce_logits[:5] if isinstance(x, (int, float)) and math.isfinite(x)]
    raw_from_hits = [rl for _, _, _, rl in parsed if rl is not None]
    if raw_from_hits:
        return raw_from_hits[:5]
    if ce_scores is not None and len(ce_scores) > 0:
        return [safe_logit(float(x)) for x in ce_scores[:5] if isinstance(x, (int, float)) and math.isfinite(x)]
    return [safe_logit(s) for _, _, s, _ in parsed if s is not None]


def _extract_num_symbols(text: str) -> set[str]:
    return {m.group(0).casefold() for m in _NUM_SYM_RE.finditer(text or "") if m.group(0)}


def extract_abstention_features(
    query: str,
    nodes: Sequence[Any],
    *,
    reranker_model: str = "",
    embedder_model: str = "",
    ce_scores: Sequence[float] | None = None,
    ce_logits: Sequence[float] | None = None,
    dense_scores: Sequence[float] | None = None,
    rrf_top1: float | None = None,
    dense_top5_ids: Sequence[Any] | None = None,
    lex_top5_ids: Sequence[Any] | None = None,
    idf_weights: Mapping[str, float] | None = None,
    reranker_stats: Mapping[str, Sequence[float]] | None = None,
    embedder_stats: Mapping[str, Sequence[float]] | None = None,
    **_unused: Any,
) -> dict[str, float]:
    """Compute the 18 v1 domain-agnostic abstention features in pure stdlib (<0.3 ms)."""
    from .pipelines.native.lexical_tokenizer import tokenize_lexical
    from .pipelines.native.rerank import (
        _distinctive_en_words,
        _en_stem_key,
        _extract_subject_terms,
        _fold_ascii,
        _source_identity,
        _strip_source_framing,
    )

    top_nodes = list(nodes[:5])
    parsed = [_node_text_and_meta(item) for item in top_nodes]
    texts = [t for t, _, _, _ in parsed]
    metas = [m for _, m, _, _ in parsed]

    # 1. Cross-encoder logits (features 0..3)
    logits = _ce_logits_from_inputs(parsed, ce_logits, ce_scores)
    mu_ce, sig_ce = _match_model_stats(reranker_model, reranker_stats or DEFAULT_RERANKER_STATS)
    if logits:
        l1 = logits[0]
        l2 = logits[1] if len(logits) >= 2 else (l1 - 4.0)
        top3_l = logits[:3]
        ce_top1_logit_z = (l1 - mu_ce) / sig_ce
        ce_logit_margin_1_2 = l1 - l2
        ce_top3_logit_mean = sum(top3_l) / len(top3_l)
        mean5 = sum(logits) / len(logits)
        ce_top5_logit_std = math.sqrt(sum((x - mean5) ** 2 for x in logits) / len(logits))
    else:
        ce_top1_logit_z = -3.0
        ce_logit_margin_1_2 = 0.0
        ce_top3_logit_mean = -6.0
        ce_top5_logit_std = 0.0

    # 2. Dense cosine distribution (features 4..5)
    d_vals = [
        float(x)
        for x in (dense_scores or [])[:5]
        if isinstance(x, (int, float)) and math.isfinite(x)
    ]
    mu_emb, sig_emb = _match_model_stats(embedder_model, embedder_stats or DEFAULT_EMBEDDER_STATS)
    if d_vals:
        dense_top1_z = (d_vals[0] - mu_emb) / sig_emb
        dense_margin_1_5 = d_vals[0] - d_vals[-1]
    else:
        dense_top1_z = 0.0
        dense_margin_1_5 = 0.0

    # 3. Dual-channel consistency & doc concentration (features 6..8)
    rrf_val = float(rrf_top1) if isinstance(rrf_top1, (int, float)) and math.isfinite(rrf_top1) else 0.0
    d_set = set(dense_top5_ids or [])
    l_set = set(lex_top5_ids or [])
    union_dl = d_set | l_set
    dense_lex_jaccard_top5 = (len(d_set & l_set) / len(union_dl)) if union_dl else 0.0

    if metas:
        doc_keys = [_node_doc_id(m, idx) for idx, m in enumerate(metas)]
        top1_doc = doc_keys[0]
        top1_doc_concentration = sum(1 for k in doc_keys if k == top1_doc) / len(doc_keys)
    else:
        top1_doc_concentration = 0.0

    # 4. Cross-chunk union lexical & IDF coverage (features 9..13)
    terms, trigrams, _ = _extract_subject_terms(query)
    chunk_tok_sets = [set(tokenize_lexical(txt)) for txt in texts]
    union_top3_toks: set[str] = set()
    for s in chunk_tok_sets[:3]:
        union_top3_toks.update(s)

    union_top3_idf_coverage = _weighted_coverage(terms, union_top3_toks, idf_weights)
    max_single_chunk_idf_coverage = (
        max((_weighted_coverage(terms, s, idf_weights) for s in chunk_tok_sets), default=0.0)
        if chunk_tok_sets
        else 0.0
    )

    distinctive = _distinctive_en_words(query, terms)
    if distinctive:
        q_stems = {_en_stem_key(t) for t in distinctive}
        union_stems = {_en_stem_key(t) for t in union_top3_toks if t.startswith("word:")}
        distinctive_stem_union_ratio = len(q_stems & union_stems) / max(1, len(q_stems))
    else:
        distinctive_stem_union_ratio = 1.0

    if trigrams:
        cjk_trigram_union_ratio = len(trigrams & union_top3_toks) / len(trigrams)
    else:
        cjk_trigram_union_ratio = 1.0

    q_lang = _dominant_lang(query)
    doc_lang = _dominant_lang(" ".join(texts[:3])[:2400]) if texts else "other"
    is_cross_lingual = 1.0 if (q_lang in {"zh", "en"} and doc_lang in {"zh", "en"} and q_lang != doc_lang) else 0.0

    # 5. Grafted-entity & source-framing structure features (features 14..17)
    stripped, had_frame = _strip_source_framing(query)
    m_en = _EN_FRAME_RE.match(query)
    m_zh = _ZH_FRAME_RE.match(query)
    source_ref = (m_en.group("source_ref") if m_en else (m_zh.group("source_ref") if m_zh else "")).strip()
    has_source_frame = 1.0 if (had_frame or bool(source_ref)) else 0.0

    if has_source_frame and source_ref and metas:
        framed_hit = any(bool(_source_identity(m, source_ref)) for m in metas)
        framed_source_hit = 1.0 if framed_hit else 0.0
    elif has_source_frame:
        framed_source_hit = 0.5
    else:
        framed_source_hit = 0.5

    if has_source_frame:
        target_text = stripped if had_frame else (
            m_en.group("target") if m_en else (m_zh.group("target") if m_zh else query)
        )
        t_terms, _, _ = _extract_subject_terms(target_text)
        target_clause_after_frame_idf_cov = _weighted_coverage(t_terms, union_top3_toks, idf_weights)
    else:
        target_clause_after_frame_idf_cov = union_top3_idf_coverage

    quoted = [q.strip() for q in _QUOTED_SPAN_RE.findall(query) if len(q.strip()) >= 2]
    if quoted:
        joined_top3_folded = _fold_ascii(" ".join(texts[:3])).casefold()
        union_stems_q = {_en_stem_key(t) for t in union_top3_toks if t.startswith("word:")}
        hits = 0
        for qspan in quoted:
            qf = _fold_ascii(qspan).casefold()
            if qf in joined_top3_folded:
                hits += 1
                continue
            q_toks = set(tokenize_lexical(qspan))
            if q_toks:
                q_word_stems = {_en_stem_key(t) for t in q_toks if t.startswith("word:")}
                if q_word_stems and len(q_word_stems & union_stems_q) / len(q_word_stems) >= 0.75:
                    hits += 1
                    continue
                if len(q_toks & union_top3_toks) / len(q_toks) >= 0.75:
                    hits += 1
        quoted_literal_hit_ratio = hits / len(quoted)
    else:
        quoted_literal_hit_ratio = 1.0

    return {
        "ce_top1_logit_z": round(float(ce_top1_logit_z), 6),
        "ce_logit_margin_1_2": round(float(ce_logit_margin_1_2), 6),
        "ce_top3_logit_mean": round(float(ce_top3_logit_mean), 6),
        "ce_top5_logit_std": round(float(ce_top5_logit_std), 6),
        "dense_top1_z": round(float(dense_top1_z), 6),
        "dense_margin_1_5": round(float(dense_margin_1_5), 6),
        "rrf_top1": round(float(rrf_val), 6),
        "dense_lex_jaccard_top5": round(float(dense_lex_jaccard_top5), 6),
        "top1_doc_concentration": round(float(top1_doc_concentration), 6),
        "union_top3_idf_coverage": round(float(union_top3_idf_coverage), 6),
        "max_single_chunk_idf_coverage": round(float(max_single_chunk_idf_coverage), 6),
        "distinctive_stem_union_ratio": round(float(distinctive_stem_union_ratio), 6),
        "cjk_trigram_union_ratio": round(float(cjk_trigram_union_ratio), 6),
        "is_cross_lingual": round(float(is_cross_lingual), 6),
        "has_source_frame": round(float(has_source_frame), 6),
        "framed_source_hit": round(float(framed_source_hit), 6),
        "target_clause_after_frame_idf_cov": round(float(target_clause_after_frame_idf_cov), 6),
        "quoted_literal_hit_ratio": round(float(quoted_literal_hit_ratio), 6),
    }


def extract_abstention_features_28d(
    query: str,
    nodes: Sequence[Any],
    *,
    reranker_model: str = "",
    embedder_model: str = "",
    ce_scores: Sequence[float] | None = None,
    ce_logits: Sequence[float] | None = None,
    dense_scores: Sequence[float] | None = None,
    dense_rr_top1_cosine: float | None = None,
    rrf_top1: float | None = None,
    lex_bm25_top1: float | None = None,
    dense_top5_ids: Sequence[Any] | None = None,
    lex_top5_ids: Sequence[Any] | None = None,
    idf_weights: Mapping[str, float] | None = None,
    reranker_stats: Mapping[str, Sequence[float]] | None = None,
    embedder_stats: Mapping[str, Sequence[float]] | None = None,
) -> dict[str, float]:
    """Compute the V2 28-feature abstention vector in pure stdlib (<0.4 ms)."""
    from .pipelines.native.lexical_tokenizer import tokenize_lexical
    from .pipelines.native.rerank import (
        _distinctive_en_words,
        _en_stem_key,
        _extract_subject_terms,
        _fold_ascii,
        _strip_source_framing,
    )

    top_nodes = list(nodes[:5])
    parsed = [_node_text_and_meta(item) for item in top_nodes]
    texts = [t for t, _, _, _ in parsed]
    metas = [m for _, m, _, _ in parsed]

    # 1..6: Cross-encoder raw-logit distribution
    logits = _ce_logits_from_inputs(parsed, ce_logits, ce_scores)
    mu_ce, sig_ce = _match_model_stats(reranker_model, reranker_stats or DEFAULT_RERANKER_STATS)
    if logits:
        l1 = logits[0]
        l2 = logits[1] if len(logits) >= 2 else (l1 - 4.0)
        l5 = logits[-1]
        top3_l = logits[:3]
        ce_top1_logit_z = (l1 - mu_ce) / sig_ce
        ce_logit_margin_1_2 = l1 - l2
        ce_logit_margin_1_5 = l1 - l5
        ce_top3_logit_mean_z = ((sum(top3_l) / len(top3_l)) - mu_ce) / sig_ce
        mean5 = sum(logits) / len(logits)
        ce_top5_logit_std = math.sqrt(sum((x - mean5) ** 2 for x in logits) / len(logits))
        max_l = max(logits)
        exps = [math.exp(max(-60.0, x - max_l)) for x in logits]
        z_sum = sum(exps) or 1.0
        probs = [e / z_sum for e in exps]
        if len(probs) >= 2:
            ent = -sum(p * math.log(max(1e-12, p)) for p in probs)
            ce_prob_entropy_top5 = ent / math.log(5.0)
        else:
            ce_prob_entropy_top5 = 0.0
    else:
        ce_top1_logit_z = -3.0
        ce_logit_margin_1_2 = 0.0
        ce_logit_margin_1_5 = 0.0
        ce_top3_logit_mean_z = -3.0
        ce_top5_logit_std = 0.0
        ce_prob_entropy_top5 = 1.0

    # 7..11: Model-family Z-normalized dense cosine distribution
    d_vals = [
        float(x)
        for x in (dense_scores or [])[:5]
        if isinstance(x, (int, float)) and math.isfinite(x)
    ]
    mu_emb, sig_emb = _match_model_stats(embedder_model, embedder_stats or DEFAULT_EMBEDDER_STATS)
    if d_vals:
        dense_top1_z = (d_vals[0] - mu_emb) / sig_emb
        top3_d = d_vals[:3]
        dense_top3_mean_z = ((sum(top3_d) / len(top3_d)) - mu_emb) / sig_emb
        d2 = d_vals[1] if len(d_vals) >= 2 else d_vals[0]
        dense_margin_1_2_z = (d_vals[0] - d2) / sig_emb
        dense_margin_1_5_z = (d_vals[0] - d_vals[-1]) / sig_emb
        # A lexical-only fusion winner has no observed cosine. Use the
        # model-family mean (neutral Z) instead of borrowing another hit's score.
        dense_rr_top1_cosine_z = (
            (float(dense_rr_top1_cosine) - mu_emb) / sig_emb
            if isinstance(dense_rr_top1_cosine, (int, float)) and math.isfinite(dense_rr_top1_cosine)
            else 0.0
        )
    else:
        dense_top1_z = 0.0
        dense_top3_mean_z = 0.0
        dense_margin_1_2_z = 0.0
        dense_margin_1_5_z = 0.0
        dense_rr_top1_cosine_z = 0.0

    # 12..15: Dual-channel fusion, BM25 & document concentration
    rrf_val = float(rrf_top1) if isinstance(rrf_top1, (int, float)) and math.isfinite(rrf_top1) else 0.0
    rrf_top1_norm = min(1.0, max(0.0, rrf_val / (2.0 / 61.0)))
    d_set = set(dense_top5_ids or [])
    l_set = set(lex_top5_ids or [])
    union_dl = d_set | l_set
    dense_lex_jaccard_top5 = (len(d_set & l_set) / len(union_dl)) if union_dl else 0.0

    bm25_raw = float(lex_bm25_top1) if isinstance(lex_bm25_top1, (int, float)) and math.isfinite(lex_bm25_top1) else 0.0
    lex_bm25_top1_norm = min(1.0, max(0.0, bm25_raw) / 14.0)

    if metas:
        doc_keys = [_node_doc_id(m, idx) for idx, m in enumerate(metas)]
        top1_doc = doc_keys[0]
        top1_doc_concentration = sum(1 for k in doc_keys if k == top1_doc) / len(doc_keys)
    else:
        top1_doc_concentration = 0.0

    # 16..22: Cross-chunk IDF coverage & OOV grafted-entity signals
    terms, trigrams, _ = _extract_subject_terms(query)
    chunk_tok_sets = [set(tokenize_lexical(txt)) for txt in texts]
    union_top3_toks: set[str] = set()
    for s in chunk_tok_sets[:3]:
        union_top3_toks.update(s)
    union_top5_toks: set[str] = set()
    for s in chunk_tok_sets[:5]:
        union_top5_toks.update(s)

    oov_idf = _resolve_oov_idf(idf_weights)
    union_top3_idf_coverage = _weighted_coverage(terms, union_top3_toks, idf_weights, default_oov_idf=oov_idf)
    union_top5_idf_coverage = _weighted_coverage(terms, union_top5_toks, idf_weights, default_oov_idf=oov_idf)
    max_single_chunk_idf_coverage = (
        max((_weighted_coverage(terms, s, idf_weights, default_oov_idf=oov_idf) for s in chunk_tok_sets), default=0.0)
        if chunk_tok_sets
        else 0.0
    )

    if terms and idf_weights:
        oov_count = 0
        max_missing_idf = 0.0
        for tok in terms:
            w, is_oov = _lookup_term_idf(tok, idf_weights, oov_idf)
            if is_oov:
                oov_count += 1
            if tok not in union_top3_toks and w > max_missing_idf:
                max_missing_idf = w
        oov_query_term_ratio = oov_count / len(terms)
        max_missing_term_idf_norm = min(1.0, max_missing_idf / max(1e-6, oov_idf))
    elif terms:
        missing_count = len(terms - union_top3_toks)
        oov_query_term_ratio = 0.0
        max_missing_term_idf_norm = 1.0 if missing_count > 0 else 0.0
    else:
        oov_query_term_ratio = 0.0
        max_missing_term_idf_norm = 0.0

    distinctive = _distinctive_en_words(query, terms)
    if distinctive:
        q_stems = {_en_stem_key(t) for t in distinctive}
        union_stems = {_en_stem_key(t) for t in union_top3_toks if t.startswith("word:")}
        distinctive_stem_union_ratio = len(q_stems & union_stems) / max(1, len(q_stems))
    else:
        distinctive_stem_union_ratio = 1.0

    if trigrams:
        cjk_trigram_union_ratio = len(trigrams & union_top3_toks) / len(trigrams)
    else:
        cjk_trigram_union_ratio = 1.0

    # 23..28: Cross-lingual, target clause, quoted literals, numeric/symbols, multi-hop, length
    q_lang = _dominant_lang(query)
    doc_lang = _dominant_lang(" ".join(texts[:3])[:2400]) if texts else "other"
    is_cross_lingual = 1.0 if (q_lang in {"zh", "en"} and doc_lang in {"zh", "en"} and q_lang != doc_lang) else 0.0

    stripped, had_frame = _strip_source_framing(query)
    m_en = _EN_FRAME_RE.match(query)
    m_zh = _ZH_FRAME_RE.match(query)
    if had_frame or m_en or m_zh:
        target_text = stripped if had_frame else (
            m_en.group("target") if m_en else (m_zh.group("target") if m_zh else query)
        )
        t_terms, _, _ = _extract_subject_terms(target_text)
        target_clause_after_frame_idf_cov = _weighted_coverage(
            t_terms, union_top3_toks, idf_weights, default_oov_idf=oov_idf
        )
    else:
        target_clause_after_frame_idf_cov = union_top3_idf_coverage

    quoted = [q.strip() for q in _QUOTED_SPAN_RE.findall(query) if len(q.strip()) >= 2]
    if quoted:
        joined_top3_folded = _fold_ascii(" ".join(texts[:3])).casefold()
        union_stems_q = {_en_stem_key(t) for t in union_top3_toks if t.startswith("word:")}
        hits = 0
        for qspan in quoted:
            qf = _fold_ascii(qspan).casefold()
            if qf in joined_top3_folded:
                hits += 1
                continue
            q_toks = set(tokenize_lexical(qspan))
            if q_toks:
                q_word_stems = {_en_stem_key(t) for t in q_toks if t.startswith("word:")}
                if q_word_stems and len(q_word_stems & union_stems_q) / len(q_word_stems) >= 0.75:
                    hits += 1
                    continue
                if len(q_toks & union_top3_toks) / len(q_toks) >= 0.75:
                    hits += 1
        quoted_literal_hit_ratio = hits / len(quoted)
    else:
        quoted_literal_hit_ratio = 1.0

    q_nums = _extract_num_symbols(query)
    if q_nums:
        u3_nums = _extract_num_symbols(" ".join(texts[:3]))
        num_symbol_preservation_ratio = len(q_nums & u3_nums) / len(q_nums)
    else:
        num_symbol_preservation_ratio = 1.0

    multi_hop_chunk_gain = max(0.0, union_top3_idf_coverage - max_single_chunk_idf_coverage)
    query_term_count_log = math.log1p(len(terms)) / 4.0

    return {
        "ce_top1_logit_z": round(float(ce_top1_logit_z), 6),
        "ce_logit_margin_1_2": round(float(ce_logit_margin_1_2), 6),
        "ce_logit_margin_1_5": round(float(ce_logit_margin_1_5), 6),
        "ce_top3_logit_mean_z": round(float(ce_top3_logit_mean_z), 6),
        "ce_top5_logit_std": round(float(ce_top5_logit_std), 6),
        "ce_prob_entropy_top5": round(float(ce_prob_entropy_top5), 6),
        "dense_top1_z": round(float(dense_top1_z), 6),
        "dense_top3_mean_z": round(float(dense_top3_mean_z), 6),
        "dense_margin_1_2_z": round(float(dense_margin_1_2_z), 6),
        "dense_margin_1_5_z": round(float(dense_margin_1_5_z), 6),
        "dense_rr_top1_cosine_z": round(float(dense_rr_top1_cosine_z), 6),
        "rrf_top1_norm": round(float(rrf_top1_norm), 6),
        "dense_lex_jaccard_top5": round(float(dense_lex_jaccard_top5), 6),
        "lex_bm25_top1_norm": round(float(lex_bm25_top1_norm), 6),
        "top1_doc_concentration": round(float(top1_doc_concentration), 6),
        "union_top3_idf_coverage": round(float(union_top3_idf_coverage), 6),
        "max_single_chunk_idf_coverage": round(float(max_single_chunk_idf_coverage), 6),
        "union_top5_idf_coverage": round(float(union_top5_idf_coverage), 6),
        "oov_query_term_ratio": round(float(oov_query_term_ratio), 6),
        "max_missing_term_idf_norm": round(float(max_missing_term_idf_norm), 6),
        "distinctive_stem_union_ratio": round(float(distinctive_stem_union_ratio), 6),
        "cjk_trigram_union_ratio": round(float(cjk_trigram_union_ratio), 6),
        "is_cross_lingual": round(float(is_cross_lingual), 6),
        "target_clause_after_frame_idf_cov": round(float(target_clause_after_frame_idf_cov), 6),
        "quoted_literal_hit_ratio": round(float(quoted_literal_hit_ratio), 6),
        "num_symbol_preservation_ratio": round(float(num_symbol_preservation_ratio), 6),
        "multi_hop_chunk_gain": round(float(multi_hop_chunk_gain), 6),
        "query_term_count_log": round(float(query_term_count_log), 6),
    }


def score_linear_platt(features: Mapping[str, float], model_spec: Mapping[str, Any]) -> float:
    """Evaluate a calibrated L2 logistic + Platt scaling model -> P(abstain) in [0, 1]."""
    names: Sequence[str] = model_spec["feature_names"]
    means: Sequence[float] = model_spec["feature_means"]
    stds: Sequence[float] = model_spec["feature_stds"]
    weights: Sequence[float] = model_spec["weights"]
    bias = float(model_spec["bias"])
    raw_margin = bias
    for name, mean, std, weight in zip(names, means, stds, weights):
        val = float(features.get(name, 0.0))
        z = (val - float(mean)) / max(1e-6, float(std))
        raw_margin += float(weight) * z
    platt_a = float(model_spec.get("platt_a", 1.0))
    platt_b = float(model_spec.get("platt_b", 0.0))
    return safe_sigmoid(platt_a * raw_margin + platt_b)


def _apply_isotonic(raw_score: float, xs: Sequence[float], ys: Sequence[float]) -> float:
    if not xs or not ys or len(xs) != len(ys):
        return safe_sigmoid(raw_score)
    if raw_score <= xs[0]:
        return float(ys[0])
    if raw_score >= xs[-1]:
        return float(ys[-1])
    lo, hi = 0, len(xs) - 1
    while lo + 1 < hi:
        mid = (lo + hi) // 2
        if xs[mid] <= raw_score:
            lo = mid
        else:
            hi = mid
    span = float(xs[hi]) - float(xs[lo])
    if span <= 1e-12:
        return float(ys[lo])
    frac = (raw_score - float(xs[lo])) / span
    return float(ys[lo]) + frac * (float(ys[hi]) - float(ys[lo]))


def score_shallow_gbdt(features: Mapping[str, float], model_spec: Mapping[str, Any]) -> float:
    """Evaluate compact array-packed shallow GBDT + Platt/Isotonic calibration -> P(abstain) in [0, 1]."""
    prob, _threshold = score_binary_gbdt(features, model_spec, default_input_domain="margin")
    return prob


def load_calibrator(path: Path | None = None) -> dict[str, Any] | None:
    """Load a calibrated JSON artifact (``envelope.v1`` via bus or legacy v1/v2) if active."""
    global _CALIBRATOR_CACHE, _CALIBRATOR_CACHE_PATH, _CALIBRATOR_CACHE_MTIME_NS, _CALIBRATOR_CACHE_IS_ENVELOPE
    target = Path(path) if path is not None else _DEFAULT_ARTIFACT_PATH
    enabled, _reason = is_calibrator_enabled("abstention")
    if not enabled:
        return get_calibrator_bus().load_envelope(
            "abstention",
            path=target,
            expected_feature_schema_hash=ABSTENTION_SCHEMA_HASH,
        )
    if not target.is_file():
        return None
    try:
        st = target.stat()
    except OSError:
        return None
    key = str(target)
    if _CALIBRATOR_CACHE_PATH == key and _CALIBRATOR_CACHE_MTIME_NS == st.st_mtime_ns:
        if _CALIBRATOR_CACHE_IS_ENVELOPE:
            return get_calibrator_bus().load_envelope(
                "abstention",
                path=target,
                expected_feature_schema_hash=ABSTENTION_SCHEMA_HASH,
            )
        if _CALIBRATOR_CACHE is not None:
            return _CALIBRATOR_CACHE
    if st.st_size > MAX_ENVELOPE_BYTES:
        return get_calibrator_bus().load_envelope(
            "abstention",
            path=target,
            expected_feature_schema_hash=ABSTENTION_SCHEMA_HASH,
        )
    try:
        data = json.loads(target.read_text(encoding="utf-8"))
    except Exception:
        return get_calibrator_bus().load_envelope(
            "abstention",
            path=target,
            expected_feature_schema_hash=ABSTENTION_SCHEMA_HASH,
        )
    if isinstance(data, Mapping) and data.get("schema_version") == ENVELOPE_SCHEMA_VERSION:
        _CALIBRATOR_CACHE = None
        _CALIBRATOR_CACHE_PATH = key
        _CALIBRATOR_CACHE_MTIME_NS = st.st_mtime_ns
        _CALIBRATOR_CACHE_IS_ENVELOPE = True
        return get_calibrator_bus().load_envelope(
            "abstention",
            path=target,
            expected_feature_schema_hash=ABSTENTION_SCHEMA_HASH,
        )
    if not isinstance(data, dict) or (
        data.get("status") != "calibrated"
        and data.get("schema_version")
        not in {"lucern.abstention_calibrator.v1", "lucern.abstention_calibrator.v2"}
    ):
        return None
    _CALIBRATOR_CACHE = data
    _CALIBRATOR_CACHE_PATH = key
    _CALIBRATOR_CACHE_MTIME_NS = st.st_mtime_ns
    _CALIBRATOR_CACHE_IS_ENVELOPE = False
    return data


def clear_calibrator_cache() -> None:
    global _CALIBRATOR_CACHE, _CALIBRATOR_CACHE_PATH, _CALIBRATOR_CACHE_MTIME_NS, _CALIBRATOR_CACHE_IS_ENVELOPE
    _CALIBRATOR_CACHE = None
    _CALIBRATOR_CACHE_PATH = None
    _CALIBRATOR_CACHE_MTIME_NS = None
    _CALIBRATOR_CACHE_IS_ENVELOPE = False
    get_calibrator_bus().clear_cache("abstention")


def _resolve_model_spec(models: Mapping[str, Any], mode: str) -> tuple[str, Mapping[str, Any]] | None:
    # Prefer exact match; seamlessly map between v1 (18d/14d) and v2 (28d/22d) aliases.
    fallbacks: dict[str, tuple[str, ...]] = {
        "rerank": ("rerank_28d", "rerank_18d"),
        "rerank_28d": ("rerank_28d", "rerank_18d"),
        "rerank_18d": ("rerank_28d", "rerank_18d"),
        "hybrid": ("hybrid_22d", "hybrid_14d"),
        "hybrid_22d": ("hybrid_22d", "hybrid_14d"),
        "hybrid_14d": ("hybrid_22d", "hybrid_14d"),
    }
    candidates = fallbacks.get(mode, (mode,))
    for key in candidates:
        spec = models.get(key)
        if isinstance(spec, Mapping):
            return key, spec
    return None


def predict_abstention(
    query: str,
    nodes: Sequence[Any],
    *,
    mode: str = "rerank_18d",
    calibrator_path: Path | None = None,
    artifact_path: Path | None = None,
    **feature_kwargs: Any,
) -> tuple[bool, float] | None:
    """Return ``(should_abstain, p_abstain)`` or ``None`` if no calibrated artifact is active."""
    artifact = load_calibrator(calibrator_path or artifact_path)
    if artifact is None:
        return None
    models = artifact.get("models") or {}
    resolved = _resolve_model_spec(models, mode)
    if resolved is None:
        return None
    resolved_key, spec = resolved
    aux = artifact.get("auxiliary_params") if isinstance(artifact.get("auxiliary_params"), Mapping) else {}
    eff_reranker_stats = aux.get("reranker_stats") or artifact.get("reranker_stats")
    eff_embedder_stats = aux.get("embedder_stats") or artifact.get("embedder_stats")
    model_type = str(spec.get("model_type") or "")
    use_v2 = model_type.startswith("shallow_gbdt") or resolved_key in {"rerank_28d", "hybrid_22d"}
    if use_v2:
        feats = extract_abstention_features_28d(
            query,
            nodes,
            reranker_stats=eff_reranker_stats,
            embedder_stats=eff_embedder_stats,
            **feature_kwargs,
        )
        p_abstain = score_shallow_gbdt(feats, spec)
    else:
        feats = extract_abstention_features(
            query,
            nodes,
            reranker_stats=eff_reranker_stats,
            embedder_stats=eff_embedder_stats,
            **feature_kwargs,
        )
        p_abstain = score_linear_platt(feats, spec)
    threshold = float(spec.get("threshold", 0.5))
    return (p_abstain >= threshold), round(p_abstain, 6)


def score_abstention_probability(
    query: str, nodes: Sequence[Any], *, mode: str, **feature_kwargs: Any,
) -> dict[str, bool | float] | None:
    """Expose the router's verdict mapping using the model's own threshold."""
    model = "hybrid_14d" if mode == "hybrid" else mode
    verdict = predict_abstention(query, nodes, mode=model, **feature_kwargs)
    if verdict is None:
        return None
    abstain, probability = verdict
    return {"abstain": abstain, "p_abstain": probability}
