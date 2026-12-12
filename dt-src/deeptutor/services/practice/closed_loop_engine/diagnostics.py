"""Blindspot radar, cognitive transitions, symbol context, KP matching, prerequisite root-cause & FIRe credit."""

from __future__ import annotations

from contextlib import closing
import json
import logging
from pathlib import Path
import re
import sqlite3
import time
from typing import Any, Literal

from deeptutor.services.storage.sqlite_conn import open_sqlite

from .llm_helpers import (
    _clean_snippet,
    _tokenize_keywords,
)
from .pedagogy import (
    _GENERIC_2CHAR_TOKENS,
    classify_learning_intent,
    ensure_closed_loop_tables,
)

logger = logging.getLogger(__name__)


def _legacy_step_fallback(tag: str, diagnosis: str) -> bool:
    """Old rows have no provenance column. Exclude the known synthesized templates on read."""
    return bool(
        re.fullmatch(r"第\d+步等价变形/边界失守|Step \d+ Non-Equivalent Transition", tag.strip())
        or "出现了非等价变形或遗漏了限制条件（标准目标为" in diagnosis
        or "introduces an invalid transition or drops a domain constraint." in diagnosis
    )


def list_active_blindspots(
    db_path: Path,
    *,
    user_text: str = "",
    material_id: str = "",
    limit: int = 5,
    allowed_material_ids: set[str] | None = None,
) -> list[dict[str, Any]]:
    """Collect active misconceptions across SQLite practice tables + Mastery ErrorRecords."""
    candidates: list[dict[str, Any]] = []
    query_tokens = _tokenize_keywords(user_text)

    from deeptutor.multi_user.learning_access import (
        assigned_reading_material_ids,
        notebook_entry_acl_sql,
    )

    eff_allowed = (
        set(allowed_material_ids)
        if allowed_material_ids is not None
        else assigned_reading_material_ids()
    )
    acl_sql, acl_params = notebook_entry_acl_sql(eff_allowed, alias="n")

    if db_path.exists():
        try:
            with open_sqlite(db_path, timeout=5) as conn:
                conn.row_factory = sqlite3.Row
                ensure_closed_loop_tables(conn)
                has_nb = conn.execute(
                    "SELECT 1 FROM sqlite_master WHERE type='table' AND name='notebook_entries'"
                ).fetchone()
                has_rs = conn.execute(
                    "SELECT 1 FROM sqlite_master WHERE type='table' AND name='practice_review_state'"
                ).fetchone()
                if has_nb and has_rs:
                    from ..learner_model import exclude_paper_fsrs_entry_sql

                    paper_guard_sql = exclude_paper_fsrs_entry_sql(conn, alias="n")
                    rows = conn.execute(
                        f"""
                        SELECT
                            n.id AS entry_id,
                            n.knowledge_point_id,
                            n.material_id,
                            n.material_title,
                            n.section_title,
                            n.question,
                            r.lapses,
                            r.is_mistake,
                            r.last_review_at,
                            (
                                SELECT tc.diagnosis_tag
                                FROM practice_transfer_challenges tc
                                WHERE tc.entry_id = n.id AND tc.diagnosis_tag != ''
                                ORDER BY tc.created_at DESC LIMIT 1
                            ) AS transfer_tag
                        FROM notebook_entries n
                        JOIN practice_review_state r ON r.entry_id = n.id
                        LEFT JOIN sessions s ON s.id = n.session_id
                        WHERE (r.is_mistake = 1 OR r.lapses >= 1)
                          AND (n.session_id IS NULL OR s.deleted_at IS NULL)
                          AND COALESCE(r.suspended, 0) = 0
                          AND {paper_guard_sql}
                          {acl_sql}
                        ORDER BY r.is_mistake DESC, r.lapses DESC, r.last_review_at DESC
                        LIMIT 24
                        """,  # nosec B608 - fixed scope SQL; values bound
                        acl_params,
                    ).fetchall()
                    kc_ids = sorted({row["knowledge_point_id"] for row in rows if row["knowledge_point_id"]})
                    kc_labels = {}
                    if kc_ids and conn.execute(
                        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='kc_registry'"
                    ).fetchone():
                        placeholders = ",".join("?" for _ in kc_ids)
                        kc_labels = {
                            row["kc_id"]: str(row["label"] or "").strip()
                            for row in conn.execute(
                                f"SELECT kc_id, label FROM kc_registry WHERE kc_id IN ({placeholders})",  # nosec B608
                                kc_ids,
                            )
                        }
                    for row in rows:
                        kc_id = str(row["knowledge_point_id"] or "").strip()
                        tag = (
                            str(row["transfer_tag"] or "").strip()
                            or kc_labels.get(kc_id)
                            or kc_id
                            or _clean_snippet(str(row["question"] or ""), 28)
                        )
                        if not tag:
                            continue
                        row_mat = str(row["material_id"] or "")
                        overlap = len(query_tokens & _tokenize_keywords(f"{tag} {row['question']}"))
                        mat_boost = 5 if (material_id and row_mat == material_id) else 0
                        score = (
                            mat_boost
                            + overlap * 3
                            + (3 if row["is_mistake"] else 0)
                            + min(5, int(row["lapses"] or 0))
                        )
                        candidates.append(
                            {
                                "tag": tag,
                                "lapses": int(row["lapses"] or 1),
                                "source": str(row["material_title"] or row["section_title"] or "错题本"),
                                "score": score,
                                "overlap": overlap,
                                "material_match": bool(mat_boost > 0),
                            }
                        )

                if has_nb:
                    from ..learner_model import exclude_paper_fsrs_entry_sql

                    step_guard_sql = exclude_paper_fsrs_entry_sql(conn, alias="n")
                    step_suspended_join = (
                        "LEFT JOIN practice_review_state r ON r.entry_id = n.id"
                        if has_rs
                        else ""
                    )
                    step_suspended_where = (
                        "AND COALESCE(r.suspended, 0) = 0" if has_rs else ""
                    )
                    step_rows = conn.execute(
                        f"""
                        SELECT sd.bug_tag, sd.broken_step_number, sd.diagnosis
                        FROM practice_step_diagnoses sd
                        LEFT JOIN notebook_entries n ON n.id = sd.entry_id
                        LEFT JOIN sessions s ON s.id = n.session_id
                        {step_suspended_join}
                        WHERE sd.bug_tag != ''
                          {step_suspended_where}
                          AND (n.id IS NULL OR ((n.session_id IS NULL OR s.deleted_at IS NULL) AND {step_guard_sql}))
                          {acl_sql}
                        ORDER BY sd.created_at DESC LIMIT 8
                        """,  # nosec B608 - fixed scope SQL; values bound
                        acl_params,
                    ).fetchall()
                elif eff_allowed is None:
                    step_rows = conn.execute(
                        """
                        SELECT bug_tag, broken_step_number, diagnosis
                        FROM practice_step_diagnoses
                        WHERE bug_tag != ''
                        ORDER BY created_at DESC LIMIT 8
                        """
                    ).fetchall()
                else:
                    step_rows = []
                for srow in step_rows:
                    btag = str(srow["bug_tag"]).strip()
                    if _legacy_step_fallback(btag, str(srow["diagnosis"])):
                        continue
                    overlap = len(query_tokens & _tokenize_keywords(f"{btag} {srow['diagnosis']}"))
                    candidates.append(
                        {
                            "tag": btag,
                            "lapses": 2,
                            "source": f"演算第{int(srow['broken_step_number'] or 1)}步排错",
                            "score": 4 + overlap * 3,
                            "overlap": overlap,
                            "material_match": False,
                        }
                    )
        except Exception as exc:  # noqa: BLE001
            logger.debug("Blindspot SQLite scan skipped: %s", exc)

    # Also merge active ErrorRecords from Mastery LearningStore
    try:
        from deeptutor.learning.storage import LearningStore
        from deeptutor.multi_user.learning_access import is_learning_path_allowed

        lstore = LearningStore()
        for tid in lstore.list_all()[:12]:
            if not tid or not lstore.exists(tid):
                continue
            if not is_learning_path_allowed(tid, eff_allowed, lstore=lstore):
                continue
            prog = lstore.load(tid)
            if prog is None:
                continue
            kp_names = {kp.id: kp.name for mod in prog.modules for kp in mod.knowledge_points}
            for err in prog.error_records:
                if err.status not in ("active", "retrying"):
                    continue
                kname = kp_names.get(err.knowledge_point_id, err.knowledge_point_id)
                if not kname:
                    continue
                overlap = len(query_tokens & _tokenize_keywords(kname))
                candidates.append(
                    {
                        "tag": kname,
                        "lapses": max(1, len(err.retry_history) + 1),
                        "source": f"精通地图·{prog.name or tid}",
                        "score": 3 + overlap * 3,
                        "overlap": overlap,
                        "material_match": False,
                    }
                )
    except Exception as exc:  # noqa: BLE001
        logger.debug("Blindspot Mastery scan skipped: %s", exc)

    dismissed_keys: set[str] = set()
    if db_path.exists():
        try:
            with open_sqlite(db_path, timeout=5) as dconn:
                ensure_closed_loop_tables(dconn)
                for (tk,) in dconn.execute("SELECT tag_key FROM practice_blindspot_dismissals"):
                    if tk:
                        dismissed_keys.add(str(tk).casefold())
        except Exception:  # noqa: BLE001
            dismissed_keys = set()

    candidates.sort(key=lambda item: item["score"], reverse=True)
    deduped: list[dict[str, Any]] = []
    seen_tags: set[str] = set()
    for item in candidates:
        norm = item["tag"].casefold()
        if norm in seen_tags or norm in dismissed_keys:
            continue
        seen_tags.add(norm)
        deduped.append(item)
        if len(deduped) >= limit:
            break
    return deduped


def list_dismissed_blindspots(db_path: Path) -> list[dict[str, Any]]:
    """Return user-dismissed blindspot tags (lossless table, leaving FSRS DSR untouched)."""
    if not db_path.exists():
        return []
    try:
        with open_sqlite(db_path, timeout=5) as conn:
            conn.row_factory = sqlite3.Row
            ensure_closed_loop_tables(conn)
            rows = conn.execute(
                "SELECT tag_key, tag, reason, dismissed_at FROM practice_blindspot_dismissals ORDER BY dismissed_at DESC"
            ).fetchall()
            return [dict(r) for r in rows]
    except Exception:  # noqa: BLE001
        return []


def dismiss_blindspot_tag(db_path: Path, tag: str, *, reason: str = "mastered") -> dict[str, Any]:
    """Mark a blindspot tag as mastered/dismissed without mutating any FSRS review state."""
    clean = " ".join((tag or "").split()).strip()[:160]
    if not clean:
        raise ValueError("blindspot tag cannot be empty")
    key = clean.casefold()
    now = time.time()
    db_path.parent.mkdir(parents=True, exist_ok=True)
    with open_sqlite(db_path, timeout=5) as conn:
        ensure_closed_loop_tables(conn)
        conn.execute(
            """
            INSERT INTO practice_blindspot_dismissals (tag_key, tag, reason, dismissed_at)
            VALUES (?, ?, ?, ?)
            ON CONFLICT(tag_key) DO UPDATE SET tag = excluded.tag, reason = excluded.reason, dismissed_at = excluded.dismissed_at
            """,
            (key, clean, (reason or "mastered")[:40], now),
        )
        conn.commit()
    return {"tag_key": key, "tag": clean, "reason": reason, "dismissed_at": now}


def restore_dismissed_blindspot_tag(db_path: Path, tag: str) -> bool:
    """Restore a previously dismissed blindspot tag back into active awareness."""
    clean = " ".join((tag or "").split()).strip()
    if not clean or not db_path.exists():
        return False
    key = clean.casefold()
    with open_sqlite(db_path, timeout=5) as conn:
        ensure_closed_loop_tables(conn)
        cur = conn.execute(
            "DELETE FROM practice_blindspot_dismissals WHERE tag_key = ?",
            (key,),
        )
        conn.commit()
        return cur.rowcount > 0


def record_verified_practice_observation(db_path, **observation):
    """One scoped evidence event drives both KC state and temporal memory."""
    from deeptutor.services.memory.recording import is_memory_recording_paused

    if is_memory_recording_paused():
        return []
    from deeptutor.services.cognition.objectives import record_practice_observation

    return record_practice_observation(db_path, **observation)


def record_practice_cognitive_transition(
    *,
    concept_label: str,
    epistemic_state: Literal["misconception", "fragile", "mastered"],
    summary: str,
    surface: str = "quiz",
    evidence_ref: str = "",
    concept_key: str | None = None,
) -> dict[str, Any] | None:
    """Legacy narrative observations have no independent verification."""
    from deeptutor.services.memory.recording import is_memory_recording_paused

    if is_memory_recording_paused():
        return None
    if evidence_ref.startswith(("micro_check:", "transfer:", "step_diag:")):
        # The event writer already projects these sources. A second free-text
        # edge could neither be revoked with the event nor prove its material.
        return {"skipped": True, "source": "cognitive_evidence_log", "evidence_ref": evidence_ref}
    label = " ".join(str(concept_label or "").split()).strip()
    if not label:
        return None
    try:
        from deeptutor.services.memory.temporal_cognition import record_cognitive_state

        return record_cognitive_state(
            concept_label=label[:120],
            epistemic_state="fragile" if epistemic_state == "fragile" else "provisional",
            summary=summary,
            surface=surface,
            concept_key=concept_key,
            evidence_ref=evidence_ref,
        )
    except Exception as exc:  # noqa: BLE001
        logger.debug("Temporal cognition transition skipped: %s", exc)
        return None


def load_page_symbol_definitions(
    material_id: str,
    locator: int = 1,
    excerpt: str = "",
    *,
    limit: int = 6,
) -> list[dict[str, Any]]:
    """Load ScholarPhi cross-page symbol definitions relevant to the open page."""
    mid = (material_id or "").strip()
    if not mid:
        return []
    try:
        from deeptutor.multi_user.learning_access import assert_learning_material
        from deeptutor.reading.store import ReadingStore
        from deeptutor.reading.symbol_glossary import get_symbol_glossary

        assert_learning_material(mid)
        rstore = ReadingStore()
        payload = get_symbol_glossary(rstore, mid, force_rebuild=False)
        entries = payload.get("entries") or []
    except Exception:  # noqa: BLE001
        return []

    target_loc = max(1, int(locator or 1))
    excerpt_norm = (excerpt or "").casefold()
    matched: list[tuple[int, dict[str, Any]]] = []
    for entry in entries:
        if not isinstance(entry, dict):
            continue
        symbol = str(entry.get("symbol") or "").strip()
        definition = str(entry.get("definition") or "").strip()
        if not symbol or not definition:
            continue
        first_loc = int(entry.get("first_locator") or 1)
        occurrences = [int(x) for x in (entry.get("occurrences") or []) if isinstance(x, int)]
        appears_on_page = target_loc in occurrences or target_loc == first_loc
        in_excerpt = bool(excerpt_norm and len(symbol) >= 1 and symbol.casefold() in excerpt_norm)
        if not appears_on_page and not in_excerpt:
            continue
        # Prioritize cross-page symbols defined earlier (highest cognitive-load savings!)
        priority = 0
        if first_loc < target_loc and (appears_on_page or in_excerpt):
            priority += 4
        if entry.get("kind") == "symbol":
            priority += 2
        if appears_on_page:
            priority += 2
        from deeptutor.utils.latex.text_safe import truncate_math_safe

        matched.append(
            (
                priority,
                {
                    "symbol": symbol,
                    "kind": str(entry.get("kind") or "symbol"),
                    "definition": truncate_math_safe(definition, 220),
                    "first_locator": first_loc,
                    "cross_page": first_loc != target_loc,
                },
            )
        )
    matched.sort(key=lambda pair: (-pair[0], pair[1]["first_locator"], pair[1]["symbol"]))
    return [item for _, item in matched[:limit]]


def build_reading_symbol_context(
    material_id: str,
    locator: int = 1,
    *,
    language: str = "zh",
    limit: int = 6,
) -> str:
    """Compact ScholarPhi cross-page symbol grounding block for TurnExecutor."""
    syms = load_page_symbol_definitions(material_id, locator, limit=limit)
    if not syms:
        return ""
    zh = language.lower().startswith("zh")
    if zh:
        lines = [
            f"- `{s['symbol']}`：{s['definition']}（首次定义：第 {s['first_locator']} 页）"
            for s in syms
        ]
        return (
            "【本页涉及的跨页符号与核心定义速注（ScholarPhi 自动溯源）】\n"
            + "\n".join(lines)
            + "\n指令：回答时请严格沿用教材原定义的符号含义，切勿混淆同名符号。"
        )
    lines = [
        f"- `{s['symbol']}`: {s['definition']} (first defined p.{s['first_locator']})"
        for s in syms
    ]
    return (
        "[Active Page Symbol & Definition Grounding (ScholarPhi)]\n"
        + "\n".join(lines)
        + "\nInstruction: Stay strictly consistent with the textbook's symbol definitions above."
    )


def _match_entry_to_mastery_kp(
    entry: dict[str, Any],
    *,
    exact_only: bool = False,
    allowed_material_ids: set[str] | frozenset[str] | None = None,
) -> tuple[Any | None, Any | None]:
    """Locate the matching `(LearningProgress, KnowledgePoint)` for a practice entry.

    When `exact_only=True` (required for FIRe implicit credit propagation), ONLY
    strict `knowledge_point_id == kp.id` exact matches are accepted — never fuzzy
    text or substring matching.
    """
    tag_norm = str(entry.get("knowledge_point_id") or "").strip().casefold()
    if exact_only:
        if not tag_norm:
            return None, None
        try:
            from deeptutor.learning.storage import LearningStore
            from deeptutor.multi_user.learning_access import is_learning_path_allowed

            lstore = LearningStore()
            for tid in lstore.list_all()[:25]:
                if not tid or not lstore.exists(tid):
                    continue
                if not is_learning_path_allowed(tid, allowed_material_ids, lstore=lstore):
                    continue
                prog = lstore.load(tid)
                if prog is None:
                    continue
                for mod in prog.modules:
                    for kp in mod.knowledge_points:
                        if kp.id.strip().casefold() == tag_norm:
                            return prog, kp
            return None, None
        except Exception:  # noqa: BLE001
            return None, None

    probe_text = " ".join(
        str(entry.get(k) or "").strip()
        for k in ("knowledge_point_id", "section_title", "question")
    )
    probe_tokens = _tokenize_keywords(probe_text) - _GENERIC_2CHAR_TOKENS
    if not tag_norm and not probe_tokens:
        return None, None
    try:
        from deeptutor.learning.storage import LearningStore
        from deeptutor.multi_user.learning_access import is_learning_path_allowed

        lstore = LearningStore()
        best_score = 0
        best_pair: tuple[Any | None, Any | None] = (None, None)
        for tid in lstore.list_all()[:15]:
            if not tid or not lstore.exists(tid):
                continue
            if not is_learning_path_allowed(tid, allowed_material_ids, lstore=lstore):
                continue
            prog = lstore.load(tid)
            if prog is None:
                continue
            for mod in prog.modules:
                for kp in mod.knowledge_points:
                    kp_id_norm = kp.id.strip().casefold()
                    kp_norm = kp.name.strip().casefold()
                    kp_tokens = _tokenize_keywords(kp.name) - _GENERIC_2CHAR_TOKENS
                    score = 0
                    if tag_norm and tag_norm == kp_id_norm:
                        score = 10
                    elif (
                        tag_norm
                        and tag_norm not in _GENERIC_2CHAR_TOKENS
                        and len(tag_norm) >= 3
                        and len(kp_norm) >= 3
                        and (tag_norm in kp_norm or kp_norm in tag_norm)
                    ):
                        score = 7
                    else:
                        overlap = len(kp_tokens & probe_tokens)
                        if len(kp_tokens) >= 2 and overlap >= 2:
                            score = 4 + overlap
                    if score > best_score:
                        best_score = score
                        best_pair = (prog, kp)
        return best_pair
    except Exception:  # noqa: BLE001
        return None, None


def find_prerequisite_root_cause(
    db_path: Path,
    *,
    entry: dict[str, Any],
    language: str = "zh",
) -> dict[str, Any] | None:
    """Round 64 P1.2: Backtrack upstream prerequisite DAG to locate root-cause gaps."""
    lapses = 0
    try:
        with open_sqlite(db_path, timeout=5) as conn:
            row = conn.execute(
                "SELECT lapses FROM practice_review_state WHERE entry_id = ?",
                (int(entry["id"]),),
            ).fetchone()
            if row:
                lapses = int(row[0] or 0)
    except Exception:
        lapses = 0

    prog, kp = _match_entry_to_mastery_kp(entry)
    if prog is None or kp is None:
        return None

    prereq_ids = list(getattr(kp, "prerequisite_ids", []) or [])
    if not prereq_ids:
        return None

    kp_by_id = {
        node.id: node
        for mod in prog.modules
        for node in mod.knowledge_points
    }
    weak_candidates: list[tuple[float, Any]] = []
    for pid in prereq_ids:
        pre_kp = kp_by_id.get(pid)
        if pre_kp is None:
            continue
        mastery_val = float(prog.mastery_levels.get(pid, 0.0) or 0.0)
        # Prioritize unmastered prerequisites (< 0.75); always surface on repeat lapses (>= 2).
        if mastery_val < 0.75 or lapses >= 2:
            weak_candidates.append((mastery_val, pre_kp))

    if not weak_candidates:
        return None
    weak_candidates.sort(key=lambda pair: pair[0])
    weakest_score, weakest_kp = weak_candidates[0]
    zh = language.lower().startswith("zh")
    causal_bridge = (
        f"你在「{kp.name}」已累计卡壳 {max(1, lapses)} 次，先修依赖图显示其底层前置「{weakest_kp.name}」掌握度仅 {int(round(weakest_score * 100))}%——建议先用 2 分钟补牢前置再攻本题。"
        if zh
        else f"Repeated misses on '{kp.name}' ({max(1, lapses)}x) trace upstream to prerequisite '{weakest_kp.name}' ({int(round(weakest_score * 100))}% mastery) — patch this foundation first."
    )
    quick_drill_prompt = (
        f"请帮我用 2 分钟彻底补牢先修概念「{weakest_kp.name}」，并讲清它如何支撑「{kp.name}」的关键推导步骤，然后出一道基础校验小题。"
        if zh
        else f"Patch my prerequisite gap in '{weakest_kp.name}' in 2 minutes, explain how it unlocks '{kp.name}', and give me one quick check."
    )
    return {
        "path_id": str(prog.book_id),
        "current_kp_id": str(kp.id),
        "current_kp_name": str(kp.name),
        "prereq_kp_id": str(weakest_kp.id),
        "prereq_kp_name": str(weakest_kp.name),
        "prereq_mastery": round(weakest_score, 3),
        "lapses": lapses,
        "causal_bridge": causal_bridge,
        "quick_drill_prompt": quick_drill_prompt,
    }


def _collect_two_hop_fire_targets(
    conn: sqlite3.Connection,
    *,
    user: str,
    workspace: str,
    src_kc_raw: str,
) -> dict[str, dict[str, Any]]:
    """Expand up to 2-hop reverse prerequisite DAG with diamond cap W_eff <= 0.60."""
    src_norm = str(src_kc_raw or "").strip().casefold()
    if not src_norm:
        return {}

    def _edge_parents(dst_id: str) -> list[tuple[str, float, str, str]]:
        rows = conn.execute(
            """
            SELECT e.src_kc_id, e.weight, COALESCE(l.objective_id, e.src_kc_id), k.display_name
            FROM kc_graph_edges e
            JOIN cognitive_kcs k ON k.kc_id = e.src_kc_id
            LEFT JOIN kc_objective_links l ON l.user_id = e.user_id AND l.workspace_id = e.workspace_id
                AND l.kc_id = e.src_kc_id AND l.path_id = e.source_path_id
            WHERE e.user_id = ? AND e.workspace_id = ? AND e.dst_kc_id = ?
              AND e.edge_type = 'prerequisite_of' AND e.deleted_at IS NULL
            """,
            (user, workspace, dst_id),
        ).fetchall()
        out: list[tuple[str, float, str, str]] = []
        for r in rows:
            pid = str(r[0] or "").strip().casefold()
            if not pid or pid == dst_id:
                continue
            alpha = min(1.0, max(0.0, float(r[1] if r[1] is not None else 1.0)))
            out.append((pid, alpha, str(r[2] or pid), str(r[3] or pid)))
        return out

    targets: dict[str, dict[str, Any]] = {}
    hop1_parents = _edge_parents(src_norm)
    for p1, a1, pid1, lbl1 in hop1_parents:
        entry1 = targets.setdefault(
            p1,
            {"w_sum": 0.0, "min_hop": 1, "matched_pid": pid1, "label": lbl1},
        )
        entry1["w_sum"] += 0.40 * a1
        entry1["min_hop"] = min(entry1["min_hop"], 1)

        hop2_parents = _edge_parents(p1)
        for p2, a2, pid2, lbl2 in hop2_parents:
            if p2 == src_norm or p2 == p1:
                continue
            entry2 = targets.setdefault(
                p2,
                {"w_sum": 0.0, "min_hop": 2, "matched_pid": pid2, "label": lbl2},
            )
            entry2["w_sum"] += 0.15 * a1 * a2
            entry2["min_hop"] = min(entry2["min_hop"], 2)

    for info in targets.values():
        info["w_eff"] = round(min(0.60, float(info["w_sum"])), 6)
    return {k: v for k, v in targets.items() if v["w_eff"] > 0.0}


def propagate_fire_implicit_credit(
    conn: sqlite3.Connection,
    *,
    entry: dict[str, Any],
    request_id: str,
    now: float,
    gamma: float = 0.40,
    allowed_material_ids: set[str] | frozenset[str] | None = None,
) -> list[str]:
    """M8-STEM FIRe (Fractional Implicit Repetition) x FSRS-6 downward credit propagation.

    Hardened invariants:
    - Enforces ``enforce_paper_fsrs_guard(material_id, source="fire_implicit")`` (no db_path arg)
      AND ``overview_only_no_debt`` / ``overview_only_material_ids`` on BOTH source and target.
    - 2-hop reverse prerequisite DAG (w1=0.40, w2=0.15, diamond cap W_eff <= 0.60).
    - 4 zombie-stability guards + fractional virtual anchor + deep-overdue & pre-exam caps.
    - Exact KC id match (``.strip().casefold()``); NEVER mutates ``last_review_at`` or ``interval_days``.
    """
    from deeptutor.learning.scheduler import compute_fire_fsrs_update
    from deeptutor.reading.paper_guard import enforce_paper_fsrs_guard
    from deeptutor.services.cognition.identity import scope_keys
    from deeptutor.services.cognition.practice import scoped_event_id
    from deeptutor.services.cognition.store import _weights, append_cognitive_evidence

    from ..scheduler import (
        DAY,
        _norm_to_d10,
        _resolve_difficulty_norm,
        _resolve_stability,
        load_study_target,
    )
    from ..storage import _ensure_review_state_columns, ensure_implicit_credit_schema

    _ = gamma  # 2-hop weights (0.40 / 0.15, capped 0.60) govern propagation deterministically.
    src_material_id = str(entry.get("material_id") or "").strip()
    if src_material_id:
        if not enforce_paper_fsrs_guard(src_material_id, source="fire_implicit").allowed:
            return []
        src_target = load_study_target(now=now, material_id=src_material_id)
        if bool(src_target.get("overview_only_no_debt")) or src_material_id in set(
            src_target.get("overview_only_material_ids") or ()
        ):
            return []

    user, workspace = scope_keys(None, None)
    raw = str(entry.get("knowledge_point_id") or "").strip().casefold()
    prereq_targets = _collect_two_hop_fire_targets(
        conn, user=user, workspace=workspace, src_kc_raw=raw
    )
    if not prereq_targets:
        return []

    _ensure_review_state_columns(conn)
    ensure_implicit_credit_schema(conn)

    from deeptutor.multi_user.learning_access import (
        assigned_reading_material_ids,
        notebook_entry_acl_sql,
        notebook_entry_material_sql,
    )

    allowed = (
        allowed_material_ids
        if allowed_material_ids is not None
        else assigned_reading_material_ids()
    )
    acl_sql, acl_params = notebook_entry_acl_sql(allowed, alias="n")
    weights = _weights(conn)
    rows = conn.execute(
        # The material expression uses a fixed alias and the grant predicate binds IDs.
        f"""
        SELECT n.id, n.knowledge_point_id, ({notebook_entry_material_sql()}) AS material_id,
               r.stability, r.difficulty, r.interval_days, r.due_at,
               r.last_review_at, r.review_count, r.is_mistake, r.version,
               r.effective_anchor_at, r.last_explicit_stability, r.consecutive_implicit_count
        FROM notebook_entries n
        JOIN practice_review_state r ON r.entry_id = n.id
        LEFT JOIN sessions session ON session.id=n.session_id
        WHERE n.id != ? AND r.is_mistake = 0 AND r.review_count >= 1
          AND COALESCE(r.suspended, 0) = 0 AND COALESCE(n.suppress_fsrs, 0) = 0
          AND (n.session_id IS NULL OR session.deleted_at IS NULL)
        {acl_sql}
        """,  # nosec B608
        (int(entry["id"]), *acl_params),
    ).fetchall()

    credited_labels: list[str] = []
    source_id = int(entry["id"])
    day_cutoff = float(now) - DAY
    global_target = load_study_target(now=now)
    overview_ids = set(global_target.get("overview_only_material_ids") or ())

    for row in rows:
        kp_col = str(row["knowledge_point_id"] or "").strip().casefold()
        if not kp_col or kp_col not in prereq_targets:
            continue
        tinfo = prereq_targets[kp_col]
        matched_pid = str(tinfo["matched_pid"])
        matched_label = str(tinfo["label"])
        w_eff = float(tinfo["w_eff"])
        hop_depth = int(tinfo["min_hop"])
        target_id = int(row["id"])
        tgt_material_id = str(row["material_id"] or "").strip()

        # Target material zero-FSRS guard (paper & overview_only_no_debt)
        if tgt_material_id:
            if not enforce_paper_fsrs_guard(tgt_material_id, source="fire_implicit").allowed:
                continue
            if tgt_material_id in overview_ids:
                continue
            tgt_target = load_study_target(now=now, material_id=tgt_material_id)
            if bool(tgt_target.get("overview_only_no_debt")):
                continue
        else:
            tgt_target = global_target

        # Respect local per-KC A/B experiment arm for FIRe credit (`auto` defaults to treatment)
        try:
            from ..experiments import is_treatment_active

            if not is_treatment_active("exp_fire_credit", matched_pid):
                continue
        except Exception as exc:  # noqa: BLE001
            logger.debug("diagnostics:fire experiment check skipped: %s", exc)

        # Daily cooldown & cumulative 24h weight cap <= 0.75
        recent_row = conn.execute(
            """
            SELECT MAX(credited_at), COALESCE(SUM(gamma), 0.0)
            FROM practice_implicit_credit_events
            WHERE target_entry_id = ? AND credited_at >= ?
              AND revoked_at IS NULL
            """,
            (target_id, day_cutoff),
        ).fetchone()
        last_fire_ts = float(recent_row[0]) if recent_row and recent_row[0] is not None else None
        recent_w_sum = float(recent_row[1] or 0.0) if recent_row else 0.0

        row_dict = dict(row)
        cur_stability = _resolve_stability(row_dict)
        d10 = _norm_to_d10(_resolve_difficulty_norm(row_dict))
        cur_due = float(row["due_at"] or now)
        prev_eff_anchor = row["effective_anchor_at"]
        prev_imp_count = int(row["consecutive_implicit_count"] or 0)
        last_exp_s = row["last_explicit_stability"]

        res = compute_fire_fsrs_update(
            stability_days=cur_stability,
            difficulty_d10=d10,
            last_review_at=row["last_review_at"],
            effective_anchor_at=prev_eff_anchor,
            old_due_at=cur_due,
            last_explicit_stability=last_exp_s,
            consecutive_implicit_count=prev_imp_count,
            last_fire_credit_at=last_fire_ts,
            w_eff=w_eff,
            now=float(now),
            desired_retention=float(tgt_target.get("desired_retention") or 0.90),
            weights=weights,
            seconds_per_unit=DAY,
            days_to_exam=tgt_target.get("days_to_exam"),
            recent_24h_weight_sum=recent_w_sum,
        )
        if not res["applied"]:
            continue

        new_due = float(res["new_due"])
        new_s = float(res["s_new"])
        new_eff_anchor = float(res["t_eff"])
        new_imp_count = int(res["new_implicit_count"])
        new_version = int(row["version"] or 0) + 1

        conn.execute(
            """
            UPDATE practice_review_state
            SET due_at = ?,
                effective_anchor_at = ?,
                stability = ?,
                consecutive_implicit_count = ?,
                version = ?
            WHERE entry_id = ?
            """,
            (new_due, new_eff_anchor, new_s, new_imp_count, new_version, target_id),
        )
        conn.execute(
            """
            INSERT INTO practice_implicit_credit_events(
                source_entry_id, target_entry_id, prereq_kp_id, gamma,
                prev_due_at, new_due_at, credited_at, source_request_id, target_version,
                hop_depth, prev_effective_anchor_at, new_effective_anchor_at,
                prev_stability, new_stability, prev_implicit_count, new_implicit_count
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                source_id,
                target_id,
                matched_pid,
                w_eff,
                cur_due,
                new_due,
                float(now),
                request_id,
                new_version,
                hop_depth,
                prev_eff_anchor,
                new_eff_anchor,
                cur_stability,
                new_s,
                prev_imp_count,
                new_imp_count,
            ),
        )
        append_cognitive_evidence(
            conn,
            user_id=user,
            workspace_id=workspace,
            event={
                "event_id": scoped_event_id(user, workspace, "fire", (request_id, target_id)),
                "kc_id": kp_col,
                "source_brain": "fire_implicit",
                "source_ref_id": request_id,
                "entry_id": target_id,
                "event_kind": "fire_credit",
                "material_id": tgt_material_id,
                "evidence_weight": w_eff,
                "observed_at": float(now),
            },
        )
        if matched_label not in credited_labels:
            credited_labels.append(matched_label)
    return credited_labels[:4]


def _build_remediation_math_lab(
    *,
    question: str,
    trap_hit: str,
    llm_math_lab: Any = None,
) -> dict[str, Any] | None:
    """Validate an InteractiveMathLab payload (from LLM or deterministic STEM counterexample)."""
    from deeptutor.visualizers.builtin import _interactive_math_validator

    if isinstance(llm_math_lab, dict):
        ok, clean, _ = _interactive_math_validator(json.dumps(llm_math_lab, ensure_ascii=False))
        if ok and isinstance(clean, dict):
            return clean

    combined = f"{question} {trap_hit}".casefold()
    preset: dict[str, Any] | None = None
    if any(k in combined for k in ("积分", "integral", "∫", "原函数", "面积")):
        preset = {
            "view": {"x_min": -3.0, "x_max": 4.0, "y_min": -2.0, "y_max": 6.0},
            "params": [{"name": "a", "label": "系数 a", "min": 0.5, "max": 2.5, "step": 0.1, "initial": 1.0}],
            "functions": [{"expr": "a*x^2 + 0.5", "label": "f(x) = a·x² + 0.5", "color": "cobalt"}],
            "integral": {"enabled": True, "func_index": 0, "from": 0.0, "to": 2.0},
        }
    elif any(k in combined for k in ("导数", "切线", "极值", "驻点", "单调", "中值", "derivative", "tangent", "slope", "f'(")):
        preset = {
            "view": {"x_min": -4.0, "x_max": 4.0, "y_min": -4.0, "y_max": 5.0},
            "params": [{"name": "k", "label": "扰动 k", "min": -2.0, "max": 2.0, "step": 0.1, "initial": 0.5}],
            "functions": [{"expr": "0.35*x^3 - 1.5*x + k", "label": "f(x) = 0.35x³ - 1.5x + k", "color": "cobalt"}],
            "tangent": {"enabled": True, "func_index": 0, "initial_x": 1.0},
        }
    elif any(k in combined for k in ("极限", "连续", "间断", "limit", "sin(x)/x", "lim")):
        preset = {
            "view": {"x_min": -6.0, "x_max": 6.0, "y_min": -1.5, "y_max": 2.0},
            "params": [{"name": "w", "label": "频率 w", "min": 0.5, "max": 3.0, "step": 0.1, "initial": 1.0}],
            "functions": [{"expr": "sin(w*x)/x", "label": "f(x) = sin(wx)/x", "color": "teal"}],
            "tangent": {"enabled": True, "func_index": 0, "initial_x": 0.4},
        }
    if preset is None:
        return None
    ok, clean, _ = _interactive_math_validator(json.dumps(preset, ensure_ascii=False))
    return clean if (ok and isinstance(clean, dict)) else None


def _build_extractive_cloze_from_text(
    source_text: str,
    *,
    language: str = "zh",
) -> dict[str, Any] | None:
    """Round 64 P2.2 + Round 69 P0.3 (F2): Atomic span-safe extractive cloze generator.

    Tokenizes `$...$` / `$$...$$` / `` `...` `` / `**...**` spans left-to-right BEFORE selecting
    a blank target so single-char variables (`$X$`, `$Y$`, `$A$`) can NEVER cause cross-delimiter
    slicing (`$X ____ Y$`) or orphan `**` markdown markers.
    """
    from deeptutor.utils.latex.text_safe import (
        has_broken_latex_env_or_braces,
        split_sentences_math_safe,
    )

    from ..card_quality import has_unbalanced_math_or_markdown, tokenize_atomic_markdown_math_spans

    raw = (source_text or "").strip()
    if len(raw) < 16:
        return None
    sentences = [
        re.sub(r"\s+", " ", seg).strip()
        for seg in split_sentences_math_safe(raw, min_len=14, split_pattern=r"[\n。！？!?]+")
        if 14 <= len(seg.strip()) <= 320
        and not re.match(r"^-{2,}\s*(?:Page|Section)\b", seg.strip(), re.I)
        and not has_unbalanced_math_or_markdown(seg.strip())
        and not has_broken_latex_env_or_braces(seg.strip())
    ]
    if not sentences:
        return None

    # Prefer sentences with math expressions or explicit definition/causal markers
    def _score_sentence(s: str) -> int:
        score = 0
        if "$" in s or "=" in s or "∫" in s or "∑" in s:
            score += 5
        if any(tok in s for tok in ("必须", "当且仅当", "成立", "定义", "等于", "定理", "条件", "if and only if", "theorem", "defined as", "must")):
            score += 4
        if 20 <= len(s) <= 110:
            score += 2
        return score

    zh = language.lower().startswith("zh")
    for best_sent in sorted(sentences, key=_score_sentence, reverse=True)[:5]:
        spans = tokenize_atomic_markdown_math_spans(best_sent)
        masked = ""
        clean_expected = ""

        # 1. Substantive atomic math span (never a lone single-letter variable like `$X$` or `$A$`!)
        math_candidates: list[tuple[int, str, str]] = []
        for idx, (kind, val) in enumerate(spans):
            if kind != "math":
                continue
            inner = val.strip("$").strip()
            if 3 <= len(inner) <= 48 and (len(inner) >= 4 or any(op in inner for op in ("=", "\\", "/", "^", "+", "-"))):
                math_candidates.append((idx, val, inner))
        if math_candidates:
            pick_idx, _, inner = max(math_candidates, key=lambda t: len(t[2]))
            rebuilt = [
                (" ____ " if i == pick_idx else val)
                for i, (_, val) in enumerate(spans)
            ]
            masked = re.sub(r"\s{2,}", " ", "".join(rebuilt)).strip()
            clean_expected = inner

        # 2. Atomic bold technical term (`**条件概率**`) without math inside
        if not masked:
            bold_candidates: list[tuple[int, str]] = []
            for idx, (kind, val) in enumerate(spans):
                if kind == "bold":
                    inner = val[2:-2].strip()
                    if 2 <= len(inner) <= 22 and "$" not in inner and inner not in _GENERIC_2CHAR_TOKENS:
                        bold_candidates.append((idx, inner))
            if bold_candidates:
                pick_idx, inner = max(bold_candidates, key=lambda t: len(t[1]))
                rebuilt = [
                    (" ____ " if i == pick_idx else val)
                    for i, (_, val) in enumerate(spans)
                ]
                masked = re.sub(r"\s{2,}", " ", "".join(rebuilt)).strip()
                clean_expected = inner

        # 3. Plain-text span ONLY (never touches `$X$`, `` `code` ``, or `**bold**` spans!)
        if not masked:
            text_candidates: list[tuple[int, str]] = []
            for idx, (kind, val) in enumerate(spans):
                if kind != "text":
                    continue
                quoted = re.search(r"[「『“\"]([^」』”\"]{2,24})[」』”\"]", val)
                if quoted:
                    text_candidates.append((idx, quoted.group(1).strip()))
                    continue
                cjk_runs = [r for r in re.findall(r"[\u4e00-\u9fff]{3,10}", val) if r not in _GENERIC_2CHAR_TOKENS]
                if cjk_runs:
                    text_candidates.append((idx, max(cjk_runs, key=len)))
                    continue
                latin_runs = re.findall(r"[A-Za-z][A-Za-z0-9_+-]{3,20}", val)
                if latin_runs:
                    text_candidates.append((idx, max(latin_runs, key=len)))
            if text_candidates:
                pick_idx, term = max(text_candidates, key=lambda t: len(t[1]))
                rebuilt = [
                    (val.replace(term, " ____ ", 1) if i == pick_idx else val)
                    for i, (_, val) in enumerate(spans)
                ]
                masked = re.sub(r"\s{2,}", " ", "".join(rebuilt)).strip()
                clean_expected = term

        if (
            masked
            and clean_expected
            and not has_unbalanced_math_or_markdown(masked)
            and not has_unbalanced_math_or_markdown(clean_expected)
        ):
            return {
                "prompt": (
                    f"【离线原文挖空核验】补全原文关键表述：{masked}"
                    if zh
                    else f"[Offline Extractive Cloze] Complete the key concept from the source: {masked}"
                ),
                "expected_answer": clean_expected,
                "source_sentence": best_sent,
                "hint": (
                    "填入缺失的关键公式或核心术语"
                    if zh
                    else "Enter the missing formula or key term"
                ),
            }
    return None


_CONCEPT_PREFIX_STRIP_RE = re.compile(
    r"^(?:请问|请|帮我|你能|能帮我|能否)?\s*"
    r"(?:直观理解|怎么理解|如何理解|讲讲|介绍一下|解释一下|什么是|何为|何谓|"
    r"what\s+is\s+(?:the\s+|a\s+|an\s+)?|what\s+are\s+|explain\s+(?:the\s+)?|define\s+|meaning\s+of\s+)",
    re.I,
)
_CONCEPT_SUFFIX_STRIP_RE = re.compile(
    r"(?:怎么理解|如何理解|是什么(?:意思)?|的定义|的概念|的含义|的本质|的原理|吗|呢|呀|[?？!！。，,\s])+$",
    re.I,
)


def extract_core_concept_target(user_text: str) -> str:
    """Extract clean core concept phrase from a learner's conceptual query (e.g. '什么是条件概率？' -> '条件概率')."""
    raw = " ".join((user_text or "").strip().split())
    if not raw or len(raw) > 120:
        return ""
    if classify_learning_intent(raw) != "concept_explain":
        return ""
    core = _CONCEPT_PREFIX_STRIP_RE.sub("", raw).strip()
    core = _CONCEPT_SUFFIX_STRIP_RE.sub("", core).strip(" \"'“”‘’「」『』")
    if len(core) < 2 or len(core) > 42:
        return ""
    return core


def detect_repeated_concept_queries(
    db_path: Path,
    *,
    user_text: str = "",
    session_id: str = "",
    exclude_message_id: int | None = None,
    window_days: int = 30,
) -> dict[str, Any] | None:
    """Round 69 P0.2 (Q2): Scan `messages` for prior learner queries on the same core concept
    so repeated re-asks pivot away from verbatim textbook definition dumps."""
    if not db_path or not db_path.exists():
        return None
    concept = extract_core_concept_target(user_text)
    if not concept:
        return None
    norm_concept = concept.casefold()

    cutoff = time.time() - max(1, int(window_days)) * 86400.0
    prior_matches = 0
    cross_session_matches = 0
    try:
        with closing(sqlite3.connect(db_path, timeout=4)) as conn:
            conn.row_factory = sqlite3.Row
            has_msg = conn.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='messages'"
            ).fetchone()
            if not has_msg:
                return None
            rows = conn.execute(
                """
                SELECT m.id, m.session_id, m.content
                FROM messages m
                LEFT JOIN sessions s ON s.id = m.session_id
                WHERE m.role = 'user'
                  AND (s.deleted_at IS NULL)
                  AND COALESCE(m.created_at, 0) >= ?
                ORDER BY m.id DESC
                LIMIT 160
                """,
                (cutoff,),
            ).fetchall()
            for r in rows:
                mid = int(r["id"])
                if exclude_message_id is not None and mid == int(exclude_message_id):
                    continue
                txt = str(r["content"] or "").strip()
                if not txt or len(txt) > 200:
                    continue
                prev_core = extract_core_concept_target(txt)
                if prev_core.casefold() == norm_concept:
                    prior_matches += 1
                    if session_id and str(r["session_id"] or "") != session_id:
                        cross_session_matches += 1
    except Exception:  # noqa: BLE001
        return None

    if prior_matches <= 0:
        return None
    return {
        "concept": concept,
        "prior_count": prior_matches,
        "cross_session_count": cross_session_matches,
    }


def build_learner_blindspot_radar(
    db_path: Path,
    *,
    user_text: str = "",
    material_id: str = "",
    language: str = "zh",
    limit: int = 4,
    session_id: str = "",
    exclude_message_id: int | None = None,
) -> str:
    """Build compact runtime prompt context combining active blindspots + bi-temporal cognition
    + Round 69 P0.2 (Q2) cross-session repeated concept-query strategy pivot."""
    zh = language.lower().startswith("zh")
    repeat_hit = detect_repeated_concept_queries(
        db_path,
        user_text=user_text,
        session_id=session_id,
        exclude_message_id=exclude_message_id,
    )
    repeat_block = ""
    if repeat_hit:
        total_asks = int(repeat_hit["prior_count"]) + 1
        cname = repeat_hit["concept"]
        if zh:
            repeat_block = (
                f"【跨会话概念重问变轨提示（第 {total_asks} 次询问「{cname}」）】\n"
                "学习者此前已询问过同一概念但尚未建立稳固直觉。**严禁原样照搬上一轮同质化的长篇教材定义倾倒！** 请立即切换教学切入点：\n"
                "1. **1 句话直觉破冰**：先点破该概念最反直觉或最核心的物理/现实图景；\n"
                "2. **极简具象微算例**：给 1 个最小可心算的具体数值/情境例子（严格标注 `[原文]` 依据与 `[推导]` 演算）；\n"
                "3. **易混边界对照**：明确对比 1 个最容易与「" + cname + "」混淆的相邻概念。"
            )
        else:
            repeat_block = (
                f"[Repeated Concept Re-Ask Pivot (Ask #{total_asks} on '{cname}')]\n"
                "The learner asked about this exact concept previously and is still building intuition. "
                "**Do NOT repeat a generic textbook definition dump.** Pivot your teaching angle:\n"
                "1. **1-sentence core intuition**: frame the concrete mental model upfront;\n"
                "2. **Minimal worked toy example**: walk through 1 tiny concrete numerical/practical case (preserving `[Source]` vs `[Derivation]` tags);\n"
                "3. **Boundary contrast**: explicitly contrast `'"+ cname + "'` against its #1 most commonly confused neighbor concept."
            )

    from deeptutor.multi_user.learning_access import assigned_reading_material_ids

    allowed_ids = assigned_reading_material_ids()
    items = list_active_blindspots(
        db_path,
        user_text=user_text,
        material_id=material_id,
        limit=limit,
        allowed_material_ids=allowed_ids,
    )
    temporal_block = ""
    try:
        from deeptutor.services.memory.temporal_cognition import (
            format_temporal_cognition_for_prompt,
        )

        temporal_block = format_temporal_cognition_for_prompt(limit=3, language=language).strip()
    except Exception:  # noqa: BLE001
        temporal_block = ""

    if not items and not temporal_block and not repeat_block:
        return ""

    # R73 P1-1: Dual-term subject relevance gate + hard <=250-token cap for silent context injection
    # so unrelated turns stay crisp and never pay hidden prompt bloat (single-term direct concept queries
    # like "SVD" still match when that exact concept appears).
    if not material_id and not repeat_block:
        query_terms = {
            tok.lower()
            for tok in re.findall(r"[\u4e00-\u9fff]{2,}|[A-Za-z][A-Za-z0-9_-]{2,}", user_text or "")
        }
        min_hits = 2 if len(query_terms) >= 2 else 1
        if items:
            corpus = " ".join(f"{it.get('tag', '')} {it.get('source', '')}" for it in items).lower()
            matched_terms = [t for t in query_terms if t in corpus]
            if len(matched_terms) < min_hits:
                items = []
        if temporal_block:
            t_lower = temporal_block.lower()
            matched_t = [t for t in query_terms if t in t_lower]
            if len(matched_t) < min_hits:
                temporal_block = ""
        if not items and not temporal_block:
            return ""

    def _cap_silent_context(text: str, max_chars: int = 480) -> str:
        clean = text.strip()
        if len(clean) <= max_chars:
            return clean
        return clean[: max_chars - 1].rstrip() + "…"

    habit_line = ""
    try:
        from .capture_and_remediation import get_cognitive_habit_ledger

        ledger = get_cognitive_habit_ledger(
            db_path,
            language=language,
            allowed_material_ids=allowed_ids,
        )
        top_habits = ledger.get("cognitive_habits") or []
        if top_habits and items:
            h0 = top_habits[0]
            habit_line = (
                f"\n深层思维病根画像：【{h0['label']}】（{h0['prescription']}）"
                if zh
                else f"\nRecurring Cognitive Habit: [{h0['label']}] ({h0['prescription']})"
            )
    except Exception:  # noqa: BLE001
        habit_line = ""

    temporal_suffix = f"\n\n{temporal_block}" if temporal_block else ""
    repeat_prefix = f"{repeat_block}\n\n" if repeat_block else ""

    if not items:
        return _cap_silent_context(f"{repeat_prefix}{temporal_block}", max_chars=900 if not zh else 480)

    if zh:
        bullets = "\n".join(
            f"- 【{it['tag']}】（来源：{it['source']}，累计失误 {it['lapses']} 次）"
            for it in items
        )
        return _cap_silent_context(
            f"{repeat_prefix}"
            "【学习者个人历史错因与薄弱点雷达（跨模块实时同步）】\n"
            f"{bullets}{habit_line}{temporal_suffix}\n"
            "教学联动指令：若本轮提问或当前教材内容恰好涉及上述任一历史易错点，请在讲解关键步骤时**主动用 1 句话点名预警**（如「⚠️ 特别留意你之前踩坑过的 ×× 条件」）；若本轮话题与上述盲点完全无关，请自然作答，切勿生硬强行提及。",
            max_chars=500,
        )

    bullets = "\n".join(
        f"- [{it['tag']}] (source: {it['source']}, lapses: {it['lapses']})"
        for it in items
    )
    return _cap_silent_context(
        f"{repeat_prefix}"
        "[Active Learner Blindspot Radar (Cross-Module Sync)]\n"
        f"{bullets}{habit_line}{temporal_suffix}\n"
        "Tutoring rule: If the current question or page touches any of these recurring misconceptions, "
        "proactively flag that exact trap in 1 crisp sentence at the critical step; if unrelated, ignore silently.",
        max_chars=950,
    )
