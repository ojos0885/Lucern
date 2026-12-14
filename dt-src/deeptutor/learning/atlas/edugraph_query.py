"""EduGraph Stage 2 clean-room Apache-2.0 read-only curriculum graph query engine.

Provides three unified read-only operations for teaching/chat/reading agents:
1. ``search_concept(query, subject_id=None, limit=10)``
2. ``get_prereq_neighborhood(kc_id, hops=2)``
3. ``plan_remediation_path(target_kc, learner_state=None, max_hops=3)``

Architecture invariants:
- 100% Apache-2.0 clean-room over Lucern's own mounted curriculum packs + built-in
  ``cross_subject_skeleton.json`` (< 80 KB). Zero CC BY-SA 4.0 data.
- Prefers live mounted curriculum packs in ``AtlasRegistry`` when installed.
- Gracefully degrades to the built-in cross-subject skeleton for uninstalled subjects
  and includes actionable ``download_hint`` metadata — NEVER raises 404/KeyError.
"""

from __future__ import annotations

from collections import deque
from collections.abc import Mapping
import re
from typing import Any

from .bridge_resolver import (
    ALL_CROSS_SUBJECT_BRIDGE_SPECS,
    CANONICAL_TEN_SUBJECTS,
    get_cross_subject_skeleton,
)

_TOKEN_RE = re.compile(r"[a-z0-9_.-]+|[\u4e00-\u9fff]+", re.IGNORECASE)


def _catalog_size_map(pack_manager: Any | None = None) -> dict[str, dict[str, Any]]:
    try:
        if pack_manager is None:
            from .pack_manager import _load_bundled_catalog

            raw = _load_bundled_catalog()
            packs = raw.get("packs") or []
        else:
            raw = pack_manager.get_catalog_view(force_refresh=False)
            packs = raw.get("packs") or []
        return {
            str(p.get("subject_id") or ""): dict(p)
            for p in packs
            if isinstance(p, dict) and str(p.get("subject_id") or "")
        }
    except Exception:
        return {}


def _download_hint_for_subject(
    subject_id: str,
    *,
    skeleton: dict[str, Any],
    catalog_by_subject: dict[str, dict[str, Any]],
) -> dict[str, Any]:
    sid = str(subject_id or "").strip()
    sk_subj = (skeleton.get("subjects") or {}).get(sid) or {}
    cat_subj = catalog_by_subject.get(sid) or {}
    name_zh = str(cat_subj.get("name_zh") or sk_subj.get("name_zh") or sid)
    name_en = str(cat_subj.get("name_en") or sk_subj.get("name_en") or sid)
    size_bytes = int(cat_subj.get("size_bytes") or 0)
    mb = round(size_bytes / (1024 * 1024), 2) if size_bytes > 0 else None
    hint_zh = (
        f"学科《{name_zh}》课程包尚未下载（约 {mb:.1f} MB），下载后可查看完整先修链与题库练习。"
        if mb is not None
        else f"学科《{name_zh}》课程包尚未下载，下载后可查看完整先修链与题库练习。"
    )
    hint_en = (
        f"Subject pack '{name_en}' is not installed (~{mb:.1f} MB). Install it to unlock full prerequisites and practice."
        if mb is not None
        else f"Subject pack '{name_en}' is not installed. Install it to unlock full prerequisites and practice."
    )
    return {
        "subject_id": sid,
        "name_zh": name_zh,
        "name_en": name_en,
        "size_bytes": size_bytes,
        "kc_count": int(cat_subj.get("kc_count") or sk_subj.get("kc_count") or 0),
        "edition_count": int(cat_subj.get("edition_count") or sk_subj.get("edition_count") or 0),
        "hint_zh": hint_zh,
        "hint_en": hint_en,
    }


def _subject_of(kc_id: str) -> str:
    clean = str(kc_id or "").strip()
    return clean.split(".", 1)[0] if "." in clean else ""


def _resolve_registry(registry: Any | None) -> Any:
    if registry is not None:
        return registry
    from .loader import get_atlas_registry

    return get_atlas_registry()


def _normalize_text(text: str) -> str:
    return re.sub(r"\s+", " ", str(text or "").strip().lower())


def _score_match(query_norm: str, query_tokens: list[str], *, kc_id: str, name_zh: str, name_en: str) -> float:
    kid_l = kc_id.lower()
    zh_l = name_zh.lower()
    en_l = name_en.lower()
    if query_norm == kid_l:
        return 100.0
    if query_norm == zh_l or (en_l and query_norm == en_l):
        return 95.0
    score = 0.0
    if query_norm in zh_l:
        score += 60.0 + min(20.0, 20.0 * len(query_norm) / max(1, len(zh_l)))
    if en_l and query_norm in en_l:
        score += 55.0 + min(15.0, 15.0 * len(query_norm) / max(1, len(en_l)))
    if query_norm in kid_l:
        score += 45.0
    if score == 0.0 and query_tokens:
        hits = 0
        for tok in query_tokens:
            if tok in zh_l or tok in en_l or tok in kid_l:
                hits += 1
        if hits > 0:
            score += 40.0 * (hits / len(query_tokens))
    return score


def _node_meta(
    kc_id: str,
    *,
    registry: Any,
    skeleton: dict[str, Any],
    catalog_by_subject: dict[str, dict[str, Any]],
) -> dict[str, Any]:
    kid = str(kc_id or "").strip()
    sid = _subject_of(kid)
    kc = registry.get_kc_or_none(kid) if registry is not None else None
    sk_concept = (skeleton.get("concepts") or {}).get(kid) or {}
    sk_subj = (skeleton.get("subjects") or {}).get(sid) or {}

    if kc is not None:
        subj = registry.get_subject_or_none(kc.subject_id)
        return {
            "kc_id": kc.atlas_kc_id,
            "subject_id": kc.subject_id,
            "subject_name_zh": subj.name_zh if subj else str(sk_subj.get("name_zh") or kc.subject_id),
            "subject_name_en": subj.name_en if subj else str(sk_subj.get("name_en") or kc.subject_id),
            "unit_id": kc.unit_id or kc.module_id,
            "name_zh": kc.name_zh,
            "name_en": str(sk_concept.get("name_en") or ""),
            "tier": str(kc.tier),
            "est_minutes": int(kc.est_minutes or 6),
            "pack_installed": True,
            "source": "mounted_pack",
        }

    installed = bool(registry.is_subject_installed(sid)) if (registry is not None and sid) else False
    out: dict[str, Any] = {
        "kc_id": kid,
        "subject_id": sid,
        "subject_name_zh": str(sk_subj.get("name_zh") or sid),
        "subject_name_en": str(sk_subj.get("name_en") or sid),
        "unit_id": str(sk_concept.get("unit_id") or (".".join(kid.split(".")[:2]) if "." in kid else "")),
        "name_zh": str(sk_concept.get("name_zh") or kid),
        "name_en": str(sk_concept.get("name_en") or ""),
        "tier": str(sk_concept.get("tier") or "A"),
        "est_minutes": 8,
        "pack_installed": installed,
        "source": "skeleton" if sk_concept else "reference_only",
    }
    if sid and not installed and sid in CANONICAL_TEN_SUBJECTS:
        out["download_hint"] = _download_hint_for_subject(
            sid, skeleton=skeleton, catalog_by_subject=catalog_by_subject
        )
    return out


def search_concept(
    query: str,
    *,
    subject_id: str | None = None,
    limit: int = 10,
    registry: Any | None = None,
    pack_manager: Any | None = None,
) -> dict[str, Any]:
    """Search STEM concepts across mounted curriculum packs and built-in cross-subject skeleton."""
    q_raw = str(query or "").strip()
    q_norm = _normalize_text(q_raw)
    clean_sid = str(subject_id or "").strip() or None
    max_results = max(1, min(int(limit or 10), 50))

    if not q_norm:
        return {
            "query": q_raw,
            "subject_filter": clean_sid,
            "total": 0,
            "results": [],
            "uninstalled_subjects": [],
        }

    reg = _resolve_registry(registry)
    skeleton = get_cross_subject_skeleton()
    catalog_by_subject = _catalog_size_map(pack_manager)
    tokens = [t.lower() for t in _TOKEN_RE.findall(q_norm) if len(t) >= 1]

    candidates: dict[str, tuple[float, dict[str, Any]]] = {}

    # 1. Search mounted packs first
    target_sids = [clean_sid] if clean_sid else reg.installed_subject_ids()
    for sid in target_sids:
        if not reg.is_subject_installed(sid):
            continue
        for kc in reg.iter_subject_kcs(sid):
            sk_c = (skeleton.get("concepts") or {}).get(kc.atlas_kc_id) or {}
            name_en = str(sk_c.get("name_en") or "")
            sc = _score_match(q_norm, tokens, kc_id=kc.atlas_kc_id, name_zh=kc.name_zh, name_en=name_en)
            if sc > 0.0:
                meta = _node_meta(
                    kc.atlas_kc_id,
                    registry=reg,
                    skeleton=skeleton,
                    catalog_by_subject=catalog_by_subject,
                )
                meta["score"] = round(sc + 5.0, 2)  # Slight boost for installed full content
                candidates[kc.atlas_kc_id] = (sc + 5.0, meta)

    # 2. Merge / degrade to built-in cross-subject skeleton for uninstalled subjects (never 404)
    for kid, sk_c in (skeleton.get("concepts") or {}).items():
        if kid in candidates:
            continue
        sid = str(sk_c.get("subject_id") or _subject_of(kid))
        if clean_sid and sid != clean_sid:
            continue
        name_zh = str(sk_c.get("name_zh") or "")
        name_en = str(sk_c.get("name_en") or "")
        sc = _score_match(q_norm, tokens, kc_id=kid, name_zh=name_zh, name_en=name_en)
        if sc > 0.0:
            meta = _node_meta(
                kid,
                registry=reg,
                skeleton=skeleton,
                catalog_by_subject=catalog_by_subject,
            )
            meta["score"] = round(sc, 2)
            candidates[kid] = (sc, meta)

    # Also match edge concept descriptions in skeleton (helps queries like "欧姆定律" or "质量守恒")
    for edge in skeleton.get("edges") or ():
        concept_zh = str(edge.get("concept_zh") or "")
        if not concept_zh:
            continue
        sc = _score_match(q_norm, tokens, kc_id="", name_zh=concept_zh, name_en="")
        if sc <= 0.0:
            continue
        for kid in (edge.get("source_kc_id"), *(edge.get("target_kc_ids") or ())):
            if not kid or kid in candidates:
                continue
            sid = _subject_of(kid)
            if clean_sid and sid != clean_sid:
                continue
            meta = _node_meta(
                kid,
                registry=reg,
                skeleton=skeleton,
                catalog_by_subject=catalog_by_subject,
            )
            meta["score"] = round(sc * 0.85, 2)
            candidates[kid] = (sc * 0.85, meta)

    ranked = [item for _score, item in sorted(candidates.values(), key=lambda pair: (-pair[0], pair[1]["kc_id"]))][
        :max_results
    ]

    uninstalled_sids: list[str] = []
    for item in ranked:
        sid = str(item.get("subject_id") or "")
        if sid and not item.get("pack_installed") and sid in CANONICAL_TEN_SUBJECTS and sid not in uninstalled_sids:
            uninstalled_sids.append(sid)
    if clean_sid and not reg.is_subject_installed(clean_sid) and clean_sid in CANONICAL_TEN_SUBJECTS:
        if clean_sid not in uninstalled_sids:
            uninstalled_sids.insert(0, clean_sid)

    return {
        "query": q_raw,
        "subject_filter": clean_sid,
        "total": len(ranked),
        "results": ranked,
        "uninstalled_subjects": [
            _download_hint_for_subject(sid, skeleton=skeleton, catalog_by_subject=catalog_by_subject)
            for sid in uninstalled_sids
        ],
    }


def _build_skeleton_adjacency(
    skeleton: dict[str, Any],
) -> tuple[dict[str, list[tuple[str, str, str]]], dict[str, list[tuple[str, str, str]]]]:
    """Build ``(prereqs_of, dependents_of)`` maps from skeleton cross-subject edges."""
    prereqs_of: dict[str, list[tuple[str, str, str]]] = {}
    dependents_of: dict[str, list[tuple[str, str, str]]] = {}
    for edge in skeleton.get("edges") or ():
        src = str(edge.get("source_kc_id") or "").strip()
        rel = str(edge.get("relation") or "hard_prereq")
        note = str(edge.get("concept_zh") or "")
        for tgt in edge.get("target_kc_ids") or ():
            t = str(tgt or "").strip()
            if not src or not t:
                continue
            prereqs_of.setdefault(src, []).append((t, rel, note))
            dependents_of.setdefault(t, []).append((src, rel, note))
    return prereqs_of, dependents_of


def get_prereq_neighborhood(
    kc_id: str,
    *,
    hops: int = 2,
    registry: Any | None = None,
    pack_manager: Any | None = None,
) -> dict[str, Any]:
    """Return 1..3-hop prerequisite and dependent neighborhood across mounted packs & skeleton."""
    kid = str(kc_id or "").strip()
    clamped_hops = max(1, min(int(hops or 2), 3))
    reg = _resolve_registry(registry)
    skeleton = get_cross_subject_skeleton()
    catalog_by_subject = _catalog_size_map(pack_manager)

    # Resolve legacy v1 alias if applicable
    resolved_kid = reg.resolve_kc_id(kid) if kid else ""
    target_id = resolved_kid or kid

    sk_prereqs, sk_dependents = _build_skeleton_adjacency(skeleton)
    root_meta = _node_meta(
        target_id, registry=reg, skeleton=skeleton, catalog_by_subject=catalog_by_subject
    )
    found = root_meta["source"] != "reference_only" or target_id in sk_prereqs or target_id in sk_dependents

    # BFS backward along prerequisites (both intra-subject from mounted packs & cross-subject bridges)
    prereq_nodes: dict[str, dict[str, Any]] = {}
    edges_out: list[dict[str, Any]] = []
    seen_edges: set[tuple[str, str, str]] = set()

    q_back: deque[tuple[str, int]] = deque([(target_id, 0)])
    visited_back: dict[str, int] = {target_id: 0}

    while q_back:
        cur, dist = q_back.popleft()
        if dist >= clamped_hops:
            continue

        neighbors: list[tuple[str, str, str]] = []
        kc = reg.get_kc_or_none(cur)
        if kc is not None:
            for pid in kc.prerequisite_ids:
                resolved_p = reg.resolve_kc_id(pid)
                neighbors.append((resolved_p or pid, "intra_prereq", ""))
            for br in kc.cross_subject_bridges:
                if br.target_kc_id:
                    neighbors.append((br.target_kc_id, f"cross_{br.relation}", br.concept_zh))
        for tgt, rel, note in sk_prereqs.get(cur, ()):
            neighbors.append((tgt, f"cross_{rel}", note))

        for nxt, edge_kind, note in neighbors:
            if not nxt or nxt == target_id:
                continue
            ekey = (nxt, cur, edge_kind)
            if ekey not in seen_edges:
                seen_edges.add(ekey)
                edges_out.append(
                    {
                        "from_kc_id": nxt,
                        "to_kc_id": cur,
                        "relation": edge_kind,
                        "concept_zh": note,
                    }
                )
            nd = dist + 1
            if nxt not in visited_back or nd < visited_back[nxt]:
                visited_back[nxt] = nd
                node_info = _node_meta(
                    nxt, registry=reg, skeleton=skeleton, catalog_by_subject=catalog_by_subject
                )
                node_info["hop"] = nd
                node_info["relation"] = edge_kind
                prereq_nodes[nxt] = node_info
                q_back.append((nxt, nd))

    # 1..hops forward dependents (intra-subject + cross-subject applications, e.g. j_math -> j_phys/j_chem)
    dependent_nodes: dict[str, dict[str, Any]] = {}
    q_fwd: deque[tuple[str, int]] = deque([(target_id, 0)])
    visited_fwd: dict[str, int] = {target_id: 0}

    while q_fwd:
        cur, dist = q_fwd.popleft()
        if dist >= clamped_hops:
            continue
        fwd_neighbors: list[tuple[str, str, str]] = []
        if reg.is_subject_installed(_subject_of(cur)):
            for dep in reg.get_dependents(cur):
                fwd_neighbors.append((dep, "intra_dependent", ""))
        for dep, rel, note in sk_dependents.get(cur, ()):
            fwd_neighbors.append((dep, f"cross_{rel}", note))

        for nxt, edge_kind, note in fwd_neighbors:
            if not nxt or nxt == target_id:
                continue
            ekey = (cur, nxt, edge_kind)
            if ekey not in seen_edges:
                seen_edges.add(ekey)
                edges_out.append(
                    {
                        "from_kc_id": cur,
                        "to_kc_id": nxt,
                        "relation": edge_kind,
                        "concept_zh": note,
                    }
                )
            nd = dist + 1
            if nxt not in visited_fwd or nd < visited_fwd[nxt]:
                visited_fwd[nxt] = nd
                node_info = _node_meta(
                    nxt, registry=reg, skeleton=skeleton, catalog_by_subject=catalog_by_subject
                )
                node_info["hop"] = nd
                node_info["relation"] = edge_kind
                dependent_nodes[nxt] = node_info
                q_fwd.append((nxt, nd))

    uninstalled_sids: list[str] = []
    for n in (root_meta, *prereq_nodes.values(), *dependent_nodes.values()):
        sid = str(n.get("subject_id") or "")
        if sid and not n.get("pack_installed") and sid in CANONICAL_TEN_SUBJECTS and sid not in uninstalled_sids:
            uninstalled_sids.append(sid)

    return {
        "kc_id": target_id,
        "found": found,
        "hops": clamped_hops,
        "root": root_meta,
        "prerequisites": sorted(prereq_nodes.values(), key=lambda x: (x["hop"], x["kc_id"])),
        "dependents": sorted(dependent_nodes.values(), key=lambda x: (x["hop"], x["kc_id"])),
        "edges": edges_out,
        "uninstalled_subjects": [
            _download_hint_for_subject(sid, skeleton=skeleton, catalog_by_subject=catalog_by_subject)
            for sid in uninstalled_sids
        ],
    }


def _extract_learner_mastery(learner_state: Mapping[str, Any] | None) -> tuple[set[str], set[str], dict[str, float]]:
    """Normalize flexible learner_state inputs into ``(mastered_ids, weak_ids, scores_map)``."""
    mastered: set[str] = set()
    weak: set[str] = set()
    scores: dict[str, float] = {}
    if not isinstance(learner_state, Mapping):
        return mastered, weak, scores

    for mid in learner_state.get("mastered_kc_ids") or ():
        s = str(mid or "").strip()
        if s:
            mastered.add(s)
            scores[s] = max(scores.get(s, 0.0), 0.9)
    for wid in learner_state.get("weak_kc_ids") or ():
        s = str(wid or "").strip()
        if s:
            weak.add(s)
            scores[s] = min(scores.get(s, 0.3), 0.3)

    raw_scores = learner_state.get("mastery_by_kc") or learner_state.get("scores")
    if isinstance(raw_scores, Mapping):
        for k, v in raw_scores.items():
            try:
                f = float(v)
            except (TypeError, ValueError):
                continue
            ks = str(k).strip()
            scores[ks] = f
            if f >= 0.8:
                mastered.add(ks)
            elif f < 0.6:
                weak.add(ks)

    # Also allow flat {kc_id: float_score} dict directly
    for k, v in learner_state.items():
        if k in {"mastered_kc_ids", "weak_kc_ids", "mastery_by_kc", "scores", "path_id"}:
            continue
        if isinstance(v, (int, float)) and not isinstance(v, bool):
            ks = str(k).strip()
            f = float(v)
            scores[ks] = f
            if f >= 0.8:
                mastered.add(ks)
            elif f < 0.6:
                weak.add(ks)

    mastered -= weak
    return mastered, weak, scores


def plan_remediation_path(
    target_kc: str,
    learner_state: Mapping[str, Any] | None = None,
    *,
    max_hops: int = 3,
    registry: Any | None = None,
    pack_manager: Any | None = None,
) -> dict[str, Any]:
    """Plan an ordered prerequisite remediation path to ``target_kc`` respecting learner mastery."""
    clamped_hops = max(1, min(int(max_hops or 3), 3))
    neighborhood = get_prereq_neighborhood(
        target_kc,
        hops=clamped_hops,
        registry=registry,
        pack_manager=pack_manager,
    )
    mastered, weak, scores = _extract_learner_mastery(learner_state)

    prereqs = list(neighborhood["prerequisites"])
    # Deepest prerequisites first (highest hop -> lowest hop) so foundational gaps come first
    ordered_steps: list[dict[str, Any]] = []
    skipped_mastered: list[str] = []

    for node in sorted(prereqs, key=lambda item: (-int(item.get("hop") or 1), 0 if item["kc_id"] in weak else 1, item["kc_id"])):
        kid = node["kc_id"]
        if kid in mastered:
            skipped_mastered.append(kid)
            continue
        status = "weak" if kid in weak else ("in_progress" if kid in scores else "unseen")
        step = {
            **node,
            "learner_status": status,
            "current_mastery": scores.get(kid),
            "priority": "high" if status == "weak" or int(node.get("hop") or 1) == 1 else "normal",
        }
        ordered_steps.append(step)

    root = dict(neighborhood["root"])
    root_id = root["kc_id"]
    if root_id not in mastered:
        ordered_steps.append(
            {
                **root,
                "hop": 0,
                "relation": "target",
                "learner_status": "weak" if root_id in weak else ("in_progress" if root_id in scores else "unseen"),
                "current_mastery": scores.get(root_id),
                "priority": "target",
            }
        )

    total_minutes = sum(int(s.get("est_minutes") or 6) for s in ordered_steps)

    return {
        "target_kc": root_id,
        "found": neighborhood["found"],
        "max_hops": clamped_hops,
        "steps": ordered_steps,
        "step_count": len(ordered_steps),
        "estimated_total_minutes": total_minutes,
        "skipped_mastered_kc_ids": skipped_mastered,
        "uninstalled_subjects": neighborhood["uninstalled_subjects"],
    }


__all__ = [
    "ALL_CROSS_SUBJECT_BRIDGE_SPECS",
    "get_prereq_neighborhood",
    "plan_remediation_path",
    "search_concept",
]
