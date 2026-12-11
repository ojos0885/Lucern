"""Pure-stdlib GBDT + isotonic/Platt inference kernels for ``calibrator_bus``.

Zero heavy runtime dependencies (0 torch / sklearn / onnxruntime / numpy / pymupdf / lxml).
"""
from __future__ import annotations

from collections.abc import Mapping, Sequence
import math
from typing import Any

from .schema import (
    ENVELOPE_SCHEMA_VERSION,
    MAX_TREE_INFERENCE_STEPS,
    CalibratorDecision,
)


def safe_sigmoid(value: float) -> float:
    """Numerically stable logistic sigmoid clamped to ``[-60, 60]``."""
    v = float(value)
    if not math.isfinite(v):
        return 0.5
    if v >= 0.0:
        z = math.exp(-min(60.0, v))
        return 1.0 / (1.0 + z)
    z = math.exp(max(-60.0, v))
    return z / (1.0 + z)


def softmax(logits: Sequence[float]) -> list[float]:
    """Numerically stable softmax over finite logits."""
    if not logits:
        return []
    clean = [float(x) if math.isfinite(float(x)) else 0.0 for x in logits]
    m = max(clean)
    exps = [math.exp(max(-60.0, min(60.0, x - m))) for x in clean]
    total = sum(exps) or 1.0
    return [v / total for v in exps]


def apply_isotonic(raw_score: float, xs: Sequence[float], ys: Sequence[float]) -> float:
    """Piecewise-linear isotonic interpolation with endpoint clamping."""
    if not xs or not ys or len(xs) != len(ys):
        return safe_sigmoid(raw_score)
    val = float(raw_score)
    if not math.isfinite(val):
        return 0.5
    x0 = float(xs[0])
    if val <= x0:
        return min(1.0, max(0.0, float(ys[0])))
    xn = float(xs[-1])
    if val >= xn:
        return min(1.0, max(0.0, float(ys[-1])))
    lo, hi = 0, len(xs) - 1
    while lo + 1 < hi:
        mid = (lo + hi) // 2
        if float(xs[mid]) <= val:
            lo = mid
        else:
            hi = mid
    span = float(xs[hi]) - float(xs[lo])
    if span <= 1e-12:
        return min(1.0, max(0.0, float(ys[lo])))
    frac = (val - float(xs[lo])) / span
    interp = float(ys[lo]) + frac * (float(ys[hi]) - float(ys[lo]))
    return min(1.0, max(0.0, interp))


def eval_compact_tree(
    x: Sequence[float],
    tree: Mapping[str, Sequence[Any]],
    *,
    max_steps: int = MAX_TREE_INFERENCE_STEPS,
) -> float:
    """Traverse an array-packed tree with bounded ``steps < max_steps`` (B8 loop guard)."""
    f_arr = tree["f"]
    t_arr = tree["t"]
    l_arr = tree["l"]
    r_arr = tree["r"]
    v_arr = tree["v"]
    n_nodes = len(f_arr)
    idx = 0
    steps = 0
    while 0 <= idx < n_nodes and steps < max_steps:
        f_idx = int(f_arr[idx])
        if f_idx < 0:
            return float(v_arr[idx])
        f_val = float(x[f_idx]) if 0 <= f_idx < len(x) else 0.0
        if not math.isfinite(f_val):
            f_val = 0.0
        idx = int(l_arr[idx]) if f_val <= float(t_arr[idx]) else int(r_arr[idx])
        steps += 1
    if 0 <= idx < len(v_arr) and int(f_arr[idx]) < 0:
        return float(v_arr[idx])
    return 0.0


def score_binary_gbdt(
    features: Mapping[str, float],
    spec: Mapping[str, Any],
    *,
    default_input_domain: str = "margin",
) -> tuple[float, float]:
    """Evaluate a compact shallow GBDT binary classifier with explicit ``input_domain``."""
    names: Sequence[str] = spec["feature_names"]
    vec = [float(features.get(name, 0.0)) for name in names]
    margin = float(spec.get("base_score", 0.0))
    lr = float(spec.get("learning_rate", 1.0))
    for tree in spec.get("trees") or ():
        margin += lr * eval_compact_tree(vec, tree)

    calib = spec.get("calibration")
    if isinstance(calib, Mapping):
        method = str(calib.get("method") or "sigmoid").lower()
        if method == "isotonic" and calib.get("isotonic_x") and calib.get("isotonic_y"):
            input_domain = str(calib.get("input_domain") or default_input_domain).strip().lower()
            cal_in = safe_sigmoid(margin) if input_domain == "sigmoid" else margin
            prob = apply_isotonic(cal_in, calib["isotonic_x"], calib["isotonic_y"])
        elif method == "platt":
            platt_a = float(calib.get("platt_a", 1.0))
            platt_b = float(calib.get("platt_b", 0.0))
            prob = safe_sigmoid(platt_a * margin + platt_b)
        else:
            prob = safe_sigmoid(margin)
    else:
        prob = safe_sigmoid(margin)

    threshold = float(spec.get("threshold", 0.5))
    return min(1.0, max(0.0, prob)), threshold


def score_ovr_gbdt(
    features: Mapping[str, float],
    spec: Mapping[str, Any],
) -> tuple[str, dict[str, float]]:
    """Evaluate a multi-class one-vs-rest shallow GBDT with temperature-scaled softmax."""
    names: Sequence[str] = spec["feature_names"]
    classes: Sequence[str] = spec["classes"]
    vec = [float(features.get(name, 0.0)) for name in names]
    lr = float(spec.get("learning_rate", 1.0))
    temperature = max(1e-3, float(spec.get("temperature", 1.0)))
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
        margin = base + lr * sum(eval_compact_tree(vec, tree) for tree in trees)
        logits.append(margin / temperature)

    probs = softmax(logits)
    prob_map = {str(cls): round(p, 6) for cls, p in zip(classes, probs)}
    best_idx = max(range(len(classes)), key=lambda i: probs[i])
    return str(classes[best_idx]), prob_map


def score_envelope_regime(
    envelope: Mapping[str, Any],
    *,
    regime: str,
    features: Mapping[str, float],
) -> CalibratorDecision:
    """Run inference on a validated ``envelope.v1`` mapping for the requested regime."""
    calibrator_id = str(envelope.get("calibrator_id") or "")
    model_gen = str(envelope.get("model_generation") or "v2_gbdt")
    schema_version = str(envelope.get("schema_version") or ENVELOPE_SCHEMA_VERSION)
    task_type = str(envelope.get("task_type") or "")
    models = envelope.get("models") or {}
    spec = models[regime]

    if task_type == "binary":
        prob, threshold = score_binary_gbdt(features, spec, default_input_domain="margin")
        labels = spec.get("class_labels") or ["negative", "positive"]
        neg_label, pos_label = str(labels[0]), str(labels[1])
        label = pos_label if prob >= threshold else neg_label
        probs = {
            neg_label: round(max(0.0, 1.0 - prob), 6),
            pos_label: round(prob, 6),
        }
        return CalibratorDecision(
            calibrator_id=calibrator_id,
            regime=regime,
            model_generation=model_gen,
            label=label,
            probability=round(prob, 6),
            probs=probs,
            threshold=threshold,
            used_fallback=False,
            fallback_reason="",
            schema_version=schema_version,
        )

    if task_type == "multiclass_ovr":
        label, probs = score_ovr_gbdt(features, spec)
        best_prob = float(probs.get(label, 0.0))
        threshold = float(spec.get("threshold", 0.5))
        return CalibratorDecision(
            calibrator_id=calibrator_id,
            regime=regime,
            model_generation=model_gen,
            label=label,
            probability=round(best_prob, 6),
            probs=probs,
            threshold=threshold,
            used_fallback=False,
            fallback_reason="",
            schema_version=schema_version,
        )

    raise ValueError(f"Unsupported task_type {task_type!r}")


__all__ = [
    "apply_isotonic",
    "eval_compact_tree",
    "safe_sigmoid",
    "score_binary_gbdt",
    "score_envelope_regime",
    "score_ovr_gbdt",
    "softmax",
]
