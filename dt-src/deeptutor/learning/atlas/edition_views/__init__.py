"""Multi-edition textbook chapter projection views over the canonical 10-subject STEM Atlas.

This module decouples Lucern's canonical concept space (the 3,992 ``sub_kc_id`` nodes,
problem banks, verifiers, and visualizers) from publisher-specific textbook structures
(volumes, chapters, and sections). All edition views are clean-room Apache-2.0 JSON
projections stored under ``deeptutor/learning/atlas/edition_views/<subject_id>/``.
"""

from __future__ import annotations

from collections.abc import Iterable
import copy
from functools import lru_cache
import json
from pathlib import Path
import re
import threading
from typing import Any

EDITION_VIEW_SCHEMA_VERSION = "lucern.edition_view.v1"
EDITION_VIEW_PROVENANCE = "lucern_original_apache2"
EDITION_VIEWS_ROOT = Path(__file__).resolve().parent
ATLAS_SUBJECTS_ROOT = EDITION_VIEWS_ROOT.parent / "subjects"

_ROOTS_LOCK = threading.RLock()
_REGISTERED_EDITION_VIEWS_ROOTS: list[Path] = []
_REGISTERED_SUBJECT_EDITION_DIRS: dict[str, Path] = {}

_SAFE_SLUG_RE = re.compile(r"^[a-z0-9_]+$")
_ALIAS_STRIP_RE = re.compile(r"[\s\-_()（）《》·/.,，。:：]+")
_FUZZY_ALIAS_STOPWORDS = frozenset(
    {
        "edition",
        "editions",
        "ed",
        "math",
        "mathematics",
        "physics",
        "chemistry",
        "biology",
        "book",
        "textbook",
        "version",
        "default",
        "standard",
        "curriculum",
        "senior",
        "junior",
        "press",
        "science",
        "education",
        "educational",
        "technology",
        "university",
        "publishing",
        "house",
        "higher",
        "calculus",
        "linear",
        "algebra",
        "probability",
        "statistics",
        "mathematical",
        "introduction",
        "course",
        "first",
        "view",
        "syllabus",
        "inference",
    }
)


def _has_cjk(text: str) -> bool:
    return any("\u4e00" <= ch <= "\u9fff" for ch in text)


def _validate_slug(value: str, *, field_name: str) -> str:
    slug = (value or "").strip()
    if not slug or not _SAFE_SLUG_RE.match(slug):
        raise ValueError(f"Invalid {field_name}: {value!r}")
    return slug


def _normalize_alias(text: str) -> str:
    return _ALIAS_STRIP_RE.sub("", (text or "").strip().lower())


def clear_edition_views_caches() -> None:
    """Clear all LRU caches for edition view discovery and projections."""
    _load_edition_view_cached.cache_clear()
    _subject_edition_ids_cached.cache_clear()
    _edition_summary_list_cached.cache_clear()
    _sub_kc_index_cached.cache_clear()


def register_edition_views_root(
    root_or_subject_dir: str | Path,
    *,
    subject_id: str | None = None,
    prepend: bool = True,
) -> Path:
    """Register an additional ``edition_views`` root (or single-subject dir) and clear caches."""
    resolved = Path(root_or_subject_dir).resolve()
    with _ROOTS_LOCK:
        if subject_id is not None:
            sid = _validate_slug(subject_id, field_name="subject_id")
            _REGISTERED_SUBJECT_EDITION_DIRS[sid] = resolved
        else:
            if resolved in _REGISTERED_EDITION_VIEWS_ROOTS:
                _REGISTERED_EDITION_VIEWS_ROOTS.remove(resolved)
            if prepend:
                _REGISTERED_EDITION_VIEWS_ROOTS.insert(0, resolved)
            else:
                _REGISTERED_EDITION_VIEWS_ROOTS.append(resolved)
        clear_edition_views_caches()
    return resolved


def unregister_edition_views_root(root_or_subject_id: str | Path) -> bool:
    """Unregister a mounted edition views root (by path or ``subject_id``) and clear caches."""
    removed = False
    with _ROOTS_LOCK:
        if isinstance(root_or_subject_id, str) and _SAFE_SLUG_RE.match(root_or_subject_id.strip()):
            sid = root_or_subject_id.strip()
            if sid in _REGISTERED_SUBJECT_EDITION_DIRS:
                del _REGISTERED_SUBJECT_EDITION_DIRS[sid]
                removed = True
        try:
            resolved = Path(root_or_subject_id).resolve()
        except OSError:
            resolved = None
        if resolved is not None:
            if resolved in _REGISTERED_EDITION_VIEWS_ROOTS:
                _REGISTERED_EDITION_VIEWS_ROOTS.remove(resolved)
                removed = True
            for sid in [k for k, v in _REGISTERED_SUBJECT_EDITION_DIRS.items() if v == resolved]:
                del _REGISTERED_SUBJECT_EDITION_DIRS[sid]
                removed = True
        if removed:
            clear_edition_views_caches()
    return removed


def list_registered_edition_views_roots() -> list[Path]:
    """Return currently registered custom edition_views root paths."""
    with _ROOTS_LOCK:
        return list(_REGISTERED_EDITION_VIEWS_ROOTS)


def _candidate_subject_edition_dirs(subject_id: str) -> list[Path]:
    dirs: list[Path] = []
    with _ROOTS_LOCK:
        direct = _REGISTERED_SUBJECT_EDITION_DIRS.get(subject_id)
        if direct is not None:
            dirs.append(direct)
        for root in _REGISTERED_EDITION_VIEWS_ROOTS:
            cand = root / subject_id
            if cand not in dirs:
                dirs.append(cand)
        builtin = EDITION_VIEWS_ROOT / subject_id
        if builtin not in dirs:
            dirs.append(builtin)
    return dirs


def _canonical_sub_kc_ids(subject_id: str) -> tuple[str, ...]:
    sid = _validate_slug(subject_id, field_name="subject_id")
    cp_path = ATLAS_SUBJECTS_ROOT / sid / "curriculum_plan.json"
    if cp_path.exists():
        data = json.loads(cp_path.read_text(encoding="utf-8"))
        ordered: list[str] = []
        for unit in data.get("units") or []:
            for topic in unit.get("topics") or []:
                for sk in topic.get("sub_kc_ids") or []:
                    ordered.append(str(sk))
        return tuple(ordered)
    try:
        from ..loader import get_atlas_registry

        reg = get_atlas_registry()
        plan = reg.get_v2_plan(sid)
        if plan is not None:
            ordered = [
                str(sk)
                for unit in plan.units
                for topic in unit.topics
                for sk in topic.sub_kc_ids
            ]
            if ordered:
                return tuple(ordered)
        kcs = reg.iter_subject_kcs(sid)
        if kcs:
            return tuple(kc.atlas_kc_id for kc in kcs)
    except KeyError:
        pass
    raise KeyError(f"Unknown atlas subject: {sid!r}")


@lru_cache(maxsize=128)
def _load_edition_view_cached(subject_id: str, edition_id: str) -> dict[str, Any]:
    sid = _validate_slug(subject_id, field_name="subject_id")
    eid = _validate_slug(edition_id, field_name="edition_id")
    for subj_dir in _candidate_subject_edition_dirs(sid):
        path = subj_dir / f"{eid}.json"
        if path.is_file():
            return json.loads(path.read_text(encoding="utf-8"))
    raise KeyError(f"Edition view not found: {sid}/{eid}")


@lru_cache(maxsize=32)
def _subject_edition_ids_cached(subject_id: str) -> tuple[str, ...]:
    sid = _validate_slug(subject_id, field_name="subject_id")
    seen: set[str] = set()
    ids: list[str] = []
    for subj_dir in _candidate_subject_edition_dirs(sid):
        if not subj_dir.is_dir():
            continue
        for p in sorted(subj_dir.glob("*.json")):
            if _SAFE_SLUG_RE.match(p.stem) and p.stem not in seen:
                seen.add(p.stem)
                ids.append(p.stem)
    if not ids:
        return ()
    # Sort default edition first, then alphabetically by edition_id.
    ids.sort(key=lambda eid: (0 if _load_edition_view_cached(sid, eid).get("is_default") else 1, eid))
    return tuple(ids)


@lru_cache(maxsize=32)
def _edition_summary_list_cached(subject_id: str) -> tuple[dict[str, Any], ...]:
    sid = _validate_slug(subject_id, field_name="subject_id")
    out: list[dict[str, Any]] = []
    for eid in _subject_edition_ids_cached(sid):
        raw = _load_edition_view_cached(sid, eid)
        volumes = raw.get("volumes") or []
        chapter_count = sum(len(v.get("chapters") or []) for v in volumes)
        section_count = sum(
            len(c.get("sections") or [])
            for v in volumes
            for c in (v.get("chapters") or [])
        )
        sub_kc_count = sum(
            len(s.get("sub_kc_ids") or [])
            for v in volumes
            for c in (v.get("chapters") or [])
            for s in (c.get("sections") or [])
        )
        out.append(
            {
                "subject_id": sid,
                "edition_id": eid,
                "edition_name_zh": str(raw.get("edition_name_zh") or ""),
                "edition_name_en": str(raw.get("edition_name_en") or ""),
                "publisher_zh": str(raw.get("publisher_zh") or ""),
                "is_default": bool(raw.get("is_default")),
                "aliases": list(raw.get("aliases") or []),
                "volume_count": len(volumes),
                "chapter_count": chapter_count,
                "section_count": section_count,
                "sub_kc_count": sub_kc_count,
            }
        )
    return tuple(out)


@lru_cache(maxsize=128)
def _sub_kc_index_cached(subject_id: str, edition_id: str) -> tuple[tuple[str, ...], dict[str, dict[str, Any]]]:
    raw = _load_edition_view_cached(subject_id, edition_id)
    edition_name_zh = str(raw.get("edition_name_zh") or edition_id)
    ordered: list[str] = []
    index: dict[str, dict[str, Any]] = {}
    pos = 0
    for vol in raw.get("volumes") or []:
        vol_id = str(vol.get("volume_id") or "")
        vol_title = str(vol.get("title_zh") or "")
        for ch in vol.get("chapters") or []:
            ch_id = str(ch.get("chapter_id") or "")
            ch_title = str(ch.get("title_zh") or "")
            for sec in ch.get("sections") or []:
                sec_id = str(sec.get("section_id") or "")
                sec_title = str(sec.get("title_zh") or "")
                topic_ids = tuple(str(tid) for tid in (sec.get("topic_ids") or []))
                coord = " · ".join(p for p in (edition_name_zh, vol_title, ch_title, sec_title) if p)
                for sk in sec.get("sub_kc_ids") or []:
                    sk_id = str(sk)
                    ordered.append(sk_id)
                    if sk_id not in index:
                        index[sk_id] = {
                            "subject_id": subject_id,
                            "edition_id": edition_id,
                            "edition_name_zh": edition_name_zh,
                            "volume_id": vol_id,
                            "volume_title_zh": vol_title,
                            "chapter_id": ch_id,
                            "chapter_title_zh": ch_title,
                            "section_id": sec_id,
                            "section_title_zh": sec_title,
                            "topic_ids": topic_ids,
                            "position_index": pos,
                            "coordinate_label_zh": coord,
                        }
                    pos += 1
    return tuple(ordered), index


def list_editions(subject_id: str) -> list[dict[str, Any]]:
    """Return edition catalog summaries for a subject (default edition first)."""
    return copy.deepcopy(list(_edition_summary_list_cached(subject_id)))


def list_all_editions() -> dict[str, list[dict[str, Any]]]:
    """Return edition catalog summaries keyed by subject_id for all subjects with views."""
    result: dict[str, list[dict[str, Any]]] = {}
    subject_names: set[str] = set()
    with _ROOTS_LOCK:
        subject_names.update(_REGISTERED_SUBJECT_EDITION_DIRS.keys())
        roots = [*_REGISTERED_EDITION_VIEWS_ROOTS, EDITION_VIEWS_ROOT]
    for root in roots:
        if not root.is_dir():
            continue
        for entry in sorted(root.iterdir()):
            if entry.is_dir() and _SAFE_SLUG_RE.match(entry.name):
                subject_names.add(entry.name)
    for sid in sorted(subject_names):
        editions = list_editions(sid)
        if editions:
            result[sid] = editions
    return result


def resolve_edition_id(
    subject_id: str,
    edition_or_alias: str | None = None,
    *,
    strict: bool = False,
) -> str:
    """Resolve an edition slug or fuzzy publisher alias to a canonical ``edition_id``."""
    sid = _validate_slug(subject_id, field_name="subject_id")
    editions = _edition_summary_list_cached(sid)
    if not editions:
        raise KeyError(f"No edition views registered for subject: {sid!r}")

    default_id = editions[0]["edition_id"]
    raw_query = (edition_or_alias or "").strip()
    if not raw_query:
        return default_id

    if _SAFE_SLUG_RE.match(raw_query):
        for item in editions:
            if item["edition_id"] == raw_query:
                return raw_query

    norm_q = _normalize_alias(raw_query)
    if norm_q:
        # 1. Exact normalized match against edition_id, edition_name, publisher, or aliases.
        for item in editions:
            candidates = [
                item["edition_id"],
                item["edition_name_zh"],
                item["edition_name_en"],
                item["publisher_zh"],
                *item["aliases"],
            ]
            if any(_normalize_alias(c) == norm_q for c in candidates if c):
                return item["edition_id"]
        # 2. Substring match (longest alias/name match first to avoid ambiguous short prefixes).
        min_len = 2 if _has_cjk(norm_q) else 4
        if (
            len(norm_q) >= min_len
            and not norm_q.isdigit()
            and norm_q not in _FUZZY_ALIAS_STOPWORDS
        ):
            scored: list[tuple[int, int, str]] = []
            for idx, item in enumerate(editions):
                candidates = [
                    item["edition_id"],
                    item["edition_name_zh"],
                    item["edition_name_en"],
                    item["publisher_zh"],
                    *item["aliases"],
                ]
                best_len = 0
                for c in candidates:
                    nc = _normalize_alias(c)
                    if not nc:
                        continue
                    if norm_q in nc:
                        best_len = max(best_len, len(norm_q))
                    elif nc in norm_q:
                        cand_min = 2 if _has_cjk(nc) else 4
                        if len(nc) >= cand_min and len(nc) * 2 >= len(norm_q):
                            best_len = max(best_len, len(nc))
                if best_len >= min_len:
                    scored.append((best_len, -idx, item["edition_id"]))
            if scored:
                scored.sort(reverse=True)
                top_len = scored[0][0]
                tied = [row for row in scored if row[0] == top_len]
                if not strict or len(tied) == 1:
                    return scored[0][2]

    if strict:
        raise KeyError(f"Unknown edition {edition_or_alias!r} for subject {sid!r}")
    return default_id


def load_edition_view(subject_id: str, edition_id: str | None = None) -> dict[str, Any]:
    """Load a defensive copy of an edition view JSON (resolving default/alias if needed)."""
    sid = _validate_slug(subject_id, field_name="subject_id")
    if edition_id is None or not edition_id.strip():
        eid = resolve_edition_id(sid, None)
    elif _SAFE_SLUG_RE.match(edition_id.strip()):
        eid = edition_id.strip()
        if eid not in _subject_edition_ids_cached(sid):
            eid = resolve_edition_id(sid, eid, strict=True)
    elif any(ch in edition_id for ch in ("/", "\\", "..")):
        _validate_slug(edition_id, field_name="edition_id")
        eid = edition_id
    else:
        eid = resolve_edition_id(sid, edition_id, strict=True)
    return copy.deepcopy(_load_edition_view_cached(sid, eid))


def project_sub_kc_order(subject_id: str, edition_id: str | None = None) -> list[str]:
    """Return canonical ``sub_kc_id``s ordered according to the textbook edition's TOC."""
    sid = _validate_slug(subject_id, field_name="subject_id")
    eid = resolve_edition_id(sid, edition_id, strict=bool(edition_id))
    ordered, _ = _sub_kc_index_cached(sid, eid)
    return list(ordered)


def locate_sub_kc_in_edition(
    subject_id: str,
    sub_kc_id: str,
    edition_id: str | None = None,
) -> dict[str, Any] | None:
    """Return the exact Volume/Chapter/Section coordinate of a ``sub_kc_id`` in an edition."""
    sid = _validate_slug(subject_id, field_name="subject_id")
    eid = resolve_edition_id(sid, edition_id, strict=bool(edition_id))
    _, index = _sub_kc_index_cached(sid, eid)
    hit = index.get(sub_kc_id)
    if hit is None:
        return None
    out = dict(hit)
    out["topic_ids"] = list(hit["topic_ids"])
    return out


def project_curriculum_outline(
    subject_id: str,
    edition_id: str | None = None,
    *,
    completed_sub_kc_ids: Iterable[str] | None = None,
) -> dict[str, Any]:
    """Project a textbook edition into a renderable outline with progress statistics."""
    sid = _validate_slug(subject_id, field_name="subject_id")
    eid = resolve_edition_id(sid, edition_id, strict=bool(edition_id))
    raw = _load_edition_view_cached(sid, eid)
    completed = set(completed_sub_kc_ids or ())

    total_all = 0
    done_all = 0
    next_sub_kc: str | None = None
    projected_volumes: list[dict[str, Any]] = []

    for vol in raw.get("volumes") or []:
        vol_total = 0
        vol_done = 0
        projected_chapters: list[dict[str, Any]] = []
        for ch in vol.get("chapters") or []:
            ch_total = 0
            ch_done = 0
            projected_sections: list[dict[str, Any]] = []
            for sec in ch.get("sections") or []:
                sids = [str(sk) for sk in (sec.get("sub_kc_ids") or [])]
                sec_total = len(sids)
                sec_done = sum(1 for sk in sids if sk in completed)
                if next_sub_kc is None:
                    for sk in sids:
                        if sk not in completed:
                            next_sub_kc = sk
                            break
                ch_total += sec_total
                ch_done += sec_done
                projected_sections.append(
                    {
                        "section_id": str(sec.get("section_id") or ""),
                        "title_zh": str(sec.get("title_zh") or ""),
                        "topic_ids": list(sec.get("topic_ids") or []),
                        "sub_kc_ids": sids,
                        "total_sub_kcs": sec_total,
                        "completed_sub_kcs": sec_done,
                        "progress_pct": round((sec_done / sec_total) * 100.0, 1) if sec_total else 0.0,
                    }
                )
            vol_total += ch_total
            vol_done += ch_done
            projected_chapters.append(
                {
                    "chapter_id": str(ch.get("chapter_id") or ""),
                    "title_zh": str(ch.get("title_zh") or ""),
                    "sections": projected_sections,
                    "total_sub_kcs": ch_total,
                    "completed_sub_kcs": ch_done,
                    "progress_pct": round((ch_done / ch_total) * 100.0, 1) if ch_total else 0.0,
                }
            )
        total_all += vol_total
        done_all += vol_done
        projected_volumes.append(
            {
                "volume_id": str(vol.get("volume_id") or ""),
                "title_zh": str(vol.get("title_zh") or ""),
                "chapters": projected_chapters,
                "total_sub_kcs": vol_total,
                "completed_sub_kcs": vol_done,
                "progress_pct": round((vol_done / vol_total) * 100.0, 1) if vol_total else 0.0,
            }
        )

    return {
        "schema_version": EDITION_VIEW_SCHEMA_VERSION,
        "subject_id": sid,
        "edition_id": eid,
        "edition_name_zh": str(raw.get("edition_name_zh") or ""),
        "edition_name_en": str(raw.get("edition_name_en") or ""),
        "publisher_zh": str(raw.get("publisher_zh") or ""),
        "is_default": bool(raw.get("is_default")),
        "total_sub_kcs": total_all,
        "completed_sub_kcs": done_all,
        "progress_pct": round((done_all / total_all) * 100.0, 1) if total_all else 0.0,
        "next_sub_kc_id": next_sub_kc,
        "volumes": projected_volumes,
    }


def validate_edition_view(subject_id: str, edition_id: str) -> list[str]:
    """Validate structural integrity, Apache-2.0 provenance, and 100% bijective KC coverage."""
    errors: list[str] = []
    sid = _validate_slug(subject_id, field_name="subject_id")
    eid = _validate_slug(edition_id, field_name="edition_id")
    raw = _load_edition_view_cached(sid, eid)

    if raw.get("schema_version") != EDITION_VIEW_SCHEMA_VERSION:
        errors.append(f"{sid}/{eid}: invalid schema_version {raw.get('schema_version')!r}")
    if raw.get("provenance") != EDITION_VIEW_PROVENANCE:
        errors.append(f"{sid}/{eid}: invalid provenance {raw.get('provenance')!r}")
    if raw.get("subject_id") != sid:
        errors.append(f"{sid}/{eid}: subject_id mismatch {raw.get('subject_id')!r}")
    if raw.get("edition_id") != eid:
        errors.append(f"{sid}/{eid}: edition_id mismatch {raw.get('edition_id')!r}")
    for req_field in ("edition_name_zh", "edition_name_en", "publisher_zh"):
        if not str(raw.get(req_field) or "").strip():
            errors.append(f"{sid}/{eid}: missing {req_field}")

    volumes = raw.get("volumes")
    if not isinstance(volumes, list) or not volumes:
        errors.append(f"{sid}/{eid}: volumes must be a non-empty list")
        return errors

    canonical_list = _canonical_sub_kc_ids(sid)
    canonical_set = set(canonical_list)
    seen_vol_ids: set[str] = set()
    seen_ch_ids: set[str] = set()
    seen_sec_ids: set[str] = set()
    seen_sub_kcs: list[str] = []
    seen_sub_kc_set: set[str] = set()

    for vol in volumes:
        vol_id = str(vol.get("volume_id") or "").strip()
        if not vol_id or vol_id in seen_vol_ids:
            errors.append(f"{sid}/{eid}: invalid or duplicate volume_id {vol_id!r}")
        seen_vol_ids.add(vol_id)
        if not str(vol.get("title_zh") or "").strip():
            errors.append(f"{sid}/{eid}: volume {vol_id!r} missing title_zh")

        chapters = vol.get("chapters")
        if not isinstance(chapters, list) or not chapters:
            errors.append(f"{sid}/{eid}: volume {vol_id!r} has no chapters")
            continue
        for ch in chapters:
            ch_id = str(ch.get("chapter_id") or "").strip()
            ch_key = f"{vol_id}/{ch_id}"
            if not ch_id or ch_key in seen_ch_ids:
                errors.append(f"{sid}/{eid}: invalid or duplicate chapter_id {ch_key!r}")
            seen_ch_ids.add(ch_key)
            if not str(ch.get("title_zh") or "").strip():
                errors.append(f"{sid}/{eid}: chapter {ch_key!r} missing title_zh")

            sections = ch.get("sections")
            if not isinstance(sections, list) or not sections:
                errors.append(f"{sid}/{eid}: chapter {ch_key!r} has no sections")
                continue
            for sec in sections:
                sec_id = str(sec.get("section_id") or "").strip()
                sec_key = f"{ch_key}/{sec_id}"
                if not sec_id or sec_key in seen_sec_ids:
                    errors.append(f"{sid}/{eid}: invalid or duplicate section_id {sec_key!r}")
                seen_sec_ids.add(sec_key)
                if not str(sec.get("title_zh") or "").strip():
                    errors.append(f"{sid}/{eid}: section {sec_key!r} missing title_zh")

                sids = sec.get("sub_kc_ids")
                if not isinstance(sids, list) or not sids:
                    errors.append(f"{sid}/{eid}: section {sec_key!r} has no sub_kc_ids")
                    continue
                for sk in sids:
                    sk_id = str(sk)
                    if sk_id not in canonical_set:
                        errors.append(f"{sid}/{eid}: dangling sub_kc_id {sk_id!r} in {sec_key}")
                    elif sk_id in seen_sub_kc_set:
                        errors.append(f"{sid}/{eid}: duplicate sub_kc_id {sk_id!r} in {sec_key}")
                    seen_sub_kc_set.add(sk_id)
                    seen_sub_kcs.append(sk_id)

    missing = sorted(canonical_set - seen_sub_kc_set)
    if missing:
        errors.append(
            f"{sid}/{eid}: missing {len(missing)} canonical sub_kc_ids (sample: {missing[:5]})"
        )
    if len(seen_sub_kcs) != len(canonical_list) and not missing:
        errors.append(
            f"{sid}/{eid}: sub_kc count {len(seen_sub_kcs)} != canonical {len(canonical_list)}"
        )

    return errors


def validate_all_edition_views() -> dict[str, list[str]]:
    """Validate every registered edition view across all subjects; returns ``{key: errors}`` for failures only."""
    failures: dict[str, list[str]] = {}
    all_editions = list_all_editions()
    for sid, items in all_editions.items():
        defaults = [it["edition_id"] for it in items if it["is_default"]]
        if len(defaults) != 1:
            failures[f"{sid}/_meta"] = [f"Expected exactly 1 default edition, found {defaults}"]
        default_order = project_sub_kc_order(sid, defaults[0]) if defaults else []
        for it in items:
            eid = it["edition_id"]
            errs = validate_edition_view(sid, eid)
            if not it["is_default"] and default_order:
                alt_order = project_sub_kc_order(sid, eid)
                default_vols = [
                    (v["volume_id"], v["title_zh"])
                    for v in (_load_edition_view_cached(sid, defaults[0]).get("volumes") or [])
                ]
                alt_vols = [
                    (v["volume_id"], v["title_zh"])
                    for v in (_load_edition_view_cached(sid, eid).get("volumes") or [])
                ]
                if alt_order == default_order and alt_vols == default_vols:
                    errs.append(f"{sid}/{eid}: non-default edition has identical order and volumes to default")
            if errs:
                failures[f"{sid}/{eid}"] = errs
    return failures


__all__ = [
    "ATLAS_SUBJECTS_ROOT",
    "EDITION_VIEWS_ROOT",
    "EDITION_VIEW_PROVENANCE",
    "EDITION_VIEW_SCHEMA_VERSION",
    "clear_edition_views_caches",
    "list_all_editions",
    "list_editions",
    "list_registered_edition_views_roots",
    "load_edition_view",
    "locate_sub_kc_in_edition",
    "project_curriculum_outline",
    "project_sub_kc_order",
    "register_edition_views_root",
    "resolve_edition_id",
    "unregister_edition_views_root",
    "validate_all_edition_views",
    "validate_edition_view",
]
