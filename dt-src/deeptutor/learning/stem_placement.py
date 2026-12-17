"""Adaptive STEM Atlas placement engine (10-15 items, Log-Odds decay propagation, M0 materialization)."""

from __future__ import annotations

from collections import deque
from collections.abc import Sequence
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation
import hashlib
import heapq
import json
import math
from pathlib import Path
import re
import time
from typing import Any, Literal
import uuid

from pydantic import BaseModel, ConfigDict, Field

from deeptutor.learning.atlas.choice_sanitizer import (
    detect_option_spoiler_leak,
    normalize_spaced_inline_math,
    sanitize_student_choice_text,
)
from deeptutor.learning.confidence import compute_kc_confidence, confidence_tier_from_score
from deeptutor.learning.models import (
    CbmConfidence,
    ConfidenceTier,
    KnowledgePoint,
    KnowledgeType,
    LearnerProfile,
    LearningModule,
    LearningProgress,
    LearningStage,
    PlacementTestOut,
    QuizAttempt,
    TemplateQuality,
    TopicMetadata,
    normalize_template_quality,
)
from deeptutor.learning.objective_relations import validate_objective_relations
from deeptutor.learning.storage import LearningStore
from deeptutor.services.file_io import atomic_write_json

MIN_PLACEMENT_ITEMS = 10
MAX_PLACEMENT_ITEMS = 15
EARLY_STOP_MIN_ITEMS = 8
EARLY_STOP_MIN_EXT_ANCHORS = 2
TEST_OUT_THRESHOLD = 0.85
INFERRED_ANCESTOR_THRESHOLD = 0.90
INFERRED_ANCESTOR_MAX_HOPS = 2
SPOT_CHECK_DAYS_PROBED = 3.0
SPOT_CHECK_DAYS_INFERRED = 2.0
WEAK_EXT_THRESHOLD = 0.35
MAX_M0_PREREQS = 6
ANCESTOR_DECAY = 0.65
DESCENDANT_DECAY = 0.60
ANCESTOR_MAX_PROB = 0.92
SKIP_POSTERIOR = 0.12


_M0_MICRO_PACK_CACHE: dict[str, dict[str, Any] | None] = {}
_REGISTERED_M0_PACK_ROOTS: list[Path] = []
_BUILTIN_M0_PACK_DIR = Path(__file__).resolve().parent / "atlas" / "m0_micro_packs"


def clear_m0_micro_pack_cache() -> None:
    """Clear the cached M0 micro-pack payloads."""
    _M0_MICRO_PACK_CACHE.clear()


def register_m0_pack_root(pack_root: str | Path, *, prepend: bool = True) -> Path:
    """Register an additional ``m0_micro_packs`` directory and clear the M0 cache."""
    resolved = Path(pack_root).resolve()
    if resolved in _REGISTERED_M0_PACK_ROOTS:
        _REGISTERED_M0_PACK_ROOTS.remove(resolved)
    if prepend:
        _REGISTERED_M0_PACK_ROOTS.insert(0, resolved)
    else:
        _REGISTERED_M0_PACK_ROOTS.append(resolved)
    clear_m0_micro_pack_cache()
    return resolved


def unregister_m0_pack_root(pack_root: str | Path) -> bool:
    """Unregister a mounted ``m0_micro_packs`` directory and clear the M0 cache."""
    resolved = Path(pack_root).resolve()
    if resolved in _REGISTERED_M0_PACK_ROOTS:
        _REGISTERED_M0_PACK_ROOTS.remove(resolved)
        clear_m0_micro_pack_cache()
        return True
    return False


def load_m0_micro_pack(subject_id: str) -> dict[str, Any] | None:
    """Lazy-load an M0 micro-patch pack JSON for *subject_id* (0 IO at module import)."""
    clean_sid = str(subject_id or "").strip()
    if not clean_sid or "/" in clean_sid or "\\" in clean_sid or ".." in clean_sid:
        return None
    if clean_sid in _M0_MICRO_PACK_CACHE:
        return _M0_MICRO_PACK_CACHE[clean_sid]
    pack_path: Path | None = None
    for root in (*_REGISTERED_M0_PACK_ROOTS, _BUILTIN_M0_PACK_DIR):
        cand = root / f"{clean_sid}_m0_6pack.json"
        if cand.is_file():
            pack_path = cand
            break
    if pack_path is None:
        _M0_MICRO_PACK_CACHE[clean_sid] = None
        return None
    try:
        data = json.loads(pack_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    if not isinstance(data, dict):
        return None
    _M0_MICRO_PACK_CACHE[clean_sid] = data
    return data


def get_m0_legal_anchor_kc_ids(subject_id: str, *, registry: Any | None = None) -> list[str]:
    """Return only valid, non-null `anchor_atlas_kc_id` entries verified against AtlasRegistry."""
    pack = load_m0_micro_pack(subject_id)
    if not pack:
        return []
    if registry is None:
        from deeptutor.learning.atlas.loader import get_atlas_registry

        registry = get_atlas_registry()
    out: list[str] = []
    for item in pack.get("items") or []:
        if not isinstance(item, dict):
            continue
        anchor = item.get("anchor_atlas_kc_id")
        if not isinstance(anchor, str) or not anchor.strip():
            continue
        clean_id = anchor.strip()
        if registry.get_kc_or_none(clean_id) is not None and clean_id not in out:
            out.append(clean_id)
    return out


def _logit(p: float) -> float:
    clamped = min(0.99, max(0.01, float(p)))
    return math.log(clamped / (1.0 - clamped))


def _sigma(z: float) -> float:
    if z >= 35.0:
        return 0.9999
    if z <= -35.0:
        return 0.0001
    return 1.0 / (1.0 + math.exp(-z))


def _binary_entropy(p: float) -> float:
    c = min(0.999999, max(0.000001, float(p)))
    return -(c * math.log2(c) + (1.0 - c) * math.log2(1.0 - c))


def _bfs_distances(
    start: str,
    adjacency: dict[str, list[str]],
    *,
    max_hops: int = 3,
) -> dict[str, int]:
    """Return shortest distance ``d in [1, max_hops]`` from *start* along *adjacency*."""
    dists: dict[str, int] = {}
    queue: deque[tuple[str, int]] = deque([(start, 0)])
    visited: set[str] = {start}
    while queue:
        node, dist = queue.popleft()
        if dist >= max_hops:
            continue
        for nxt in adjacency.get(node, ()):
            if nxt in visited:
                continue
            visited.add(nxt)
            nd = dist + 1
            dists[nxt] = nd
            queue.append((nxt, nd))
    return dists


def _topological_sort_subset(
    node_ids: list[str],
    prereqs_by_id: dict[str, list[str]],
) -> list[str]:
    subset = set(node_ids)
    indegree: dict[str, int] = {nid: 0 for nid in node_ids}
    children: dict[str, list[str]] = {nid: [] for nid in node_ids}
    for nid in node_ids:
        for pid in prereqs_by_id.get(nid, ()):
            if pid in subset and pid != nid:
                indegree[nid] += 1
                children[pid].append(nid)
    queue: deque[str] = deque(sorted(nid for nid, deg in indegree.items() if deg == 0))
    ordered: list[str] = []
    while queue:
        cur = queue.popleft()
        ordered.append(cur)
        for ch in sorted(children.get(cur, ())):
            indegree[ch] -= 1
            if indegree[ch] == 0:
                queue.append(ch)
    if len(ordered) < len(node_ids):
        for nid in node_ids:
            if nid not in ordered:
                ordered.append(nid)
    return ordered


def _bf_log_odds(question_type: str, guess: float | None = None, slip: float | None = None) -> tuple[float, float, float, float]:
    g = float(guess) if guess is not None else (0.20 if question_type == "choice" else 0.05)
    s = float(slip) if slip is not None else 0.10
    g = min(0.45, max(0.01, g))
    s = min(0.45, max(0.01, s))
    ln_bf_pass = math.log((1.0 - s) / g)
    ln_bf_fail = math.log(s / (1.0 - g))
    return g, s, ln_bf_pass, ln_bf_fail


def _grade_placement_response(item: Any, user_answer: str) -> tuple[bool, str]:
    """Deterministically grade a placement item and return ``(passed, misconception_code)``."""
    ans = str(user_answer or "").strip()
    if not ans:
        return False, ""
    qtype = str(getattr(item, "question_type", "choice") or "choice")
    correct_ans = str(getattr(item, "correct_answer", "") or "").strip()
    distractors = dict(getattr(item, "distractor_misconceptions", {}) or {})
    subject_id = str(getattr(item, "subject_id", "") or "").strip()
    plugin = str(getattr(item, "verifier_plugin", "") or "").strip()
    checker = str(getattr(item, "checker", "") or "").strip()
    is_chem = subject_id.lower() in {"j_chem", "h_chem"} or plugin.lower() == "chemistry"

    if qtype == "choice":
        # Match label key first, then option body (case-sensitive for chemistry formulas).
        opts = dict(getattr(item, "options", {}) or {})
        norm_ans = ans.casefold()
        chosen_label = ""
        for lbl in opts:
            if norm_ans == str(lbl).strip().casefold():
                chosen_label = str(lbl).strip()
                break
        if not chosen_label:
            for lbl, body in opts.items():
                body_str = str(body).strip()
                matched = ans == body_str if is_chem else norm_ans == body_str.casefold()
                if matched:
                    chosen_label = str(lbl).strip()
                    break
        if not chosen_label:
            chosen_label = ans
        correct_label = ""
        for lbl in opts:
            lbl_str = str(lbl).strip()
            if correct_ans.casefold() == lbl_str.casefold():
                correct_label = lbl_str
                break
        if not correct_label:
            for lbl, body in opts.items():
                body_str = str(body).strip()
                matched = correct_ans == body_str if is_chem else correct_ans.casefold() == body_str.casefold()
                if matched:
                    correct_label = str(lbl).strip()
                    break
        if not correct_label:
            correct_label = correct_ans
        if chosen_label not in opts and is_chem:
            passed = chosen_label == correct_label
        else:
            passed = chosen_label.casefold() == correct_label.casefold()
        if passed:
            return True, ""
        chosen_body = str(opts.get(chosen_label, "")).strip() if chosen_label in opts else ""
        misc = str(
            distractors.get(chosen_label)
            or distractors.get(chosen_label.upper())
            or distractors.get(chosen_label.casefold())
            or (distractors.get(chosen_body) if chosen_body else "")
            or ("" if is_chem or not chosen_body else distractors.get(chosen_body.casefold()))
            or ""
        )
        return False, misc

    # Short-answer: try 0-token stem_verifiers if available, else exact/Decimal fallback.
    if plugin or checker or subject_id:
        try:
            from deeptutor.services.practice.stem_verifiers import dispatch_stem_answer

            res = dispatch_stem_answer(
                correct_ans,
                ans,
                question=str(getattr(item, "prompt_zh", "") or ""),
                subject_id=subject_id,
                verifier_plugin=plugin,
                checker=checker,
                distractor_misconceptions=distractors or None,
            )
            if res is not None and getattr(res, "passed", None) is not None:
                return bool(res.passed), str(getattr(res, "misconception_code", "") or "")
        except ImportError:
            pass
    if is_chem:
        if ans == correct_ans:
            return True, ""
    elif ans.casefold() == correct_ans.casefold():
        return True, ""
    try:
        d_ans = Decimal(ans.replace(",", ""))
        d_cor = Decimal(correct_ans.replace(",", ""))
        if d_ans.is_finite() and d_cor.is_finite() and abs(d_ans - d_cor) <= Decimal("1e-6"):
            return True, ""
    except (InvalidOperation, ValueError):
        pass
    misc = str(
        distractors.get(ans)
        or ("" if is_chem else distractors.get(ans.casefold()))
        or ""
    )
    return False, misc


def _lookup_misconception_prereq(code: str) -> str:
    clean = str(code or "").strip()
    if not clean:
        return ""
    try:
        from deeptutor.services.practice.misconceptions import MISCONCEPTION_TAXONOMY

        meta = MISCONCEPTION_TAXONOMY.get(clean)
        if isinstance(meta, dict):
            return str(meta.get("prerequisite_atlas_id") or "").strip()
    except ImportError:
        pass
    return ""


_VALID_TEMPLATE_QUALITIES = ("dedicated", "dedicated_verified", "module_level", "generic")


def _resolve_raw_tq(raw_tq: Any, meta_tq: Any = None, *, default_tq: str = "generic") -> str:
    if raw_tq in _VALID_TEMPLATE_QUALITIES:
        return str(raw_tq)
    if meta_tq in _VALID_TEMPLATE_QUALITIES:
        return str(meta_tq)
    return default_tq


def _is_tier_folded(
    kc_id: str,
    tier: str | None,
    *,
    active_unfolded_tiers: set[str] | frozenset[str],
    folded_kc_ids: set[str] | frozenset[str],
    is_external_prereq: bool = False,
) -> bool:
    if kc_id in folded_kc_ids:
        return True
    if is_external_prereq:
        return False
    eff_tier = str(tier or "A").strip().upper() or "A"
    unfolded = {str(t or "").strip().upper() for t in active_unfolded_tiers if str(t or "").strip()}
    if not unfolded:
        unfolded = {"A"}
    return eff_tier not in unfolded


def _is_session_kc_folded(session: PlacementSession, kc_id: str) -> bool:
    meta = session.kc_meta.get(kc_id, {})
    is_ext = bool(meta.get("is_external_prereq")) or (kc_id in set(session.ext_kc_ids))
    return _is_tier_folded(
        kc_id,
        meta.get("tier"),
        active_unfolded_tiers=session.active_unfolded_tiers,
        folded_kc_ids=session.folded_kc_ids,
        is_external_prereq=is_ext,
    )


def compute_outer_fringe(
    all_kc_ids: Sequence[str],
    prereqs: dict[str, Sequence[str]],
    mastered_or_exempted_ids: set[str] | frozenset[str],
    *,
    folded_kc_ids: set[str] | frozenset[str] = frozenset(),
    optional_prereqs: dict[str, set[str] | frozenset[str]] | None = None,
) -> list[str]:
    """ALEKS KST outer fringe: unmastered non-folded KCs whose hard non-folded prereqs are mastered/exempted."""
    mastered_set = set(mastered_or_exempted_ids)
    folded_set = set(folded_kc_ids)
    fringe: list[str] = []
    seen: set[str] = set()
    for kid in all_kc_ids:
        if kid in seen or kid in folded_set or kid in mastered_set:
            continue
        opt = optional_prereqs.get(kid, ()) if optional_prereqs else ()
        hard_prereqs = [
            p
            for p in (prereqs.get(kid, ()) or ())
            if p != kid and p not in folded_set and p not in opt
        ]
        if all(p in mastered_set for p in hard_prereqs):
            fringe.append(kid)
            seen.add(kid)
    return fringe


class PublicPlacementItem(BaseModel):
    model_config = ConfigDict(extra="ignore")

    item_id: str = ""
    template_id: str
    atlas_kc_id: str
    kc_name_zh: str = ""
    module_id: str = ""
    module_name: str = ""
    subject_id: str = ""
    verifier_plugin: str = ""
    is_external_prereq: bool = False
    template_quality: TemplateQuality | Literal["dedicated"] = "generic"
    question_type: Literal["choice", "short"] = "choice"
    prompt_zh: str
    prompt_en: str = ""
    options: dict[str, str] = Field(default_factory=dict)


@dataclass
class PlacementSession:
    """In-memory / serializable adaptive placement state for one subject."""

    session_id: str
    subject_id: str
    book_id: str = ""
    language: str = "zh"
    target_kc_ids: list[str] = field(default_factory=list)
    ext_kc_ids: list[str] = field(default_factory=list)
    all_kc_ids: list[str] = field(default_factory=list)
    prereqs: dict[str, list[str]] = field(default_factory=dict)
    children: dict[str, list[str]] = field(default_factory=dict)
    kc_meta: dict[str, dict[str, Any]] = field(default_factory=dict)
    posteriors: dict[str, float] = field(default_factory=dict)
    drill_weights: dict[str, float] = field(default_factory=dict)
    direct_results: dict[str, bool] = field(default_factory=dict)
    skipped_kcs: set[str] = field(default_factory=set)
    asked_kc_ids: list[str] = field(default_factory=list)
    consecutive_skips: int = 0
    current_item: dict[str, Any] | None = None
    history: list[dict[str, Any]] = field(default_factory=list)
    completed: bool = False
    zero_base_fast_start: bool = False
    active_unfolded_tiers: set[str] = field(default_factory=lambda: {"A"})
    folded_kc_ids: set[str] = field(default_factory=set)
    created_at: float = field(default_factory=time.time)
    updated_at: float = field(default_factory=time.time)

    def __post_init__(self) -> None:
        cleaned_tiers = {
            str(t or "").strip().upper()
            for t in (self.active_unfolded_tiers or set())
            if str(t or "").strip()
        }
        self.active_unfolded_tiers = cleaned_tiers or {"A"}
        self.folded_kc_ids = {
            str(k or "").strip()
            for k in (self.folded_kc_ids or set())
            if str(k or "").strip()
        }

    def to_dict(self) -> dict[str, Any]:
        return {
            "session_id": self.session_id,
            "subject_id": self.subject_id,
            "book_id": self.book_id,
            "language": self.language,
            "target_kc_ids": self.target_kc_ids,
            "ext_kc_ids": self.ext_kc_ids,
            "all_kc_ids": self.all_kc_ids,
            "prereqs": self.prereqs,
            "children": self.children,
            "kc_meta": self.kc_meta,
            "posteriors": self.posteriors,
            "drill_weights": self.drill_weights,
            "direct_results": self.direct_results,
            "skipped_kcs": sorted(self.skipped_kcs),
            "asked_kc_ids": self.asked_kc_ids,
            "consecutive_skips": self.consecutive_skips,
            "current_item": self.current_item,
            "history": self.history,
            "completed": self.completed,
            "zero_base_fast_start": self.zero_base_fast_start,
            "active_unfolded_tiers": sorted(self.active_unfolded_tiers),
            "folded_kc_ids": sorted(self.folded_kc_ids),
            "created_at": self.created_at,
            "updated_at": self.updated_at,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> PlacementSession:
        raw_tiers = data.get("active_unfolded_tiers")
        tiers = (
            {str(t or "").strip().upper() for t in raw_tiers if str(t or "").strip()}
            if raw_tiers
            else {"A"}
        )
        return cls(
            session_id=str(data["session_id"]),
            subject_id=str(data["subject_id"]),
            book_id=str(data.get("book_id") or ""),
            language=str(data.get("language") or "zh"),
            target_kc_ids=list(data.get("target_kc_ids") or []),
            ext_kc_ids=list(data.get("ext_kc_ids") or []),
            all_kc_ids=list(data.get("all_kc_ids") or []),
            prereqs={k: list(v) for k, v in (data.get("prereqs") or {}).items()},
            children={k: list(v) for k, v in (data.get("children") or {}).items()},
            kc_meta=dict(data.get("kc_meta") or {}),
            posteriors={k: float(v) for k, v in (data.get("posteriors") or {}).items()},
            drill_weights={k: float(v) for k, v in (data.get("drill_weights") or {}).items()},
            direct_results={k: bool(v) for k, v in (data.get("direct_results") or {}).items()},
            skipped_kcs=set(data.get("skipped_kcs") or []),
            asked_kc_ids=list(data.get("asked_kc_ids") or []),
            consecutive_skips=int(data.get("consecutive_skips") or 0),
            current_item=data.get("current_item"),
            history=list(data.get("history") or []),
            completed=bool(data.get("completed", False)),
            zero_base_fast_start=bool(data.get("zero_base_fast_start", False)),
            active_unfolded_tiers=tiers or {"A"},
            folded_kc_ids=set(data.get("folded_kc_ids") or []),
            created_at=float(data.get("created_at") or time.time()),
            updated_at=float(data.get("updated_at") or time.time()),
        )


def _apply_observation_to_posteriors(
    posteriors: dict[str, float],
    *,
    kc_id: str,
    passed: bool,
    skipped: bool,
    question_type: str,
    prereqs: dict[str, list[str]],
    children: dict[str, list[str]],
    direct_results: dict[str, bool],
    skipped_kcs: set[str],
    guess: float | None = None,
    slip: float | None = None,
    template_quality: TemplateQuality | Literal["dedicated"] = "dedicated",
    kc_meta: dict[str, dict[str, Any]] | None = None,
    folded_kc_ids: set[str] | frozenset[str] = frozenset(),
) -> dict[str, float]:
    """Pure Log-Odds bidirectional decayed propagation over *posteriors*."""
    out = dict(posteriors)
    _, _, ln_bf_pass, ln_bf_fail = _bf_log_odds(question_type, guess=guess, slip=slip)
    norm_tq = normalize_template_quality(template_quality)
    is_dedicated = norm_tq == "dedicated_verified"

    if skipped:
        out[kc_id] = SKIP_POSTERIOR
        if norm_tq == "generic":
            # Ban multi-hop propagation from generic templates.
            return out
        desc_dists = _bfs_distances(kc_id, children, max_hops=3)
        for w, dist in desc_dists.items():
            if w in folded_kc_ids or direct_results.get(w) is True:
                continue
            z_w = _logit(out.get(w, 0.50)) + (DESCENDANT_DECAY**dist) * ln_bf_fail
            out[w] = max(0.01, min(0.99, _sigma(z_w)))
        return out

    if passed:
        z_q = _logit(out.get(kc_id, 0.50)) + ln_bf_pass
        p_q = max(0.01, min(0.99, _sigma(z_q)))
        if not is_dedicated:
            # Generic / module_level probes never cross TEST_OUT_THRESHOLD and never propagate pass evidence.
            out[kc_id] = min(p_q, TEST_OUT_THRESHOLD - 0.10)
            return out
        out[kc_id] = p_q
        anc_dists = _bfs_distances(kc_id, prereqs, max_hops=INFERRED_ANCESTOR_MAX_HOPS)
        for u, dist in anc_dists.items():
            if u in folded_kc_ids or u in skipped_kcs or direct_results.get(u) is False:
                continue
            if kc_meta is not None:
                u_tq = normalize_template_quality(
                    kc_meta.get(u, {}).get("template_quality", "dedicated")
                )
                if u_tq != "dedicated_verified":
                    continue
            z_u = _logit(out.get(u, 0.50)) + (ANCESTOR_DECAY**dist) * ln_bf_pass
            out[u] = min(_sigma(z_u), p_q, ANCESTOR_MAX_PROB)
        return out

    z_q = _logit(out.get(kc_id, 0.50)) + ln_bf_fail
    p_q = max(0.01, min(0.99, _sigma(z_q)))
    if not is_dedicated:
        if norm_tq == "generic":
            # Fix 16-3: generic wrong answers never propagate downward across 3 hops and
            # gently lower self advisory score without dropping below WEAK_EXT_THRESHOLD into M0.
            out[kc_id] = min(out.get(kc_id, 0.50), max(WEAK_EXT_THRESHOLD + 0.01, p_q))
        else:
            out[kc_id] = p_q
        return out
    out[kc_id] = p_q
    desc_dists = _bfs_distances(kc_id, children, max_hops=3)
    for w, dist in desc_dists.items():
        if w in folded_kc_ids or direct_results.get(w) is True:
            continue
        z_w = _logit(out.get(w, 0.50)) + (DESCENDANT_DECAY**dist) * ln_bf_fail
        out[w] = max(0.01, min(0.99, _sigma(z_w)))
    return out


def _total_entropy(
    posteriors: dict[str, float],
    *,
    excluded_ids: set[str] | frozenset[str] = frozenset(),
) -> float:
    return sum(
        _binary_entropy(p)
        for kid, p in posteriors.items()
        if kid not in excluded_ids
    )


def _tested_ext_anchor_count(session: PlacementSession) -> int:
    ext_set = set(session.ext_kc_ids)
    return sum(
        1
        for kid in session.asked_kc_ids
        if kid in ext_set
        and not _is_session_kc_folded(session, kid)
        and bool(session.kc_meta.get(kid, {}).get("placement_anchor", True))
    )


def _anchors_converged(session: PlacementSession) -> bool:
    unfolded_ids = [
        kid for kid in session.all_kc_ids if not _is_session_kc_folded(session, kid)
    ]
    anchors = [
        kid
        for kid in unfolded_ids
        if bool(session.kc_meta.get(kid, {}).get("placement_anchor"))
    ]
    if not anchors:
        anchors = unfolded_ids
    if not anchors:
        return True

    dedicated_anchors = [
        kid
        for kid in anchors
        if normalize_template_quality(
            session.kc_meta.get(kid, {}).get("template_quality") or "dedicated"
        )
        == "dedicated_verified"
    ]
    if dedicated_anchors:
        for kid in dedicated_anchors:
            p = session.posteriors.get(kid, 0.5)
            if p < TEST_OUT_THRESHOLD and p > 0.25:
                return False
        # Unasked generic / module_level anchors never deadlock early stopping once dedicated anchors converge.
        return True

    if len(session.asked_kc_ids) >= EARLY_STOP_MIN_ITEMS:
        return True
    for kid in anchors:
        p = session.posteriors.get(kid, 0.5)
        if kid not in session.direct_results and kid not in session.skipped_kcs and p > 0.25:
            return False
    return True


def should_stop_placement(session: PlacementSession) -> bool:
    """Enforce [10, 15] item bounds and Patch #15 early convergence >= 2 external prereq anchors."""
    asked = len(session.asked_kc_ids)
    if asked >= MAX_PLACEMENT_ITEMS:
        return True
    if asked < EARLY_STOP_MIN_ITEMS:
        return False
    if asked < MIN_PLACEMENT_ITEMS:
        return (
            _tested_ext_anchor_count(session) >= EARLY_STOP_MIN_EXT_ANCHORS
            and _anchors_converged(session)
        )
    return _anchors_converged(session)


def select_next_kc(session: PlacementSession) -> str | None:
    """Select the next unasked non-folded KC maximizing expected entropy reduction * drill weight."""
    asked_set = set(session.asked_kc_ids)
    folded_set = {
        kid for kid in session.all_kc_ids if _is_session_kc_folded(session, kid)
    }
    eligible_ids = [
        kid for kid in session.all_kc_ids if kid not in asked_set and kid not in folded_set
    ]
    candidates = [
        kid
        for kid in eligible_ids
        if session.kc_meta.get(kid, {}).get("diagnostic_template_id")
    ]
    if not candidates:
        candidates = eligible_ids
    if not candidates:
        return None

    anchors = [kid for kid in candidates if session.kc_meta.get(kid, {}).get("placement_anchor")]
    pool = anchors if anchors else candidates

    # Strictly prefer dedicated/verified diagnostic KCs over generic fallbacks whenever available.
    dedicated_pool = [
        kid
        for kid in pool
        if normalize_template_quality(
            _resolve_raw_tq(session.kc_meta.get(kid, {}).get("template_quality"), default_tq="dedicated")
        )
        == "dedicated_verified"
    ]
    if dedicated_pool:
        pool = dedicated_pool

    # Patch #15: Ensure external prereq anchors are eligible/prioritized if we're approaching Q8
    # and haven't tested >= 2 external prereqs yet.
    ext_set = set(session.ext_kc_ids)
    need_ext_anchors = _tested_ext_anchor_count(session) < EARLY_STOP_MIN_EXT_ANCHORS
    ext_pool = [kid for kid in pool if kid in ext_set]
    if need_ext_anchors and len(session.asked_kc_ids) >= EARLY_STOP_MIN_ITEMS - 2 and ext_pool:
        pool = ext_pool

    # Fix 16-3: Cap consecutive items from the same module at 2 when other modules remain.
    if len(session.asked_kc_ids) >= 2:
        m_last1 = str(session.kc_meta.get(session.asked_kc_ids[-1], {}).get("module_id") or "")
        m_last2 = str(session.kc_meta.get(session.asked_kc_ids[-2], {}).get("module_id") or "")
        if m_last1 and m_last1 == m_last2:
            other_mod_pool = [
                kid
                for kid in pool
                if str(session.kc_meta.get(kid, {}).get("module_id") or "") != m_last1
            ]
            if other_mod_pool:
                pool = other_mod_pool

    probed_modules = {
        str(session.kc_meta.get(asked_id, {}).get("module_id") or "")
        for asked_id in session.asked_kc_ids
    }
    probed_modules.discard("")

    h_cur = _total_entropy(session.posteriors, excluded_ids=folded_set)
    best_kid = pool[0]
    best_score = -1.0

    for kid in pool:
        meta = session.kc_meta.get(kid, {})
        qtype = str(meta.get("question_type") or "choice")
        g, s, _, _ = _bf_log_odds(qtype)
        p_k = session.posteriors.get(kid, 0.50)
        p_pass = p_k * (1.0 - s) + (1.0 - p_k) * g
        p_fail = 1.0 - p_pass

        raw_tq = _resolve_raw_tq(meta.get("template_quality"), default_tq="dedicated")
        kid_tq_norm = normalize_template_quality(raw_tq)
        post_pass = _apply_observation_to_posteriors(
            session.posteriors,
            kc_id=kid,
            passed=True,
            skipped=False,
            question_type=qtype,
            prereqs=session.prereqs,
            children=session.children,
            direct_results=session.direct_results,
            skipped_kcs=session.skipped_kcs,
            template_quality=raw_tq,  # type: ignore[arg-type]
            kc_meta=session.kc_meta,
            folded_kc_ids=folded_set,
        )
        post_fail = _apply_observation_to_posteriors(
            session.posteriors,
            kc_id=kid,
            passed=False,
            skipped=False,
            question_type=qtype,
            prereqs=session.prereqs,
            children=session.children,
            direct_results=session.direct_results,
            skipped_kcs=session.skipped_kcs,
            template_quality=raw_tq,  # type: ignore[arg-type]
            kc_meta=session.kc_meta,
            folded_kc_ids=folded_set,
        )
        expected_h = (
            p_pass * _total_entropy(post_pass, excluded_ids=folded_set)
            + p_fail * _total_entropy(post_fail, excluded_ids=folded_set)
        )
        info_gain = max(0.0, h_cur - expected_h)
        mod_id = str(meta.get("module_id") or "")
        module_weight = 1.5 if (mod_id and mod_id not in probed_modules) else 1.0
        quality_weight = 1.25 if kid_tq_norm == "dedicated_verified" else 1.0
        score = (
            (info_gain + 1e-4)
            * float(session.drill_weights.get(kid, 1.0))
            * module_weight
            * quality_weight
        )
        if score > best_score:
            best_score = score
            best_kid = kid

    return best_kid


def _render_item_for_kc(registry: Any, kc_id: str, meta: dict[str, Any], seed: int) -> dict[str, Any]:
    tpl_id = str(meta.get("diagnostic_template_id") or f"diag.{kc_id}")
    if hasattr(registry, "render_diagnostic_item"):
        item = registry.render_diagnostic_item(tpl_id, seed=seed)
        if isinstance(item, dict):
            def _get_attr(k: str, d: Any = None) -> Any:
                return item.get(k, d)
        else:
            def _get_attr(k: str, d: Any = None) -> Any:
                return getattr(item, k, d)
        resolved_tpl = str(_get_attr("template_id", tpl_id) or tpl_id)
        resolved_kc = str(_get_attr("atlas_kc_id", kc_id) or kc_id)
        if hasattr(registry, "atlas_path"):
            req_parts = str(kc_id or "").strip().split(".")
            res_parts = str(resolved_kc or "").strip().split(".")
            if (
                len(req_parts) >= 2
                and len(res_parts) >= 2
                and (req_parts[0] != res_parts[0] or req_parts[1] != res_parts[1])
            ):
                raise ValueError(
                    f"Cross-chapter placement fallback forbidden: requested {kc_id!r}, got {resolved_kc!r}"
                )
        default_tq = "generic" if hasattr(registry, "atlas_path") else "dedicated"
        template_quality = _resolve_raw_tq(
            _get_attr("template_quality", None),
            meta.get("template_quality"),
            default_tq=default_tq,
        )
        raw_options = dict(_get_attr("options", {}) or {})
        raw_correct = str(_get_attr("correct_answer", "") or "")
        raw_dmap = dict(_get_attr("distractor_misconceptions", {}) or {})
        qtype = str(_get_attr("question_type", "choice") or "choice")

        orig_body_to_clean: dict[str, str] = {}
        clean_options: dict[str, str] = {}
        for k, v in raw_options.items():
            k_str = str(k)
            v_str = str(v)
            v_clean = sanitize_student_choice_text(v_str)
            clean_options[k_str] = v_clean
            orig_body_to_clean[v_str.strip()] = v_clean

        if qtype == "choice" and raw_correct.strip() not in clean_options:
            clean_correct = orig_body_to_clean.get(
                raw_correct.strip(),
                sanitize_student_choice_text(raw_correct),
            )
        else:
            clean_correct = raw_correct.strip() if qtype == "choice" else normalize_spaced_inline_math(raw_correct)

        clean_dmap: dict[str, str] = {}
        for dk, dv in raw_dmap.items():
            dk_str = str(dk).strip()
            if dk_str in clean_options:
                new_dk = dk_str
            elif dk_str in orig_body_to_clean:
                new_dk = orig_body_to_clean[dk_str]
            elif qtype == "choice":
                new_dk = sanitize_student_choice_text(dk_str)
            else:
                new_dk = normalize_spaced_inline_math(dk_str)
            if new_dk:
                clean_dmap[new_dk] = str(dv)

        return {
            "item_id": f"{resolved_kc}:{seed}",
            "template_id": resolved_tpl,
            "atlas_kc_id": resolved_kc,
            "kc_name_zh": str(meta.get("name_zh") or kc_id),
            "module_id": str(meta.get("module_id") or ""),
            "module_name": str(meta.get("module_name") or ""),
            "subject_id": str(meta.get("subject_id") or ""),
            "is_external_prereq": bool(meta.get("is_external_prereq", False)),
            "template_quality": template_quality,
            "question_type": qtype,
            "prompt_zh": normalize_spaced_inline_math(str(_get_attr("prompt_zh", "") or "")),
            "prompt_en": normalize_spaced_inline_math(str(_get_attr("prompt_en", "") or "")),
            "options": clean_options,
            "correct_answer": clean_correct,
            "distractor_misconceptions": clean_dmap,
            "verifier_plugin": str(_get_attr("verifier_plugin", "") or ""),
            "checker": str(_get_attr("checker", "") or ""),
            "guess": float(_get_attr("guess", 0.20) or 0.20),
            "slip": float(_get_attr("slip", 0.10) or 0.10),
        }
    raise RuntimeError("AtlasRegistry does not expose render_diagnostic_item")


def _load_bkt_priors(db_path: Path | None) -> dict[str, float]:
    if db_path is None or not Path(db_path).is_file():
        return {}
    import sqlite3

    priors: dict[str, float] = {}
    try:
        from deeptutor.services.storage.sqlite_conn import open_sqlite

        with open_sqlite(Path(db_path), timeout=2.0) as conn:
            has_tbl = conn.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='learner_kc_state'"
            ).fetchone()
            if not has_tbl:
                return {}
            rows = conn.execute(
                """
                SELECT k.canonical_slug, s.bkt_p_known
                FROM learner_kc_state s
                JOIN cognitive_kcs k ON k.kc_id = s.kc_id
                WHERE s.verified_attempts > 0 AND k.domain_tag LIKE 'stem_atlas:%'
                """
            ).fetchall()
            for slug, p_known in rows:
                if slug and p_known is not None:
                    priors[str(slug)] = min(0.85, max(0.15, float(p_known)))
    except (sqlite3.Error, OSError):
        return {}
    return priors


def _placement_sessions_dir() -> Path:
    try:
        from deeptutor.services.path_service import get_path_service

        ps = get_path_service()
        base = Path(ps.get_settings_dir()).parent / "learning" / "stem_placement_sessions"
    except Exception:
        base = Path.cwd() / ".stem_placement_sessions"
    base.mkdir(parents=True, exist_ok=True)
    return base


_PLACEMENT_SESSION_ID_RE = re.compile(r"^plc_[a-f0-9]+$")


def validate_placement_session_id(session_id: str) -> str:
    """Validate placement session IDs against strict format to prevent path traversal."""
    sid = str(session_id or "").strip()
    if not _PLACEMENT_SESSION_ID_RE.fullmatch(sid):
        raise ValueError(f"Invalid placement session_id: {session_id!r}")
    return sid


def _session_file_path(target_dir: Path, session_id: str) -> Path:
    sid = validate_placement_session_id(session_id)
    base_resolved = target_dir.resolve()
    candidate = (target_dir / f"{sid}.json").resolve()
    if candidate.parent != base_resolved:
        raise ValueError(f"Invalid placement session_id path: {session_id!r}")
    return candidate


def save_placement_session(session: PlacementSession, *, store_dir: Path | None = None) -> None:
    target_dir = store_dir or _placement_sessions_dir()
    target_dir.mkdir(parents=True, exist_ok=True)
    path = _session_file_path(target_dir, session.session_id)
    atomic_write_json(path, session.to_dict())


_STALE_DUAL_STEM_MARKERS: tuple[str, ...] = ("及乘法维度条件",)


def _resolve_choice_correct_idx(
    keys: list[str],
    choices: list[str],
    corr_raw: str,
) -> int:
    if not corr_raw:
        return -1
    if corr_raw in keys:
        return keys.index(corr_raw)
    lower_keys = [k.strip().casefold() for k in keys]
    if corr_raw.casefold() in lower_keys:
        return lower_keys.index(corr_raw.casefold())
    stripped_choices = [c.strip() for c in choices]
    if corr_raw in stripped_choices:
        return stripped_choices.index(corr_raw)
    lower_choices = [c.casefold() for c in stripped_choices]
    if corr_raw.casefold() in lower_choices:
        return lower_choices.index(corr_raw.casefold())
    return -1


def _sanitize_loaded_current_item(session: PlacementSession) -> None:
    if not isinstance(session.current_item, dict):
        return
    item = session.current_item
    lang = str(session.language or "zh")
    qtype = str(item.get("question_type", "choice") or "choice")
    opts = item.get("options") if isinstance(item.get("options"), dict) else {}

    has_option_leak = False
    if qtype == "choice" and len(opts) > 0:
        keys = [str(k) for k in opts.keys()]
        choices = [str(opts[k]) for k in opts.keys()]
        corr_raw = str(item.get("correct_answer") or "").strip()
        corr_idx = _resolve_choice_correct_idx(keys, choices, corr_raw)
        has_option_leak = bool(detect_option_spoiler_leak(choices, corr_idx, lang=lang))

    prompt_zh = str(item.get("prompt_zh") or "")
    prompt_en = str(item.get("prompt_en") or "")
    has_dual_stem_residue = (
        any(marker in prompt_zh for marker in _STALE_DUAL_STEM_MARKERS)
        or "\t" in prompt_zh
        or "\t" in prompt_en
    )

    if not session.history and item.get("atlas_kc_id") and (has_option_leak or has_dual_stem_residue):
        kc_id = str(item["atlas_kc_id"]).strip()
        raw_item_id = str(item.get("item_id") or "").strip()
        raw_tail = raw_item_id.rsplit(":", 1)[-1] if ":" in raw_item_id else ""
        seed = int(raw_tail) if raw_tail.isdigit() else (len(session.asked_kc_ids) + 1)
        meta = dict(session.kc_meta.get(kc_id) or {})
        if not meta.get("diagnostic_template_id") and item.get("template_id"):
            meta["diagnostic_template_id"] = str(item["template_id"])
        for meta_key, item_key in (
            ("name_zh", "kc_name_zh"),
            ("module_id", "module_id"),
            ("module_name", "module_name"),
            ("subject_id", "subject_id"),
            ("template_quality", "template_quality"),
        ):
            if not meta.get(meta_key) and item.get(item_key):
                meta[meta_key] = item[item_key]
        if "is_external_prereq" not in meta and "is_external_prereq" in item:
            meta["is_external_prereq"] = bool(item["is_external_prereq"])
        try:
            from deeptutor.learning.atlas.loader import get_atlas_registry

            registry = get_atlas_registry()
            refreshed = _render_item_for_kc(registry, kc_id, meta, seed)
            if raw_item_id:
                refreshed["item_id"] = raw_item_id
            session.current_item = refreshed
            item = session.current_item
            qtype = str(item.get("question_type", "choice") or "choice")
            opts = item.get("options") if isinstance(item.get("options"), dict) else {}
        except Exception:
            pass

    if qtype == "choice" and opts:
        orig_body_to_clean: dict[str, str] = {}
        clean_options: dict[str, str] = {}
        for k, v in opts.items():
            k_str = str(k)
            v_str = str(v)
            v_clean = normalize_spaced_inline_math(sanitize_student_choice_text(v_str, lang=lang))
            clean_options[k_str] = v_clean
            orig_body_to_clean[v_str.strip()] = v_clean
        item["options"] = clean_options

        corr_raw = str(item.get("correct_answer") or "").strip()
        if corr_raw in clean_options:
            item["correct_answer"] = corr_raw
        else:
            item["correct_answer"] = orig_body_to_clean.get(
                corr_raw,
                normalize_spaced_inline_math(sanitize_student_choice_text(corr_raw, lang=lang)),
            )

        raw_dmap = item.get("distractor_misconceptions")
        if isinstance(raw_dmap, dict):
            clean_dmap: dict[str, str] = {}
            for dk, dv in raw_dmap.items():
                dk_str = str(dk).strip()
                if dk_str in clean_options:
                    new_dk = dk_str
                elif dk_str in orig_body_to_clean:
                    new_dk = orig_body_to_clean[dk_str]
                else:
                    new_dk = normalize_spaced_inline_math(sanitize_student_choice_text(dk_str, lang=lang))
                if new_dk:
                    clean_dmap[new_dk] = str(dv)
            item["distractor_misconceptions"] = clean_dmap

    if "prompt_zh" in item and item["prompt_zh"] is not None:
        item["prompt_zh"] = normalize_spaced_inline_math(str(item["prompt_zh"]))
    if "prompt_en" in item and item["prompt_en"] is not None:
        item["prompt_en"] = normalize_spaced_inline_math(str(item["prompt_en"]))


def load_placement_session(session_id: str, *, store_dir: Path | None = None) -> PlacementSession | None:
    target_dir = store_dir or _placement_sessions_dir()
    path = _session_file_path(target_dir, session_id)
    if not path.is_file():
        return None
    data = json.loads(path.read_text(encoding="utf-8"))
    session = PlacementSession.from_dict(data)
    _sanitize_loaded_current_item(session)
    return session


def start_placement_session(
    subject_id: str,
    *,
    book_id: str = "",
    language: str = "zh",
    zero_base_fast_start: bool = False,
    active_unfolded_tiers: set[str] | Sequence[str] | None = None,
    folded_kc_ids: set[str] | Sequence[str] | None = None,
    registry: Any | None = None,
    db_path: Path | None = None,
    store_dir: Path | None = None,
) -> tuple[PlacementSession, PublicPlacementItem | None]:
    """Initialize a cross-band placement session for *subject_id*."""
    if registry is None:
        from deeptutor.learning.atlas.loader import get_atlas_registry

        registry = get_atlas_registry()

    target_kcs = list(registry.iter_subject_kcs(subject_id))
    ext_kcs = list(registry.get_external_prereqs(subject_id, max_hops=2))
    target_ids = [kc.atlas_kc_id for kc in target_kcs]
    ext_ids = [kc.atlas_kc_id for kc in ext_kcs if kc.atlas_kc_id not in set(target_ids)]
    all_kcs = [*target_kcs, *[kc for kc in ext_kcs if kc.atlas_kc_id in set(ext_ids)]]
    all_ids = [kc.atlas_kc_id for kc in all_kcs]
    all_set = set(all_ids)
    ext_set = set(ext_ids)

    module_names: dict[str, str] = {}
    try:
        subj_spec = registry.get_subject(subject_id)
        for mod in getattr(subj_spec, "modules", ()) or ():
            mid = str(getattr(mod, "module_id", "") or "")
            mname = str(getattr(mod, "name_zh", "") or mid)
            if mid:
                module_names[mid] = mname
    except (KeyError, AttributeError):
        pass

    prereqs: dict[str, list[str]] = {kid: [] for kid in all_ids}
    children: dict[str, list[str]] = {kid: [] for kid in all_ids}
    kc_meta: dict[str, dict[str, Any]] = {}
    default_tq = "generic" if hasattr(registry, "atlas_path") else "dedicated"
    for kc in all_kcs:
        kid = kc.atlas_kc_id
        kc_tq = _resolve_raw_tq(getattr(kc, "template_quality", None), default_tq=default_tq)
        kc_tier = str(getattr(kc, "tier", None) or "A").strip().upper() or "A"
        kc_meta[kid] = {
            "subject_id": kc.subject_id,
            "module_id": kc.module_id,
            "module_name": module_names.get(kc.module_id, ""),
            "grade_band": kc.grade_band,
            "name_zh": kc.name_zh,
            "kp_type": kc.kp_type,
            "tier": kc_tier,
            "placement_anchor": bool(getattr(kc, "placement_anchor", False)),
            "diagnostic_template_id": str(getattr(kc, "diagnostic_template_id", "") or ""),
            "is_external_prereq": kid in ext_set,
            "template_quality": kc_tq,
        }
        for pid in getattr(kc, "prerequisite_ids", ()) or ():
            if pid in all_set and pid != kid:
                prereqs[kid].append(pid)
                children[pid].append(kid)

    bkt_priors = _load_bkt_priors(db_path)
    posteriors = {
        kid: (SKIP_POSTERIOR if (zero_base_fast_start and kid in ext_set) else bkt_priors.get(kid, 0.50))
        for kid in all_ids
    }
    unfolded_tiers_set = (
        {str(t or "").strip().upper() for t in active_unfolded_tiers if str(t or "").strip()}
        if active_unfolded_tiers is not None
        else {"A"}
    )
    session = PlacementSession(
        session_id=f"plc_{uuid.uuid4().hex[:12]}",
        subject_id=subject_id,
        book_id=book_id,
        language=language,
        target_kc_ids=target_ids,
        ext_kc_ids=ext_ids,
        all_kc_ids=all_ids,
        prereqs=prereqs,
        children=children,
        kc_meta=kc_meta,
        posteriors=posteriors,
        drill_weights={kid: 1.0 for kid in all_ids},
        completed=bool(zero_base_fast_start),
        zero_base_fast_start=bool(zero_base_fast_start),
        active_unfolded_tiers=unfolded_tiers_set or {"A"},
        folded_kc_ids={str(k or "").strip() for k in (folded_kc_ids or set()) if str(k or "").strip()},
    )

    public_item: PublicPlacementItem | None = None
    if not zero_base_fast_start:
        first_kid = select_next_kc(session)
        if first_kid is not None:
            raw_item = _render_item_for_kc(registry, first_kid, kc_meta[first_kid], seed=1)
            session.current_item = raw_item
            public_item = PublicPlacementItem.model_validate(raw_item)
        else:
            session.completed = True

    save_placement_session(session, store_dir=store_dir)
    return session, public_item


def answer_placement_item(
    session: PlacementSession,
    *,
    user_answer: str = "",
    skipped: bool = False,
    confidence: CbmConfidence | None = None,
    cognition_db_path: Path | None = None,
    user_id: str | None = None,
    workspace_id: str | None = None,
    registry: Any | None = None,
    store_dir: Path | None = None,
) -> dict[str, Any]:
    """Process one learner response or skip, update Log-Odds posteriors, and emit next item or completion."""
    if registry is None:
        from deeptutor.learning.atlas.loader import get_atlas_registry

        registry = get_atlas_registry()

    if session.completed or session.current_item is None:
        return {
            "session_id": session.session_id,
            "completed": True,
            "asked_count": len(session.asked_kc_ids),
            "next_item": None,
            "suggest_zero_base_fast_start": session.consecutive_skips >= 3,
            "message": "",
        }

    item_dict = dict(session.current_item)
    kc_id = str(item_dict["atlas_kc_id"])
    qtype = str(item_dict.get("question_type") or "choice")

    class _ItemView:
        def __init__(self, d: dict[str, Any]) -> None:
            for k, v in d.items():
                setattr(self, k, v)

    item_obj = _ItemView(item_dict)
    if skipped:
        passed = False
        misc_code = ""
        session.skipped_kcs.add(kc_id)
        session.direct_results[kc_id] = False
        session.consecutive_skips += 1
        msg = (
            "已标记待补地基，帮你省去猜题时间"
            if session.language.lower().startswith("zh")
            else "Marked as a foundation to patch — saved you from guessing."
        )
    else:
        passed, misc_code = _grade_placement_response(item_obj, user_answer)
        session.direct_results[kc_id] = passed
        session.consecutive_skips = 0
        msg = ""

    session.asked_kc_ids.append(kc_id)
    default_tq = "generic" if hasattr(registry, "atlas_path") else "dedicated"
    tpl_quality = _resolve_raw_tq(
        item_dict.get("template_quality"),
        session.kc_meta.get(kc_id, {}).get("template_quality"),
        default_tq=default_tq,
    )
    folded_set = {
        kid for kid in session.all_kc_ids if _is_session_kc_folded(session, kid)
    }
    session.posteriors = _apply_observation_to_posteriors(
        session.posteriors,
        kc_id=kc_id,
        passed=passed,
        skipped=skipped,
        question_type=qtype,
        prereqs=session.prereqs,
        children=session.children,
        direct_results=session.direct_results,
        skipped_kcs=session.skipped_kcs,
        guess=item_dict.get("guess"),
        slip=item_dict.get("slip"),
        template_quality=tpl_quality,  # type: ignore[arg-type]
        kc_meta=session.kc_meta,
        folded_kc_ids=folded_set,
    )

    if not passed and misc_code:
        drill_prereq = _lookup_misconception_prereq(misc_code)
        if (
            drill_prereq
            and drill_prereq in session.drill_weights
            and not _is_session_kc_folded(session, drill_prereq)
        ):
            session.drill_weights[drill_prereq] *= 2.0

    advisory_status = ""
    if not skipped and not passed and normalize_template_quality(tpl_quality) != "dedicated_verified":
        advisory_status = "待核验地基"
        if not msg:
            msg = (
                "已标记待核验地基（通用题不直接判定前置缺失）"
                if session.language.lower().startswith("zh")
                else "Marked foundation to verify (generic probe does not mark prerequisites missing)"
            )

    obs_time = time.time()
    effective_confidence: CbmConfidence | None = (
        confidence if (not skipped and confidence in ("certain", "unsure", "guess")) else None
    )
    session.history.append(
        {
            "atlas_kc_id": kc_id,
            "passed": passed,
            "skipped": skipped,
            "misconception_code": misc_code,
            "template_quality": tpl_quality,
            "question_type": qtype,
            "observed_at": obs_time,
            "posterior_after": round(session.posteriors.get(kc_id, 0.5), 4),
            **({"confidence": effective_confidence} if effective_confidence else {}),
            **({"advisory_status": advisory_status} if advisory_status else {}),
        }
    )

    if effective_confidence is not None and cognition_db_path is not None:
        try:
            from deeptutor.services.cognition.identity import (
                follow_kc,
                resolve_or_mint_kc,
                scope_keys,
            )
            from deeptutor.services.cognition.schema import (
                ensure_cognition_schema,
                project_stem_atlas_to_cognition,
            )
            from deeptutor.services.cognition.store import append_cognitive_evidence
            from deeptutor.services.storage.sqlite_conn import open_sqlite

            eff_user, eff_workspace = scope_keys(user_id, workspace_id)
            idx = len(session.history) - 1
            raw_eid = f"plc:{session.session_id}:{idx}:{kc_id}"
            if len(raw_eid) > 128:
                digest = hashlib.sha256(raw_eid.encode("utf-8")).hexdigest()[:16]
                raw_eid = f"plc:{session.session_id}:{idx}:{digest}"
            norm_tq = normalize_template_quality(tpl_quality)
            grading_tier = "deterministic" if norm_tq == "dedicated_verified" else "llm_unconfirmed"
            post_val = session.posteriors.get(kc_id, 0.5)
            score_val = min(1.0, max(0.0, float(post_val)))
            with open_sqlite(Path(cognition_db_path), timeout=5.0) as conn:
                ensure_cognition_schema(conn)
                resolved_kc = follow_kc(conn, eff_user, eff_workspace, kc_id) or follow_kc(
                    conn, eff_user, eff_workspace, kc_id.casefold()
                )
                if not resolved_kc:
                    project_stem_atlas_to_cognition(
                        conn,
                        user_id=eff_user,
                        workspace_id=eff_workspace,
                        registry=registry,
                        now=obs_time,
                        kc_ids=None if eff_workspace == "default" else [kc_id],
                    )
                    resolved_kc = follow_kc(conn, eff_user, eff_workspace, kc_id) or follow_kc(
                        conn, eff_user, eff_workspace, kc_id.casefold()
                    )
                if not resolved_kc:
                    resolved_kc = resolve_or_mint_kc(
                        conn,
                        workspace_id=eff_workspace,
                        user_id=eff_user,
                        label=kc_id,
                        domain_tag=f"stem_atlas:{session.subject_id}",
                        path_id=str(session.book_id or ""),
                        objective_id=kc_id,
                    )
                append_cognitive_evidence(
                    conn,
                    user_id=eff_user,
                    workspace_id=eff_workspace,
                    event={
                        "event_id": raw_eid,
                        "kc_id": resolved_kc,
                        "source_brain": "mastery_path",
                        "source_ref_id": session.session_id,
                        "path_id": str(session.book_id or ""),
                        "objective_id": kc_id,
                        "event_kind": "quiz_attempt",
                        "is_correct": 1 if passed else 0,
                        "score": score_val,
                        "grading_tier": grading_tier,
                        "hint_level": 0,
                        "answer_revealed": 0,
                        "is_generative": 0 if qtype == "choice" else 1,
                        "confidence": effective_confidence,
                        "misconception_code": str(misc_code or "")[:128],
                        "evidence_weight": 1.0,
                        "observed_at": obs_time,
                    },
                )
                conn.commit()
        except Exception:
            pass

    session.updated_at = obs_time
    next_public: PublicPlacementItem | None = None
    if should_stop_placement(session):
        session.completed = True
        session.current_item = None
    else:
        nxt_kid = select_next_kc(session)
        if nxt_kid is None:
            session.completed = True
            session.current_item = None
        else:
            raw_next = _render_item_for_kc(
                registry,
                nxt_kid,
                session.kc_meta[nxt_kid],
                seed=len(session.asked_kc_ids) + 1,
            )
            session.current_item = raw_next
            next_public = PublicPlacementItem.model_validate(raw_next)

    save_placement_session(session, store_dir=store_dir)
    return {
        "session_id": session.session_id,
        "last_kc_id": kc_id,
        "last_passed": passed,
        "last_skipped": skipped,
        "misconception_code": misc_code,
        "advisory_status": advisory_status,
        "confidence": effective_confidence,
        "completed": session.completed,
        "asked_count": len(session.asked_kc_ids),
        "tested_ext_anchors": _tested_ext_anchor_count(session),
        "next_item": next_public.model_dump() if next_public is not None else None,
        "suggest_zero_base_fast_start": session.consecutive_skips >= 3,
        "message": msg,
    }


def _order_module_kps_by_advisory(
    kps: list[KnowledgePoint],
    advisory_scores: dict[str, float],
) -> list[KnowledgePoint]:
    """Order KCs within a module by ascending advisory score while respecting intra-module prerequisites."""
    if len(kps) <= 1:
        return kps
    by_id = {kp.id: kp for kp in kps}
    orig_idx = {kp.id: idx for idx, kp in enumerate(kps)}
    indegree: dict[str, int] = {kp.id: 0 for kp in kps}
    children: dict[str, list[str]] = {kp.id: [] for kp in kps}
    for kp in kps:
        for pid in kp.prerequisite_ids:
            if pid in by_id and pid != kp.id:
                indegree[kp.id] += 1
                children[pid].append(kp.id)
    heap: list[tuple[float, int, str]] = [
        (float(advisory_scores.get(kp.id, 0.50)), orig_idx[kp.id], kp.id)
        for kp in kps
        if indegree[kp.id] == 0
    ]
    heapq.heapify(heap)
    ordered: list[KnowledgePoint] = []
    while heap:
        _, _, kid = heapq.heappop(heap)
        ordered.append(by_id[kid])
        for ch in children[kid]:
            indegree[ch] -= 1
            if indegree[ch] == 0:
                heapq.heappush(heap, (float(advisory_scores.get(ch, 0.50)), orig_idx[ch], ch))
    if len(ordered) < len(kps):
        seen = {kp.id for kp in ordered}
        ordered.extend(kp for kp in kps if kp.id not in seen)
    return ordered


def materialize_placement_progress(
    session: PlacementSession,
    *,
    book_id: str | None = None,
    registry: Any | None = None,
    zero_base_fast_start: bool | None = None,
    now: float | None = None,
) -> LearningProgress:
    """Materialize placement posteriors into an acyclic ``LearningProgress`` with ``M0`` & ``"placement"`` provenance."""
    if registry is None:
        from deeptutor.learning.atlas.loader import get_atlas_registry

        registry = get_atlas_registry()

    moment = time.time() if now is None else float(now)
    fast_start = session.zero_base_fast_start if zero_base_fast_start is None else bool(zero_base_fast_start)
    subject = registry.get_subject(session.subject_id)
    target_kcs = list(registry.iter_subject_kcs(session.subject_id))
    target_by_id = {kc.atlas_kc_id: kc for kc in target_kcs}
    target_set = set(target_by_id)

    ext_kcs = list(registry.get_external_prereqs(session.subject_id, max_hops=2))
    ext_by_id = {kc.atlas_kc_id: kc for kc in ext_kcs if kc.atlas_kc_id not in target_set}

    folded_set: set[str] = set()
    for kid, kc in target_by_id.items():
        tier = session.kc_meta.get(kid, {}).get("tier") or getattr(kc, "tier", None)
        if _is_tier_folded(
            kid,
            tier,
            active_unfolded_tiers=session.active_unfolded_tiers,
            folded_kc_ids=session.folded_kc_ids,
            is_external_prereq=False,
        ):
            folded_set.add(kid)
    for kid in ext_by_id:
        if _is_tier_folded(
            kid,
            None,
            active_unfolded_tiers=session.active_unfolded_tiers,
            folded_kc_ids=session.folded_kc_ids,
            is_external_prereq=True,
        ):
            folded_set.add(kid)

    # Determine test-outs within target subject (strictly "placement" provenance, never "system")
    # P0-3: Only non-folded KCs with dedicated_verified templates may enter placement_test_outs.
    test_outs: dict[str, PlacementTestOut] = {}
    default_tq = "generic" if hasattr(registry, "atlas_path") else "dedicated"
    if not fast_start:
        probed_passed_dedicated_kids: list[str] = []
        for kid, passed_flag in session.direct_results.items():
            if not passed_flag or kid in folded_set or kid not in target_by_id:
                continue
            pk_raw_tq = _resolve_raw_tq(
                session.kc_meta.get(kid, {}).get("template_quality"),
                getattr(target_by_id[kid], "template_quality", None),
                default_tq=default_tq,
            )
            if normalize_template_quality(pk_raw_tq) == "dedicated_verified":
                probed_passed_dedicated_kids.append(kid)

        anc_hop_map: dict[str, int] = {}
        all_ancestors_of_direct_passed: set[str] = set()
        max_graph_hops = max(len(target_by_id) + len(ext_by_id), 16)
        for pk in probed_passed_dedicated_kids:
            for anc_id, hop in _bfs_distances(
                pk, session.prereqs, max_hops=INFERRED_ANCESTOR_MAX_HOPS
            ).items():
                anc_hop_map[anc_id] = min(hop, anc_hop_map.get(anc_id, 999))
            all_ancestors_of_direct_passed.update(
                _bfs_distances(pk, session.prereqs, max_hops=max_graph_hops).keys()
            )
        legacy_synthetic_descendant_mode = (
            not session.asked_kc_ids
            and not session.history
            and bool(probed_passed_dedicated_kids)
        )

        for kid in target_by_id:
            if kid in folded_set:
                continue
            kc = target_by_id[kid]
            resolved_raw_tq = _resolve_raw_tq(
                session.kc_meta.get(kid, {}).get("template_quality"),
                getattr(kc, "template_quality", None),
                default_tq=default_tq,
            )
            if normalize_template_quality(resolved_raw_tq) != "dedicated_verified":
                continue
            if kid in session.skipped_kcs or session.direct_results.get(kid) is False:
                continue
            post = float(session.posteriors.get(kid, 0.50))
            if session.direct_results.get(kid) is True:
                if post < TEST_OUT_THRESHOLD:
                    continue
                mode: Literal["probed_direct", "inferred_ancestor"] = "probed_direct"
            else:
                if kid in anc_hop_map:
                    if post < INFERRED_ANCESTOR_THRESHOLD:
                        continue
                elif (
                    legacy_synthetic_descendant_mode
                    and kid not in all_ancestors_of_direct_passed
                ):
                    if post < TEST_OUT_THRESHOLD:
                        continue
                else:
                    continue
                mode = "inferred_ancestor"

            spot_days = (
                SPOT_CHECK_DAYS_PROBED
                if mode == "probed_direct"
                else SPOT_CHECK_DAYS_INFERRED
            )
            conf_info = compute_kc_confidence(
                p_known=post,
                elapsed_days=0.0,
                stability_days=spot_days,
                verified_attempts=1 if mode == "probed_direct" else 0,
                pending_confirmation=(mode == "inferred_ancestor"),
            )
            conf_tier: ConfidenceTier = conf_info["confidence_tier"]
            stored_tq: TemplateQuality | Literal["dedicated"] = (
                "dedicated" if resolved_raw_tq == "dedicated" else "dedicated_verified"
            )
            test_outs[kid] = PlacementTestOut(
                mode=mode,
                posterior=round(post, 4),
                tested_at=moment,
                template_quality=stored_tq,
                spot_check_due_at=moment + spot_days * 86400.0,
                confidence_tier=conf_tier,
            )

    advisory_scores: dict[str, float] = {
        kid: round(float(session.posteriors.get(kid, 0.50)), 4)
        for kid in dict.fromkeys([*target_by_id.keys(), *session.posteriors.keys()])
        if kid not in folded_set
    }

    # Identify weak external prereqs depended on (directly or transitively within G) by unmastered unfolded target KCs
    unmastered_targets = [
        kid for kid in target_by_id if kid not in test_outs and kid not in folded_set
    ]
    reachable_prereqs: set[str] = set()
    q_reach: deque[str] = deque(unmastered_targets)
    visited_reach: set[str] = set(unmastered_targets)
    while q_reach:
        cur = q_reach.popleft()
        for pid in session.prereqs.get(cur, ()):
            if pid not in visited_reach and pid not in folded_set:
                visited_reach.add(pid)
                if pid in ext_by_id:
                    reachable_prereqs.add(pid)
                q_reach.append(pid)

    if fast_start:
        weak_ext_candidates = sorted(reachable_prereqs)
    else:
        weak_ext_candidates = [
            kid
            for kid in reachable_prereqs
            if float(session.posteriors.get(kid, 0.50)) <= WEAK_EXT_THRESHOLD
        ]

    # Prioritize verified non-null M0 micro-pack anchors that exist in ext_by_id (never fake IDs)
    m0_legal_anchors = [
        aid for aid in get_m0_legal_anchor_kc_ids(session.subject_id, registry=registry) if aid in ext_by_id
    ]
    curated_m0: list[str] = []
    for aid in m0_legal_anchors:
        if aid in reachable_prereqs:
            if fast_start or float(session.posteriors.get(aid, 0.50)) <= WEAK_EXT_THRESHOLD:
                curated_m0.append(aid)
                if aid not in weak_ext_candidates:
                    weak_ext_candidates.append(aid)

    if curated_m0:
        curated_set = set(curated_m0)
        ordered_curated = _topological_sort_subset(curated_m0, session.prereqs)
        remaining_slots = max(0, MAX_M0_PREREQS - len(ordered_curated))
        other_candidates = [kid for kid in weak_ext_candidates if kid not in curated_set]
        ordered_rest = (
            _topological_sort_subset(other_candidates, session.prereqs)[:remaining_slots]
            if remaining_slots > 0
            else []
        )
        topo_weak = (ordered_curated + ordered_rest)[:MAX_M0_PREREQS]
    else:
        topo_weak = _topological_sort_subset(weak_ext_candidates, session.prereqs)[:MAX_M0_PREREQS]
    m0_set = set(topo_weak)

    outer_fringe_ids = compute_outer_fringe(
        [*topo_weak, *(kc.atlas_kc_id for kc in target_kcs)],
        session.prereqs,
        set(test_outs.keys()) | (set(ext_by_id.keys()) - m0_set),
        folded_kc_ids=folded_set,
    )
    for tout in test_outs.values():
        tout.outer_fringe_snapshot = list(outer_fringe_ids)

    modules: list[LearningModule] = []
    m0_id = f"{session.subject_id}.m0"
    if topo_weak:
        m0_kps: list[KnowledgePoint] = []
        for kid in topo_weak:
            ekc = ext_by_id[kid]
            intra_prereqs = [p for p in (ekc.prerequisite_ids or ()) if p in m0_set and p != kid]
            m0_kps.append(
                KnowledgePoint(
                    id=kid,
                    name=ekc.name_zh,
                    type=KnowledgeType(ekc.kp_type),
                    module_id=m0_id,
                    prerequisite_ids=intra_prereqs,
                    atlas_kc_id=kid,
                    subject_id=ekc.subject_id,
                    grade_band=ekc.grade_band,
                    tier=str(getattr(ekc, "tier", None) or "A").strip().upper() or "A",
                    atlas_prerequisite_ids=list(ekc.prerequisite_ids or ()),
                )
            )
        modules.append(
            LearningModule(
                id=m0_id,
                name="M0：地基快补（前置补齐）"
                if session.language.lower().startswith("zh")
                else "M0: Foundation Fast-Patch",
                order=0,
                objective=(
                    "快速补齐当前学科最核心的跨学段先修基础"
                    if session.language.lower().startswith("zh")
                    else "Patch essential cross-grade foundation prerequisites"
                ),
                knowledge_points=m0_kps,
            )
        )

    in_path_ids = target_set | m0_set
    raw_modules = list(getattr(subject, "modules", ()) or ())
    if not raw_modules:
        # Fallback grouping if SubjectSpec.modules is empty in synthetic fixtures
        mod_groups: dict[str, list[Any]] = {}
        for kc in target_kcs:
            mod_groups.setdefault(kc.module_id, []).append(kc)
        for idx, (mid, kcs_list) in enumerate(mod_groups.items(), start=1):
            kps_out = [
                KnowledgePoint(
                    id=kc.atlas_kc_id,
                    name=kc.name_zh,
                    type=KnowledgeType(kc.kp_type),
                    module_id=mid,
                    prerequisite_ids=[
                        p for p in (kc.prerequisite_ids or ()) if p in in_path_ids and p != kc.atlas_kc_id
                    ],
                    atlas_kc_id=kc.atlas_kc_id,
                    subject_id=kc.subject_id,
                    grade_band=kc.grade_band,
                    tier=str(getattr(kc, "tier", None) or "A").strip().upper() or "A",
                    atlas_prerequisite_ids=list(kc.prerequisite_ids or ()),
                )
                for kc in kcs_list
            ]
            modules.append(
                LearningModule(
                    id=mid,
                    name=mid,
                    order=idx,
                    knowledge_points=_order_module_kps_by_advisory(kps_out, advisory_scores),
                )
            )
    else:
        for mod in sorted(raw_modules, key=lambda m: int(getattr(m, "order", 1))):
            mod_order = int(getattr(mod, "order", 1))
            if mod_order <= 0:
                mod_order = 1
            kc_ids_in_mod = list(getattr(mod, "kc_ids", ()) or ())
            kps_out: list[KnowledgePoint] = []
            for kid in kc_ids_in_mod:
                kc = target_by_id.get(kid)
                if kc is None:
                    continue
                kps_out.append(
                    KnowledgePoint(
                        id=kc.atlas_kc_id,
                        name=kc.name_zh,
                        type=KnowledgeType(kc.kp_type),
                        module_id=mod.module_id,
                        prerequisite_ids=[
                            p for p in (kc.prerequisite_ids or ()) if p in in_path_ids and p != kc.atlas_kc_id
                        ],
                        atlas_kc_id=kc.atlas_kc_id,
                        subject_id=kc.subject_id,
                        grade_band=kc.grade_band,
                        tier=str(getattr(kc, "tier", None) or "A").strip().upper() or "A",
                        atlas_prerequisite_ids=list(kc.prerequisite_ids or ()),
                    )
                )
            modules.append(
                LearningModule(
                    id=mod.module_id,
                    name=mod.name_zh,
                    order=mod_order,
                    objective=str(getattr(mod, "objective_zh", "") or ""),
                    knowledge_points=_order_module_kps_by_advisory(kps_out, advisory_scores),
                )
            )

    validate_objective_relations(modules, [])

    resolved_book_id = str(book_id or session.book_id or f"stem_{session.subject_id}_{uuid.uuid4().hex[:8]}")
    knowledge_types = {
        kp.id: kp.type for mod in modules for kp in mod.knowledge_points
    }
    quiz_attempts: list[QuizAttempt] = []
    mastery_levels: dict[str, float] = {}
    for kid, tout in test_outs.items():
        if tout.mode == "probed_direct":
            kp_mod_id = next(
                (m.id for m in modules for kp in m.knowledge_points if kp.id == kid),
                "",
            )
            quiz_attempts.append(
                QuizAttempt(
                    question_id=f"plc_{session.session_id}_{kid}",
                    knowledge_point_id=kid,
                    module_id=kp_mod_id,
                    is_correct=True,
                    result="correct",
                    mastery_estimate=0.5,
                    timestamp=moment,
                    independent=True,
                )
            )
            mastery_levels[kid] = 0.5

    # Low-burden 2-4 day check cards for placement test-outs without faking "system" mastery
    from deeptutor.learning.scheduler import FSRSScheduler

    sched = FSRSScheduler(desired_retention=0.9)
    repetition_states = {}
    for kid, tout in test_outs.items():
        kt = knowledge_types.get(kid, KnowledgeType.CONCEPT)
        st = sched.get_initial_state(kt, now=moment)
        spot_days = (
            SPOT_CHECK_DAYS_PROBED
            if tout.mode == "probed_direct"
            else SPOT_CHECK_DAYS_INFERRED
        )
        st.next_review_at = tout.spot_check_due_at or (moment + spot_days * 86400.0)
        repetition_states[kid] = st

    has_verified_direct = any(
        session.direct_results.get(kid) is True
        and normalize_template_quality(
            _resolve_raw_tq(
                session.kc_meta.get(kid, {}).get("template_quality"),
                getattr(target_by_id.get(kid), "template_quality", None),
                default_tq=default_tq,
            )
        )
        == "dedicated_verified"
        for kid in session.asked_kc_ids
        if kid not in folded_set
    )
    learner_profile = (
        LearnerProfile(teaching_strategy="teach_first")
        if (fast_start or (not test_outs and not has_verified_direct))
        else None
    )

    progress = LearningProgress(
        book_id=resolved_book_id,
        name=str(getattr(subject, "name_zh", session.subject_id) or session.subject_id),
        path_kind="curriculum",
        modules=modules,
        current_module_id=modules[0].id if modules else "",
        current_stage=LearningStage.EXPLAIN,
        mastery_levels=mastery_levels,
        knowledge_types=knowledge_types,
        quiz_attempts=quiz_attempts,
        repetition_states=repetition_states,
        learner_profile=learner_profile,
        atlas_subject_id=session.subject_id,
        atlas_version="stem_atlas_v2",
        placement_completed=True,
        placement_test_outs=test_outs,
        placement_advisory_scores=advisory_scores,
        active_unfolded_tiers=sorted(session.active_unfolded_tiers),
        folded_kc_ids=sorted(folded_set),
        outer_fringe_ids=list(outer_fringe_ids),
        created_at=moment,
        updated_at=moment,
    )
    progress.review_queue = sched.build_review_queue(progress, now=moment)
    return progress


def commit_placement_session(
    session: PlacementSession,
    *,
    book_id: str | None = None,
    zero_base_fast_start: bool | None = None,
    registry: Any | None = None,
    learning_store: LearningStore | None = None,
    cognition_db_path: Path | None = None,
    store_dir: Path | None = None,
    user_id: str | None = None,
    workspace_id: str | None = None,
) -> LearningProgress:
    """Materialize, persist to LearningStore, and project Atlas + evidence into cognition SQLite."""
    if registry is None:
        from deeptutor.learning.atlas.loader import get_atlas_registry

        registry = get_atlas_registry()

    progress = materialize_placement_progress(
        session,
        book_id=book_id,
        registry=registry,
        zero_base_fast_start=zero_base_fast_start,
    )
    store = learning_store or LearningStore()
    existing_progress = store.load(progress.book_id)
    if existing_progress is None:
        store.save(progress)
        subj = registry.get_subject(session.subject_id) if hasattr(registry, "get_subject") else None
        store.put_topic(
            TopicMetadata(
                path_id=progress.book_id,
                goal=progress.name,
                description=str(getattr(subj, "name_en", "") or ""),
                emoji="🧭",
                map_seed=store._default_map_seed(progress.book_id),
                path_kind=progress.path_kind,
                sprint_deliverable=progress.sprint_deliverable,
            ),
            [],
        )
        progress = store.load(progress.book_id) or progress
    else:
        from deeptutor.learning.policy import is_kp_folded, rebuild_unfolded_review_queue
        from deeptutor.learning.scheduler import FSRSScheduler

        tier_by_kp_id: dict[str, str] = {}
        try:
            for kc in registry.iter_subject_kcs(session.subject_id):
                tier_by_kp_id[kc.atlas_kc_id] = str(getattr(kc, "tier", None) or "A").strip().upper() or "A"
        except (KeyError, AttributeError, ValueError):
            pass
        for mod in progress.modules:
            for kp in mod.knowledge_points:
                tier_by_kp_id.setdefault(kp.id, str(getattr(kp, "tier", None) or "A").strip().upper() or "A")

        def _merge_existing_placement(tx: Any) -> LearningProgress:
            target = tx.progress
            target.atlas_subject_id = progress.atlas_subject_id
            target.atlas_version = progress.atlas_version
            target.placement_completed = True
            target.active_unfolded_tiers = list(progress.active_unfolded_tiers)
            target.folded_kc_ids = list(progress.folded_kc_ids)
            target.outer_fringe_ids = list(progress.outer_fringe_ids)
            if target.learner_profile is None and progress.learner_profile is not None:
                target.learner_profile = progress.learner_profile
            target.placement_test_outs = {
                k: v
                for k, v in progress.placement_test_outs.items()
                if normalize_template_quality(getattr(v, "template_quality", "dedicated"))
                == "dedicated_verified"
                and not is_kp_folded(target, k)
            }
            for k in list(target.placement_advisory_scores):
                if is_kp_folded(target, k):
                    target.placement_advisory_scores.pop(k, None)
            for k, v in progress.placement_advisory_scores.items():
                if not is_kp_folded(target, k):
                    target.placement_advisory_scores[k] = v
            if not target.name:
                target.name = progress.name

            new_m0 = next(
                (m for m in progress.modules if m.id == "M0" or m.id.endswith(".m0") or m.order == 0),
                None,
            )
            if not target.modules:
                target.modules = list(progress.modules)
                if progress.current_module_id:
                    target.current_module_id = progress.current_module_id
            else:
                kept_modules = [
                    m
                    for m in target.modules
                    if not (m.id == "M0" or m.id.endswith(".m0") or m.order == 0)
                ]
                # #5A: Backfill tier onto kept modules when merging re-placement into existing paths.
                for mod in kept_modules:
                    updated_kps = []
                    for kp in mod.knowledge_points:
                        lookup = kp.atlas_kc_id or kp.id
                        backfill_tier = tier_by_kp_id.get(kp.id) or tier_by_kp_id.get(lookup)
                        if backfill_tier and getattr(kp, "tier", None) != backfill_tier:
                            kp = kp.model_copy(update={"tier": backfill_tier})
                        updated_kps.append(kp)
                    mod.knowledge_points = updated_kps

                existing_kp_ids = {
                    kp.id for m in kept_modules for kp in m.knowledge_points
                }
                if new_m0 is not None:
                    filtered_m0_kps = [
                        kp for kp in new_m0.knowledge_points if kp.id not in existing_kp_ids
                    ]
                    if filtered_m0_kps:
                        m0_copy = new_m0.model_copy(update={"knowledge_points": filtered_m0_kps})
                        target.modules = [m0_copy, *kept_modules]
                    else:
                        target.modules = kept_modules
                else:
                    # Strip stale M0 when re-placement no longer requires M0 prereq patching.
                    target.modules = kept_modules

                valid_mod_ids = {m.id for m in target.modules}
                if target.modules and target.current_module_id not in valid_mod_ids:
                    target.current_module_id = target.modules[0].id

            target.detour_stack = [
                f
                for f in target.detour_stack
                if not is_kp_folded(target, f.target_atlas_kc_id)
            ]
            if target.pending_question is not None and is_kp_folded(
                target, target.pending_question.knowledge_point_id
            ):
                target.pending_question = None

            for kp_id, kt in progress.knowledge_types.items():
                target.knowledge_types.setdefault(kp_id, kt)
            for mod in target.modules:
                for kp in mod.knowledge_points:
                    target.knowledge_types.setdefault(kp.id, kp.type)

            for kp_id, lvl in progress.mastery_levels.items():
                if is_kp_folded(target, kp_id):
                    continue
                target.mastery_levels[kp_id] = max(
                    float(target.mastery_levels.get(kp_id, 0.0) or 0.0),
                    float(lvl),
                )

            existing_qids = {a.question_id for a in target.quiz_attempts}
            for attempt in progress.quiz_attempts:
                if attempt.question_id not in existing_qids and not is_kp_folded(
                    target, attempt.knowledge_point_id
                ):
                    target.quiz_attempts.append(attempt)
                    existing_qids.add(attempt.question_id)

            for kp_id, rep_state in progress.repetition_states.items():
                if kp_id not in target.repetition_states and not is_kp_folded(target, kp_id):
                    target.repetition_states[kp_id] = rep_state

            sched = FSRSScheduler(desired_retention=target.desired_retention)
            rebuild_unfolded_review_queue(target, sched)
            tx.touch()
            tx.emit(
                "placement.committed",
                {
                    "atlas_subject_id": target.atlas_subject_id,
                    "test_out_count": len(target.placement_test_outs),
                },
            )
            return target

        progress, _ = store.mutate(progress.book_id, _merge_existing_placement)

    if not store.get_topic(progress.book_id, progress=progress):
        store.put_topic(
            TopicMetadata(
                path_id=progress.book_id,
                goal=progress.name,
                description=f"STEM Mastery Atlas · {session.subject_id}",
            ),
            [],
        )

    session.completed = True
    session.book_id = progress.book_id
    save_placement_session(session, store_dir=store_dir)

    if cognition_db_path is not None:
        from deeptutor.services.cognition.identity import follow_kc, scope_keys
        from deeptutor.services.cognition.outbox import drain_cognitive_outbox
        from deeptutor.services.cognition.schema import (
            ensure_cognition_schema,
            project_stem_atlas_to_cognition,
        )
        from deeptutor.services.cognition.store import append_cognitive_evidence
        from deeptutor.services.storage.sqlite_conn import open_sqlite

        eff_user, eff_workspace = scope_keys(user_id, workspace_id)
        with open_sqlite(Path(cognition_db_path), timeout=5.0) as conn:
            ensure_cognition_schema(conn)
            evidence_rows: list[tuple[int, dict[str, Any]]] = []
            if session.history:
                for idx, entry in enumerate(session.history):
                    evidence_rows.append((idx, dict(entry)))
            elif session.direct_results:
                for idx, (kid, passed_val) in enumerate(sorted(session.direct_results.items())):
                    if kid in session.skipped_kcs:
                        continue
                    meta_item = session.kc_meta.get(kid, {})
                    evidence_rows.append(
                        (
                            idx,
                            {
                                "atlas_kc_id": kid,
                                "passed": bool(passed_val),
                                "skipped": False,
                                "misconception_code": "",
                                "template_quality": str(
                                    meta_item.get("template_quality") or "dedicated"
                                ),
                                "question_type": str(meta_item.get("question_type") or "choice"),
                                "posterior_after": float(session.posteriors.get(kid, 0.5)),
                                "observed_at": float(session.updated_at or session.created_at),
                            },
                        )
                    )
            missing_kc_ids = [
                raw_kid
                for raw_kid in dict.fromkeys(
                    str(entry.get("atlas_kc_id") or "").strip() for _, entry in evidence_rows
                )
                if raw_kid
                and not (
                    follow_kc(conn, eff_user, eff_workspace, raw_kid)
                    or follow_kc(conn, eff_user, eff_workspace, raw_kid.casefold())
                )
            ]
            if missing_kc_ids:
                project_stem_atlas_to_cognition(
                    conn,
                    user_id=eff_user,
                    workspace_id=eff_workspace,
                    registry=registry,
                    kc_ids=None if eff_workspace == "default" else missing_kc_ids,
                )
            for idx, entry in evidence_rows:
                raw_kid = str(entry.get("atlas_kc_id") or "").strip()
                if not raw_kid:
                    continue
                resolved_kc = follow_kc(conn, eff_user, eff_workspace, raw_kid) or follow_kc(
                    conn, eff_user, eff_workspace, raw_kid.casefold()
                )
                if not resolved_kc:
                    continue
                skipped_entry = bool(entry.get("skipped", False))
                passed_entry = bool(entry.get("passed", False))
                raw_tq = str(
                    entry.get("template_quality")
                    or session.kc_meta.get(raw_kid, {}).get("template_quality")
                    or "generic"
                )
                norm_tq = normalize_template_quality(raw_tq)
                if skipped_entry:
                    grading_tier = "self_report"
                elif norm_tq == "dedicated_verified":
                    grading_tier = "deterministic"
                else:
                    grading_tier = "llm_unconfirmed"
                qtype_entry = str(
                    entry.get("question_type")
                    or session.kc_meta.get(raw_kid, {}).get("question_type")
                    or "choice"
                )
                raw_eid = f"plc:{session.session_id}:{idx}:{raw_kid}"
                if len(raw_eid) > 128:
                    digest = hashlib.sha256(raw_eid.encode("utf-8")).hexdigest()[:16]
                    raw_eid = f"plc:{session.session_id}:{idx}:{digest}"
                if conn.execute(
                    "SELECT 1 FROM cognitive_evidence_log WHERE event_id = ?", (raw_eid,)
                ).fetchone():
                    continue
                obs_at = float(entry.get("observed_at") or session.created_at or time.time())
                post_val = entry.get("posterior_after")
                score_val = (
                    min(1.0, max(0.0, float(post_val)))
                    if isinstance(post_val, (int, float))
                    else (1.0 if (passed_entry and not skipped_entry) else 0.0)
                )
                entry_conf = str(entry.get("confidence") or "").strip().lower()
                if skipped_entry or entry_conf not in {"certain", "unsure", "guess"}:
                    entry_conf = ""
                append_cognitive_evidence(
                    conn,
                    user_id=user_id,
                    workspace_id=workspace_id,
                    event={
                        "event_id": raw_eid,
                        "kc_id": resolved_kc,
                        "source_brain": "mastery_path",
                        "source_ref_id": session.session_id,
                        "path_id": progress.book_id,
                        "objective_id": raw_kid,
                        "event_kind": "quiz_attempt",
                        "is_correct": 1 if (passed_entry and not skipped_entry) else 0,
                        "score": score_val,
                        "grading_tier": grading_tier,
                        "hint_level": 0,
                        "answer_revealed": 0,
                        "is_generative": 0 if qtype_entry == "choice" else 1,
                        "confidence": entry_conf,
                        "misconception_code": str(entry.get("misconception_code") or "")[:128],
                        "evidence_weight": 0.5 if skipped_entry else 1.0,
                        "observed_at": obs_at,
                    },
                )
            conn.commit()
        drain_cognitive_outbox(
            Path(cognition_db_path),
            user_id=user_id,
            workspace_id=workspace_id,
            store=store,
        )

    return progress


__all__ = [
    "EARLY_STOP_MIN_EXT_ANCHORS",
    "EARLY_STOP_MIN_ITEMS",
    "INFERRED_ANCESTOR_MAX_HOPS",
    "INFERRED_ANCESTOR_THRESHOLD",
    "MAX_M0_PREREQS",
    "MAX_PLACEMENT_ITEMS",
    "MIN_PLACEMENT_ITEMS",
    "PlacementSession",
    "PublicPlacementItem",
    "answer_placement_item",
    "commit_placement_session",
    "compute_outer_fringe",
    "get_m0_legal_anchor_kc_ids",
    "load_m0_micro_pack",
    "load_placement_session",
    "materialize_placement_progress",
    "save_placement_session",
    "select_next_kc",
    "should_stop_placement",
    "start_placement_session",
    "validate_placement_session_id",
]
