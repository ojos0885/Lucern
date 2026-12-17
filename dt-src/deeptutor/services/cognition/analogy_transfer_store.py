"""Local SQLite 4-signal Cognitive Analogy transfer loop & negative-transfer sentinel.

Zero external network, zero LLM calls, workspace-scoped SQLite ledger tracking:
1. ``explicit_feedback``: learner clicked helpful (+1.0), swap (-0.35), or pure_math (-1.0).
2. ``followup_success``: learner solved (+1.0) or stumbled (-0.6) on the immediate follow-up check.
3. ``pure_math_opt_out``: learner switched/requested pure math (-1.0).
4. ``mastery_transfer``: learner passed delayed/unseen transfer (+1.2) or exhibited
   negative transfer / analogy boundary error (-1.2).

Negative-Transfer Sentinel invariant:
- 2 consecutive ``pure_math`` / ``pure_math_opt_out`` events in the same ``subject_id``
  (or >= 2 negative-transfer errors in 14 days, or rolling score <= -0.5 over >= 3 events)
  automatically downweights unsolicited analogies for that subject until the learner
  explicitly requests an analogy or records a positive transfer signal.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
import sqlite3
import time
from typing import Literal, Sequence

from deeptutor.services.cognition.identity import scope_keys
from deeptutor.services.storage.sqlite_conn import open_sqlite

AnalogySignalKind = Literal[
    "explicit_feedback",
    "followup_success",
    "pure_math_opt_out",
    "mastery_transfer",
]

AnalogySignalOutcome = Literal[
    "helpful",
    "swap",
    "pure_math",
    "passed",
    "failed",
    "opt_out",
    "transfer_pass",
    "negative_transfer",
]

_SIGNAL_WEIGHTS: dict[tuple[str, str], float] = {
    ("explicit_feedback", "helpful"): 1.0,
    ("explicit_feedback", "swap"): -0.35,
    ("explicit_feedback", "pure_math"): -1.0,
    ("followup_success", "passed"): 1.0,
    ("followup_success", "failed"): -0.6,
    ("pure_math_opt_out", "opt_out"): -1.0,
    ("pure_math_opt_out", "pure_math"): -1.0,
    ("mastery_transfer", "transfer_pass"): 1.2,
    ("mastery_transfer", "negative_transfer"): -1.2,
}

_PURE_MATH_EVENTS = frozenset(
    {
        ("explicit_feedback", "pure_math"),
        ("pure_math_opt_out", "opt_out"),
        ("pure_math_opt_out", "pure_math"),
    }
)
_POSITIVE_RESET_EVENTS = frozenset(
    {
        ("explicit_feedback", "helpful"),
        ("followup_success", "passed"),
        ("mastery_transfer", "transfer_pass"),
    }
)

NEGATIVE_TRANSFER_WINDOW_SECONDS = 14 * 86_400


@dataclass(frozen=True)
class SubjectTransferState:
    """Aggregated local SQLite transfer & negative-transfer sentinel state for one subject."""

    subject_id: str
    downweight: bool = False
    reason: str = ""
    consecutive_pure_math: int = 0
    negative_transfer_count: int = 0
    sample_count: int = 0
    rolling_score: float = 0.0
    domain_scores: dict[str, float] = field(default_factory=dict)


def normalize_subject_key(subject_id: str = "", kc_id: str = "") -> str:
    """Normalize a subject key (extracting prefix from KC IDs like ``u_linalg.u01.t01.s1``)."""
    raw = str(subject_id or "").strip().lower()
    if not raw and kc_id:
        k = str(kc_id).strip().lower()
        raw = k.split(".", 1)[0] if "." in k else k
    elif "." in raw:
        raw = raw.split(".", 1)[0]
    return raw[:64]


def ensure_analogy_transfer_schema(conn: sqlite3.Connection) -> None:
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS analogy_transfer_signals (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id TEXT NOT NULL,
            workspace_id TEXT NOT NULL,
            subject_id TEXT NOT NULL,
            domain_key TEXT NOT NULL DEFAULT '',
            kc_id TEXT NOT NULL DEFAULT '',
            signal_kind TEXT NOT NULL,
            outcome TEXT NOT NULL,
            weight_delta REAL NOT NULL,
            created_at REAL NOT NULL
        )
        """
    )
    conn.execute(
        """
        CREATE INDEX IF NOT EXISTS idx_ats_scope_subject_time
            ON analogy_transfer_signals(user_id, workspace_id, subject_id, created_at DESC)
        """
    )


def record_analogy_transfer_signal(
    db_path: Path,
    *,
    signal_kind: AnalogySignalKind,
    outcome: AnalogySignalOutcome,
    subject_id: str = "",
    domain_key: str = "",
    kc_id: str = "",
    user_id: str | None = None,
    workspace_id: str | None = None,
    now: float | None = None,
) -> float:
    """Persist one of the 4 local transfer signals and return its ``weight_delta``."""
    weight = _SIGNAL_WEIGHTS.get((signal_kind, outcome))
    if weight is None:
        raise ValueError(f"Unsupported signal/outcome pair: {signal_kind!r}/{outcome!r}")
    uid, wid = scope_keys(user_id, workspace_id)
    subj = normalize_subject_key(subject_id, kc_id) or "general"
    dom = str(domain_key or "").strip().lower()[:64]
    clean_kc = str(kc_id or "").strip()[:128]
    ts = float(now) if now is not None else time.time()

    db_path.parent.mkdir(parents=True, exist_ok=True)
    with open_sqlite(db_path, timeout=4.0) as conn:
        ensure_analogy_transfer_schema(conn)
        conn.execute(
            """
            INSERT INTO analogy_transfer_signals(
                user_id, workspace_id, subject_id, domain_key, kc_id,
                signal_kind, outcome, weight_delta, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (uid, wid, subj, dom, clean_kc, signal_kind, outcome, weight, ts),
        )
        conn.commit()
    return weight


def evaluate_subject_transfer_state(
    db_path: Path | None,
    *,
    subject_id: str = "",
    kc_id: str = "",
    user_id: str | None = None,
    workspace_id: str | None = None,
    now: float | None = None,
) -> SubjectTransferState:
    """Compute negative-transfer sentinel status and per-domain transfer scores for ``subject_id``."""
    subj = normalize_subject_key(subject_id, kc_id)
    if not subj or db_path is None or not Path(db_path).is_file():
        return SubjectTransferState(subject_id=subj)

    uid, wid = scope_keys(user_id, workspace_id)
    moment = float(now) if now is not None else time.time()
    cutoff = moment - NEGATIVE_TRANSFER_WINDOW_SECONDS

    try:
        with open_sqlite(Path(db_path), timeout=3.0) as conn:
            has_tbl = conn.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='analogy_transfer_signals'"
            ).fetchone()
            if not has_tbl:
                return SubjectTransferState(subject_id=subj)
            rows = conn.execute(
                """
                SELECT domain_key, signal_kind, outcome, weight_delta, created_at
                FROM analogy_transfer_signals
                WHERE user_id = ? AND workspace_id = ? AND subject_id = ?
                ORDER BY created_at DESC, id DESC
                LIMIT 64
                """,
                (uid, wid, subj),
            ).fetchall()
    except Exception:
        return SubjectTransferState(subject_id=subj)

    if not rows:
        return SubjectTransferState(subject_id=subj)

    # 1. Consecutive pure-math streak from most recent events backwards
    consec_pure = 0
    for _dom, sk, oc, _w, _ts in rows:
        pair = (str(sk), str(oc))
        if pair in _PURE_MATH_EVENTS:
            consec_pure += 1
        elif pair in _POSITIVE_RESET_EVENTS:
            break
        elif sk == "explicit_feedback" and oc == "swap":
            # A swap requests a different analogy rather than confirming pure math
            break

    # 2. Recent negative transfer count & rolling transfer score + domain weights
    neg_transfer_recent = 0
    domain_totals: dict[str, float] = {}
    domain_counts: dict[str, int] = {}
    recent_weights: list[float] = []

    for dom, sk, oc, w, ts in rows:
        wf = float(w or 0.0)
        ts_f = float(ts or 0.0)
        if ts_f >= cutoff:
            recent_weights.append(wf)
            if sk == "mastery_transfer" and oc == "negative_transfer":
                neg_transfer_recent += 1
        dom_k = str(dom or "").strip().lower()
        if dom_k:
            domain_totals[dom_k] = domain_totals.get(dom_k, 0.0) + wf
            domain_counts[dom_k] = domain_counts.get(dom_k, 0) + 1

    sample_n = len(recent_weights)
    rolling = round(sum(recent_weights) / sample_n, 4) if sample_n > 0 else 0.0
    domain_scores = {
        d: round(domain_totals[d] / domain_counts[d], 4)
        for d in domain_totals
        if domain_counts.get(d, 0) > 0
    }

    downweight = False
    reason = ""
    if consec_pure >= 2:
        downweight = True
        reason = "consecutive_pure_math_in_subject"
    elif neg_transfer_recent >= 2:
        downweight = True
        reason = "repeated_negative_transfer"
    elif sample_n >= 3 and rolling <= -0.5:
        downweight = True
        reason = "low_rolling_transfer_score"

    return SubjectTransferState(
        subject_id=subj,
        downweight=downweight,
        reason=reason,
        consecutive_pure_math=consec_pure,
        negative_transfer_count=neg_transfer_recent,
        sample_count=sample_n,
        rolling_score=rolling,
        domain_scores=domain_scores,
    )


def suggest_familiar_domain_prompt(
    db_path: Path | None,
    *,
    subject_id: str = "",
    kc_id: str = "",
    existing_domains: Sequence[str] = (),
    user_id: str | None = None,
    workspace_id: str | None = None,
    now: float | None = None,
    language: str = "zh",
) -> dict[str, object]:
    """Low-intrusion suggestion to add a familiar everyday domain for analogies.

    Triggers ONLY when the learner has positive local analogy transfer signals
    (>= 2 recent samples, rolling score > 0, not downweighted by pure-math opt-out)
    and has fewer than 2 configured familiar domains.
    """
    configured = [str(d).strip() for d in existing_domains if str(d).strip()]
    state = evaluate_subject_transfer_state(
        db_path,
        subject_id=subject_id,
        kc_id=kc_id,
        user_id=user_id,
        workspace_id=workspace_id,
        now=now,
    )
    should_suggest = (
        not state.downweight
        and len(configured) < 2
        and state.sample_count >= 2
        and state.rolling_score > 0.0
    )
    is_zh = str(language or "zh").strip().lower().startswith("zh")
    message = ""
    if should_suggest:
        message = (
            "如果你喜欢用生活类比理解抽象概念，可以在学习画像里补充 1–2 个你熟悉的领域（如音乐、摄影、运动或游戏），后续讲解会更贴近你的直觉。"
            if is_zh
            else "If everyday analogies help you grasp abstract ideas, you can optionally add 1–2 familiar domains (e.g., music, photography, sports) in your learner profile."
        )
    return {
        "should_suggest": should_suggest,
        "subject_id": state.subject_id,
        "reason": "positive_transfer_sparse_domains" if should_suggest else (state.reason or "not_applicable"),
        "rolling_score": state.rolling_score,
        "sample_count": state.sample_count,
        "configured_domain_count": len(configured),
        "message": message,
    }


__all__ = [
    "AnalogySignalKind",
    "AnalogySignalOutcome",
    "NEGATIVE_TRANSFER_WINDOW_SECONDS",
    "SubjectTransferState",
    "ensure_analogy_transfer_schema",
    "evaluate_subject_transfer_state",
    "normalize_subject_key",
    "record_analogy_transfer_signal",
    "suggest_familiar_domain_prompt",
]
