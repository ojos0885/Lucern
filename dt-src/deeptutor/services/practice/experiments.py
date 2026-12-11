"""Local, privacy-preserving within-learner per-KC A/B experiment engine (Round 65 P0.2).

Inspired by Carnegie Learning's UpGrade platform, adapted for a single-learner
local-first product:
- Never sends data off-device; all assignment state lives under DEEPTUTOR_HOME.
- Deterministically hashes `(salt, experiment_id, normalized_kc_key)` so each
  knowledge component stays cleanly in either `treatment` or `control`, avoiding
  cross-arm contamination on the same topic.
- Supports explicit user override (`auto` | `treatment` | `control`) and toggle.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
import secrets
import time
from typing import Any, Literal

from deeptutor.services.file_io import atomic_write_json

ExperimentArm = Literal["treatment", "control"]
ExperimentOverride = Literal["auto", "treatment", "control"]

_EXPERIMENTS_FILENAME = "local_ab_experiments.json"

EXPERIMENT_REGISTRY: tuple[dict[str, str], ...] = (
    {
        "experiment_id": "exp_fire_credit",
        "title_zh": "FIRe 先修隐式复习对照",
        "title_en": "FIRe Implicit Prerequisite Credit",
        "treatment_label_zh": "开启 FIRe 延后先修卡",
        "treatment_label_en": "FIRe On",
        "control_label_zh": "对照（常规独立复习）",
        "control_label_en": "Control (Independent Reviews)",
    },
    {
        "experiment_id": "exp_try_first_coach",
        "title_zh": "先想后讲启发教练对照",
        "title_en": "Try-First Guided Coaching",
        "treatment_label_zh": "先想后讲（首轮留步）",
        "treatment_label_en": "Try-First Coach",
        "control_label_zh": "对照（直出解析+追问）",
        "control_label_en": "Control (Direct + Check)",
    },
)

_REGISTRY_BY_ID: dict[str, dict[str, str]] = {
    row["experiment_id"]: row for row in EXPERIMENT_REGISTRY
}


def _experiments_path() -> Path:
    import os

    override_dir = (os.environ.get("DEEPTUTOR_DATA_DIR") or "").strip()
    if override_dir:
        return Path(override_dir) / _EXPERIMENTS_FILENAME
    from deeptutor.services.path_service import get_path_service

    ps = get_path_service()
    ws_getter = getattr(ps, "get_workspace_dir", None)
    if callable(ws_getter):
        return Path(ws_getter()) / _EXPERIMENTS_FILENAME
    return Path(ps.get_settings_dir()) / _EXPERIMENTS_FILENAME


def _load_raw_store() -> dict[str, Any]:
    path = _experiments_path()
    data: dict[str, Any] = {}
    if path.exists():
        try:
            parsed = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(parsed, dict):
                data = parsed
        except (OSError, ValueError):
            data = {}
    if not isinstance(data.get("salt"), str) or len(data["salt"]) < 8:
        data["salt"] = secrets.token_hex(12)
        data.setdefault("experiments", {})
        data["updated_at"] = time.time()
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            atomic_write_json(path, data)
        except OSError:
            pass
    if not isinstance(data.get("experiments"), dict):
        data["experiments"] = {}
    return data


def _save_raw_store(data: dict[str, Any]) -> None:
    path = _experiments_path()
    data["updated_at"] = time.time()
    path.parent.mkdir(parents=True, exist_ok=True)
    atomic_write_json(path, data)


def list_experiment_configs() -> list[dict[str, Any]]:
    raw = _load_raw_store()
    overrides = raw.get("experiments") or {}
    out: list[dict[str, Any]] = []
    for meta in EXPERIMENT_REGISTRY:
        eid = meta["experiment_id"]
        cfg = overrides.get(eid) if isinstance(overrides.get(eid), dict) else {}
        enabled = bool(cfg.get("enabled", True))
        override = str(cfg.get("override") or "auto")
        if override not in {"auto", "treatment", "control"}:
            override = "auto"
        out.append(
            {
                **meta,
                "enabled": enabled,
                "override": override,
            }
        )
    return out


def update_experiment_config(
    experiment_id: str,
    *,
    enabled: bool | None = None,
    override: ExperimentOverride | None = None,
) -> dict[str, Any]:
    if experiment_id not in _REGISTRY_BY_ID:
        raise ValueError(f"Unknown experiment: {experiment_id}")
    raw = _load_raw_store()
    exps = raw.setdefault("experiments", {})
    cur = dict(exps.get(experiment_id) or {})
    if enabled is not None:
        cur["enabled"] = bool(enabled)
    if override is not None:
        if override not in {"auto", "treatment", "control"}:
            raise ValueError("override must be auto, treatment, or control")
        cur["override"] = override
    exps[experiment_id] = cur
    _save_raw_store(raw)
    for item in list_experiment_configs():
        if item["experiment_id"] == experiment_id:
            return item
    raise ValueError(f"Unknown experiment: {experiment_id}")


def normalize_kc_key(kc_key: str) -> str:
    return " ".join(str(kc_key or "").strip().casefold().split())


def assign_kc_arm(experiment_id: str, kc_key: str) -> ExperimentArm:
    """Return deterministic `treatment` or `control` arm for a KC in a local experiment."""
    if experiment_id not in _REGISTRY_BY_ID:
        return "treatment"
    raw = _load_raw_store()
    cfg = (raw.get("experiments") or {}).get(experiment_id) or {}
    enabled = bool(cfg.get("enabled", True))
    override = str(cfg.get("override") or "auto")
    if not enabled or override == "treatment":
        return "treatment"
    if override == "control":
        return "control"
    # Round 69 P0.2 (Q1): Core Try-First guided pedagogy and FIRe credit default to active in `auto` mode
    # rather than randomly disabling them on 50% of a learner's questions (explicit `control` override preserved).
    if experiment_id in ("exp_try_first_coach", "exp_fire_credit"):
        return "treatment"

    norm = normalize_kc_key(kc_key)
    if not norm:
        return "treatment"
    salt = str(raw.get("salt") or "deeptutor_local_ab")
    digest = hashlib.sha256(f"{salt}:{experiment_id}:{norm}".encode("utf-8")).digest()
    return "treatment" if (digest[0] % 2 == 0) else "control"


def is_treatment_active(experiment_id: str, kc_key: str) -> bool:
    return assign_kc_arm(experiment_id, kc_key) == "treatment"


def get_kc_assignments(kc_key: str) -> dict[str, ExperimentArm]:
    norm = normalize_kc_key(kc_key)
    if not norm:
        return {}
    return {
        meta["experiment_id"]: assign_kc_arm(meta["experiment_id"], norm)
        for meta in EXPERIMENT_REGISTRY
    }
