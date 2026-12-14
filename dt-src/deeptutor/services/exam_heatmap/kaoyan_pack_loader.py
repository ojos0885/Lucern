"""Lazy cleanroom loader & validator for the 2021-2025 15/15 Kaoyan exam pack."""

from __future__ import annotations

import json
from pathlib import Path
import threading
from typing import Any

_PACK_PATH = (
    Path(__file__).resolve().parents[2]
    / "learning"
    / "atlas"
    / "exam_packs"
    / "kaoyan_exam_freq_5yr_2021_2025.json"
)

_FORBIDDEN_KEYS = frozenset({"stem", "solution", "author", "teacher", "ocr_text", "raw_text"})
_BLACKLIST_TERMS = (
    "张宇",
    "汤家凤",
    "武忠祥",
    "李永乐",
    "王式安",
    "余炳森",
    "肖秀荣",
    "徐涛",
    "腿姐",
    "启航",
    "新东方",
    "文都",
    "海文",
    "中公",
    "研途",
    "高途",
    "考虫",
)

_CACHE_LOCK = threading.RLock()
_CACHED_PACK: dict[str, Any] | None = None
_REGISTERED_EXAM_PACK_ROOTS: list[Path] = []


class CleanroomYearViolationError(ValueError):
    """Raised when an exam pack entry has exam_year < 2021 or outside [2021, 2025]."""


class CleanroomComplianceError(ValueError):
    """Raised when an exam pack violates zero-stem/blacklist or KC validity rules."""


def clear_kaoyan_pack_cache() -> None:
    global _CACHED_PACK
    with _CACHE_LOCK:
        _CACHED_PACK = None


def register_exam_pack_root(pack_root: str | Path, *, prepend: bool = True) -> Path:
    """Register an additional ``exam_packs`` directory and clear the exam pack cache."""
    resolved = Path(pack_root).resolve()
    with _CACHE_LOCK:
        if resolved in _REGISTERED_EXAM_PACK_ROOTS:
            _REGISTERED_EXAM_PACK_ROOTS.remove(resolved)
        if prepend:
            _REGISTERED_EXAM_PACK_ROOTS.insert(0, resolved)
        else:
            _REGISTERED_EXAM_PACK_ROOTS.append(resolved)
        _CACHED_PACK = None
    return resolved


def unregister_exam_pack_root(pack_root: str | Path) -> bool:
    """Unregister a mounted ``exam_packs`` directory and clear the exam pack cache."""
    resolved = Path(pack_root).resolve()
    with _CACHE_LOCK:
        if resolved in _REGISTERED_EXAM_PACK_ROOTS:
            _REGISTERED_EXAM_PACK_ROOTS.remove(resolved)
            _CACHED_PACK = None
            return True
    return False


def _resolve_default_exam_pack_path() -> Path:
    with _CACHE_LOCK:
        for root in _REGISTERED_EXAM_PACK_ROOTS:
            cand = root / _PACK_PATH.name
            if cand.is_file():
                return cand
    return _PACK_PATH


def _scan_cleanroom_node(node: Any, path: str = "$") -> None:
    if isinstance(node, dict):
        for k, v in node.items():
            kl = str(k).strip().lower()
            if kl in _FORBIDDEN_KEYS:
                raise CleanroomComplianceError(
                    f"Forbidden cleanroom key {k!r} found at {path}.{k}"
                )
            for term in _BLACKLIST_TERMS:
                if term in str(k):
                    raise CleanroomComplianceError(
                        f"Blacklisted term {term!r} found in key at {path}.{k}"
                    )
            _scan_cleanroom_node(v, f"{path}.{k}")
    elif isinstance(node, list):
        for idx, item in enumerate(node):
            _scan_cleanroom_node(item, f"{path}[{idx}]")
    elif isinstance(node, str):
        for term in _BLACKLIST_TERMS:
            if term in node:
                raise CleanroomComplianceError(
                    f"Blacklisted term {term!r} found at {path}"
                )


def validate_cleanroom_pack(
    pack: dict[str, Any],
    *,
    registry: Any | None = None,
) -> None:
    """Enforce cleanroom year window [2021, 2025], zero-stem/blacklist, and Atlas KC validity."""
    if not isinstance(pack, dict):
        raise CleanroomComplianceError("Exam pack payload must be a JSON object")

    year_window = pack.get("year_window")
    if not isinstance(year_window, list) or len(year_window) != 2:
        raise CleanroomYearViolationError(f"Invalid year_window: {year_window!r}")
    w_start, w_end = int(year_window[0]), int(year_window[1])
    if w_start < 2021 or w_end > 2025 or w_start > w_end:
        raise CleanroomYearViolationError(
            f"Cleanroom year_window must lie within [2021, 2025], got {year_window!r}"
        )

    att = pack.get("cleanroom_attestation") or {}
    if not att.get("zero_raw_stems") or not att.get("zero_pre_2021_rows"):
        raise CleanroomComplianceError("Cleanroom attestation flags must be true")
    if att.get("papers_counted") != {"M1": 5, "M2": 5, "M3": 5}:
        raise CleanroomComplianceError(
            f"Unexpected papers_counted: {att.get('papers_counted')!r}"
        )

    _scan_cleanroom_node(pack)

    if registry is None:
        from deeptutor.learning.atlas.loader import get_atlas_registry

        registry = get_atlas_registry()

    tracks = pack.get("tracks") or {}
    for track in ("M1", "M2", "M3"):
        tdata = tracks.get(track)
        if not isinstance(tdata, dict):
            raise CleanroomComplianceError(f"Missing track {track!r}")
        for entry in tdata.get("entries") or []:
            if not isinstance(entry, dict):
                raise CleanroomComplianceError(f"Invalid entry in track {track!r}")
            year = entry.get("exam_year")
            if not isinstance(year, int) or year < 2021 or year > 2025:
                raise CleanroomYearViolationError(
                    f"Entry {entry.get('evidence_id')!r} has illegal exam_year={year!r} (must be in [2021, 2025])"
                )
            kc_ids: list[str] = []
            primary = str(entry.get("mapped_kc_id") or "").strip()
            if not primary:
                raise CleanroomComplianceError(
                    f"Entry {entry.get('evidence_id')!r} missing mapped_kc_id"
                )
            kc_ids.append(primary)
            for sec in entry.get("secondary_kc_ids") or []:
                sec_id = str(sec or "").strip()
                if sec_id:
                    kc_ids.append(sec_id)
            for kid in kc_ids:
                sid = kid.split(".", 1)[0] if "." in kid else ""
                if (
                    sid in {"u_calc", "u_linalg", "u_prob"}
                    and hasattr(registry, "is_subject_installed")
                    and not registry.is_subject_installed(sid)
                ):
                    continue
                try:
                    registry.get_kc(kid)
                except KeyError as exc:
                    raise CleanroomComplianceError(
                        f"Orphan KC ID {kid!r} in entry {entry.get('evidence_id')!r}"
                    ) from exc

        for kid in (tdata.get("kc_rollups") or {}).keys():
            sid = str(kid).split(".", 1)[0] if "." in str(kid) else ""
            if (
                sid in {"u_calc", "u_linalg", "u_prob"}
                and hasattr(registry, "is_subject_installed")
                and not registry.is_subject_installed(sid)
            ):
                continue
            try:
                registry.get_kc(str(kid))
            except KeyError as exc:
                raise CleanroomComplianceError(
                    f"Orphan KC ID {kid!r} in track {track!r} kc_rollups"
                ) from exc


def load_kaoyan_exam_pack(
    path: Path | None = None,
    *,
    validate: bool = True,
    registry: Any | None = None,
) -> dict[str, Any]:
    """Lazy-load and validate the 2021-2025 15/15 Kaoyan exam pack (0 IO at import time)."""
    global _CACHED_PACK
    target = Path(path) if path is not None else _resolve_default_exam_pack_path()
    if path is None:
        with _CACHE_LOCK:
            if _CACHED_PACK is not None:
                return _CACHED_PACK

    raw_text = target.read_text(encoding="utf-8")
    data = json.loads(raw_text)
    if validate:
        validate_cleanroom_pack(data, registry=registry)

    if path is None and validate:
        with _CACHE_LOCK:
            _CACHED_PACK = data
    return data


def get_official_pack_meta(track: str, *, pack: dict[str, Any] | None = None) -> dict[str, Any]:
    data = pack if pack is not None else load_kaoyan_exam_pack()
    tdata = (data.get("tracks") or {}).get(track) or {}
    return {
        "pack_id": str(data.get("pack_id") or "kaoyan_exam_freq_5yr_2021_2025"),
        "year_window": list(data.get("year_window") or [2021, 2025]),
        "paper_count": int(tdata.get("paper_count") or 5),
    }


def get_official_kc_scores_and_evidence(
    track: str,
    *,
    subject_id: str | None = None,
    kc_ids_filter: set[str] | None = None,
    pack: dict[str, Any] | None = None,
) -> tuple[dict[str, float], dict[str, list[dict[str, Any]]]]:
    """Return `(kc_score_5yr_map, kc_evidence_map)` for `track`."""
    data = pack if pack is not None else load_kaoyan_exam_pack()
    tdata = (data.get("tracks") or {}).get(track) or {}
    pack_id = str(data.get("pack_id") or "kaoyan_exam_freq_5yr_2021_2025")

    scores: dict[str, float] = {}
    for kid, rollup in (tdata.get("kc_rollups") or {}).items():
        if subject_id and not kid.startswith(f"{subject_id}."):
            continue
        if kc_ids_filter is not None and kid not in kc_ids_filter:
            continue
        scores[kid] = float((rollup or {}).get("total_score_5yr") or 0.0)

    ev_by_kc: dict[str, list[dict[str, Any]]] = {}
    for entry in tdata.get("entries") or []:
        primary = str(entry.get("mapped_kc_id") or "")
        all_kids = [primary, *(str(s) for s in (entry.get("secondary_kc_ids") or ()) if s)]
        ev_item = {
            "pack_id": pack_id,
            "evidence_id": str(entry.get("evidence_id") or ""),
            "exam_year": int(entry["exam_year"]),
            "question_no": str(entry.get("question_no") or ""),
            "question_type": str(entry.get("question_type") or "choice"),
            "points": float(entry.get("points") or 0.0),
            "mapping_confidence": float(entry.get("mapping_confidence") or 1.0),
        }
        for kid in dict.fromkeys(all_kids):
            if not kid:
                continue
            if subject_id and not kid.startswith(f"{subject_id}."):
                continue
            if kc_ids_filter is not None and kid not in kc_ids_filter:
                continue
            ev_by_kc.setdefault(kid, []).append(ev_item)

    return scores, ev_by_kc
