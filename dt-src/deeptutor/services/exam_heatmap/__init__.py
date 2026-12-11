"""Exam Heatmap service package (lazy imports to protect cold-start budget)."""

from __future__ import annotations

import importlib
from typing import Any

_EXPORT_MAP: dict[str, tuple[str, str]] = {
    "CleanroomComplianceError": (".kaoyan_pack_loader", "CleanroomComplianceError"),
    "CleanroomYearViolationError": (".kaoyan_pack_loader", "CleanroomYearViolationError"),
    "ExamHeatmapStore": (".store", "ExamHeatmapStore"),
    "ExamParseWorker": (".worker", "ExamParseWorker"),
    "OfflineOcrPort": (".ocr_port", "OfflineOcrPort"),
    "ParseJobConflictError": (".worker", "ParseJobConflictError"),
    "classify_mece_quadrant": (".roi_engine", "classify_mece_quadrant"),
    "compute_exam_overlay": (".roi_engine", "compute_exam_overlay"),
    "compute_honest_mastery": (".roi_engine", "compute_honest_mastery"),
    "get_exam_parse_worker": (".worker", "get_exam_parse_worker"),
    "get_offline_ocr_port": (".ocr_port", "get_offline_ocr_port"),
    "load_kaoyan_exam_pack": (".kaoyan_pack_loader", "load_kaoyan_exam_pack"),
    "register_offline_ocr_port": (".ocr_port", "register_offline_ocr_port"),
}

__all__ = sorted(_EXPORT_MAP.keys())


def __getattr__(name: str) -> Any:
    target = _EXPORT_MAP.get(name)
    if target is not None:
        mod = importlib.import_module(target[0], __name__)
        val = getattr(mod, target[1])
        globals()[name] = val
        return val
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
