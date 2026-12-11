"""Unified Learner Cognition Snapshot Facade (WP-12 · TARN Core).

Aggregates the learner's fragmented state across 4 independent subsystems into
one read-only, compact (~300-token) snapshot without duplicating storage or
coupling TARN Core to ``deeptutor.api``:

1. **BKT Weak Knowledge Points** — Mastery ``LearningStore`` active error
   records & low-mastery KPs.
2. **FSRS-6 High-Risk Due Cards** — SQLite ``practice_review_state`` cards due
   now or with low FSRS-6 retrievability (``R < 0.72``) or repeated lapses.
3. **Current-Document Epistemic Margin Notes** — Recalled learner annotations
   and handwritten derivations from ``ReadingFtsIndex`` tagged strictly as
   ``learner_hypothesis_verify_against_source`` (never blended with ground truth).
4. **L3 Durable Preferences** — Compact excerpt of long-term learner memory.
"""

from __future__ import annotations

from contextlib import closing
from dataclasses import dataclass, field
from datetime import datetime, timezone
import logging
from pathlib import Path
import sqlite3
from typing import Any

from deeptutor.services.storage.sqlite_conn import open_sqlite

logger = logging.getLogger(__name__)


def _approx_tokens(text: str) -> int:
    s = (text or "").strip()
    if not s:
        return 0
    cjk = sum(1 for ch in s if "\u4e00" <= ch <= "\u9fff")
    other = max(0, len(s) - cjk)
    return max(1, int(cjk * 1.15 + other / 3.6))


def _trim_to_token_budget(text: str, max_tokens: int) -> str:
    if max_tokens <= 0 or not text:
        return ""
    if _approx_tokens(text) <= max_tokens:
        return text
    lines = text.splitlines()
    kept: list[str] = []
    used = 0
    for line in lines:
        cost = _approx_tokens(line)
        if used + cost > max_tokens:
            remaining = max_tokens - used
            if not kept or remaining >= 24:
                ratio = max(0.1, remaining / max(1, cost))
                cut = max(20, int(len(line) * ratio) - 1)
                kept.append(line[:cut].rstrip() + "…")
            break
        kept.append(line)
        used += cost
    return "\n".join(kept)


@dataclass(frozen=True)
class LearnerCognitionSnapshot:
    """Compact cross-workbench read-only view of a learner's cognitive state."""

    weak_kps: tuple[dict[str, Any], ...] = field(default_factory=tuple)
    high_risk_cards: tuple[dict[str, Any], ...] = field(default_factory=tuple)
    recurring_misconceptions: tuple[dict[str, Any], ...] = field(default_factory=tuple)
    margin_notes: tuple[dict[str, Any], ...] = field(default_factory=tuple)
    paper_context: dict[str, Any] = field(default_factory=dict)
    book_symbols: tuple[dict[str, Any], ...] = field(default_factory=tuple)
    l3_preferences: str = ""
    material_id: str = ""

    def is_empty(self) -> bool:
        return not (
            self.weak_kps
            or self.high_risk_cards
            or self.recurring_misconceptions
            or self.margin_notes
            or self.paper_context
            or self.book_symbols
            or self.l3_preferences.strip()
        )

    def to_prompt_block(self, *, language: str = "zh", max_tokens: int = 300) -> str:
        """Render a compact, token-budgeted prompt block (default <= 300 tokens)."""
        if self.is_empty():
            return ""
        zh = str(language or "zh").lower().startswith("zh")
        sections: list[str] = []
        if zh:
            sections.append("[统一学习者认知快照 · 仅供因材施教]")
        else:
            sections.append("[Unified Learner Cognition Snapshot]")

        if self.weak_kps:
            kp_items = [
                f"{kp['name']}({kp['source']})" if kp.get("source") else str(kp["name"])
                for kp in self.weak_kps[:4]
                if kp.get("name")
            ]
            if kp_items:
                label = "薄弱知识点(BKT): " if zh else "Weak KPs (BKT): "
                sections.append(label + "；".join(kp_items))

        if self.high_risk_cards:
            card_items: list[str] = []
            for card in self.high_risk_cards[:3]:
                title = str(card.get("label") or "").strip()[:48]
                r_val = card.get("retrievability")
                if title:
                    suffix = f" (R={r_val:.2f})" if isinstance(r_val, float) else ""
                    card_items.append(f"{title}{suffix}")
            if card_items:
                label = "高遗忘风险待复习(FSRS-6): " if zh else "High-risk due cards (FSRS-6): "
                sections.append(label + "；".join(card_items))

        if self.recurring_misconceptions:
            misc_items = [
                f"{m['tag']}({m['count']}次)" if zh else f"{m['tag']}({m['count']}x)"
                for m in self.recurring_misconceptions[:3]
                if m.get("tag")
            ]
            if misc_items:
                label = (
                    "盲区雷达(高频历史误区，讲解时优先主动核验): "
                    if zh
                    else "Blindspot radar (recurring misconceptions to check proactively): "
                )
                sections.append(label + "；".join(misc_items))

        if self.paper_context:
            p_parts: list[str] = []
            if self.paper_context.get("is_retracted"):
                notice = str(self.paper_context.get("retraction_notice") or "").strip()[:80]
                p_parts.append(
                    f"⚠️已撤稿({notice or '切勿作为有效依据'})"
                    if zh
                    else f"⚠️RETRACTED({notice or 'do not cite as valid evidence'})"
                )
            stage = str(self.paper_context.get("stage") or "").strip()
            if stage:
                p_parts.append(f"阶段={stage}" if zh else f"stage={stage}")
            core_claim = str(self.paper_context.get("core_claim") or "").strip()[:90]
            if core_claim:
                p_parts.append(f"核心论点={core_claim}" if zh else f"claim={core_claim}")
            open_q = str(self.paper_context.get("open_critique") or "").strip()[:90]
            if open_q:
                p_parts.append(
                    f"待批判/质疑点={open_q}" if zh else f"open_critique={open_q}"
                )
            code_diffs = self.paper_context.get("code_diffs") or []
            if isinstance(code_diffs, list) and code_diffs:
                diff_summaries: list[str] = []
                for diff in code_diffs[:3]:
                    if not isinstance(diff, dict):
                        continue
                    area = str(diff.get("symbol_or_area") or "").strip()
                    paper_spec = str(diff.get("paper_spec") or "").strip()[:48]
                    code_impl = str(diff.get("code_impl") or "").strip()[:48]
                    if area or paper_spec or code_impl:
                        diff_summaries.append(f"{area}:{paper_spec} vs {code_impl}".strip(": "))
                if diff_summaries:
                    p_parts.append(
                        ("Pass-3代码核验差异=" if zh else "Pass-3 code diffs=")
                        + " | ".join(diff_summaries)
                    )
            if p_parts:
                label = "当前论文精读上下文: " if zh else "Active paper reading state: "
                sections.append(label + "；".join(p_parts))

        if self.book_symbols:
            sym_items: list[str] = []
            for item in self.book_symbols[:6]:
                sym = str(item.get("plain_symbol") or item.get("symbol") or "").strip()
                defn = str(item.get("definition") or "").strip()[:48]
                loc = int(item.get("first_locator") or 1)
                if sym and defn:
                    sym_items.append(f"{sym}={defn}(p.{loc})")
            if sym_items:
                label = (
                    "本书符号约定(推导须严格沿用原符号): "
                    if zh
                    else "Book notation conventions (preserve exact symbols in derivations): "
                )
                sections.append(label + "；".join(sym_items))

        if self.margin_notes:
            from deeptutor.reading.fts_index import format_epistemic_margin_notes

            note_xml = format_epistemic_margin_notes(self.margin_notes[:3])
            if note_xml:
                header = (
                    "学习者批注/草稿(主观假设，须对照教材原文核实，切勿当成权威结论):"
                    if zh
                    else "Learner margin notes (hypotheses — verify against source text, not ground truth):"
                )
                sections.append(header + "\n" + note_xml)

        if self.l3_preferences.strip():
            pref_excerpt = " ".join(self.l3_preferences.strip().split())[:110]
            label = "长期学习偏好(L3): " if zh else "Long-term preferences (L3): "
            sections.append(label + pref_excerpt)

        if len(sections) <= 1:
            return ""
        return _trim_to_token_budget("\n".join(sections), max_tokens=max_tokens)


def _resolve_allowed_material_ids(requested=None):
    from deeptutor.multi_user.learning_access import assigned_reading_material_ids

    assigned = assigned_reading_material_ids()
    if requested is None:
        return assigned
    return set(requested) if assigned is None else assigned.intersection(requested)


def _collect_bkt_weak_kps(
    *, limit: int = 5, db_path: Path | None = None, allowed_material_ids=None
) -> list[dict[str, Any]]:
    from dataclasses import replace

    from deeptutor.services.cognition.memory_claims import MemoryScope
    from deeptutor.services.cognition.store import list_kc_snapshot

    scope = MemoryScope.current()
    if db_path is not None:
        scope = replace(scope, database=Path(db_path))
    if not scope.database.is_file():
        return []
    allowed = _resolve_allowed_material_ids(allowed_material_ids)
    if scope.allowed_materials is not None:
        allowed = (
            scope.allowed_materials
            if allowed is None
            else scope.allowed_materials.intersection(allowed)
        )
    with scope.connect() as conn:
        rows = list_kc_snapshot(
            conn,
            user_id=scope.user,
            workspace_id=scope.workspace,
            allowed_material_ids=allowed,
            limit=500,
        )
    return [
        {
            "kp_id": r["kc_id"],
            "name": r["display_name"],
            "mastery": r["bkt_p_known"],
            "source": "BKT",
        }
        for r in sorted(rows, key=lambda r: r["m_live"])
        if r["verified_attempts"] and r["m_live"] < 0.65
    ][:limit]


def _parse_ts(raw_val: Any) -> float | None:
    if raw_val is None or raw_val == "":
        return None
    if isinstance(raw_val, (int, float)):
        return float(raw_val)
    text = str(raw_val).strip()
    if not text:
        return None
    try:
        return float(text)
    except ValueError:
        pass
    try:
        dt = datetime.fromisoformat(text.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.timestamp()
    except (ValueError, TypeError, OSError):
        return None


def _collect_fsrs_high_risk_cards(
    db_path: Path | None,
    *,
    material_id: str = "",
    limit: int = 4,
    allowed_material_ids=None,
) -> list[dict[str, Any]]:
    if db_path is None or not Path(db_path).exists():
        return []
    cards: list[dict[str, Any]] = []
    now_ts = datetime.now(timezone.utc).timestamp()
    try:
        from deeptutor.multi_user.learning_access import notebook_entry_acl_sql
        from deeptutor.services.practice.scheduler import compute_retrievability

        acl_sql, acl_params = notebook_entry_acl_sql(
            _resolve_allowed_material_ids(allowed_material_ids), alias="n"
        )

        with open_sqlite(str(db_path), timeout=5.0) as conn:
            conn.row_factory = sqlite3.Row
            tables = {
                str(r["name"])
                for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
            }
            if "notebook_entries" not in tables or "practice_review_state" not in tables:
                return []
            state_cols = {
                str(r["name"])
                for r in conn.execute("PRAGMA table_info(practice_review_state)").fetchall()
            }
            # Canonical production column is `due_at` (REAL Unix timestamp); tolerate legacy `next_review_at` if present.
            due_col = "due_at" if "due_at" in state_cols else ("next_review_at" if "next_review_at" in state_cols else None)
            if due_col is None:
                return []
            suspended_clause = "COALESCE(r.suspended, 0) = 0 AND " if "suspended" in state_cols else ""
            if due_col == "due_at":
                where_due = "(r.due_at IS NOT NULL AND r.due_at <= ?)"
                due_param: Any = now_ts
            else:
                where_due = "(r.next_review_at IS NOT NULL AND r.next_review_at != '' AND r.next_review_at <= ?)"
                due_param = datetime.fromtimestamp(now_ts, tz=timezone.utc).isoformat()
            rows = conn.execute(
                f"""
                SELECT n.id, n.question, n.knowledge_point_id, n.material_id,
                       r.stability, r.difficulty, r.lapses, r.is_mistake,
                       r.last_review_at, r.{due_col} AS due_value
                FROM notebook_entries n
                JOIN practice_review_state r ON r.entry_id = n.id
                WHERE {suspended_clause}(r.is_mistake = 1 OR r.lapses >= 1 OR {where_due}){acl_sql}
                ORDER BY r.is_mistake DESC, r.lapses DESC, r.{due_col} ASC
                LIMIT 20
                """,  # nosec B608 - fixed scope SQL; values bound
                (due_param, *acl_params),
            ).fetchall()
            for row in rows:
                last_ts = _parse_ts(row["last_review_at"])
                due_ts = _parse_ts(row["due_value"])
                due = bool(due_ts is not None and due_ts <= now_ts)
                raw_stab = row["stability"]
                if raw_stab is not None and float(raw_stab) > 0:
                    elapsed_days = max(0.0, (now_ts - last_ts) / 86400.0) if last_ts is not None else (
                        max(0.0, (now_ts - due_ts) / 86400.0 + 1.0) if due_ts is not None else 1.0
                    )
                    r_val = compute_retrievability(
                        elapsed_days=elapsed_days,
                        stability_days=float(raw_stab),
                    )
                else:
                    # Brand-new mistake card without FSRS stability yet
                    r_val = 0.25 if due else 0.55
                if not due and r_val >= 0.78 and not row["is_mistake"]:
                    continue
                mat_boost = 0.25 if (material_id and str(row["material_id"] or "") == material_id) else 0.0
                label = str(row["knowledge_point_id"] or "").strip() or str(row["question"] or "").strip()[:60]
                cards.append(
                    {
                        "entry_id": str(row["id"]),
                        "label": label,
                        "retrievability": round(float(r_val), 3),
                        "lapses": int(row["lapses"] or 0),
                        "due": due,
                        "material_id": str(row["material_id"] or ""),
                        "_priority": (1.0 - float(r_val)) + (0.4 if due else 0.0) + mat_boost,
                    }
                )
    except Exception:  # noqa: BLE001
        logger.warning("LearnerCognitionSnapshot: FSRS scan failed", exc_info=True)
    cards.sort(key=lambda item: float(item.get("_priority", 0.0)), reverse=True)
    return [{k: v for k, v in item.items() if k != "_priority"} for item in cards[:limit]]


def _collect_paper_cognition(
    *,
    material_id: str = "",
    paper_db_path: Path | None = None,
    allowed_material_ids: set[str] | frozenset[str] | None = None,
) -> dict[str, Any]:
    """Read active material retraction/integrity status from ReadingStore manifest."""
    del paper_db_path
    mid = str(material_id or "").strip()
    if not mid:
        return {}
    eff_allowed = _resolve_allowed_material_ids(allowed_material_ids)
    if eff_allowed is not None and mid not in eff_allowed:
        return {}
    summary: dict[str, Any] = {}
    try:
        from deeptutor.reading import ReadingCatalogStore, ReadingStore

        store = ReadingStore(ReadingCatalogStore().root)
        manifest = store.manifest(mid)
        pmeta = dict(getattr(manifest, "paper_meta", None) or {})
        if getattr(manifest, "material_kind", "general") == "paper" or pmeta.get("is_retracted"):
            summary.setdefault("material_id", mid)
            summary["material_kind"] = str(getattr(manifest, "material_kind", "paper"))
            summary["is_retracted"] = bool(pmeta.get("is_retracted", False))
            summary["retraction_notice"] = str(pmeta.get("retraction_notice") or "")
            summary["integrity_status"] = (
                "retracted"
                if summary["is_retracted"]
                else str(pmeta.get("integrity_status") or "unverified")
            )
            if pmeta.get("doi"):
                summary.setdefault("doi", str(pmeta["doi"]))
            if pmeta.get("arxiv_id"):
                summary.setdefault("arxiv_id", str(pmeta["arxiv_id"]))
    except Exception:  # noqa: BLE001
        logger.debug("LearnerCognitionSnapshot: reading manifest lookup skipped", exc_info=True)

    return summary


def _collect_epistemic_margin_notes(
    *,
    query: str,
    material_id: str = "",
    fts_db_path: Path | None = None,
    limit: int = 3,
    allowed_material_ids: set[str] | frozenset[str] | None = None,
) -> list[dict[str, Any]]:
    if not (query or "").strip():
        return []
    eff_allowed = _resolve_allowed_material_ids(allowed_material_ids)
    mid = str(material_id or "").strip()
    if eff_allowed is not None and mid and mid not in eff_allowed:
        return []
    try:
        from deeptutor.reading.fts_index import ReadingFtsIndex

        idx = ReadingFtsIndex(db_path=fts_db_path) if fts_db_path is not None else ReadingFtsIndex()
        return idx.search_annotations_fts(
            query=query,
            material_id=mid,
            allowed_material_ids=eff_allowed,
            limit=limit,
        )
    except Exception:  # noqa: BLE001
        logger.debug("LearnerCognitionSnapshot: margin-note scan skipped", exc_info=True)
        return []


def _collect_book_symbols(
    *,
    material_id: str = "",
    query: str = "",
    limit: int = 6,
    allowed_material_ids: set[str] | frozenset[str] | None = None,
) -> list[dict[str, Any]]:
    mid = str(material_id or "").strip()
    if not mid:
        return []
    eff_allowed = _resolve_allowed_material_ids(allowed_material_ids)
    if eff_allowed is not None and mid not in eff_allowed:
        return []
    try:
        from deeptutor.reading import ReadingCatalogStore, ReadingStore
        from deeptutor.reading.symbol_glossary import get_symbol_glossary, select_relevant_symbols

        store = ReadingStore(ReadingCatalogStore().root)
        payload = get_symbol_glossary(store, mid, force_rebuild=False)
        return select_relevant_symbols(payload, query=query, limit=limit)
    except Exception:  # noqa: BLE001
        logger.debug("LearnerCognitionSnapshot: symbol glossary lookup skipped", exc_info=True)
        return []


def _collect_recurring_misconceptions(
    db_path: Path | None,
    *,
    material_id: str = "",
    limit: int = 4,
    allowed_material_ids: set[str] | frozenset[str] | None = None,
) -> list[dict[str, Any]]:
    """Query recurring structured misconceptions from SQLite for Blindspot Radar."""
    if not db_path or not db_path.exists():
        return []
    eff_allowed = _resolve_allowed_material_ids(allowed_material_ids)
    out: list[dict[str, Any]] = []
    try:
        from deeptutor.multi_user.learning_access import notebook_entry_acl_sql
        from deeptutor.services.storage.sqlite_conn import connect_sqlite

        with closing(connect_sqlite(db_path, timeout=4.0, row_factory=sqlite3.Row)) as conn:
            tables = {
                str(r[0])
                for r in conn.execute(
                    "SELECT name FROM sqlite_master WHERE type='table'"
                ).fetchall()
            }
            if "practice_distractor_misconceptions" not in tables:
                return []
            misc_cols = {
                r[1]
                for r in conn.execute("PRAGMA table_info(practice_distractor_misconceptions)").fetchall()
            }
            active_clause = (
                " AND (m.cleared_at IS NULL OR m.cleared_at = 0)"
                if "cleared_at" in misc_cols
                else ""
            )
            acl_clause = ""
            acl_params: list[Any] = []
            if eff_allowed is not None:
                acl_n_sql, acl_n_params = notebook_entry_acl_sql(eff_allowed, alias="n")
                owner_branches: list[str] = []
                if "notebook_entries" in tables:
                    owner_branches.append(
                        # The owner and grant predicates use fixed identifiers and bound material IDs.
                        f"(m.owner_kind IN ('entry', 'step_check') AND EXISTS ("
                        f"SELECT 1 FROM notebook_entries n WHERE CAST(n.id AS TEXT) = m.owner_id{acl_n_sql}))"  # nosec B608
                    )
                    acl_params.extend(acl_n_params)
                if "practice_micro_checks" in tables:
                    if eff_allowed:
                        ph = ",".join("?" for _ in eff_allowed)
                        mc_cond = f"(COALESCE(mc.material_id, '') = '' OR mc.material_id IN ({ph}))"
                        acl_params.extend(sorted(eff_allowed))
                    else:
                        mc_cond = "COALESCE(mc.material_id, '') = ''"
                    owner_branches.append(
                        # The owner and grant predicates use fixed identifiers and bound material IDs.
                        f"(m.owner_kind = 'micro_check' AND EXISTS ("
                        f"SELECT 1 FROM practice_micro_checks mc WHERE mc.check_id = m.owner_id AND {mc_cond}))"  # nosec B608
                    )
                if "practice_transfer_challenges" in tables and "notebook_entries" in tables:
                    owner_branches.append(
                        # The owner and grant predicates use fixed identifiers and bound material IDs.
                        f"(m.owner_kind = 'transfer' AND EXISTS ("
                        f"SELECT 1 FROM practice_transfer_challenges tc "
                        f"JOIN notebook_entries n ON n.id = tc.entry_id "
                        f"WHERE tc.challenge_id = m.owner_id{acl_n_sql}))"  # nosec B608
                    )
                    acl_params.extend(acl_n_params)
                if not owner_branches:
                    return []
                acl_clause = " AND (" + " OR ".join(owner_branches) + ")"
            rows = conn.execute(
                f"""
                SELECT m.code, m.tag, m.bridge, COUNT(*) AS cnt
                FROM practice_distractor_misconceptions m
                WHERE m.tag != ''{active_clause}{acl_clause}
                GROUP BY m.code, m.tag
                ORDER BY cnt DESC, MAX(m.updated_at) DESC
                LIMIT ?
                """,  # nosec B608 - fixed scope SQL; values bound
                (*acl_params, max(1, int(limit))),
            ).fetchall()
            for r in rows:
                out.append(
                    {
                        "code": str(r["code"] or "").strip(),
                        "tag": str(r["tag"] or "").strip()[:48],
                        "bridge": str(r["bridge"] or "").strip()[:140],
                        "count": int(r["cnt"] or 1),
                    }
                )
    except Exception:  # noqa: BLE001
        logger.debug("Recurring misconceptions snapshot skipped", exc_info=True)
    return out


def build_learner_cognition_snapshot(
    *,
    db_path: Path | None = None,
    query: str = "",
    material_id: str = "",
    fts_db_path: Path | None = None,
    paper_db_path: Path | None = None,
    l3_preferences: str | None = None,
    allowed_material_ids=None,
) -> LearnerCognitionSnapshot:
    """Assemble a read-only ``LearnerCognitionSnapshot`` from live local stores."""
    allowed = _resolve_allowed_material_ids(allowed_material_ids)
    if material_id and allowed is not None and material_id not in allowed:
        return LearnerCognitionSnapshot()
    weak_kps = _collect_bkt_weak_kps(limit=5, db_path=db_path, allowed_material_ids=allowed)
    high_risk_cards = _collect_fsrs_high_risk_cards(
        db_path, material_id=material_id, limit=4, allowed_material_ids=allowed
    )
    recurring_misconceptions = _collect_recurring_misconceptions(
        db_path, material_id=material_id, limit=4, allowed_material_ids=allowed
    )
    margin_notes = _collect_epistemic_margin_notes(
        query=query,
        material_id=material_id,
        fts_db_path=fts_db_path,
        limit=3,
        allowed_material_ids=allowed,
    )
    paper_context = _collect_paper_cognition(
        material_id=material_id, paper_db_path=paper_db_path, allowed_material_ids=allowed
    )
    book_symbols = _collect_book_symbols(
        material_id=material_id, query=query, limit=6, allowed_material_ids=allowed
    )
    resolved_l3 = l3_preferences or ""
    return LearnerCognitionSnapshot(
        weak_kps=tuple(weak_kps),
        high_risk_cards=tuple(high_risk_cards),
        recurring_misconceptions=tuple(recurring_misconceptions),
        margin_notes=tuple(margin_notes),
        paper_context=paper_context,
        book_symbols=tuple(book_symbols),
        l3_preferences=str(resolved_l3 or ""),
        material_id=str(material_id or ""),
    )


__all__ = [
    "LearnerCognitionSnapshot",
    "build_learner_cognition_snapshot",
]
