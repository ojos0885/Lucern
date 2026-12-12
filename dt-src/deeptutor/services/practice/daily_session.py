"""Round 66 P0.3: Single Two-Phase Daily Learning Session Runner (`Q9`–`Q11`).

Unifies Practice due cards, Mastery Path due `ReviewTask`s, and Exam Sprint due recall
topics into ONE inline interleaved Phase-1 review queue (zero external page-hopping),
followed by an unlocked Phase-2 New Learning continuation into the next Mastery Path lesson:
- Q10: For Mastery Path / Sprint due items that carry no question stem, first reuse an
  existing `notebook_entries` card for that KC (preferring a different item than the last
  reviewed one when >= 2 exist); otherwise synthesize a source-grounded atomic recall item
  verified through `audit_card_candidate` and materialize it into `notebook_entries`.
- Q11: Interleave Phase-1 due reviews up to `daily_budget`, expose `phase2_new_lesson`
  handoff metadata, and support manual skip to Phase 2.
"""

from __future__ import annotations

from collections import deque
from datetime import datetime
import logging
from pathlib import Path
import sqlite3
import time
from typing import Any
from zoneinfo import ZoneInfo

from deeptutor.services.storage.sqlite_conn import open_sqlite

from .card_quality import audit_card_candidate
from .learner_model import _is_kp_folded_safe, resolve_canonical_kc_id
from .scheduler import load_study_target
from .storage import PracticeStore, initialize_practice

logger = logging.getLogger(__name__)


def _find_reusable_entry_for_kc(
    conn: sqlite3.Connection,
    *,
    kc_id: str,
    kc_label: str,
    mastery_path_id: str = "",
    allowed_material_ids: set[str] | None = None,
) -> int | None:
    """Return an existing non-suspended `notebook_entries.id` for this KC, preferring a
    card different from the most recently reviewed one when >= 2 candidates exist (Q10)."""
    norm_id = (kc_id or "").strip().casefold()
    norm_label = (kc_label or "").strip().casefold()
    if not norm_id and not norm_label:
        return None

    from deeptutor.multi_user.learning_access import (
        assigned_reading_material_ids,
        notebook_entry_acl_sql,
    )
    from deeptutor.services.cognition.identity import scope_keys
    from deeptutor.services.cognition.schema import ensure_cognition_schema

    ensure_cognition_schema(conn)
    user, workspace = scope_keys(None, None)
    allowed = (
        allowed_material_ids
        if allowed_material_ids is not None
        else assigned_reading_material_ids()
    )
    acl_sql, acl_params = notebook_entry_acl_sql(allowed, alias="n")
    from .learner_model import exclude_paper_fsrs_entry_sql

    paper_guard_sql = exclude_paper_fsrs_entry_sql(conn, alias="n")
    rows = conn.execute(
        # Only the notebook grant predicate varies. Material and entry IDs are bound parameters.
        f"""
        SELECT n.id, COALESCE(r.last_review_at, 0) AS last_rev
        FROM notebook_entries n
        LEFT JOIN practice_review_state r ON r.entry_id = n.id
        LEFT JOIN sessions s ON s.id = n.session_id
        WHERE COALESCE(r.suspended, 0) = 0
          AND {paper_guard_sql}
          AND (n.session_id IS NULL OR s.deleted_at IS NULL)
          AND COALESCE(n.mastery_path_id, '') IN ('', ?)
          AND (
              (? != '' AND lower(COALESCE(n.knowledge_point_id, '')) = ?)
              OR EXISTS(SELECT 1 FROM kc_aliases a WHERE a.user_id=? AND a.workspace_id=? AND a.kc_id=n.knowledge_point_id
                  AND a.alias_norm=? AND a.alias_kind IN ('label','legacy_kp_id'))
              OR EXISTS(SELECT 1 FROM kc_objective_links l WHERE l.user_id=? AND l.workspace_id=? AND l.path_id=?
                  AND lower(l.objective_id)=? AND l.kc_id=n.knowledge_point_id)
              OR (? != '' AND lower(COALESCE(n.section_title, '')) = ?)
          )
          {acl_sql}
        ORDER BY last_rev ASC, n.id ASC
        """,  # nosec B608
        (
            mastery_path_id,
            norm_id,
            norm_id,
            user,
            workspace,
            norm_id,
            user,
            workspace,
            mastery_path_id,
            norm_id,
            norm_label,
            norm_label,
            *acl_params,
        ),
    ).fetchall()
    if not rows:
        return None
    if len(rows) == 1:
        return int(rows[0]["id"])
    # `rows` is ordered `last_rev ASC`, so `rows[0]` is the LEAST recently reviewed card
    # (guaranteed different from the most recently reviewed `rows[-1]`!).
    return int(rows[0]["id"])


def _mark_entry_due_now(conn: sqlite3.Connection, entry_id: int, moment: float) -> None:
    cur = conn.execute(
        "SELECT entry_id, due_at FROM practice_review_state WHERE entry_id = ?",
        (entry_id,),
    ).fetchone()
    if cur is None:
        conn.execute(
            """
            INSERT INTO practice_review_state(
                entry_id, is_mistake, first_wrong_at, due_at, interval_days,
                ease, streak, lapses, review_count, last_review_at, version
            ) VALUES (?, 0, ?, ?, 1.0, 2.5, 0, 0, 0, NULL, 0)
            """,
            (entry_id, moment, moment - 1.0),
        )
    elif float(cur["due_at"] or 0.0) > moment:
        conn.execute(
            "UPDATE practice_review_state SET due_at = ? WHERE entry_id = ?",
            (moment - 1.0, entry_id),
        )


async def _synthesize_grounded_card_for_kc(
    *,
    kc_label: str,
    context_title: str,
    source_excerpt: str,
    language: str = "zh",
) -> dict[str, str] | None:
    """Generate 1 source-grounded atomic recall item and pass it through `audit_card_candidate`."""
    from . import closed_loop_engine as cle

    zh = language.lower().startswith("zh")
    clean_excerpt = (source_excerpt or "").strip()

    # 1. Try LLM grounded card generation when configured
    sys_p = (
        "你是严谨的间隔重复命题助手。请基于给定教材原文与知识点，生成 1 道简短、可确定性判分的主动回忆题（填空或简答核心表达式/关键词）。\n"
        "严格只输出 JSON：{\"question\":\"题干（含具体约束）\",\"correct_answer\":\"唯一精炼标准答案（≤30字或纯公式）\",\"explanation\":\"1句话原文依据\"}"
        if zh
        else "Generate ONE concise, deterministically gradable active-recall question grounded in the source excerpt.\n"
        "Return ONLY JSON: {\"question\":\"stem\",\"correct_answer\":\"short exact target\",\"explanation\":\"1-sentence rationale\"}"
    )
    usr_p = f"课程：{context_title}\n知识点：{kc_label}\n教材依据：{clean_excerpt[:1400] or kc_label}"
    llm_data = await cle._call_llm_json(sys_p, usr_p, timeout_sec=8.0, temperature=0.2) if clean_excerpt else None
    candidates: list[dict[str, str]] = []
    if isinstance(llm_data, dict):
        q = str(llm_data.get("question") or "").strip()
        a = str(llm_data.get("correct_answer") or "").strip()
        e = str(llm_data.get("explanation") or "").strip()
        if q and a:
            candidates.append({"question": q, "correct_answer": a, "explanation": e})

    # 2. Deterministic extractive cloze fallback from source excerpt
    if clean_excerpt:
        cloze = cle._build_extractive_cloze_from_text(clean_excerpt, language=language)
        if cloze is not None:
            candidates.append(
                {
                    "question": cloze["prompt"],
                    "correct_answer": cloze["expected_answer"],
                    "explanation": cloze["source_sentence"],
                }
            )

    # 3. Grounded concept-term recall fallback when excerpt is minimal
    if zh:
        candidates.append(
            {
                "question": f"在《{context_title or '当前课程'}》中，写出与下述模块核心直接对应的关键概念名称：{clean_excerpt[:80] or ('围绕「' + kc_label[:2] + '…」的核心考点')}",
                "correct_answer": kc_label[:48],
                "explanation": clean_excerpt[:200] or f"核心考点：{kc_label}。",
            }
        )
    else:
        candidates.append(
            {
                "question": f"In '{context_title or 'Current Course'}', state the exact core concept matching: {clean_excerpt[:90] or (kc_label[:3] + '...')}",
                "correct_answer": kc_label[:64],
                "explanation": clean_excerpt[:200] or f"Core concept: {kc_label}.",
            }
        )

    for cand in candidates:
        audit = audit_card_candidate(
            question=cand["question"],
            correct_answer=cand["correct_answer"],
            source_excerpt=clean_excerpt or f"{context_title} {kc_label}",
        )
        if audit["passed"]:
            return cand
    return None


def _entry_kc_and_module(row: dict[str, Any]) -> tuple[str, str]:
    entry = row.get("entry") or {}
    raw_kc = (
        str(entry.get("knowledge_point_id") or "").strip()
        or str(entry.get("section_title") or "").strip()
        or f"_singleton_{entry.get('id')}"
    )
    kc = raw_kc.casefold()
    raw_mod = str(entry.get("module_id") or "").strip()
    if not raw_mod:
        parts = raw_kc.split(".")
        if len(parts) >= 3 and parts[1].lower().startswith("m"):
            raw_mod = ".".join(parts[:2])
        else:
            raw_mod = (
                str(entry.get("mastery_path_id") or "").strip()
                or str(entry.get("material_id") or "").strip()
                or str(entry.get("session_id") or "").strip()
                or raw_kc
            )
    return kc, raw_mod.casefold()


def _interleave_entries_by_kc(rows: list[dict[str, Any]], limit: int) -> list[dict[str, Any]]:
    """Cross-module & cross-KC interleaving (>=3 KCs & >=2 modules when pool permits,
    avoiding adjacent same-KC / same-module runs while preserving intra-KC priority)."""
    if limit <= 0 or not rows:
        return []
    if len(rows) <= 1 or limit == 1:
        return rows[:limit]

    buckets: dict[tuple[str, str], deque[dict[str, Any]]] = {}
    first_pos: dict[tuple[str, str], int] = {}
    kc_remaining: dict[str, int] = {}
    distinct_kcs: set[str] = set()
    distinct_mods: set[str] = set()
    for idx, r in enumerate(rows):
        kc, mod = _entry_kc_and_module(r)
        key = (mod, kc)
        if key not in buckets:
            buckets[key] = deque()
            first_pos[key] = idx
        buckets[key].append(r)
        kc_remaining[kc] = kc_remaining.get(kc, 0) + 1
        distinct_kcs.add(kc)
        distinct_mods.add(mod)

    interleaved: list[dict[str, Any]] = []
    kc_picked: dict[str, int] = {}
    mod_picked: dict[str, int] = {}
    used_kcs: set[str] = set()
    used_mods: set[str] = set()
    prev_kc: str | None = None
    prev_mod: str | None = None
    total_target = min(limit, len(rows))
    need_mod_diversity = len(distinct_mods) >= 2 and total_target >= 2
    need_kc_diversity = len(distinct_kcs) >= 3 and total_target >= 3

    def _future_placement_health(cand_kc: str, rem_after: int, total_rem_after: int) -> tuple[int, int]:
        """Return `(no_trap, -unavoidable_adj)` after placing `cand_kc` with `rem_after` slots left."""
        if rem_after <= 0:
            return (1, 0)
        max_cand = rem_after // 2
        max_other = (rem_after + 1) // 2
        total_cap = 0
        excess_adj = 0
        all_must_fit = total_rem_after <= rem_after
        for k_name, cnt in kc_remaining.items():
            eff_cnt = cnt - 1 if k_name == cand_kc else cnt
            if eff_cnt <= 0:
                continue
            cap = max_cand if k_name == cand_kc else max_other
            total_cap += min(eff_cnt, cap)
            if all_must_fit:
                other_cnt = total_rem_after - eff_cnt
                allowed_non_adj = other_cnt if k_name == cand_kc else (other_cnt + 1)
                if eff_cnt > allowed_non_adj:
                    excess_adj += eff_cnt - allowed_non_adj
        no_trap = 1 if total_cap >= rem_after else 0
        if no_trap:
            return (1, 0)
        unavoidable_adj = excess_adj if all_must_fit else max(0, rem_after - total_cap)
        return (0, -unavoidable_adj)

    while len(interleaved) < total_target:
        candidates = [k for k, q in buckets.items() if q]
        if not candidates:
            break
        rem_after = total_target - len(interleaved) - 1
        total_rem_after = sum(kc_remaining.values()) - 1

        def _score(key: tuple[str, str]) -> tuple[int, int, int, int, int, int, int, int, int, int]:
            mod, kc = key
            diff_kc = 1 if kc != prev_kc else 0
            no_trap, neg_adj = _future_placement_health(kc, rem_after, total_rem_after)
            diff_mod = 1 if mod != prev_mod else 0
            new_mod = 1 if (need_mod_diversity and len(used_mods) < 2 and mod not in used_mods) else 0
            new_kc = 1 if (need_kc_diversity and len(used_kcs) < 3 and kc not in used_kcs) else 0
            return (
                diff_kc,
                no_trap,
                neg_adj,
                diff_mod,
                new_mod,
                new_kc,
                -kc_picked.get(kc, 0),
                -mod_picked.get(mod, 0),
                len(buckets[key]),
                -first_pos[key],
            )

        best_key = max(candidates, key=_score)
        best_mod, best_kc = best_key
        interleaved.append(buckets[best_key].popleft())
        kc_remaining[best_kc] = max(0, kc_remaining.get(best_kc, 0) - 1)
        kc_picked[best_kc] = kc_picked.get(best_kc, 0) + 1
        mod_picked[best_mod] = mod_picked.get(best_mod, 0) + 1
        used_kcs.add(best_kc)
        used_mods.add(best_mod)
        prev_kc = best_kc
        prev_mod = best_mod

    return interleaved


def find_next_phase2_lesson(
    *,
    allowed_material_ids: set[str] | frozenset[str] | None = None,
    subject_id: str = "",
    course_id: str = "",
) -> dict[str, Any] | None:
    """Locate the next eligible unmastered Mastery Path KP for Phase 2 New Learning (Q11)."""
    try:
        from deeptutor.learning import policy as learning_policy
        from deeptutor.learning.storage import LearningStore
        from deeptutor.multi_user.learning_access import (
            assigned_reading_material_ids,
            is_learning_path_allowed,
        )
        from deeptutor.services.workspace.context import workspace_url

        eff_allowed = (
            set(allowed_material_ids)
            if allowed_material_ids is not None
            else assigned_reading_material_ids()
        )
        lstore = LearningStore()
        clean_subj = str(subject_id or "").strip()
        clean_course = str(course_id or "").strip()
        if clean_subj.startswith("course:") and not clean_course:
            clean_course = clean_subj[len("course:") :].strip()
        if clean_subj or clean_course:
            progs = [
                p
                for tid in lstore.list_all()
                if tid and lstore.exists(tid) and (p := lstore.load(tid)) is not None
            ]
        else:
            progs = lstore.list_recent_active_progress(limit=30)
        for prog in progs:
            pid = prog.book_id
            if not is_learning_path_allowed(pid, eff_allowed, lstore=lstore):
                continue
            if clean_course and pid != clean_course:
                continue
            if clean_subj and not clean_subj.startswith(("course:", "material:", "category:")):
                if clean_subj != "custom":
                    if str(getattr(prog, "atlas_subject_id", "") or "").strip() != clean_subj:
                        continue
            summary = learning_policy.map_summary(prog)
            kp_lookup = {
                kp.id: kp
                for mod_obj in prog.modules
                for kp in mod_obj.knowledge_points
            }
            prog_subj = str(getattr(prog, "atlas_subject_id", "") or "").strip()
            ext_kcs = {
                kp.id
                for mod_obj in prog.modules
                for kp in mod_obj.knowledge_points
                if str(getattr(mod_obj, "id", "") or "").endswith(".m0")
                or (
                    prog_subj
                    and str(getattr(kp, "subject_id", "") or "").strip()
                    and str(getattr(kp, "subject_id", "") or "").strip() != prog_subj
                )
            }
            for mod in summary.get("modules") or []:
                mod_name = str(mod.get("name") or "")
                for kp in mod.get("knowledge_points") or []:
                    status = str(kp.get("status") or "")
                    if kp.get("mastered") or status in ("mastered", "locked"):
                        continue
                    kp_id = str(kp.get("id") or "").strip()
                    kp_name = str(kp.get("name") or "").strip()
                    kp_obj = kp_lookup.get(kp_id)
                    if kp_obj is not None and _is_kp_folded_safe(
                        prog,
                        kp_id,
                        kp_tier=getattr(kp_obj, "tier", "A"),
                        atlas_kc_id=str(getattr(kp_obj, "atlas_kc_id", "") or ""),
                        ext_kcs=ext_kcs,
                    ):
                        continue
                    if kp_id and kp_name:
                        return {
                            "path_id": pid,
                            "path_name": str(prog.name or pid),
                            "module_name": mod_name,
                            "kp_id": kp_id,
                            "kp_name": kp_name,
                            "href": workspace_url(f"/learning/mastery/{pid}"),
                        }
    except Exception as exc:  # noqa: BLE001
        logger.debug("Phase 2 next lesson lookup skipped: %s", exc)
    return None


def _select_targeted_entry_ids(
    db_path: Path,
    *,
    budget: int,
    now: float,
    allowed_material_ids: set[str] | None,
    scope_filter: Any | None,
) -> list[int]:
    """4-tier deterministic ordering for targeted drill (M8-Review §3.3):
    1) overdue (`due_at <= now`, non-unseen) sorted by R ASC
    2) mistake / weak (`is_mistake=1` or `lapses>=1` or `is_correct=0`)
    3) unseen in scope (`_IS_UNSEEN_BANK_SQL`)
    4) consolidation cards in scope sorted by R ASC
    """
    from .fsrs_optimizer_local import get_active_fsrs_weights
    from .scheduler import compute_card_retrievability
    from .storage import _DUE_AT_SQL, _IS_UNSEEN_BANK_SQL, PracticeStore

    with open_sqlite(db_path, timeout=10) as conn:
        conn.row_factory = sqlite3.Row
        initialize_practice(conn)
        scope_sql, scope_params = PracticeStore._scope(
            None,
            allowed_material_ids,
            conn=conn,
            scope_filter=scope_filter,
        )
        rows = conn.execute(
            f"""
            SELECT n.id, n.created_at, n.is_correct,
                   CASE WHEN {_IS_UNSEEN_BANK_SQL} THEN 1 ELSE 0 END AS is_unseen,
                   {_DUE_AT_SQL} AS effective_due,
                   r.interval_days, r.stability, r.difficulty, r.card_state,
                   r.last_review_at, r.effective_anchor_at, COALESCE(r.is_mistake, 0) AS is_mistake,
                   COALESCE(r.lapses, 0) AS lapses, COALESCE(r.review_count, 0) AS review_count
            FROM notebook_entries n
            LEFT JOIN sessions s ON s.id = n.session_id
            LEFT JOIN practice_review_state r ON r.entry_id = n.id
            WHERE {scope_sql}
              AND COALESCE(r.suspended, 0) = 0
            ORDER BY n.id ASC
            LIMIT 1000
            """,  # nosec B608
            scope_params,
        ).fetchall()

    weights = get_active_fsrs_weights(db_path)
    tier0: list[tuple[float, float, int]] = []
    tier1: list[tuple[int, float, int]] = []
    tier2: list[tuple[float, int]] = []
    tier3: list[tuple[float, int]] = []
    for row in rows:
        rd = dict(row)
        eid = int(rd["id"])
        is_unseen = bool(rd["is_unseen"])
        eff_due = float(rd["effective_due"] or 0.0)
        r_val = compute_card_retrievability(rd, now, weights=weights)
        if not is_unseen and eff_due <= now:
            tier0.append((r_val, eff_due, eid))
        elif int(rd["is_mistake"] or 0) == 1 or int(rd["lapses"] or 0) >= 1 or rd.get("is_correct") == 0:
            tier1.append((-int(rd["lapses"] or 0), r_val, eid))
        elif is_unseen:
            tier2.append((float(rd["created_at"] or 0.0), eid))
        else:
            tier3.append((r_val, eid))

    tier0.sort(key=lambda x: (x[0], x[1], x[2]))
    tier1.sort(key=lambda x: (x[0], x[1], x[2]))
    tier2.sort(key=lambda x: (x[0], x[1]))
    tier3.sort(key=lambda x: (x[0], x[1]))

    ordered: list[int] = []
    seen: set[int] = set()
    for grp in (
        [x[2] for x in tier0],
        [x[2] for x in tier1],
        [x[1] for x in tier2],
        [x[1] for x in tier3],
    ):
        for eid in grp:
            if eid not in seen:
                seen.add(eid)
                ordered.append(eid)
                if len(ordered) >= budget:
                    return ordered
    return ordered


async def prepare_daily_learning_session(
    store: Any,
    *,
    timezone: str = "UTC",
    limit: int | None = None,
    language: str = "zh",
    now: float | None = None,
    allow_manual_review_override: bool = False,
    manual_override: bool = False,
    mode: str = "daily",
    scope_filter: Any | None = None,
) -> dict[str, Any]:
    """Build one inline Phase-1 interleaved due queue (materializing Mastery & Sprint due items
    into `notebook_entries`) + Phase-2 New Learning continuation target."""
    moment = time.time() if now is None else float(now)
    db_path = Path(store.db_path)
    effective_override = bool(allow_manual_review_override or manual_override)
    scope_norm = scope_filter.normalized() if scope_filter is not None else None
    has_scope = bool(scope_norm is not None and not scope_norm.is_empty())
    eff_mode = "targeted" if str(mode or "").strip().lower() == "targeted" else "daily"
    subj_for_target = scope_norm.subject_id if (scope_norm and scope_norm.subject_id) else None
    target = load_study_target(timezone=timezone, now=moment, subject_id=subj_for_target)
    base_budget = int(target.get("daily_budget") or 20)
    extra_new_today = int(target.get("extra_new_today") or 0)
    budget = (
        int(limit)
        if (limit is not None and int(limit) > 0)
        else (base_budget + extra_new_today)
    )
    vacation_active = bool(target.get("vacation_active", False))
    vacation_daily_cap = int(target.get("vacation_daily_cap") or 0)
    vacation_until = target.get("vacation_until")
    needs_post_vacation_ramp = bool(target.get("needs_post_vacation_ramp", False))
    safe_dr_clamped = bool(target.get("safe_dr_clamped", False))
    if vacation_active and not effective_override and eff_mode != "targeted" and vacation_daily_cap > 0:
        budget = min(budget, vacation_daily_cap)

    from deeptutor.multi_user.learning_access import assigned_reading_material_ids

    allowed_material_ids = assigned_reading_material_ids()
    repo = PracticeStore(db_path)
    ov = repo.overview(
        timezone,
        now=moment,
        allowed_material_ids=allowed_material_ids,
        scope_filter=scope_norm,
    )
    effective_overview_only = bool(ov.get("overview_only_no_debt", False)) and eff_mode != "targeted"
    suppressed_due_count = (
        0
        if (effective_override or eff_mode == "targeted")
        else int(ov.get("suppressed_due_count") or 0)
    )

    if (
        vacation_active
        and vacation_daily_cap == 0
        and not effective_override
        and eff_mode != "targeted"
    ):
        vac_suppressed = int(ov.get("due") or 0)
        return {
            "entry_ids": [],
            "questions": [],
            "counts": {
                "practice": 0,
                "mastery": 0,
                "sprint": 0,
                "new_bank": 0,
            },
            "total_due": 0,
            "suppressed_due_count": suppressed_due_count,
            "daily_budget": base_budget,
            "overview_only_no_debt": effective_overview_only,
            "active_goal_tier": target.get("active_goal_tier"),
            "vacation_active": True,
            "vacation_start_date": target.get("vacation_start_date"),
            "vacation_until": vacation_until,
            "vacation_days": target.get("vacation_days"),
            "vacation_daily_cap": 0,
            "vacation_note": str(target.get("vacation_note") or ""),
            "vacation_suppressed_due_count": vac_suppressed,
            "needs_post_vacation_ramp": needs_post_vacation_ramp,
            "safe_dr_clamped": safe_dr_clamped,
            "phase2_new_lesson": find_next_phase2_lesson(
                allowed_material_ids=allowed_material_ids,
                subject_id=scope_norm.subject_id if scope_norm else "",
                course_id=scope_norm.course_id if scope_norm else "",
            ),
        }

    if eff_mode == "targeted":
        initial_due_ids = _select_targeted_entry_ids(
            db_path,
            budget=budget,
            now=moment,
            allowed_material_ids=allowed_material_ids,
            scope_filter=scope_norm,
        )
    else:
        initial_due_ids = repo.queue(
            timezone,
            limit=budget * 2,
            now=moment,
            due_only=True,
            allow_manual_review_override=effective_override,
            allowed_material_ids=allowed_material_ids,
            scope_filter=scope_norm,
        )

    # L0 overview-only zero-debt policy: suppress auto-scheduled review & new-card debt ONLY when
    # effective_overview_only is True (no active L1..L4 due or unseen cards), unless manually overridden.
    if effective_overview_only and not effective_override:
        return {
            "entry_ids": [],
            "questions": [],
            "counts": {
                "practice": 0,
                "mastery": 0,
                "sprint": 0,
                "new_bank": 0,
            },
            "total_due": 0,
            "suppressed_due_count": suppressed_due_count,
            "daily_budget": base_budget,
            "overview_only_no_debt": True,
            "active_goal_tier": target.get("active_goal_tier"),
            "vacation_active": vacation_active,
            "vacation_start_date": target.get("vacation_start_date"),
            "vacation_until": vacation_until,
            "vacation_days": target.get("vacation_days"),
            "vacation_daily_cap": vacation_daily_cap,
            "vacation_note": str(target.get("vacation_note") or ""),
            "vacation_suppressed_due_count": 0,
            "needs_post_vacation_ramp": needs_post_vacation_ramp,
            "safe_dr_clamped": safe_dr_clamped,
            "phase2_new_lesson": find_next_phase2_lesson(
                allowed_material_ids=allowed_material_ids,
                subject_id=scope_norm.subject_id if scope_norm else "",
                course_id=scope_norm.course_id if scope_norm else "",
            ),
        }

    covered_kcs: set[str] = set()
    covered_labels: set[str] = set()
    with open_sqlite(db_path, timeout=10) as conn:
        conn.row_factory = sqlite3.Row
        initialize_practice(conn)
        if initial_due_ids:
            ph = ",".join("?" * len(initial_due_ids))
            for r in conn.execute(
                f"SELECT knowledge_point_id, section_title FROM notebook_entries WHERE id IN ({ph})",
                initial_due_ids,
            ).fetchall():
                if r["knowledge_point_id"]:
                    covered_kcs.add(str(r["knowledge_point_id"]).strip().casefold())
                if r["section_title"]:
                    covered_labels.add(str(r["section_title"]).strip().casefold())

    practice_count = len(initial_due_ids)
    remaining_slots = max(0, budget - practice_count)
    mastery_materialized_ids: list[int] = []
    sprint_materialized_ids: list[int] = []

    # 1. Materialize due Mastery Path ReviewTasks inline (Q10)
    try:
        from deeptutor.learning.storage import LearningStore
        from deeptutor.multi_user.learning_access import (
            assigned_reading_material_ids,
            is_learning_path_allowed,
            learning_path_material_ids,
        )

        lstore = LearningStore()
        allowed_material_ids = assigned_reading_material_ids()
        for tid in lstore.list_all():
            if len(mastery_materialized_ids) >= remaining_slots:
                break
            if not tid or not lstore.exists(tid):
                continue
            if not is_learning_path_allowed(tid, allowed_material_ids, lstore=lstore):
                continue
            prog = lstore.load(tid)
            if prog is None:
                continue
            if has_scope and scope_norm is not None:
                prog_subj = str(getattr(prog, "atlas_subject_id", "") or "").strip()
                if scope_norm.subject_id:
                    if scope_norm.subject_id.startswith("course:"):
                        if scope_norm.subject_id != f"course:{tid}":
                            continue
                    elif prog_subj != scope_norm.subject_id:
                        continue
                if scope_norm.course_id and scope_norm.course_id != tid:
                    continue
            bound_mids = learning_path_material_ids(tid, lstore=lstore)
            resolved_mat_id = (
                sorted(bound_mids)[0]
                if bound_mids
                else (
                    "" if tid.startswith("topic_") else (tid[4:] if tid.startswith("mat_") else tid)
                )
            )
            topic_meta = None
            try:
                topic_meta = lstore.get_topic(tid, progress=prog)
            except Exception:  # noqa: BLE001
                topic_meta = None
            source_excerpt = ""
            if topic_meta and getattr(topic_meta, "sources", None):
                source_excerpt = "\n".join(
                    str(getattr(s, "excerpt", "") or "") for s in topic_meta.sources[:3]
                    if s.available
                    and (s.kind != "book" or allowed_material_ids is None or s.source_id in allowed_material_ids)
                ).strip()
            kp_names = {kp.id: kp.name for mod in prog.modules for kp in mod.knowledge_points}
            kp_objs = {kp.id: kp for mod in prog.modules for kp in mod.knowledge_points}
            prog_subj = str(getattr(prog, "atlas_subject_id", "") or "").strip()
            ext_kcs = {
                kp.id
                for mod in prog.modules
                for kp in mod.knowledge_points
                if str(getattr(mod, "id", "") or "").endswith(".m0")
                or (
                    prog_subj
                    and str(getattr(kp, "subject_id", "") or "").strip()
                    and str(getattr(kp, "subject_id", "") or "").strip() != prog_subj
                )
            }
            for task in prog.review_queue or []:
                if len(mastery_materialized_ids) >= remaining_slots:
                    break
                if float(getattr(task, "due_at", moment + 1)) > moment:
                    continue
                kp_id = str(getattr(task, "knowledge_point_id", "") or "").strip()
                kp_obj = kp_objs.get(kp_id)
                if _is_kp_folded_safe(
                    prog,
                    kp_id,
                    kp_tier=getattr(kp_obj, "tier", "A") if kp_obj is not None else "A",
                    atlas_kc_id=str(getattr(kp_obj, "atlas_kc_id", "") or "") if kp_obj is not None else "",
                    ext_kcs=ext_kcs,
                ):
                    continue
                kp_name = kp_names.get(kp_id, kp_id)
                if not kp_id or kp_id.casefold() in covered_kcs or kp_name.casefold() in covered_labels:
                    continue
                covered_kcs.add(kp_id.casefold())
                covered_labels.add(kp_name.casefold())

                reused_id: int | None = None
                with open_sqlite(db_path, timeout=10) as conn:
                    conn.row_factory = sqlite3.Row
                    reused_id = _find_reusable_entry_for_kc(
                        conn,
                        kc_id=kp_id,
                        kc_label=kp_name,
                        mastery_path_id=tid,
                        allowed_material_ids=allowed_material_ids,
                    )
                if reused_id is not None:
                    mastery_materialized_ids.append(reused_id)
                    continue

                card = await _synthesize_grounded_card_for_kc(
                    kc_label=kp_name,
                    context_title=str(prog.name or tid),
                    source_excerpt=source_excerpt,
                    language=language,
                )
                if card is None:
                    continue
                sess_id = f"imported_mastery_{tid[:32]}"
                await store.ensure_notebook_session(sess_id, str(prog.name or "精通地图复习"))
                qid = f"mp_due_{tid[:16]}_{kp_id[:24]}"
                await store.upsert_notebook_entries(
                    sess_id,
                    [
                        {
                            "question_id": qid,
                            "question": card["question"],
                            "question_type": "fill_blank",
                            "options": {},
                            "correct_answer": card["correct_answer"],
                            "explanation": card["explanation"],
                            "is_correct": None,
                            "mastery_path_id": tid,
                            "material_id": resolved_mat_id,
                            "knowledge_point_id": kp_id,
                            "section_title": kp_name,
                            "material_title": str(prog.name or tid),
                            "source": "mastery_path",
                        }
                    ],
                )
                created_entry = await store.find_notebook_entry(sess_id, qid)
                if created_entry:
                    eid = int(created_entry["id"])
                    with open_sqlite(db_path, timeout=10) as conn:
                        conn.row_factory = sqlite3.Row
                        initialize_practice(conn)
                        _mark_entry_due_now(conn, eid, moment)
                        conn.commit()
                    mastery_materialized_ids.append(eid)
    except Exception as exc:  # noqa: BLE001
        logger.debug("Mastery due inline materialization skipped: %s", exc)

    # 2. Exam Sprint module was removed in Stage 1; keep sprint_materialized_ids empty.

    # Combine unique ordered due IDs first, then fill remaining capacity with paced unseen bank items (Q3)
    due_ids: list[int] = []
    seen_ids: set[int] = set()
    for eid in [*initial_due_ids, *mastery_materialized_ids, *sprint_materialized_ids]:
        if eid not in seen_ids:
            seen_ids.add(eid)
            due_ids.append(eid)

    new_bank_ids: list[int] = []
    if eff_mode != "targeted" and not (vacation_active and not effective_override) and len(due_ids) < budget:
        for nid in repo.new_bank_queue(
            timezone,
            limit=budget - len(due_ids),
            now=moment,
            allowed_material_ids=allowed_material_ids,
            scope_filter=scope_norm,
        ):
            if nid not in seen_ids and (len(due_ids) + len(new_bank_ids)) < budget:
                seen_ids.add(nid)
                new_bank_ids.append(nid)

    from deeptutor.services.workspace.context import current_workspace_id

    from .modality import classify_entry_modality
    from .scheduler import enrich_state_with_fsrs
    from .fsrs_optimizer_local import get_active_fsrs_weights

    weights = get_active_fsrs_weights(db_path)
    ws_id = current_workspace_id()

    async def _hydrate(id_list: list[int]) -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = []
        for eid in id_list:
            entry = await store.get_notebook_entry(eid)
            if not entry:
                continue
            out.append(
                {
                    "entry": entry,
                    "state": repo.state(eid),
                    "content_workspace_id": ws_id,
                }
            )
        return out

    due_hydrated = await _hydrate(due_ids)
    new_hydrated = await _hydrate(new_bank_ids)
    reviewed = [r for r in due_hydrated if r["state"]["review_count"] > 0]
    first_reviews = [r for r in due_hydrated if not r["state"]["review_count"]]
    interleaved_due = _interleave_entries_by_kc(reviewed, budget)
    interleaved_due.extend(_interleave_entries_by_kc(first_reviews, budget - len(interleaved_due)))
    rem_after_due = max(0, budget - len(interleaved_due))
    interleaved_new = _interleave_entries_by_kc(new_hydrated, rem_after_due) if rem_after_due > 0 else []
    interleaved_raw = [*interleaved_due, *interleaved_new]

    prev_topic = ""
    interleaved: list[dict[str, Any]] = []
    for r in interleaved_raw:
        ent = r["entry"]
        cur_topic = (
            str(ent.get("knowledge_point_id") or "").strip()
            or str(ent.get("section_title") or "").strip()
        ).casefold()
        is_interleaved = bool(prev_topic and cur_topic and cur_topic != prev_topic)
        interleaved.append(
            {
                "entry": ent,
                "state": enrich_state_with_fsrs(r["state"], moment, interleaved=is_interleaved, weights=weights),
                "assessment_modality": classify_entry_modality(ent).modality,
                "content_workspace_id": ws_id,
            }
        )
        if cur_topic:
            prev_topic = cur_topic
    phase2 = find_next_phase2_lesson(
        allowed_material_ids=allowed_material_ids,
        subject_id=scope_norm.subject_id if scope_norm else "",
        course_id=scope_norm.course_id if scope_norm else "",
    )

    vac_suppressed = (
        max(0, int(ov.get("due") or 0) - len(interleaved_due))
        if (vacation_active and not effective_override and eff_mode != "targeted")
        else 0
    )

    return {
        "entry_ids": [int(r["entry"]["id"]) for r in interleaved],
        "questions": interleaved,
        "counts": {
            "practice": practice_count,
            "mastery": len(mastery_materialized_ids),
            "sprint": len(sprint_materialized_ids),
            "new_bank": len(interleaved_new),
        },
        "total_due": len(due_ids),
        "suppressed_due_count": suppressed_due_count,
        "daily_budget": base_budget,
        "overview_only_no_debt": effective_overview_only,
        "active_goal_tier": target.get("active_goal_tier"),
        "vacation_active": vacation_active,
        "vacation_start_date": target.get("vacation_start_date"),
        "vacation_until": vacation_until,
        "vacation_days": target.get("vacation_days"),
        "vacation_daily_cap": vacation_daily_cap,
        "vacation_note": str(target.get("vacation_note") or ""),
        "vacation_suppressed_due_count": vac_suppressed,
        "needs_post_vacation_ramp": needs_post_vacation_ramp,
        "safe_dr_clamped": safe_dr_clamped,
        "phase2_new_lesson": phase2,
    }
