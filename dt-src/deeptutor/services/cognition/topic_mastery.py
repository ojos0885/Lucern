"""Zero-LLM Axis B TopicMastery cold-start & convergence estimator (M1-01).

Uses a single indexed SQL query against ``cognition_snapshot_scope``
(``learner_kc_state(user_id, workspace_id, last_evidence_at)``) with strict
``primary_material_id = ?`` isolation whenever ``material_id`` is non-empty,
followed by the 4-step convergence model and ``±0.05`` hysteresis deadzone.
"""

from __future__ import annotations

from collections.abc import Sequence
from contextlib import nullcontext
import math
from pathlib import Path
import re
import sqlite3
import time
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from deeptutor.services.storage.sqlite_conn import connect_sqlite

from .store import _weights, retention_and_mastery

CognitiveBand = Literal["foundational", "undergrad_exam", "research_pro"]
TopicMasteryLevel = Literal["novice", "intermediate", "proficient"]
MaterialKind = Literal["general", "paper"]

_GENERIC_2CHAR_TOKENS = frozenset(
    {
        "线性",
        "基本",
        "概念",
        "定义",
        "计算",
        "性质",
        "方法",
        "定理",
        "公式",
        "应用",
        "问题",
        "条件",
        "分析",
        "基础",
        "推导",
        "判断",
    }
)

_EXPLICIT_BEGINNER_RE = re.compile(
    r"(听不懂|通俗讲|零基础|小白|大白话|没学过|"
    r"\b(?:eli5|for beginners|explain simply|no background)\b)",
    re.I,
)

_BEGINNER_QUERY_RE = re.compile(
    r"(什么是|是什么|啥意思|听不懂|通俗讲|零基础|小白|大白话|没学过|"
    r"\b(?:what is|what are|eli5|for beginners|explain simply|no background)\b)",
    re.I,
)

_TECH_LATEX_RE = re.compile(
    r"\\(?:int|lim|sum|prod|partial|nabla|sigma|mathcal|mathbb|forall|exists|iff|implies|frac|det|otimes|oplus)\b"
)

_TECH_TERM_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"(放宽|充要条件|反例|边界条件|边界|消融|收敛阶|一致连续|半紧致|紧致|测度|同构|奇异值|特征值|正定|梯度|拉格朗日|抵销分录|合并报表|递延所得税资产|递延所得税负债)", re.I),
    re.compile(
        r"\b(relax|sufficient and necessary|counterexample|ablation|convergence rate|"
        r"boundary condition|compactness|semi-compact|radon-nikodym|theorem|lemma|corollary|"
        r"iff|almost surely|a\.s\.|eigenvalue|singular value|lagrangian|measure-theoretic)\b",
        re.I,
    ),
)

_PRIOR_NOVICE_RE = re.compile(r"(零基础|没学过|未学|初学|\bbeginner\b|\bnone\b|\bnovice\b|\bnever\b)", re.I)
_PRIOR_PROFICIENT_RE = re.compile(r"(熟练|复习|\bproficient\b|\badvanced\b|\bmastered\b|\bexpert\b)", re.I)
_PRIOR_INTERMEDIATE_RE = re.compile(r"(学过|了解|\bsome\b|\bintermediate\b|\bfamiliar\b)", re.I)


class TopicMasterySignal(BaseModel):
    """Axis B topic mastery signal estimated in <2ms without LLM calls."""

    model_config = ConfigDict(extra="forbid")

    level: TopicMasteryLevel = "intermediate"
    score: float = Field(default=0.5, ge=0.0, le=1.0)
    confidence: float = Field(default=0.0, ge=0.0, le=1.0)
    is_cross_domain: bool = False
    matched_kc_count: int = 0
    active_misconception: bool = False
    evidence_sources: list[str] = Field(default_factory=list)
    elapsed_ms: float = 0.0


def _cold_prior_m0(
    *,
    prior_knowledge_text: str,
    material_kind: MaterialKind,
    effective_band: CognitiveBand,
) -> tuple[float, bool]:
    text = (prior_knowledge_text or "").strip()
    if text:
        if _PRIOR_NOVICE_RE.search(text):
            return 0.18, True
        if _PRIOR_PROFICIENT_RE.search(text):
            return 0.78, True
        if _PRIOR_INTERMEDIATE_RE.search(text):
            return 0.48, True
    if material_kind == "paper":
        if effective_band == "research_pro":
            return 0.68, False
        if effective_band == "undergrad_exam":
            return 0.42, False
        return 0.22, False
    return 0.25, False


def compute_query_lexical_delta(user_text: str) -> float:
    """Compute bounded ``Δ_query in [-0.20, +0.22]`` from lexical/symbolic density."""
    raw = (user_text or "").strip()
    if not raw:
        return 0.0

    latex_hits = len(_TECH_LATEX_RE.findall(raw))
    term_hits = sum(len(pat.findall(raw)) for pat in _TECH_TERM_PATTERNS)
    tech_signals = latex_hits + term_hits

    if _EXPLICIT_BEGINNER_RE.search(raw):
        return -0.18 if tech_signals < 2 else -0.10

    if _BEGINNER_QUERY_RE.search(raw) and tech_signals < 2:
        return -0.18

    if tech_signals > 0:
        # 1 signal -> +0.14, 2 signals -> +0.18, 3+ signals -> +0.22
        return min(0.22, 0.10 + 0.04 * tech_signals)

    return 0.0


def update_turn_ema_delta(
    prev_delta: float,
    *,
    attempt_correct: bool | None = None,
    stuck_hint: bool = False,
) -> float:
    """Update bounded ``Δ_turn_ema = clip(0.55 * prev + delta_t, -0.30, +0.30)``."""
    step = 0.0
    if attempt_correct is True:
        step = 0.16
    elif attempt_correct is False or stuck_hint:
        step = -0.15
    updated = 0.55 * float(prev_delta) + step
    return max(-0.30, min(0.30, updated))


def _extract_query_tokens(user_text: str) -> list[str]:
    return [
        tok
        for tok in re.findall(r"[\u4e00-\u9fff]{2,8}|[a-zA-Z]{3,20}", (user_text or "").casefold())
        if tok not in _GENERIC_2CHAR_TOKENS
    ]


def _row_matches_query(row: dict[str, Any], user_text_lower: str, tokens: list[str]) -> bool:
    name = str(row.get("display_name") or "").casefold().strip()
    slug = str(row.get("canonical_slug") or "").casefold().strip()
    candidates = [c for c in (name, slug) if len(c) >= 2]
    if not candidates:
        return False
    for cand in candidates:
        if cand in user_text_lower:
            return True
    if tokens:
        return any(tok in cand for cand in candidates for tok in tokens[:8])
    return False


def _has_proficient_other_material(
    rows: list[dict[str, Any]],
    *,
    exclude_material_id: str,
) -> bool:
    """Return True iff another non-empty material has verified avg mastery >= 0.72."""
    totals: dict[str, list[float]] = {}
    for row in rows:
        mat = str(row.get("primary_material_id") or "").strip()
        if not mat or mat == exclude_material_id:
            continue
        if int(row.get("verified_attempts") or 0) < 3:
            continue
        totals.setdefault(mat, []).append(float(row.get("bkt_p_known") or 0.0))
    return any((sum(vals) / len(vals)) >= 0.72 for vals in totals.values() if vals)


_KC_SELECT_COLS = (
    "s.kc_id, s.primary_material_id, s.bkt_p_known, s.bkt_p_init, "
    "s.fsrs_stability_days, s.closed_book_pending, s.pending_confirmation, "
    "s.last_verified_at, s.verified_attempts, s.epistemic_tier, "
    "s.fsrs_consecutive_lapses, k.display_name, k.canonical_slug"
)


# The secondary bucket is used only to estimate cross-domain proficiency.
# Keep the UNION's shape without hydrating names or per-card scheduling data.
_PROFICIENCY_COLS = ", ".join(
    column if column in {"s.primary_material_id", "s.bkt_p_known"} else "NULL"
    for column in _KC_SELECT_COLS.split(", ")
)


def _query_kc_state(
    conn_or_db_path: sqlite3.Connection | str | Path | None,
    *,
    user_id: str,
    workspace_id: str,
    material_id: str,
    check_other_domain_competence: bool,
    atlas_kc_id: str = "",
    atlas_prereq_ids: Sequence[str] = (),
) -> tuple[list[dict[str, Any]], bool]:
    """Run a single indexed SQL query hitting ``cognition_snapshot_scope``."""
    if conn_or_db_path is None:
        return [], False

    owns_conn = False
    if isinstance(conn_or_db_path, sqlite3.Connection):
        conn = conn_or_db_path
    else:
        db_path = Path(conn_or_db_path)
        if not db_path.is_file():
            return [], False
        try:
            conn = connect_sqlite(f"file:{db_path}?mode=ro", uri=True, timeout=2.0)
            owns_conn = True
        except sqlite3.OperationalError:
            conn = connect_sqlite(db_path, timeout=2.0)
            owns_conn = True

    atlas_slug = str(atlas_kc_id or "").strip()
    prereq_slugs: list[str] = []
    seen_prereqs: set[str] = set()
    for raw_pid in atlas_prereq_ids or ():
        pid = str(raw_pid or "").strip()
        if pid and pid != atlas_slug and pid not in seen_prereqs:
            seen_prereqs.add(pid)
            prereq_slugs.append(pid)
            if len(prereq_slugs) >= 20:
                break

    cm = conn if owns_conn else nullcontext(conn)
    try:
        with cm:
            # Both material buckets require the same owner on the concept and state.
            # A stale imported kc_id must not change another learner's profile.
            material_scope = (
                " FROM learner_kc_state s "
                "JOIN cognitive_kcs k ON s.kc_id = k.kc_id "
                "AND s.user_id = k.user_id AND s.workspace_id = k.workspace_id "
                "WHERE s.user_id = ? AND s.workspace_id = ? "
                "AND k.status = 'active' AND k.deleted_at IS NULL "
            )
            recent = "ORDER BY s.last_evidence_at DESC LIMIT 200)"
            primary = [
                "SELECT * FROM (SELECT 'material' AS _bucket, ",
                _KC_SELECT_COLS,
                material_scope,
            ]
            params: list[Any] = [user_id, workspace_id]
            if material_id:
                primary.append("AND s.primary_material_id = ? ")
                params.append(material_id)
            primary.append(recent)
            branches = ["".join(primary)]
            if material_id and check_other_domain_competence:
                branches.append(
                    "".join(
                        (
                            "SELECT * FROM (SELECT 'other_material' AS _bucket, ",
                            _PROFICIENCY_COLS,
                            material_scope,
                            "AND s.primary_material_id != '' AND s.primary_material_id != ? "
                            "AND s.verified_attempts >= 3 ",
                            recent,
                        )
                    )
                )
                params.extend((user_id, workspace_id, material_id))

            if atlas_slug:
                branches.append(
                    "SELECT * FROM ("
                    f"SELECT 'atlas_target' AS _bucket, {_KC_SELECT_COLS} "
                    "FROM cognitive_kcs k "
                    "JOIN learner_kc_state s ON s.kc_id = k.kc_id "
                    "AND s.user_id = k.user_id AND s.workspace_id = k.workspace_id "
                    "WHERE k.user_id = ? AND k.workspace_id = ? "
                    "AND k.canonical_slug = ? "
                    "AND k.status = 'active' AND k.deleted_at IS NULL "
                    "ORDER BY s.last_evidence_at DESC "
                    "LIMIT 20"
                    ")"
                )
                params.extend((user_id, workspace_id, atlas_slug))

            if prereq_slugs:
                placeholders = ",".join("?" for _ in prereq_slugs)
                branches.append(
                    "SELECT * FROM ("
                    f"SELECT 'atlas_prereq' AS _bucket, {_KC_SELECT_COLS} "
                    "FROM cognitive_kcs k "
                    "JOIN learner_kc_state s ON s.kc_id = k.kc_id "
                    "AND s.user_id = k.user_id AND s.workspace_id = k.workspace_id "
                    "WHERE k.user_id = ? AND k.workspace_id = ? "
                    f"AND k.canonical_slug IN ({placeholders}) "
                    "AND k.status = 'active' AND k.deleted_at IS NULL "
                    "ORDER BY s.last_evidence_at DESC "
                    "LIMIT 50"
                    ")"
                )
                params.extend((user_id, workspace_id, *prereq_slugs))

            sql = " UNION ALL ".join(branches)
            cur = conn.execute(sql, tuple(params))

            cols = [item[0] for item in cur.description]
            rows = []
            totals: dict[str, list[float]] = {}
            mat_idx = cols.index("primary_material_id")
            p_idx = cols.index("bkt_p_known")
            for raw in cur:
                if raw[0] == "other_material":
                    # The SQL has already enforced verified_attempts >= 3.
                    other_mat = str(raw[mat_idx] or "").strip()
                    if other_mat and other_mat != material_id:
                        totals.setdefault(other_mat, []).append(float(raw[p_idx] or 0.0))
                else:
                    rows.append(dict(zip(cols, raw, strict=True)))
            if material_id:
                has_other_proficient = any(
                    sum(values) / len(values) >= 0.72 for values in totals.values()
                )
            else:
                has_other_proficient = (
                    check_other_domain_competence
                    and _has_proficient_other_material(
                        [row for row in rows if row["_bucket"] == "material"],
                        exclude_material_id=material_id,
                    )
                )
            if rows:
                weights = _weights(conn, learner_id=user_id)
                for row in rows:
                    row["_weights"] = weights
            return rows, has_other_proficient
    except sqlite3.OperationalError:
        return [], False
    finally:
        if owns_conn:
            conn.close()


def _discretize_with_hysteresis(
    score: float,
    *,
    prev_level: TopicMasteryLevel | None,
    bypass_deadzone: bool,
) -> TopicMasteryLevel:
    if prev_level is None or bypass_deadzone:
        if score < 0.35:
            return "novice"
        if score < 0.72:
            return "intermediate"
        return "proficient"

    if prev_level == "novice":
        if score >= 0.77:
            return "proficient"
        if score >= 0.40:
            return "intermediate"
        return "novice"

    if prev_level == "intermediate":
        if score < 0.30:
            return "novice"
        if score >= 0.77:
            return "proficient"
        return "intermediate"

    # prev_level == "proficient"
    if score < 0.30:
        return "novice"
    if score < 0.67:
        return "intermediate"
    return "proficient"


def estimate_topic_mastery(
    conn_or_db_path: sqlite3.Connection | str | Path | None,
    *,
    user_id: str = "local",
    workspace_id: str = "default",
    material_id: str = "",
    material_kind: MaterialKind = "general",
    user_text: str = "",
    prior_knowledge_text: str = "",
    turn_index: int = 0,
    prev_level: TopicMasteryLevel | None = None,
    turn_ema_delta: float = 0.0,
    pace_delta: int = 0,
    effective_band: CognitiveBand = "undergrad_exam",
    explicit_pace_clicked: bool = False,
    atlas_kc_id: str = "",
    atlas_prereq_ids: Sequence[str] = (),
    now: float | None = None,
) -> TopicMasterySignal:
    """Estimate Axis B topic mastery using strict material isolation & 4-step convergence."""
    t0 = time.perf_counter()
    now_ts = time.time() if now is None else float(now)
    mat_id = (material_id or "").strip()
    evidence_sources: list[str] = []

    # Step 1: Cold-start prior m0
    m0, used_prior_text = _cold_prior_m0(
        prior_knowledge_text=prior_knowledge_text,
        material_kind=material_kind,
        effective_band=effective_band,
    )
    if used_prior_text:
        evidence_sources.append("prior_knowledge")
    else:
        evidence_sources.append(f"cold_prior:{material_kind}:{effective_band}")

    # Query domain KCs via single indexed SQL on cognition_snapshot_scope
    check_other = effective_band == "undergrad_exam"
    all_rows, has_other_proficient = _query_kc_state(
        conn_or_db_path,
        user_id=str(user_id or "local"),
        workspace_id=str(workspace_id or "default"),
        material_id=mat_id,
        check_other_domain_competence=check_other,
        atlas_kc_id=atlas_kc_id,
        atlas_prereq_ids=atlas_prereq_ids,
    )

    material_rows = [r for r in all_rows if r.get("_bucket", "material") == "material"]
    atlas_target_rows = [r for r in all_rows if r.get("_bucket") == "atlas_target"]
    atlas_prereq_rows = [r for r in all_rows if r.get("_bucket") == "atlas_prereq"]

    tokens = _extract_query_tokens(user_text)
    user_lower = (user_text or "").casefold()
    if mat_id:
        # Strict primary_material_id isolation (zero empty-material leakage)
        scoped_rows = [r for r in material_rows if r.get("primary_material_id") == mat_id]
        stem_matched = [r for r in scoped_rows if _row_matches_query(r, user_lower, tokens)] if user_lower else []
        domain_kcs = list(stem_matched if stem_matched else scoped_rows)
    else:
        domain_kcs = [r for r in material_rows if _row_matches_query(r, user_lower, tokens)] if user_lower else []

    if atlas_target_rows:
        seen_keys = {(str(r.get("kc_id") or ""), str(r.get("primary_material_id") or "")) for r in domain_kcs}
        added_target = False
        for row in atlas_target_rows:
            key = (str(row.get("kc_id") or ""), str(row.get("primary_material_id") or ""))
            if key not in seen_keys:
                seen_keys.add(key)
                domain_kcs.append(row)
                added_target = True
        if added_target:
            evidence_sources.append("atlas_target")

    matched_kc_count = len(domain_kcs)
    n_verified = sum(int(r.get("verified_attempts") or 0) for r in domain_kcs)

    active_misconception = any(
        r.get("epistemic_tier") == "misconception_active" or int(r.get("fsrs_consecutive_lapses") or 0) >= 2
        for r in domain_kcs
    )

    # Step 2: Same-dimension base anchor m_base
    if n_verified > 0:
        evidence_sources.append("kc_sql")
        verified_rows = [r for r in domain_kcs if int(r.get("verified_attempts") or 0) > 0]
        target_rows = verified_rows if verified_rows else domain_kcs
        num = 0.0
        den = 0.0
        for row in target_rows:
            att = max(1, int(row.get("verified_attempts") or 0))
            _, m_live = retention_and_mastery(row, now_ts, row.get("_weights"))
            num += att * m_live
            den += att
        s_kc = num / den if den > 0 else m0
        if active_misconception:
            s_kc = min(s_kc, 0.32)
            evidence_sources.append("active_misconception")
        w0 = 0.35 * math.exp(-0.45 * max(0, int(turn_index)))
        w_kc = min(0.85, 0.25 + 0.15 * n_verified)
        m_base = (w0 * m0 + w_kc * s_kc) / (w0 + w_kc)
    else:
        m_base = min(m0, 0.32) if active_misconception else m0
        if active_misconception:
            evidence_sources.append("active_misconception")
        weak_atlas_prereq = any(
            r.get("epistemic_tier") == "misconception_active"
            or int(r.get("fsrs_consecutive_lapses") or 0) >= 2
            or (
                int(r.get("verified_attempts") or 0) > 0
                and retention_and_mastery(r, now_ts, r.get("_weights"))[1] < 0.40
            )
            or float(r.get("bkt_p_known") or 0.5) < 0.40
            for r in atlas_prereq_rows
        )
        if weak_atlas_prereq:
            m_base = min(m_base, 0.30)
            evidence_sources.append("weak_atlas_prereq")

    # Step 3: 3-way bounded deltas
    delta_query = max(-0.20, min(0.22, compute_query_lexical_delta(user_text)))
    if delta_query != 0.0:
        evidence_sources.append("query_lexical")

    delta_turn_ema = max(-0.30, min(0.30, float(turn_ema_delta)))
    if delta_turn_ema != 0.0:
        evidence_sources.append("turn_ema")

    delta_fb = max(-0.45, min(0.45, 0.28 * int(pace_delta)))
    if delta_fb != 0.0 or explicit_pace_clicked:
        evidence_sources.append("pace_feedback")

    # Cross-domain detection (Step 1.3)
    if mat_id:
        other_domain_ok = effective_band == "research_pro" or (
            effective_band == "undergrad_exam" and has_other_proficient
        )
    else:
        other_domain_ok = effective_band == "research_pro" or (
            effective_band == "undergrad_exam"
            and has_other_proficient
            and n_verified == 0
        )

    is_cross_domain = bool(
        other_domain_ok
        and n_verified == 0
        and delta_query < 0.10
    )
    if is_cross_domain:
        evidence_sources.append("cross_domain")

    score = max(0.0, min(1.0, m_base + delta_query + delta_turn_ema + delta_fb))
    if (
        material_kind != "paper"
        and n_verified == 0
        and delta_query > 0.0
        and int(pace_delta) <= 0
        and not explicit_pace_clicked
        and m_base < 0.72
    ):
        score = min(score, 0.68)

    # Step 4: ±0.05 hysteresis deadzone (bypass on misconception or explicit pace click)
    bypass_deadzone = active_misconception or explicit_pace_clicked or (int(pace_delta) != 0)
    level = _discretize_with_hysteresis(
        score,
        prev_level=prev_level,
        bypass_deadzone=bypass_deadzone,
    )

    if n_verified > 0:
        confidence = min(1.0, 0.25 + 0.12 * n_verified)
    elif delta_query != 0.0 or delta_turn_ema != 0.0 or explicit_pace_clicked:
        confidence = 0.25
    else:
        confidence = 0.10

    elapsed_ms = (time.perf_counter() - t0) * 1000.0
    return TopicMasterySignal(
        level=level,
        score=round(score, 6),
        confidence=round(confidence, 6),
        is_cross_domain=is_cross_domain,
        matched_kc_count=matched_kc_count,
        active_misconception=active_misconception,
        evidence_sources=evidence_sources,
        elapsed_ms=round(elapsed_ms, 4),
    )


__all__ = [
    "CognitiveBand",
    "MaterialKind",
    "TopicMasteryLevel",
    "TopicMasterySignal",
    "compute_query_lexical_delta",
    "estimate_topic_mastery",
    "update_turn_ema_delta",
]
