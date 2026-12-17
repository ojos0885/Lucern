"""Orchestrator & strict FSRS-6 mastery promotion gate for 100-point Feynman Verification.

Promotion Invariant (Hard Red Line):
- FSRS-6 mastery promotion is ONLY invoked when BOTH conditions hold:
  1. ``scoring_mode == "llm_rubric"``
  2. ``score >= 80``
- Under ``scoring_mode == "offline_heuristic"`` OR ``score < 80``:
  - Promotion is STRICTLY FORBIDDEN (zero FSRS-6 / mastery writes).
  - The caller retains the learner's draft for incremental patch-and-retry.
"""

from __future__ import annotations

import asyncio
from datetime import datetime, timezone
import json
import logging
from pathlib import Path
import sqlite3
import time
from typing import Any
from urllib.parse import urlsplit
from uuid import uuid4

from deeptutor.services.settings.cognitive_profile import (
    UnifiedLearningProfile,
    get_account_learning_profile,
)
from deeptutor.services.storage.sqlite_conn import open_sqlite

from .rubric_scorer import (
    PROMOTION_SCORE_THRESHOLD,
    RubricScoreOutcome,
    merge_explanations,
    resolve_effective_locale,
    resolve_user_familiar_domains,
    score_feynman_offline,
    score_feynman_with_llm,
    strip_internal_kc_ids,
)
from .schemas import (
    FeynmanEntrySource,
    FeynmanPromotionResult,
    FeynmanRubricRequest,
    FeynmanRubricResponse,
)

logger = logging.getLogger(__name__)

_PLACEHOLDER_API_KEYS = frozenset({"", "no-key", "sk-no-key-required"})

_SOURCE_BRAIN_BY_ENTRY: dict[FeynmanEntrySource, str] = {
    "mastery_kc": "mastery_path",
    "drill_tree": "reading",
    "reading_checkpoint": "reading",
    "mistake_review": "practice",
    "feynman_defuse": "practice",
    "manual": "practice",
}


def _is_offline_mode() -> bool:
    try:
        from deeptutor.services.config.provider_runtime import _is_offline_mode_enabled

        return bool(_is_offline_mode_enabled())
    except Exception:
        return False


def _has_configured_llm() -> bool:
    """Return True when an active LLM provider (cloud key, OAuth, or local loopback model) is ready."""
    try:
        from deeptutor.services.keypool import primary_api_key
        from deeptutor.services.llm import LLMConfigError
        from deeptutor.services.llm.config import get_llm_config

        cfg = get_llm_config()
        model = str(getattr(cfg, "model", "") or "").strip()
        if not model:
            return False
        if str(getattr(cfg, "provider_mode", "") or "").strip().lower() == "oauth":
            return True
        resolved_key = (
            cfg.get_api_key().strip()
            if hasattr(cfg, "get_api_key")
            else str(primary_api_key(getattr(cfg, "api_key", None)) or "").strip()
        )
        if resolved_key and resolved_key.lower() not in _PLACEHOLDER_API_KEYS:
            return True
        endpoint_url = str(
            getattr(cfg, "effective_url", None) or getattr(cfg, "base_url", "") or ""
        ).strip()
        host = (urlsplit(endpoint_url).hostname or "").lower()
        return host in {"127.0.0.1", "localhost", "::1"}
    except (LLMConfigError, PermissionError):
        return False
    except Exception:
        return False


def _load_profile_safe(settings_dir: Path | None = None) -> UnifiedLearningProfile:
    try:
        return get_account_learning_profile(settings_dir)
    except Exception:
        logger.debug("Falling back to default UnifiedLearningProfile", exc_info=True)
        return UnifiedLearningProfile()


def _lookup_reference_feynman_card(kc_id: str | None) -> dict[str, Any] | None:
    clean_kc = str(kc_id or "").strip()
    if not clean_kc:
        return None
    try:
        from deeptutor.learning.atlas import offline_tutor_store

        card = offline_tutor_store.get_feynman_card(clean_kc)
        return dict(card) if isinstance(card, dict) else None
    except Exception:
        return None


def _resolve_db_path(db_path: Path | None = None) -> Path | None:
    if db_path is not None:
        return Path(db_path)
    try:
        from deeptutor.services.session import get_sqlite_session_store

        return Path(get_sqlite_session_store().db_path)
    except Exception:
        return None


_GENERIC_PLACEHOLDER_TITLES = frozenset(
    {
        "当前错题核心概念",
        "current mistake concept",
        "本节核心概念",
        "current section core concept",
    }
)


def _resolve_scope(workspace_id: str | None = None) -> tuple[str, str]:
    raw_ws = str(workspace_id or "").strip()
    ws_arg = None if raw_ws in {"", "*"} or raw_ws.startswith("rw_") else raw_ws
    try:
        from deeptutor.multi_user.context import current_account_id
        from deeptutor.services.cognition.identity import scope_keys

        owner = current_account_id() or "local"
        return scope_keys(owner, ws_arg)
    except Exception:
        return "local", ws_arg or "default"


def _resolve_mastery_kp(progress: Any, kc_id: str) -> tuple[str, Any | None]:
    """Match ``kc_id`` against ``progress.modules`` by either ``kp.id`` or ``kp.atlas_kc_id``."""
    for module in getattr(progress, "modules", ()) or ():
        for kp in getattr(module, "knowledge_points", ()) or ():
            if getattr(kp, "id", "") == kc_id:
                return str(kp.id), kp
    for module in getattr(progress, "modules", ()) or ():
        for kp in getattr(module, "knowledge_points", ()) or ():
            if getattr(kp, "atlas_kc_id", "") == kc_id:
                return str(kp.id), kp
    return kc_id, None


def _enrich_request_context(
    req: FeynmanRubricRequest,
    *,
    db_path: Path | None = None,
    learning_store: Any | None = None,
) -> FeynmanRubricRequest:
    """Fill missing reference context from `notebook_entries` or `LearningStore` for lightweight triggers."""
    updates: dict[str, Any] = {}
    is_generic_title = req.concept_title.strip().lower() in _GENERIC_PLACEHOLDER_TITLES

    if req.entry_id is not None and (is_generic_title or not req.concept_summary or not req.source_context or not req.kc_id):
        p_db = _resolve_db_path(db_path)
        if p_db is not None and p_db.exists():
            try:
                from deeptutor.services.cognition.practice import assert_entry_accessible

                with open_sqlite(p_db, timeout=5.0, row_factory=sqlite3.Row) as conn:
                    has_nb = conn.execute(
                        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='notebook_entries'"
                    ).fetchone()
                    if has_nb is not None:
                        try:
                            row_dict = assert_entry_accessible(conn, int(req.entry_id))
                        except (LookupError, PermissionError):
                            row_dict = None
                        if row_dict is not None:
                            sec_title = str(row_dict.get("section_title") or "").strip()
                            question = str(row_dict.get("question") or "").strip()
                            explanation = str(row_dict.get("explanation") or "").strip()
                            correct_ans = str(row_dict.get("correct_answer") or "").strip()
                            row_kc = str(row_dict.get("knowledge_point_id") or "").strip()
                            if is_generic_title:
                                better_title = sec_title or question[:120]
                                if better_title:
                                    updates["concept_title"] = better_title[:300]
                            if not req.concept_summary:
                                summary_parts = [p for p in (explanation, correct_ans) if p]
                                if summary_parts:
                                    updates["concept_summary"] = "\n".join(summary_parts)[:3000]
                            if not req.source_context and question:
                                updates["source_context"] = question[:2000]
                            if not req.kc_id and row_kc:
                                updates["kc_id"] = row_kc[:200]
            except Exception:
                logger.debug("Optional notebook_entries enrichment skipped for entry_id=%s", req.entry_id, exc_info=True)

    if req.path_id and req.kc_id and (not req.concept_summary or is_generic_title):
        try:
            from deeptutor.learning.storage import LearningStore

            store = learning_store if learning_store is not None else LearningStore()
            prog = store.load(str(req.path_id).strip())
            if prog is not None:
                _resolved_id, kp = _resolve_mastery_kp(prog, str(req.kc_id).strip())
                if kp is not None:
                    kp_desc = str(getattr(kp, "description", "") or "").strip()
                    kp_name = str(getattr(kp, "name", "") or "").strip()
                    if is_generic_title and kp_name:
                        updates["concept_title"] = kp_name[:300]
                    if not req.concept_summary and kp_desc:
                        updates["concept_summary"] = kp_desc[:3000]
        except Exception:
            logger.debug("Optional LearningStore enrichment skipped for path_id=%s", req.path_id, exc_info=True)

    if not updates:
        return req
    return req.model_copy(update=updates)


def _utc_second_iso(ts: float) -> str:
    return datetime.fromtimestamp(float(ts), tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _promote_mastery_path_fsrs6(
    req: FeynmanRubricRequest,
    outcome: RubricScoreOutcome,
    combined_explanation: str,
    *,
    learning_store: Any | None = None,
) -> tuple[FeynmanPromotionResult | None, str]:
    """Promote a Mastery Path objective via existing `LearningService` + FSRS-6 `FSRSScheduler`."""
    path_id = str(req.path_id or "").strip()
    kc_id = str(req.kc_id or "").strip()
    if not (path_id and kc_id):
        return None, ""
    try:
        from deeptutor.learning.models import KnowledgeType
        from deeptutor.learning.review_strategy import scheduler_for_path
        from deeptutor.learning.service import LearningService
        from deeptutor.learning.storage import LearningStore

        store = learning_store if learning_store is not None else LearningStore()
        if store.load(path_id) is None:
            return None, ""
        scheduler = scheduler_for_path(store, path_id)
        svc = LearningService(store)
        turn_token = f"feynman:{uuid4().hex[:12]}"
        session_token = str(req.session_id or f"feynman:{req.entry_source}")

        resolved_holder: dict[str, Any] = {"kp_id": kc_id, "applied": False}

        def _mutate(tx: Any) -> None:
            resolved_kp_id, kp_obj = _resolve_mastery_kp(tx.progress, kc_id)
            if (
                kp_obj is None
                and getattr(tx.progress, "modules", None)
                and kc_id not in tx.progress.knowledge_types
                and kc_id not in tx.progress.mastery_levels
            ):
                # Do not inject phantom KCs into a populated Mastery Path
                return
            resolved_holder["kp_id"] = resolved_kp_id
            kp_type = getattr(kp_obj, "type", None) or KnowledgeType.CONCEPT
            tx.progress.knowledge_types.setdefault(resolved_kp_id, kp_type)
            previously_mastered = bool(tx.progress.qualitative_mastery.get(resolved_kp_id, False))
            applied = svc.record_qualitative_in_memory(
                tx.progress,
                resolved_kp_id,
                passed=True,
                evidence=combined_explanation[:4000],
                scheduler=scheduler,
                session_id=session_token,
                turn_id=turn_token,
                verdict={
                    "result": "correct",
                    "score": round(outcome.score / 100.0, 4),
                    "confidence": round(outcome.score / 100.0, 4),
                    "feedback": outcome.followup_prompt,
                    "independent": True,
                    "unprompted_recall": True,
                    "after_direct_explanation": False,
                    "angle": "feynman_rubric",
                },
                independent=True,
                unprompted_recall=True,
                after_direct_explanation=False,
                angle="feynman_rubric",
            )
            resolved_holder["applied"] = bool(applied)
            if applied:
                # A calibrated >=80 LLM 100-point Feynman teach-back is an explicit unprompted
                # generative verification: honor promotion even if the tutor previously explained
                # the concept (`explained_objectives`), and never downgrade an already-mastered KC.
                if (
                    outcome.scoring_mode == "llm_rubric"
                    and outcome.score >= PROMOTION_SCORE_THRESHOLD
                ) or previously_mastered:
                    tx.progress.qualitative_mastery[resolved_kp_id] = True
                    tx.progress.mastery_levels[resolved_kp_id] = max(
                        float(tx.progress.mastery_levels.get(resolved_kp_id, 0.0)),
                        1.0,
                    )
                tx.touch()
                tx.emit(
                    "mastery.assessed",
                    {"knowledge_point_id": resolved_kp_id, "passed": True, "source": "feynman_rubric"},
                    session_id=session_token,
                    turn_id=turn_token,
                )

        updated, _ = store.mutate(path_id, _mutate)
        if not resolved_holder["applied"]:
            return None, ""
        resolved_kp_id = str(resolved_holder["kp_id"])
        rep = updated.repetition_states.get(resolved_kp_id)
        stability = float(getattr(rep, "stability", 0.0) or 0.0) if rep is not None else None
        next_due = (
            float(
                getattr(rep, "next_review_at", None)
                or getattr(rep, "due_at", None)
                or 0.0
            )
            if rep is not None
            else None
        )
        if next_due == 0.0:
            next_due = None
        mastery_val = float(updated.mastery_levels.get(resolved_kp_id, 1.0))
        actually_promoted = bool(updated.qualitative_mastery.get(resolved_kp_id, False))
        return (
            FeynmanPromotionResult(
                promoted=actually_promoted,
                eligible=True,
                target="mastery_path" if actually_promoted else "none",
                scheduler_engine="fsrs-6",
                reason="promoted_fsrs6" if actually_promoted else "dual_verification_pending",
                next_due_at=next_due,
                stability_days=stability,
                mastery_level=round(mastery_val, 4),
            ),
            resolved_kp_id,
        )
    except Exception:
        logger.warning(
            "Feynman FSRS-6 mastery path promotion failed for path=%s",
            path_id,
            exc_info=True,
        )
        return None, ""


def _promote_practice_entry_fsrs6(
    req: FeynmanRubricRequest,
    outcome: RubricScoreOutcome,
    combined_explanation: str,
    *,
    db_path: Path | None = None,
    learning_store: Any | None = None,
) -> FeynmanPromotionResult | None:
    """Promote a Practice/Mistake entry via existing FSRS-6 scheduler + cognitive evidence log."""
    if req.entry_id is None or int(req.entry_id) <= 0:
        return None
    p_db = _resolve_db_path(db_path)
    if p_db is None or not p_db.exists():
        return None
    entry_id = int(req.entry_id)
    now = time.time()
    rating = "easy" if outcome.score >= 95 else "good"
    user_id, workspace_id = _resolve_scope(req.workspace_id)
    request_id = f"feynman:{entry_id}:{uuid4().hex[:12]}"

    try:
        from deeptutor.learning.scheduler import ACTIVE_SCHEDULER_VERSION
        from deeptutor.services.cognition.outbox import drain_cognitive_outbox
        from deeptutor.services.cognition.practice import assert_entry_accessible, record_review
        from deeptutor.services.practice.fsrs_optimizer_local import get_active_fsrs_weights
        from deeptutor.services.practice.scheduler import schedule
        from deeptutor.services.practice.storage import initialize_practice

        active_weights = get_active_fsrs_weights(p_db)
        with open_sqlite(p_db, timeout=8.0, row_factory=sqlite3.Row) as conn:
            has_nb = conn.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='notebook_entries'"
            ).fetchone()
            if has_nb is None:
                return None
            try:
                entry_dict = assert_entry_accessible(conn, entry_id)
            except (LookupError, PermissionError):
                return FeynmanPromotionResult(
                    promoted=False,
                    eligible=True,
                    target="none",
                    scheduler_engine="fsrs-6",
                    reason="entry_unavailable",
                )
            initialize_practice(conn)
            if not conn.in_transaction:
                conn.execute("BEGIN IMMEDIATE")
            cur_row = conn.execute(
                "SELECT * FROM practice_review_state WHERE entry_id = ?",
                (entry_id,),
            ).fetchone()
            prev_state = dict(cur_row) if cur_row is not None else {}
            sched = schedule(prev_state, rating, now, weights=active_weights)
            first_wrong_at = float(
                prev_state.get("first_wrong_at")
                or entry_dict.get("created_at")
                or now
            )
            conn.execute(
                """INSERT INTO practice_review_state(
                    entry_id, is_mistake, first_wrong_at, due_at, interval_days,
                    ease, stability, difficulty, card_state, streak, lapses,
                    review_count, last_review_at, version,
                    effective_anchor_at, last_explicit_stability, consecutive_implicit_count
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 1, ?, ?, 0)
                ON CONFLICT(entry_id) DO UPDATE SET
                    is_mistake = excluded.is_mistake,
                    due_at = excluded.due_at,
                    interval_days = excluded.interval_days,
                    ease = excluded.ease,
                    stability = excluded.stability,
                    difficulty = excluded.difficulty,
                    card_state = excluded.card_state,
                    streak = excluded.streak,
                    lapses = excluded.lapses,
                    review_count = excluded.review_count,
                    last_review_at = excluded.last_review_at,
                    version = practice_review_state.version + 1,
                    effective_anchor_at = excluded.effective_anchor_at,
                    last_explicit_stability = excluded.last_explicit_stability,
                    consecutive_implicit_count = 0""",
                (
                    entry_id,
                    int(bool(prev_state.get("is_mistake", 0))),
                    first_wrong_at,
                    float(sched["due_at"]),
                    float(sched["interval_days"]),
                    float(sched.get("ease", 2.5)),
                    float(sched["stability"]),
                    float(sched["difficulty"]),
                    str(sched["card_state"]),
                    int(sched["streak"]),
                    int(sched["lapses"]),
                    int(sched["review_count"]),
                    now,
                    now,
                    float(sched["stability"]),
                ),
            )
            outcome_payload = {
                "entry_id": entry_id,
                "correct": True,
                "rating": rating,
                "score": round(outcome.score / 100.0, 4),
                "grading_tier": "rubric_verified",
                "confirmed_after_delay": True,
                "generative_recall": True,
                "source": "feynman_rubric",
                "stability": float(sched["stability"]),
                "due_at": float(sched["due_at"]),
                "interval_days": float(sched["interval_days"]),
            }
            conn.execute(
                """INSERT INTO practice_review_events(
                    request_id, entry_id, rating, answer, reviewed_at, outcome_json,
                    reviewed_at_iso, scheduler_version
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    request_id,
                    entry_id,
                    rating,
                    combined_explanation[:4000],
                    now,
                    json.dumps(outcome_payload, ensure_ascii=False),
                    _utc_second_iso(now),
                    ACTIVE_SCHEDULER_VERSION,
                ),
            )
            record_review(
                conn,
                user_id=user_id,
                workspace_id=workspace_id,
                entry=entry_dict,
                request_id=request_id,
                rating=rating,
                outcome=outcome_payload,
                now=now,
                hint_level=0,
                revealed=False,
                kind="confirmation_check",
            )
        try:
            drain_cognitive_outbox(
                p_db,
                user_id=user_id,
                workspace_id=workspace_id,
                store=learning_store,
            )
        except Exception:
            logger.debug("Optional cognitive outbox drain skipped after practice promotion", exc_info=True)
        return FeynmanPromotionResult(
            promoted=True,
            eligible=True,
            target="practice_entry",
            scheduler_engine="fsrs-6",
            reason="promoted_fsrs6",
            next_due_at=float(sched["due_at"]),
            stability_days=round(float(sched["stability"]), 4),
            mastery_level=round(outcome.score / 100.0, 4),
        )
    except Exception:
        logger.warning(
            "Feynman FSRS-6 practice promotion failed for entry_id=%s",
            entry_id,
            exc_info=True,
        )
        return None


def _promote_cognitive_kc_fsrs6(
    req: FeynmanRubricRequest,
    outcome: RubricScoreOutcome,
    *,
    db_path: Path | None = None,
    resolved_objective_id: str | None = None,
) -> FeynmanPromotionResult:
    """Promote KC mastery in the unified FSRS-6 cognitive ledger (`learner_kc_state`)."""
    p_db = _resolve_db_path(db_path)
    if p_db is None:
        return FeynmanPromotionResult(
            promoted=False,
            eligible=True,
            target="none",
            scheduler_engine="fsrs-6",
            reason="promotion_store_unavailable",
        )
    p_db.parent.mkdir(parents=True, exist_ok=True)
    user_id, workspace_id = _resolve_scope(req.workspace_id)
    now = time.time()
    fsrs_rating = 4 if outcome.score >= 95 else 3
    source_brain = _SOURCE_BRAIN_BY_ENTRY.get(req.entry_source, "practice")
    clean_label = strip_internal_kc_ids(req.concept_title) or "Feynman concept"
    raw_kc = str(req.kc_id or "").strip()
    path_id = str(req.path_id or "").strip()
    objective_id = str(resolved_objective_id or "").strip() or (raw_kc if path_id else "")
    material_id = str(req.material_id or "").strip()
    if path_id and material_id == path_id:
        material_id = ""

    try:
        from deeptutor.services.cognition.identity import follow_kc, resolve_or_mint_kc
        from deeptutor.services.cognition.schema import ensure_cognition_schema
        from deeptutor.services.cognition.store import append_cognitive_evidence
        from deeptutor.services.session.sqlite_store import SQLiteSessionStore

        # Ensure base workspace tables (`sessions`, `notebook_entries`) exist on fresh DBs
        SQLiteSessionStore(p_db)
        with open_sqlite(p_db, timeout=8.0, row_factory=sqlite3.Row) as conn:
            ensure_cognition_schema(conn)
            if not conn.in_transaction:
                conn.execute("BEGIN IMMEDIATE")
            kc = follow_kc(conn, user_id, workspace_id, raw_kc) if raw_kc else None
            if not kc:
                kc = resolve_or_mint_kc(
                    conn,
                    user_id=user_id,
                    workspace_id=workspace_id,
                    label=clean_label[:120],
                    path_id=path_id,
                    objective_id=objective_id if path_id else "",
                    origin_kind="mastery_path"
                    if source_brain == "mastery_path"
                    else ("reading" if source_brain == "reading" else "practice"),
                )
            ref_id = f"feynman:{req.entry_source}:{uuid4().hex[:12]}"
            append_cognitive_evidence(
                conn,
                user_id=user_id,
                workspace_id=workspace_id,
                event={
                    "event_id": f"ce_feynman_{uuid4().hex}",
                    "kc_id": kc,
                    "source_brain": source_brain,
                    "source_ref_id": ref_id,
                    "path_id": path_id,
                    "objective_id": objective_id if path_id else "",
                    "entry_id": req.entry_id,
                    "material_id": material_id,
                    "event_kind": "confirmation_check",
                    "is_correct": 1,
                    "score": round(outcome.score / 100.0, 4),
                    "fsrs_rating": fsrs_rating,
                    "grading_tier": "rubric_verified",
                    "hint_level": 0,
                    "answer_revealed": 0,
                    "is_generative": 1,
                    "is_closed_book": 1,
                    "evidence_weight": 1.0,
                    "observed_at": now,
                },
            )
            state_row = conn.execute(
                """SELECT fsrs_stability_days, fsrs_due_at, bkt_p_known
                   FROM learner_kc_state
                   WHERE user_id = ? AND workspace_id = ? AND kc_id = ?""",
                (user_id, workspace_id, kc),
            ).fetchone()
            stability = float(state_row["fsrs_stability_days"]) if state_row else None
            due_at = (
                float(state_row["fsrs_due_at"])
                if state_row and state_row["fsrs_due_at"] is not None
                else None
            )
            mastery = float(state_row["bkt_p_known"]) if state_row else round(outcome.score / 100.0, 4)

        return FeynmanPromotionResult(
            promoted=True,
            eligible=True,
            target="cognitive_kc",
            scheduler_engine="fsrs-6",
            reason="promoted_fsrs6",
            next_due_at=due_at,
            stability_days=round(stability, 4) if stability is not None else None,
            mastery_level=round(mastery, 4) if mastery is not None else None,
        )
    except Exception:
        logger.warning("Feynman FSRS-6 cognitive KC promotion failed", exc_info=True)
        return FeynmanPromotionResult(
            promoted=False,
            eligible=True,
            target="none",
            scheduler_engine="fsrs-6",
            reason="promotion_write_failed",
        )


def _promote_fsrs6_mastery_sync(
    req: FeynmanRubricRequest,
    outcome: RubricScoreOutcome,
    combined_explanation: str,
    *,
    db_path: Path | None = None,
    learning_store: Any | None = None,
) -> FeynmanPromotionResult:
    """Defense-in-depth FSRS-6 promotion gate — NEVER promotes unless llm_rubric and score >= 80."""
    if outcome.scoring_mode != "llm_rubric":
        return FeynmanPromotionResult(
            promoted=False,
            eligible=False,
            target="none",
            scheduler_engine="",
            reason="offline_heuristic_no_promotion",
        )
    if outcome.score < PROMOTION_SCORE_THRESHOLD:
        return FeynmanPromotionResult(
            promoted=False,
            eligible=False,
            target="none",
            scheduler_engine="",
            reason="score_below_threshold",
        )

    # When triggered from Mistake Review / Feynman Defuse with an entry_id, promote Practice FSRS-6 first.
    if req.entry_source in {"mistake_review", "feynman_defuse"} and req.entry_id is not None:
        res = _promote_practice_entry_fsrs6(
            req,
            outcome,
            combined_explanation,
            db_path=db_path,
            learning_store=learning_store,
        )
        if res is not None and res.promoted:
            if req.path_id and req.kc_id:
                _promote_mastery_path_fsrs6(
                    req,
                    outcome,
                    combined_explanation,
                    learning_store=learning_store,
                )
            return res
        if res is not None and res.reason == "entry_unavailable":
            return res

    # 1. Mastery Path promotion (LearningService + FSRSScheduler)
    if req.path_id and req.kc_id:
        res, resolved_kp_id = _promote_mastery_path_fsrs6(
            req,
            outcome,
            combined_explanation,
            learning_store=learning_store,
        )
        if res is not None and res.promoted:
            # Best-effort mirror to unified cognitive FSRS-6 ledger using the resolved local KP ID
            _promote_cognitive_kc_fsrs6(
                req,
                outcome,
                db_path=db_path,
                resolved_objective_id=resolved_kp_id,
            )
            return res

    # 2. Practice / Mistake Notebook promotion (practice_review_state + cognitive ledger)
    if req.entry_id is not None:
        res = _promote_practice_entry_fsrs6(
            req,
            outcome,
            combined_explanation,
            db_path=db_path,
            learning_store=learning_store,
        )
        if res is not None and (res.promoted or res.reason == "entry_unavailable"):
            return res

    # 3. Unified Cognitive KC FSRS-6 ledger (DrillTree / ReadingCheckpoint / Standalone)
    return _promote_cognitive_kc_fsrs6(req, outcome, db_path=db_path)


async def evaluate_feynman_rubric(
    req: FeynmanRubricRequest,
    *,
    settings_dir: Path | None = None,
    db_path: Path | None = None,
    learning_store: Any | None = None,
) -> FeynmanRubricResponse:
    """Evaluate a learner's Feynman explanation on a 0–100 rubric with strict FSRS-6 gating."""
    t0 = time.perf_counter()
    enriched_req = await asyncio.to_thread(
        _enrich_request_context,
        req,
        db_path=db_path,
        learning_store=learning_store,
    )
    locale = resolve_effective_locale(enriched_req)
    profile = await asyncio.to_thread(_load_profile_safe, settings_dir)
    familiar_domains = resolve_user_familiar_domains(profile, enriched_req.familiar_domain, locale)
    reference_card = await asyncio.to_thread(_lookup_reference_feynman_card, enriched_req.kc_id)

    combined_explanation = merge_explanations(
        enriched_req.previous_explanation,
        enriched_req.explanation,
    )

    outcome: RubricScoreOutcome
    if _is_offline_mode():
        outcome = score_feynman_offline(
            enriched_req,
            locale=locale,
            familiar_domains=familiar_domains,
            degraded_reason="offline_mode",
        )
    elif not await asyncio.to_thread(_has_configured_llm):
        outcome = score_feynman_offline(
            enriched_req,
            locale=locale,
            familiar_domains=familiar_domains,
            degraded_reason="no_llm_configured",
        )
    else:
        llm_outcome, fail_reason = await score_feynman_with_llm(
            enriched_req,
            locale=locale,
            familiar_domains=familiar_domains,
            reference_card=reference_card,
        )
        if llm_outcome is not None:
            outcome = llm_outcome
        else:
            outcome = score_feynman_offline(
                enriched_req,
                locale=locale,
                familiar_domains=familiar_domains,
                degraded_reason=fail_reason or "llm_error",
            )

    # STRICT PROMOTION GATE: ONLY when scoring_mode == "llm_rubric" AND score >= 80
    if outcome.scoring_mode == "llm_rubric" and outcome.score >= PROMOTION_SCORE_THRESHOLD:
        promotion = await asyncio.to_thread(
            _promote_fsrs6_mastery_sync,
            enriched_req,
            outcome,
            combined_explanation,
            db_path=db_path,
            learning_store=learning_store,
        )
    else:
        promotion = FeynmanPromotionResult(
            promoted=False,
            eligible=False,
            target="none",
            scheduler_engine="",
            reason=(
                "offline_heuristic_no_promotion"
                if outcome.scoring_mode != "llm_rubric"
                else "score_below_threshold"
            ),
        )

    elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 2)
    return FeynmanRubricResponse(
        score=outcome.score,
        tier=outcome.tier,
        covered_points=outcome.covered_points,
        missing_or_wrong_points=outcome.missing_or_wrong_points,
        analogy_feedback=outcome.analogy_feedback,
        followup_prompt=outcome.followup_prompt,
        scoring_mode=outcome.scoring_mode,
        promoted=promotion.promoted,
        promotion=promotion,
        locale=outcome.locale,
        attempt_number=req.attempt_number,
        latency_ms=elapsed_ms,
        degraded_reason=outcome.degraded_reason,
    )


__all__ = [
    "evaluate_feynman_rubric",
]
