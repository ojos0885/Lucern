"""Zero-dependency 4-bucket PDF page OCR routing calibrator (<20 KB JSON, <0.15 ms/page).

Classifies PDF pages into four deterministic routing buckets strictly from 22 fast
pure ``pypdfium2 + pypdf`` page features (while maintaining backward compatibility
with v1 14d multinomial linear artifacts):
  - ``clean``: native text layer is clean; skip OCR/VLM repair
  - ``scan_empty``: scanned / image-only / sparse text page; route to OCR/VLM
  - ``garbled_text``: broken CMap / PUA / control-char / vertical river; route to repair
  - ``formula_review``: dense mathematical notation or Type1 shift anomalies; route to formula healer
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
)

OCR_BUCKETS: tuple[str, ...] = (
    "clean",
    "scan_empty",
    "garbled_text",
    "formula_review",
)

OCR_FEATURE_NAMES_14D: tuple[str, ...] = (
    "char_count",
    "whitespace_ratio",
    "pua_replacement_ratio",
    "control_char_ratio",
    "readable_word_ratio",
    "tiny_math_line_ratio",
    "max_vertical_river_lines",
    "isolated_cjk_ratio",
    "image_area_ratio",
    "drawings_count",
    "unbalanced_latex_count",
    "type1_shift_hits",
    "math_op_density",
    "font_embed_anomaly",
)

OCR_FEATURE_NAMES_22D: tuple[str, ...] = (
    "char_count",
    "non_ws_char_count_log",
    "whitespace_ratio",
    "pua_replacement_ratio",
    "control_char_ratio",
    "cid_escape_ratio",
    "readable_word_ratio",
    "tiny_math_line_ratio",
    "max_vertical_river_lines",
    "isolated_cjk_ratio",
    "cjk_char_ratio",
    "image_area_ratio",
    "full_page_image_flag",
    "drawings_count",
    "horizontal_rule_ratio",
    "unbalanced_latex_count",
    "type1_shift_hits",
    "math_op_density",
    "math_font_ratio",
    "missing_tounicode_font_ratio",
    "bbox_overlap_ratio",
    "avg_chars_per_line",
)

_PAGE_22D_SPECS: tuple[FeatureSpec, ...] = (
    ("char_count", "int", (0, None)),
    ("non_ws_char_count_log", "float", (0.0, 16.0)),
    ("whitespace_ratio", "float", (0.0, 1.0)),
    ("pua_replacement_ratio", "float", (0.0, 1.0)),
    ("control_char_ratio", "float", (0.0, 1.0)),
    ("cid_escape_ratio", "float", (0.0, 1.0)),
    ("readable_word_ratio", "float", (0.0, 1.0)),
    ("tiny_math_line_ratio", "float", (0.0, 1.0)),
    ("max_vertical_river_lines", "int", (0, None)),
    ("isolated_cjk_ratio", "float", (0.0, 1.0)),
    ("cjk_char_ratio", "float", (0.0, 1.0)),
    ("image_area_ratio", "float", (0.0, 1.0)),
    ("full_page_image_flag", "float", (0.0, 1.0)),
    ("drawings_count", "int", (0, 2000)),
    ("horizontal_rule_ratio", "float", (0.0, 1.0)),
    ("unbalanced_latex_count", "int", (0, None)),
    ("type1_shift_hits", "int", (0, None)),
    ("math_op_density", "float", (0.0, 1.0)),
    ("math_font_ratio", "float", (0.0, 1.0)),
    ("missing_tounicode_font_ratio", "float", (0.0, 1.0)),
    ("bbox_overlap_ratio", "float", (0.0, 1.0)),
    ("avg_chars_per_line", "float", (0.0, None)),
)

FEATURE_SPECS: Mapping[str, tuple[FeatureSpec, ...]] = MappingProxyType(
    {
        "page_22d": _PAGE_22D_SPECS,
    }
)

OCR_SCHEMA_HASH: str = compute_feature_schema_hash(FEATURE_SPECS)

DEFAULT_REGION_REVIEW_THRESHOLDS: dict[str, float] = {
    "formula_review": 0.34,
    "garbled_text": 0.40,
    "scan_empty": 0.30,
}

_DEFAULT_ARTIFACT_PATH = Path(__file__).with_name("ocr_bucket_calibrator.json")
_CACHE: dict[str, Any] | None = None
_CACHE_PATH: str | None = None
_CACHE_MTIME_NS: int | None = None
_CACHE_IS_ENVELOPE: bool = False


def _softmax(logits: Sequence[float]) -> list[float]:
    m = max(logits)
    exps = [math.exp(max(-60.0, min(60.0, x - m))) for x in logits]
    s = sum(exps) or 1.0
    return [v / s for v in exps]


def _feature_lookup(features: Mapping[str, float], name: str) -> float:
    if name in features:
        return float(features[name])
    if name == "font_embed_anomaly":
        return float(features.get("missing_tounicode_font_ratio", 0.0))
    if name == "missing_tounicode_font_ratio":
        return float(features.get("font_embed_anomaly", 0.0))
    return 0.0


def _eval_compact_tree(x: Sequence[float], tree: Mapping[str, Sequence[Any]]) -> float:
    return _bus_eval_compact_tree(x, tree)


def score_ocr_buckets(
    features: Mapping[str, float],
    spec: Mapping[str, Any],
) -> tuple[str, dict[str, float]]:
    """Evaluate a calibrated 4-class linear (v1) or OvR shallow GBDT (v2/envelope.v1) model."""
    names: Sequence[str] = spec["feature_names"]
    classes: Sequence[str] = spec["classes"]
    model_type = str(spec.get("model_type") or "multinomial_linear")
    temperature = max(1e-3, float(spec.get("temperature", 1.0)))

    if model_type in {"ovr_shallow_gbdt", "ovr_shallow_gbdt_v2"}:
        x = [_feature_lookup(features, name) for name in names]
        lr = float(spec.get("learning_rate", 1.0))
        base_scores: Sequence[float] = spec.get("base_scores") or [0.0] * len(classes)
        class_trees = spec.get("class_trees") or {}
        logits: list[float] = []
        for idx, cls in enumerate(classes):
            base = float(base_scores[idx]) if idx < len(base_scores) else 0.0
            trees = (
                class_trees.get(cls, ())
                if isinstance(class_trees, Mapping)
                else (class_trees[idx] if idx < len(class_trees) else ())
            )
            margin = base + lr * sum(_eval_compact_tree(x, tree) for tree in trees)
            logits.append(margin / temperature)
    else:
        means: Sequence[float] = spec["feature_means"]
        stds: Sequence[float] = spec["feature_stds"]
        weights: Sequence[Sequence[float]] = spec["weights"]
        biases: Sequence[float] = spec["biases"]
        z = [
            (_feature_lookup(features, name) - float(mu)) / max(1e-6, float(sd))
            for name, mu, sd in zip(names, means, stds)
        ]
        logits = [
            (float(b) + sum(float(wj) * xj for wj, xj in zip(w_row, z))) / temperature
            for w_row, b in zip(weights, biases)
        ]

    probs = _softmax(logits)
    prob_map = {cls: round(p, 6) for cls, p in zip(classes, probs)}
    best_idx = max(range(len(classes)), key=lambda i: probs[i])
    return str(classes[best_idx]), prob_map


_PUA_RE = re.compile(r"[\ufffd\ue000-\uf8ff]")
_CTRL_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f]")
_CID_RE = re.compile(r"\(cid:\d+\)")
_WORD_RE = re.compile(r"[A-Za-z]{2,}|[\u4e00-\u9fff]{2,}")
_MATH_OP_RE = re.compile(r"[∫∑∏√∂∇≈≠≤≥∞±×÷∈∉⊂⊆∪∩∀∃⇒⇔→←λμσφωπΔΣΩ]")
_TYPE1_RE = re.compile(
    r"(?:(?<![A-Za-z])[a-zA-Z]\s*\.[a-zA-Z0-9,\s]{1,12}/(?![A-Za-z0-9/])|"
    r"(?<![A-Za-z])[a-zA-Z](?![A-Za-z])\s+D\s+[-+]?\d|"
    r"[a-zA-Z0-9)\]]\s*[¤¥£]\s*[-+]?[a-zA-Z0-9])"
)
_TINY_LINE_RE = re.compile(r"^[A-Za-z0-9+\-=()/∫∑∂]{1,2}$")
_CJK_CHAR_RE = re.compile(r"[\u4e00-\u9fff]")
_ISOLATED_CJK_RE = re.compile(r"(?<![\u4e00-\u9fff])[\u4e00-\u9fff](?![\u4e00-\u9fff])")


def extract_ocr_page_features_22d(
    text: str,
    *,
    raw_text_before_repair: str | None = None,
    image_area_ratio: float = 0.0,
    full_page_image_flag: float | None = None,
    drawings_count: int = 0,
    horizontal_rule_ratio: float = 0.0,
    math_font_ratio: float = 0.0,
    missing_tounicode_font_ratio: float = 0.0,
    bbox_overlap_ratio: float = 0.0,
    font_embed_anomaly: float = 0.0,
) -> dict[str, float]:
    """Compute the 22 pure-stdlib + PdfBackend page features (0 PyMuPDF)."""
    raw = str(text or "")
    pre_repair = str(raw_text_before_repair) if raw_text_before_repair is not None else raw
    n_chars = len(raw)
    denom = max(1, n_chars)
    ws = sum(1 for ch in raw if ch.isspace())
    non_ws_raw = max(0, n_chars - ws)
    non_ws = max(1, non_ws_raw)
    pua = len(_PUA_RE.findall(raw))
    ctrl = len(_CTRL_RE.findall(raw))
    cid_hits = len(_CID_RE.findall(raw))
    words = _WORD_RE.findall(raw)
    word_chars = sum(len(w) for w in words)

    lines = [ln.strip() for ln in raw.splitlines() if ln.strip()]
    tiny_lines = sum(1 for ln in lines if _TINY_LINE_RE.match(ln))
    max_river = 0
    cur_river = 0
    for ln in lines:
        if _TINY_LINE_RE.match(ln):
            cur_river += 1
            if cur_river > max_river:
                max_river = cur_river
        else:
            cur_river = 0

    cjk_total = len(_CJK_CHAR_RE.findall(raw))
    iso_cjk = len(_ISOLATED_CJK_RE.findall(raw)) if cjk_total > 0 else 0
    unbalanced = (raw.count("$") % 2) + abs(raw.count(r"\begin{") - raw.count(r"\end{"))
    type1_hits = len(_TYPE1_RE.findall(pre_repair))
    math_ops = len(_MATH_OP_RE.findall(raw))

    clamped_img_ratio = float(max(0.0, min(1.0, image_area_ratio)))
    if full_page_image_flag is None:
        eff_full_img = 1.0 if clamped_img_ratio >= 0.65 else 0.0
    else:
        eff_full_img = 1.0 if float(full_page_image_flag) >= 0.5 else 0.0
    eff_missing_tounicode = (
        float(missing_tounicode_font_ratio)
        if missing_tounicode_font_ratio > 0.0
        else float(font_embed_anomaly)
    )

    return {
        "char_count": float(n_chars),
        "non_ws_char_count_log": math.log1p(non_ws_raw),
        "whitespace_ratio": ws / denom,
        "pua_replacement_ratio": pua / denom,
        "control_char_ratio": ctrl / denom,
        "cid_escape_ratio": (cid_hits * 7.0) / denom,
        "readable_word_ratio": min(1.0, word_chars / non_ws),
        "tiny_math_line_ratio": tiny_lines / max(1, len(lines)),
        "max_vertical_river_lines": float(max_river),
        "isolated_cjk_ratio": (iso_cjk / cjk_total) if cjk_total > 0 else 0.0,
        "cjk_char_ratio": (cjk_total / non_ws) if non_ws_raw > 0 else 0.0,
        "image_area_ratio": clamped_img_ratio,
        "full_page_image_flag": eff_full_img,
        "drawings_count": float(min(2000, max(0, drawings_count))),
        "horizontal_rule_ratio": float(max(0.0, min(1.0, horizontal_rule_ratio))),
        "unbalanced_latex_count": float(unbalanced),
        "type1_shift_hits": float(type1_hits),
        "math_op_density": math_ops / denom,
        "math_font_ratio": float(max(0.0, min(1.0, math_font_ratio))),
        "missing_tounicode_font_ratio": float(max(0.0, min(1.0, eff_missing_tounicode))),
        "bbox_overlap_ratio": float(max(0.0, min(1.0, bbox_overlap_ratio))),
        "avg_chars_per_line": float(non_ws_raw) / max(1, len(lines)) if lines else 0.0,
    }


def extract_ocr_page_features_14d(
    text: str,
    *,
    raw_text_before_repair: str | None = None,
    image_area_ratio: float = 0.0,
    drawings_count: int = 0,
    font_embed_anomaly: float = 0.0,
) -> dict[str, float]:
    """Compute the legacy 14d page features (with fixed ``isolated_cjk_ratio``)."""
    feats22 = extract_ocr_page_features_22d(
        text,
        raw_text_before_repair=raw_text_before_repair,
        image_area_ratio=image_area_ratio,
        drawings_count=drawings_count,
        font_embed_anomaly=font_embed_anomaly,
    )
    return {
        "char_count": feats22["char_count"],
        "whitespace_ratio": feats22["whitespace_ratio"],
        "pua_replacement_ratio": feats22["pua_replacement_ratio"],
        "control_char_ratio": feats22["control_char_ratio"],
        "readable_word_ratio": feats22["readable_word_ratio"],
        "tiny_math_line_ratio": feats22["tiny_math_line_ratio"],
        "max_vertical_river_lines": feats22["max_vertical_river_lines"],
        "isolated_cjk_ratio": feats22["isolated_cjk_ratio"],
        "image_area_ratio": feats22["image_area_ratio"],
        "drawings_count": feats22["drawings_count"],
        "unbalanced_latex_count": feats22["unbalanced_latex_count"],
        "type1_shift_hits": feats22["type1_shift_hits"],
        "math_op_density": feats22["math_op_density"],
        "font_embed_anomaly": float(font_embed_anomaly),
    }


def load_ocr_calibrator(path: Path | None = None) -> dict[str, Any] | None:
    global _CACHE, _CACHE_PATH, _CACHE_MTIME_NS, _CACHE_IS_ENVELOPE
    target = Path(path) if path is not None else _DEFAULT_ARTIFACT_PATH
    enabled, _reason = is_calibrator_enabled("ocr")
    if not enabled:
        return get_calibrator_bus().load_envelope(
            "ocr",
            path=target,
            expected_feature_schema_hash=OCR_SCHEMA_HASH,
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
                "ocr",
                path=target,
                expected_feature_schema_hash=OCR_SCHEMA_HASH,
            )
        if _CACHE is not None:
            return _CACHE
    if st.st_size > MAX_ENVELOPE_BYTES:
        return get_calibrator_bus().load_envelope(
            "ocr",
            path=target,
            expected_feature_schema_hash=OCR_SCHEMA_HASH,
        )
    try:
        data = json.loads(target.read_text(encoding="utf-8"))
    except Exception:
        return get_calibrator_bus().load_envelope(
            "ocr",
            path=target,
            expected_feature_schema_hash=OCR_SCHEMA_HASH,
        )
    if isinstance(data, Mapping) and data.get("schema_version") == ENVELOPE_SCHEMA_VERSION:
        _CACHE = None
        _CACHE_PATH = key
        _CACHE_MTIME_NS = st.st_mtime_ns
        _CACHE_IS_ENVELOPE = True
        return get_calibrator_bus().load_envelope(
            "ocr",
            path=target,
            expected_feature_schema_hash=OCR_SCHEMA_HASH,
        )
    if not isinstance(data, dict) or data.get("status") != "calibrated":
        return None
    _CACHE = data
    _CACHE_PATH = key
    _CACHE_MTIME_NS = st.st_mtime_ns
    _CACHE_IS_ENVELOPE = False
    return data


def clear_ocr_calibrator_cache() -> None:
    global _CACHE, _CACHE_PATH, _CACHE_MTIME_NS, _CACHE_IS_ENVELOPE
    _CACHE = None
    _CACHE_PATH = None
    _CACHE_MTIME_NS = None
    _CACHE_IS_ENVELOPE = False
    get_calibrator_bus().clear_cache("ocr")


def get_region_review_thresholds(path: Path | None = None) -> dict[str, float]:
    """Resolve region review thresholds (Patch #2 / V5):
    ``auxiliary_params.region_review_thresholds`` -> ``auxiliary_params.region_thresholds``
    -> top-level ``region_review_thresholds`` -> top-level ``region_thresholds`` -> defaults.
    """
    art = load_ocr_calibrator(path)
    if isinstance(art, Mapping):
        aux = art.get("auxiliary_params")
        if isinstance(aux, Mapping):
            for key in ("region_review_thresholds", "region_thresholds"):
                reg = aux.get(key)
                if isinstance(reg, Mapping) and len(reg) > 0:
                    return {str(k): float(v) for k, v in reg.items()}
        for key in ("region_review_thresholds", "region_thresholds"):
            legacy_reg = art.get(key)
            if isinstance(legacy_reg, Mapping) and len(legacy_reg) > 0:
                return {str(k): float(v) for k, v in legacy_reg.items()}
    return dict(DEFAULT_REGION_REVIEW_THRESHOLDS)


def predict_ocr_bucket(
    features: Mapping[str, float],
    *,
    calibrator_path: Path | None = None,
) -> tuple[str, dict[str, float]] | None:
    """Return ``(bucket, class_probs)`` or ``None`` if no calibrated artifact is active."""
    art = load_ocr_calibrator(calibrator_path)
    if art is None:
        return None
    if art.get("schema_version") == ENVELOPE_SCHEMA_VERSION:
        models = art.get("models")
        spec = models.get("page_22d") if isinstance(models, Mapping) else None
    else:
        spec = art.get("model")
        if not isinstance(spec, Mapping) and isinstance(art.get("models"), Mapping):
            spec = art["models"].get("page_22d")
    if not isinstance(spec, Mapping):
        return None
    return score_ocr_buckets(features, spec)
