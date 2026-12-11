"""Thread-safe, pure-stdlib hot-reload loader & fallback bus for ``lucern.calibrator.envelope.v1``.

Enforces:
- Unified Env kill-switch precedence (global -> per-calibrator -> legacy env vars)
- ``<= 51,200 B`` hard size limit
- ``mtime_ns`` thread-safe cache keyed by ``(calibrator_id, resolved_path)``
- Single-warning log deduplication per ``(calibrator_id, reason, path)``
- Zero exceptions on missing/corrupt/tampered/schema-mismatched artifacts
"""
from __future__ import annotations

from collections.abc import Mapping
import json
import logging
import os
from pathlib import Path
import threading
from typing import Any

from .kernels import score_envelope_regime
from .schema import (
    MAX_ENVELOPE_BYTES,
    CalibratorDecision,
    validate_envelope,
)

logger = logging.getLogger(__name__)

_FALSY_ENV_VALUES = frozenset({"0", "false", "off", "no", "disabled"})

_LEGACY_ENV_MAP: dict[str, str] = {
    "abstention": "DEEPTUTOR_ABSTENTION_CALIBRATOR",
    "ocr": "DEEPTUTOR_OCR_BUCKET_CALIBRATOR",
    "spoiler": "DEEPTUTOR_SPOILER_CALIBRATOR",
}


def _is_env_falsy(var_name: str) -> bool:
    raw = os.environ.get(var_name)
    if raw is None:
        return False
    return raw.strip().lower() in _FALSY_ENV_VALUES


def is_calibrator_enabled(calibrator_id: str) -> tuple[bool, str]:
    """Check global, per-calibrator, and legacy env switches in strict priority order."""
    if _is_env_falsy("DEEPTUTOR_CALIBRATOR_BUS"):
        return False, "env_disabled:DEEPTUTOR_CALIBRATOR_BUS"
    per_id_var = f"DEEPTUTOR_CALIBRATOR_{calibrator_id.strip().upper()}"
    if _is_env_falsy(per_id_var):
        return False, f"env_disabled:{per_id_var}"
    legacy_var = _LEGACY_ENV_MAP.get(calibrator_id.strip().lower())
    if legacy_var and _is_env_falsy(legacy_var):
        return False, f"env_disabled:{legacy_var}"
    return True, ""


class CalibratorBus:
    """Thread-safe unified loader, validator, and thermal-fallback inference bus."""

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._cache: dict[tuple[str, str], tuple[int, dict[str, Any]]] = {}
        self._warned: set[tuple[str, str, str]] = set()
        self._health: dict[str, dict[str, Any]] = {}
        self._last_error: dict[str, str] = {}

    def _record_health(
        self,
        calibrator_id: str,
        *,
        status: str,
        reason: str = "",
        path: str = "",
        artifact_version: str = "",
        feature_schema_hash: str = "",
        model_generation: str = "",
    ) -> None:
        self._health[calibrator_id] = {
            "calibrator_id": calibrator_id,
            "status": status,
            "reason": reason,
            "path": path,
            "artifact_version": artifact_version,
            "feature_schema_hash": feature_schema_hash,
            "model_generation": model_generation,
        }
        if reason:
            self._last_error[calibrator_id] = reason
        elif status == "active":
            self._last_error.pop(calibrator_id, None)

    def _warn_once(self, calibrator_id: str, reason: str, path_str: str, detail: str = "") -> None:
        key = (calibrator_id, reason, path_str)
        if key not in self._warned:
            self._warned.add(key)
            suffix = f" ({detail})" if detail else ""
            logger.warning(
                "calibrator_bus fallback for %s [%s] at %s%s",
                calibrator_id,
                reason,
                path_str,
                suffix,
            )
        self._record_health(calibrator_id, status="fallback", reason=reason, path=path_str)

    def load_envelope(
        self,
        calibrator_id: str,
        *,
        path: Path | str,
        expected_feature_schema_hash: str | None = None,
    ) -> dict[str, Any] | None:
        """Load and validate an ``envelope.v1`` artifact. Returns ``None`` on any failure."""
        cid = calibrator_id.strip()
        target = Path(path)
        try:
            path_str = str(target.resolve())
        except OSError:
            path_str = str(target)

        with self._lock:
            enabled, disable_reason = is_calibrator_enabled(cid)
            if not enabled:
                self._record_health(cid, status="disabled", reason=disable_reason, path=path_str)
                return None

            if not target.is_file():
                self._warn_once(cid, "missing_artifact", path_str)
                return None

            try:
                st = target.stat()
            except OSError as exc:
                self._warn_once(cid, "stat_failed", path_str, str(exc))
                return None

            if st.st_size > MAX_ENVELOPE_BYTES:
                self._warn_once(
                    cid,
                    "artifact_too_large",
                    path_str,
                    f"{st.st_size}B > {MAX_ENVELOPE_BYTES}B",
                )
                return None

            cache_key = (cid, path_str)
            cached = self._cache.get(cache_key)
            if cached is not None and cached[0] == st.st_mtime_ns:
                cached_env = cached[1]
                if expected_feature_schema_hash is None or (
                    str(cached_env.get("feature_schema_hash") or "").lower()
                    == expected_feature_schema_hash.lower()
                ):
                    self._record_health(
                        cid,
                        status="active",
                        path=path_str,
                        artifact_version=str(cached_env.get("artifact_version") or ""),
                        feature_schema_hash=str(cached_env.get("feature_schema_hash") or ""),
                        model_generation=str(cached_env.get("model_generation") or ""),
                    )
                    return cached_env

            try:
                raw_text = target.read_text(encoding="utf-8")
                data = json.loads(raw_text)
            except Exception as exc:
                self._warn_once(cid, "corrupt_json", path_str, str(exc))
                return None

            ok, err_reason = validate_envelope(
                data,
                expected_calibrator_id=cid,
                expected_feature_schema_hash=expected_feature_schema_hash,
            )
            if not ok:
                self._warn_once(cid, err_reason, path_str)
                return None

            env_dict = dict(data)
            self._cache[cache_key] = (st.st_mtime_ns, env_dict)
            self._record_health(
                cid,
                status="active",
                path=path_str,
                artifact_version=str(env_dict.get("artifact_version") or ""),
                feature_schema_hash=str(env_dict.get("feature_schema_hash") or ""),
                model_generation=str(env_dict.get("model_generation") or ""),
            )
            return env_dict

    def predict(
        self,
        calibrator_id: str,
        *,
        regime: str,
        features: Mapping[str, float],
        path: Path | str,
        expected_feature_schema_hash: str | None = None,
        default_label: str = "",
        default_threshold: float = 0.5,
        default_probs: Mapping[str, float] | None = None,
    ) -> CalibratorDecision:
        """Load (cached) and score ``regime``; never raises, always returns ``CalibratorDecision``."""
        cid = calibrator_id.strip()
        env = self.load_envelope(
            cid,
            path=path,
            expected_feature_schema_hash=expected_feature_schema_hash,
        )
        if env is None:
            reason = self._last_error.get(cid, "unavailable")
            return CalibratorDecision(
                calibrator_id=cid,
                regime=regime,
                model_generation="rule_fallback",
                label=default_label,
                probability=0.0,
                probs=dict(default_probs or {}),
                threshold=default_threshold,
                used_fallback=True,
                fallback_reason=reason,
                schema_version="",
            )

        models = env.get("models") or {}
        if regime not in models:
            try:
                path_str = str(Path(path).resolve())
            except OSError:
                path_str = str(path)
            with self._lock:
                self._warn_once(cid, f"missing_regime:{regime}", path_str)
            return CalibratorDecision(
                calibrator_id=cid,
                regime=regime,
                model_generation="rule_fallback",
                label=default_label,
                probability=0.0,
                probs=dict(default_probs or {}),
                threshold=default_threshold,
                used_fallback=True,
                fallback_reason=f"missing_regime:{regime}",
                schema_version=str(env.get("schema_version") or ""),
            )

        try:
            return score_envelope_regime(env, regime=regime, features=features)
        except Exception as exc:
            try:
                path_str = str(Path(path).resolve())
            except OSError:
                path_str = str(path)
            with self._lock:
                self._warn_once(cid, "inference_error", path_str, str(exc))
            return CalibratorDecision(
                calibrator_id=cid,
                regime=regime,
                model_generation="rule_fallback",
                label=default_label,
                probability=0.0,
                probs=dict(default_probs or {}),
                threshold=default_threshold,
                used_fallback=True,
                fallback_reason="inference_error",
                schema_version=str(env.get("schema_version") or ""),
            )

    def health_snapshot(self) -> dict[str, dict[str, Any]]:
        """Return diagnostic health snapshot across all queried calibrators."""
        with self._lock:
            return {k: dict(v) for k, v in self._health.items()}

    def clear_cache(self, calibrator_id: str | None = None) -> None:
        with self._lock:
            if calibrator_id is None:
                self._cache.clear()
                self._warned.clear()
                self._health.clear()
                self._last_error.clear()
            else:
                cid = calibrator_id.strip()
                for k in [key for key in self._cache if key[0] == cid]:
                    self._cache.pop(k, None)
                for w in [key for key in self._warned if key[0] == cid]:
                    self._warned.discard(w)
                self._health.pop(cid, None)
                self._last_error.pop(cid, None)


_BUS_SINGLETON = CalibratorBus()


def get_calibrator_bus() -> CalibratorBus:
    """Return the process-wide thread-safe ``CalibratorBus`` singleton."""
    return _BUS_SINGLETON


__all__ = [
    "CalibratorBus",
    "get_calibrator_bus",
    "is_calibrator_enabled",
]
