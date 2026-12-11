"""Pure-stdlib schema, canonical hashing, and DAG validation for ``lucern.calibrator.envelope.v1``.

Zero heavy runtime dependencies (0 torch / sklearn / onnxruntime / numpy / pymupdf / lxml).
"""
from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
import hashlib
import hmac
import json
import math
from typing import Any

ENVELOPE_SCHEMA_VERSION = "lucern.calibrator.envelope.v1"
MAX_ENVELOPE_BYTES = 51_200
MAX_PACK_BYTES = 48_000
MAX_TREE_DEPTH = 8
MAX_PACK_TREE_DEPTH = 3
MAX_TREE_INFERENCE_STEPS = 16
MAX_BINARY_TREES = 48
MAX_OVR_TOTAL_TREES = 64

VALID_TASK_TYPES = frozenset({"binary", "multiclass_ovr"})
VALID_INPUT_DOMAINS = frozenset({"margin", "sigmoid"})
VALID_CALIBRATION_METHODS = frozenset({"isotonic", "platt", "sigmoid"})
VALID_FEATURE_DTYPES = frozenset({"float", "int", "bool"})

FeatureBounds = tuple[float | None, float | None] | None
FeatureSpec = tuple[str, str, FeatureBounds]


@dataclass(frozen=True, slots=True)
class CalibratorDecision:
    """Structured inference result returned by ``calibrator_bus``."""

    calibrator_id: str
    regime: str
    model_generation: str
    label: str
    probability: float
    probs: dict[str, float] = field(default_factory=dict)
    threshold: float = 0.5
    used_fallback: bool = False
    fallback_reason: str = ""
    schema_version: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "calibrator_id": self.calibrator_id,
            "regime": self.regime,
            "model_generation": self.model_generation,
            "label": self.label,
            "probability": self.probability,
            "probs": dict(self.probs),
            "threshold": self.threshold,
            "used_fallback": self.used_fallback,
            "fallback_reason": self.fallback_reason,
            "schema_version": self.schema_version,
        }


def _is_finite_number(val: Any) -> bool:
    return isinstance(val, (int, float)) and not isinstance(val, bool) and math.isfinite(float(val))


def _is_strict_int(val: Any) -> bool:
    return isinstance(val, int) and not isinstance(val, bool)


def _canonical_feature_entry(spec: FeatureSpec) -> list[Any]:
    if not isinstance(spec, (tuple, list)) or len(spec) != 3:
        raise ValueError(f"Invalid FeatureSpec entry: {spec!r}")
    name, dtype, bounds = spec
    if not isinstance(name, str) or not name:
        raise ValueError(f"Invalid feature name in spec: {spec!r}")
    if dtype not in VALID_FEATURE_DTYPES:
        raise ValueError(f"Invalid feature dtype {dtype!r} for {name!r}")
    if bounds is None:
        canon_bounds: list[float | None] | None = None
    else:
        if not isinstance(bounds, (tuple, list)) or len(bounds) != 2:
            raise ValueError(f"Invalid feature bounds {bounds!r} for {name!r}")
        lo, hi = bounds
        canon_lo = float(lo) if lo is not None else None
        canon_hi = float(hi) if hi is not None else None
        if canon_lo is not None and not math.isfinite(canon_lo):
            raise ValueError(f"Non-finite lower bound for {name!r}")
        if canon_hi is not None and not math.isfinite(canon_hi):
            raise ValueError(f"Non-finite upper bound for {name!r}")
        if canon_lo is not None and canon_hi is not None and canon_lo > canon_hi:
            raise ValueError(f"Inverted bounds for {name!r}: {bounds!r}")
        canon_bounds = [canon_lo, canon_hi]
    return [str(name), str(dtype), canon_bounds]


def compute_feature_schema_hash(
    feature_specs: Mapping[str, Sequence[FeatureSpec]] | Sequence[FeatureSpec],
) -> str:
    """Compute canonical SHA256 over multi-regime (Patch #9) or flat ``FEATURE_SPECS``."""
    if isinstance(feature_specs, Mapping):
        if not feature_specs:
            raise ValueError("feature_specs mapping cannot be empty")
        canonical_obj: Any = {
            str(regime): [_canonical_feature_entry(item) for item in specs]
            for regime, specs in sorted(feature_specs.items(), key=lambda kv: str(kv[0]))
        }
    else:
        if not feature_specs:
            raise ValueError("feature_specs sequence cannot be empty")
        canonical_obj = [_canonical_feature_entry(item) for item in feature_specs]
    raw = json.dumps(canonical_obj, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def compute_envelope_sha256(env: Mapping[str, Any]) -> str:
    """Compute canonical SHA256 over ``calibrator_id``, ``feature_schema_hash``, ``task_type``,
    ``auxiliary_params``, ``fallback_defaults``, and ``models``."""
    payload = {
        "calibrator_id": env["calibrator_id"],
        "feature_schema_hash": env["feature_schema_hash"],
        "task_type": env["task_type"],
        "auxiliary_params": env.get("auxiliary_params", {}),
        "fallback_defaults": env["fallback_defaults"],
        "models": env["models"],
    }
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode("utf-8")
    return hashlib.sha256(canonical).hexdigest()


def validate_tree_structure(
    tree: Any,
    *,
    n_features: int,
    max_depth: int = MAX_TREE_DEPTH,
) -> tuple[bool, str]:
    """Validate array-packed GBDT tree: lengths, finite floats, indices, DAG acyclicity, and max depth."""
    if not isinstance(tree, Mapping):
        return False, "tree_not_mapping"
    for key in ("f", "t", "l", "r", "v"):
        arr = tree.get(key)
        if not isinstance(arr, Sequence) or isinstance(arr, (str, bytes, bytearray)):
            return False, f"tree_missing_or_invalid_{key}"
    f_arr = tree["f"]
    t_arr = tree["t"]
    l_arr = tree["l"]
    r_arr = tree["r"]
    v_arr = tree["v"]
    n_nodes = len(f_arr)
    if n_nodes == 0:
        return False, "tree_empty"
    if not (len(t_arr) == len(l_arr) == len(r_arr) == len(v_arr) == n_nodes):
        return False, "tree_length_mismatch"

    for i in range(n_nodes):
        if not (_is_strict_int(f_arr[i]) and _is_strict_int(l_arr[i]) and _is_strict_int(r_arr[i])):
            return False, "tree_non_int_topology"
        if not (_is_finite_number(t_arr[i]) and _is_finite_number(v_arr[i])):
            return False, "tree_non_finite_value"
        f_idx = int(f_arr[i])
        if f_idx >= 0:
            if f_idx >= n_features:
                return False, "tree_feature_out_of_range"
            l_idx = int(l_arr[i])
            r_idx = int(r_arr[i])
            if not (0 <= l_idx < n_nodes and 0 <= r_idx < n_nodes):
                return False, "tree_child_out_of_range"

    # Iterative DFS from root node 0 to enforce acyclicity and depth <= max_depth.
    stack: list[tuple[int, int, frozenset[int]]] = [(0, 0, frozenset())]
    while stack:
        node, depth, ancestors = stack.pop()
        if node < 0 or node >= n_nodes:
            return False, "tree_node_out_of_range"
        if node in ancestors:
            return False, "tree_cycle_detected"
        if depth > max_depth:
            return False, "tree_depth_exceeded"
        f_idx = int(f_arr[node])
        if f_idx < 0:
            continue
        next_ancestors = ancestors | {node}
        stack.append((int(l_arr[node]), depth + 1, next_ancestors))
        stack.append((int(r_arr[node]), depth + 1, next_ancestors))

    return True, ""


def _validate_binary_model_spec(
    spec: Mapping[str, Any],
    *,
    max_tree_depth: int,
) -> tuple[bool, str]:
    model_type = str(spec.get("model_type") or "")
    if model_type not in {"shallow_gbdt_v2", "shallow_gbdt", "shallow_gbdt_platt"}:
        return False, "invalid_binary_model_type"
    fnames = spec.get("feature_names")
    if not isinstance(fnames, Sequence) or isinstance(fnames, (str, bytes)) or len(fnames) == 0:
        return False, "invalid_feature_names"
    if not all(isinstance(n, str) and n for n in fnames):
        return False, "invalid_feature_name_entry"
    for num_key in ("base_score", "learning_rate", "threshold"):
        if not _is_finite_number(spec.get(num_key)):
            return False, f"invalid_{num_key}"
    labels = spec.get("class_labels")
    if not isinstance(labels, Sequence) or isinstance(labels, (str, bytes)) or len(labels) != 2:
        return False, "invalid_class_labels"
    if not all(isinstance(lbl, str) and lbl for lbl in labels):
        return False, "invalid_class_label_entry"
    trees = spec.get("trees")
    if not isinstance(trees, Sequence) or isinstance(trees, (str, bytes)):
        return False, "invalid_trees_sequence"
    for tree in trees:
        ok, err = validate_tree_structure(tree, n_features=len(fnames), max_depth=max_tree_depth)
        if not ok:
            return False, err

    calib = spec.get("calibration")
    if not isinstance(calib, Mapping):
        return False, "missing_calibration"
    method = str(calib.get("method") or "").lower()
    if method not in VALID_CALIBRATION_METHODS:
        return False, "invalid_calibration_method"
    input_domain = str(calib.get("input_domain") or "").lower()
    if input_domain not in VALID_INPUT_DOMAINS:
        return False, "invalid_calibration_input_domain"
    if method == "isotonic":
        xs = calib.get("isotonic_x")
        ys = calib.get("isotonic_y")
        if (
            not isinstance(xs, Sequence)
            or isinstance(xs, (str, bytes))
            or not isinstance(ys, Sequence)
            or isinstance(ys, (str, bytes))
            or len(xs) < 2
            or len(xs) != len(ys)
        ):
            return False, "invalid_isotonic_table"
        if not all(_is_finite_number(x) for x in xs) or not all(_is_finite_number(y) for y in ys):
            return False, "non_finite_isotonic_table"
        for i in range(len(xs) - 1):
            if float(xs[i]) > float(xs[i + 1]):
                return False, "unsorted_isotonic_x"
    elif method == "platt":
        if not (_is_finite_number(calib.get("platt_a")) and _is_finite_number(calib.get("platt_b"))):
            return False, "invalid_platt_params"
    return True, ""


def _validate_ovr_model_spec(
    spec: Mapping[str, Any],
    *,
    max_tree_depth: int,
) -> tuple[bool, str]:
    model_type = str(spec.get("model_type") or "")
    if model_type not in {"ovr_shallow_gbdt_v2", "ovr_shallow_gbdt"}:
        return False, "invalid_ovr_model_type"
    fnames = spec.get("feature_names")
    if not isinstance(fnames, Sequence) or isinstance(fnames, (str, bytes)) or len(fnames) == 0:
        return False, "invalid_feature_names"
    if not all(isinstance(n, str) and n for n in fnames):
        return False, "invalid_feature_name_entry"
    classes = spec.get("classes")
    if not isinstance(classes, Sequence) or isinstance(classes, (str, bytes)) or len(classes) < 2:
        return False, "invalid_classes"
    if not all(isinstance(c, str) and c for c in classes):
        return False, "invalid_class_entry"
    base_scores = spec.get("base_scores")
    if (
        not isinstance(base_scores, Sequence)
        or isinstance(base_scores, (str, bytes))
        or len(base_scores) != len(classes)
        or not all(_is_finite_number(v) for v in base_scores)
    ):
        return False, "invalid_base_scores"
    if not _is_finite_number(spec.get("learning_rate")):
        return False, "invalid_learning_rate"
    temp = spec.get("temperature", 1.0)
    if not _is_finite_number(temp) or float(temp) <= 0.0:
        return False, "invalid_temperature"
    class_trees = spec.get("class_trees")
    if not isinstance(class_trees, Mapping):
        return False, "invalid_class_trees"
    for cls in classes:
        trees = class_trees.get(cls)
        if trees is None:
            return False, f"missing_class_trees_{cls}"
        if not isinstance(trees, Sequence) or isinstance(trees, (str, bytes)):
            return False, f"invalid_class_trees_{cls}"
        for tree in trees:
            ok, err = validate_tree_structure(tree, n_features=len(fnames), max_depth=max_tree_depth)
            if not ok:
                return False, err
    return True, ""


def validate_envelope(
    env: Any,
    *,
    expected_calibrator_id: str | None = None,
    expected_feature_schema_hash: str | None = None,
    max_tree_depth: int = MAX_TREE_DEPTH,
) -> tuple[bool, str]:
    """Validate ``lucern.calibrator.envelope.v1`` schema, integrity SHA256, and model DAGs."""
    if not isinstance(env, Mapping):
        return False, "envelope_not_mapping"
    if env.get("schema_version") != ENVELOPE_SCHEMA_VERSION:
        return False, "unsupported_schema_version"
    if env.get("status") != "calibrated":
        return False, "status_not_calibrated"

    required_keys = (
        "schema_version",
        "calibrator_id",
        "artifact_version",
        "model_generation",
        "status",
        "trained_at_utc",
        "trained_git_rev",
        "training_source",
        "task_type",
        "feature_schema_version",
        "feature_schema_hash",
        "auxiliary_params",
        "calibration_metrics",
        "fallback_defaults",
        "models",
        "sha256",
    )
    for key in required_keys:
        if key not in env:
            return False, f"missing_field_{key}"

    calibrator_id = env.get("calibrator_id")
    if not isinstance(calibrator_id, str) or not calibrator_id:
        return False, "invalid_calibrator_id"
    if expected_calibrator_id is not None and calibrator_id != expected_calibrator_id:
        return False, "calibrator_id_mismatch"

    task_type = env.get("task_type")
    if task_type not in VALID_TASK_TYPES:
        return False, "invalid_task_type"

    fhash = env.get("feature_schema_hash")
    if not isinstance(fhash, str) or len(fhash) != 64 or any(c not in "0123456789abcdefABCDEF" for c in fhash):
        return False, "invalid_feature_schema_hash"
    if expected_feature_schema_hash is not None and not hmac.compare_digest(
        fhash.lower(), expected_feature_schema_hash.lower()
    ):
        return False, "feature_schema_hash_mismatch"

    training_source = env.get("training_source")
    if not isinstance(training_source, Mapping) or training_source.get("holdout_isolated") is not True:
        return False, "holdout_isolation_not_verified"
    if not isinstance(training_source.get("forge_pools"), Sequence) or isinstance(
        training_source.get("forge_pools"), (str, bytes)
    ) or len(training_source.get("forge_pools") or ()) == 0:
        return False, "invalid_forge_pools"

    if not isinstance(env.get("auxiliary_params"), Mapping):
        return False, "invalid_auxiliary_params"
    if not isinstance(env.get("calibration_metrics"), Mapping) or len(env["calibration_metrics"]) == 0:
        return False, "invalid_calibration_metrics"
    if not isinstance(env.get("fallback_defaults"), Mapping) or len(env["fallback_defaults"]) == 0:
        return False, "invalid_fallback_defaults"

    models = env.get("models")
    if not isinstance(models, Mapping) or len(models) == 0:
        return False, "empty_models"

    declared_sha = env.get("sha256")
    if not isinstance(declared_sha, str) or len(declared_sha) != 64:
        return False, "invalid_sha256_format"
    try:
        expected_sha = compute_envelope_sha256(env)
    except Exception:
        return False, "sha256_compute_error"
    if not hmac.compare_digest(declared_sha.lower(), expected_sha.lower()):
        return False, "sha256_mismatch"

    for regime_name, spec in models.items():
        if not isinstance(regime_name, str) or not regime_name or not isinstance(spec, Mapping):
            return False, "invalid_model_regime_entry"
        if task_type == "binary":
            ok, err = _validate_binary_model_spec(spec, max_tree_depth=max_tree_depth)
        else:
            ok, err = _validate_ovr_model_spec(spec, max_tree_depth=max_tree_depth)
        if not ok:
            return False, f"{regime_name}:{err}"

    return True, ""


__all__ = [
    "CalibratorDecision",
    "ENVELOPE_SCHEMA_VERSION",
    "FeatureBounds",
    "FeatureSpec",
    "MAX_BINARY_TREES",
    "MAX_ENVELOPE_BYTES",
    "MAX_OVR_TOTAL_TREES",
    "MAX_PACK_BYTES",
    "MAX_PACK_TREE_DEPTH",
    "MAX_TREE_DEPTH",
    "MAX_TREE_INFERENCE_STEPS",
    "VALID_CALIBRATION_METHODS",
    "VALID_FEATURE_DTYPES",
    "VALID_INPUT_DOMAINS",
    "VALID_TASK_TYPES",
    "compute_envelope_sha256",
    "compute_feature_schema_hash",
    "validate_envelope",
    "validate_tree_structure",
]
