"""Traceable Interactive Concept Map for Immersive Reading (R72 Batch 3.2 · Q9).

Design invariants:
- **Zero-token instant mode (default)**: Builds a clean hierarchical concept tree
  directly from the material's PDF/EPUB/text outline + user annotations + linked
  practice mistakes/KCs (from SQLite `notebook_entries`), returning in milliseconds
  with zero LLM calls.
- **Optional 1-click AI deep synthesis**: Calls the configured LLM to synthesize
  conceptual dependencies grounded strictly in valid page/unit locators, caching
  the result under `<material_dir>/concept_map_ai.json` keyed by `manifest.revision`.
- **100% page-grounded**: Every single node carries a valid 1-based `locator` so
  clicking any node in the UI jumps the reader directly to the source page.
"""

from __future__ import annotations

import asyncio
from datetime import date, datetime, timezone
import json
import logging
from pathlib import Path
import re
import sqlite3
import time
from typing import Any

from deeptutor.reading.store import ReadingStore
from deeptutor.services.storage.sqlite_conn import open_sqlite

logger = logging.getLogger(__name__)

EXAM_RISK_CRITICAL_THRESHOLD = 0.78
EXAM_RISK_WARNING_THRESHOLD = 0.88


def _parse_exam_target(exam_date: str | None, *, now: float | None = None) -> tuple[str, int, float] | None:
    """Parse optional ISO exam_date (YYYY-MM-DD) into `(iso_date, days_left, exam_ts)`."""
    raw = str(exam_date or "").strip()
    if not raw:
        return None
    try:
        target = date.fromisoformat(raw[:10])
    except ValueError as exc:
        raise ValueError("Invalid exam_date; expected YYYY-MM-DD.") from exc
    now_ts = float(now if now is not None else time.time())
    today = datetime.fromtimestamp(now_ts, tz=timezone.utc).date()
    delta_days = (target - today).days
    if delta_days < 0:
        raise ValueError("exam_date cannot be in the past; pick today or a future date.")
    exam_ts = datetime(target.year, target.month, target.day, 23, 59, 59, tzinfo=timezone.utc).timestamp()
    return target.isoformat(), max(1, delta_days), exam_ts


def _compute_fsrs_retrievability(
    stability: float | None,
    last_review: float | None,
    now: float,
    *,
    w20: float | None = None,
) -> float | None:
    """Compute FSRS-6 power-law retrievability R(t, S) in [0.0, 1.0] honoring active learner `w20` (M13)."""
    if stability is None or stability <= 0.0 or last_review is None or last_review <= 0.0:
        return None
    elapsed_days = max(0.0, (now - last_review) / 86400.0)
    decay = max(0.05, min(0.80, float(w20))) if w20 is not None else 0.1542
    factor = (0.9 ** (-1.0 / decay)) - 1.0
    r = (1.0 + factor * elapsed_days / max(0.05, float(stability))) ** (-decay)
    return max(0.0, min(1.0, round(float(r), 4)))


_LOCATOR_TEXT_RE = re.compile(
    r"(?:^|[\s·•|/(\[,，：:])(?:p\.?\s*|page\s*|第\s*|loc(?:ator)?\s*[:=#]?\s*)(\d+)",
    re.IGNORECASE,
)


def _extract_entry_locator(
    raw_loc: Any,
    section_title: Any = "",
    section_id: Any = "",
    options_json: Any = "",
    origin_ref: Any = "",
) -> int:
    """Resolve 1-based page locator from real `notebook_entries` columns without schema assumptions."""
    if raw_loc is not None and str(raw_loc).strip() != "":
        try:
            val = int(raw_loc)
            if val >= 1:
                return val
        except (TypeError, ValueError):
            pass

    raw_opts = str(options_json or "").strip()
    if raw_opts.startswith("{") and (
        "__lucern_image_occlusion__" in raw_opts or "__tarn_image_occlusion__" in raw_opts
    ):
        try:
            parsed = json.loads(raw_opts)
            if isinstance(parsed, dict):
                occ = parsed.get("__lucern_image_occlusion__") or parsed.get("__tarn_image_occlusion__")
                if isinstance(occ, dict) and occ.get("locator") is not None:
                    val = int(occ["locator"])
                    if val >= 1:
                        return val
        except (ValueError, TypeError):
            pass

    for field in (section_title, section_id, origin_ref):
        text = str(field or "").strip()
        if not text:
            continue
        m = _LOCATOR_TEXT_RE.search(text)
        if m:
            try:
                val = int(m.group(1))
                if val >= 1:
                    return val
            except ValueError:
                continue
    return 1


def _notebook_scope_sql(columns: set[str], alias: str) -> tuple[str, list[str]]:
    """Bind private rows to this account and workspace, including legacy session-backed entries."""
    from deeptutor.multi_user.context import current_account_id
    from deeptutor.services.workspace.context import current_workspace_id

    if alias not in ("n", "ne"):
        raise ValueError("Unexpected notebook table alias")
    workspace = current_workspace_id()
    sql = ""
    params = []
    for column in ("owner_id", "user_id"):
        if column in columns:
            sql += f" AND {alias}.{column} = ?"
            params.append(current_account_id())
    if "workspace_id" in columns:
        sql += f" AND COALESCE({alias}.workspace_id, '') = ?"
        params.append(workspace)
    if "session_id" in columns:
        # Sessionless entries are scoped by the physical account/workspace database.
        sql += f""" AND (COALESCE({alias}.session_id, '') = '' OR EXISTS (
            SELECT 1 FROM sessions s WHERE s.id = {alias}.session_id
            AND COALESCE(json_extract(s.preferences_json, '$.workspace_id'), '') = ?
        ))"""
        params.append(workspace)
    return sql, params


def _collect_page_learning_telemetry(
    db_path: Path | None,
    material_id: str,
    *,
    exam_ts: float | None = None,
    restrict_scope: bool = False,
) -> dict[str, Any]:
    """Query REAL FSRS-6 retrievability, exam-day projection, due status, misconceptions & occlusion lapses per page."""
    counts: dict[int, int] = {}
    kc_by_page: dict[int, list[str]] = {}
    ret_by_page: dict[int, list[float]] = {}
    exam_ret_by_page: dict[int, list[float]] = {}
    at_risk_entries_by_page: dict[int, list[int]] = {}
    all_at_risk_scored: list[tuple[float, int]] = []
    due_by_page: dict[int, int] = {}
    misc_by_page: dict[int, list[str]] = {}
    occ_lapses_by_page: dict[int, int] = {}

    empty: dict[str, Any] = {
        "counts": counts,
        "kcs": kc_by_page,
        "retrievabilities": ret_by_page,
        "exam_retrievabilities": exam_ret_by_page,
        "at_risk_entries": at_risk_entries_by_page,
        "all_at_risk_entry_ids": [],
        "due": due_by_page,
        "misconceptions": misc_by_page,
        "occlusion_lapses": occ_lapses_by_page,
    }
    if not db_path or not db_path.exists() or not material_id:
        return empty
    if restrict_scope:
        from deeptutor.services.path_service import get_path_service

        if db_path.resolve() != get_path_service().get_chat_history_db().resolve():
            return empty
    now = time.time()
    try:
        with open_sqlite(db_path, timeout=5) as conn:
            conn.row_factory = sqlite3.Row
            has_ne = conn.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='notebook_entries'"
            ).fetchone()
            if not has_ne:
                return empty
            cols = {r[1] for r in conn.execute("PRAGMA table_info(notebook_entries)").fetchall()}
            if "material_id" not in cols:
                return empty

            sel_loc = (
                "ne.page_locator"
                if "page_locator" in cols
                else ("ne.locator" if "locator" in cols else "NULL")
            )
            sel_sec_title = "ne.section_title" if "section_title" in cols else "''"
            sel_sec_id = "ne.section_id" if "section_id" in cols else "''"
            sel_opts = "ne.options_json" if "options_json" in cols else "''"
            sel_origin = "ne.origin_ref" if "origin_ref" in cols else "''"
            sel_kp = "ne.knowledge_point_id" if "knowledge_point_id" in cols else "''"
            sel_qtype = "ne.question_type" if "question_type" in cols else "''"

            has_prs = bool(
                conn.execute(
                    "SELECT 1 FROM sqlite_master WHERE type='table' AND name='practice_review_state'"
                ).fetchone()
            )
            has_misc = bool(
                conn.execute(
                    "SELECT 1 FROM sqlite_master WHERE type='table' AND name='practice_distractor_misconceptions'"
                ).fetchone()
            )

            prs_cols: set[str] = set()
            if has_prs:
                prs_cols = {
                    r[1] for r in conn.execute("PRAGMA table_info(practice_review_state)").fetchall()
                }
            sel_stab = "prs.stability" if "stability" in prs_cols else "NULL"
            if "last_review_at" in prs_cols:
                sel_last = "prs.last_review_at"
            elif "last_reviewed_at" in prs_cols:
                sel_last = "prs.last_reviewed_at"
            elif "last_review" in prs_cols:
                sel_last = "prs.last_review"
            else:
                sel_last = "NULL"
            sel_due = "prs.due_at" if "due_at" in prs_cols else ("prs.due" if "due" in prs_cols else "NULL")
            sel_lapses = "prs.lapses" if "lapses" in prs_cols else "0"
            # Legacy mistake-only notebooks predate both judgment and review state.
            # Current notebooks also hold newly accepted, ungraded reading cards.
            if "is_mistake" in prs_cols:
                sel_is_mistake = (
                    "COALESCE(prs.is_mistake, ne.is_correct = 0)"
                    if "is_correct" in cols
                    else "prs.is_mistake"
                )
            elif "is_correct" in cols:
                sel_is_mistake = "ne.is_correct = 0"
            else:
                sel_is_mistake = "0" if has_prs else "1"
            sel_suspended = "COALESCE(prs.suspended, 0)" if "suspended" in prs_cols else "0"
            join_prs = "LEFT JOIN practice_review_state prs ON prs.entry_id = ne.id" if has_prs else ""

            scope_sql, scope_args = _notebook_scope_sql(cols, "ne") if restrict_scope else ("", [])
            rows = conn.execute(
                f"""
                SELECT ne.id AS entry_id,
                       {sel_loc} AS raw_loc,
                       {sel_sec_title} AS section_title,
                       {sel_sec_id} AS section_id,
                       {sel_opts} AS options_json,
                       {sel_origin} AS origin_ref,
                       {sel_kp} AS knowledge_point_id,
                       {sel_qtype} AS qtype,
                       {sel_stab} AS stability,
                       {sel_last} AS last_review,
                       {sel_due} AS due_ts,
                       {sel_lapses} AS lapses,
                       {sel_is_mistake} AS is_mistake,
                       {sel_suspended} AS suspended
                FROM notebook_entries ne
                {join_prs}
                WHERE ne.material_id = ? {scope_sql}
                """,
                (material_id, *scope_args),
            ).fetchall()

            active_w20: float | None = None
            try:
                from deeptutor.services.practice.fsrs_optimizer_local import get_active_fsrs_weights

                active_weights = get_active_fsrs_weights(db_path)
                if len(active_weights) >= 21:
                    active_w20 = float(active_weights[20])
            except Exception:
                active_w20 = None

            entry_loc_map: dict[str, int] = {}
            for r in rows:
                loc = _extract_entry_locator(
                    r["raw_loc"],
                    r["section_title"],
                    r["section_id"],
                    r["options_json"],
                    r["origin_ref"],
                )
                eid = int(r["entry_id"])
                entry_loc_map[str(eid)] = loc
                mistake = bool(r["is_mistake"])
                # Keep non-mistake page anchors for books without an outline.
                counts[loc] = counts.get(loc, 0) + int(mistake)
                kc = str(r["knowledge_point_id"] or "").strip()
                if kc:
                    bucket = kc_by_page.setdefault(loc, [])
                    if kc not in bucket and len(bucket) < 5:
                        bucket.append(kc)
                stab_val = float(r["stability"]) if r["stability"] is not None else None
                last_val = float(r["last_review"]) if r["last_review"] is not None else None
                ret = _compute_fsrs_retrievability(stab_val, last_val, now, w20=active_w20)
                if ret is not None:
                    ret_by_page.setdefault(loc, []).append(ret)
                # The exam planner's priority defaults are not measured recall.
                active = not int(r["suspended"] or 0)
                exam_ret = (
                    _compute_fsrs_retrievability(stab_val, last_val, exam_ts, w20=active_w20)
                    if exam_ts is not None and active
                    else None
                )
                if exam_ret is not None:
                    exam_ret_by_page.setdefault(loc, []).append(exam_ret)
                    if exam_ret < EXAM_RISK_CRITICAL_THRESHOLD:
                        at_risk_entries_by_page.setdefault(loc, []).append(eid)
                        all_at_risk_scored.append((exam_ret, eid))
                due_val = float(r["due_ts"]) if r["due_ts"] is not None else None
                # New cards are immediately available in the review queue. Until
                # first study this is not an overdue repetition or a warning.
                if active and (last_val or mistake) and due_val is not None and due_val <= now:
                    due_by_page[loc] = due_by_page.get(loc, 0) + 1
                lapses = int(r["lapses"] or 0)
                if str(r["qtype"] or "").strip() == "image_occlusion" and lapses > 0:
                    occ_lapses_by_page[loc] = occ_lapses_by_page.get(loc, 0) + lapses

            if all_at_risk_scored:
                all_at_risk_scored.sort(key=lambda pair: (pair[0], pair[1]))
                empty["all_at_risk_entry_ids"] = [eid for _, eid in all_at_risk_scored]

            if has_misc and entry_loc_map:
                misc_cols = {
                    r[1]
                    for r in conn.execute("PRAGMA table_info(practice_distractor_misconceptions)").fetchall()
                }
                active_clause = (
                    " AND (cleared_at IS NULL OR cleared_at = 0)"
                    if "cleared_at" in misc_cols
                    else ""
                )
                placeholders = ",".join("?" for _ in entry_loc_map)
                m_rows = conn.execute(
                    f"""
                    SELECT owner_id, tag
                    FROM practice_distractor_misconceptions
                    WHERE owner_id IN ({placeholders}) AND tag != ''{active_clause}
                    """,
                    tuple(entry_loc_map.keys()),
                ).fetchall()
                for mr in m_rows:
                    loc = entry_loc_map.get(str(mr["owner_id"]))
                    tag = str(mr["tag"] or "").strip()
                    if loc and tag:
                        mb = misc_by_page.setdefault(loc, [])
                        if tag not in mb and len(mb) < 4:
                            mb.append(tag)
    except Exception:  # noqa: BLE001
        logger.warning("Linked learning telemetry lookup failed for %s", material_id, exc_info=True)
    return empty


def _collect_linked_mistakes(
    db_path: Path | None,
    material_id: str,
) -> tuple[dict[int, int], dict[int, list[str]]]:
    """Backwards-compatible wrapper returning `(locator -> mistake_count, locator -> kc_tags)`."""
    tel = _collect_page_learning_telemetry(db_path, material_id)
    return tel["counts"], tel["kcs"]


def _ai_cache_path(store: ReadingStore, material_id: str) -> Path:
    return store._dir(material_id) / "concept_map_ai.json"


def _attach_page_metrics(
    nodes: list[dict[str, Any]],
    *,
    unit_count: int,
    ann_by_page: dict[int, list[Any]],
    mistakes_by_page: dict[int, int],
    kcs_by_page: dict[int, list[str]],
    telemetry: dict[str, Any] | None = None,
    exam_active: bool = False,
) -> list[dict[str, Any]]:
    """Enrich concept nodes with exact page-span annotations, FSRS-6 retrievability (or exam-day projection), misconceptions & occlusion lapses."""
    ret_by_page: dict[int, list[float]] = (telemetry or {}).get("retrievabilities") or {}
    exam_ret_by_page: dict[int, list[float]] = (telemetry or {}).get("exam_retrievabilities") or {}
    at_risk_by_page: dict[int, list[int]] = (telemetry or {}).get("at_risk_entries") or {}
    due_by_page: dict[int, int] = (telemetry or {}).get("due") or {}
    misc_by_page: dict[int, list[str]] = (telemetry or {}).get("misconceptions") or {}
    occ_by_page: dict[int, int] = (telemetry or {}).get("occlusion_lapses") or {}

    ordered = sorted(
        [(idx, max(1, min(unit_count, int(n.get("locator") or 1)))) for idx, n in enumerate(nodes)],
        key=lambda pair: (pair[1], pair[0]),
    )
    span_end_by_idx: dict[int, int] = {}
    for pos, (idx, start_loc) in enumerate(ordered):
        if pos + 1 < len(ordered):
            next_loc = ordered[pos + 1][1]
            span_end_by_idx[idx] = max(start_loc, next_loc - 1) if next_loc > start_loc else start_loc
        else:
            span_end_by_idx[idx] = max(start_loc, unit_count)

    enriched: list[dict[str, Any]] = []
    for idx, node in enumerate(nodes):
        loc = max(1, min(unit_count, int(node.get("locator") or 1)))
        end_loc = span_end_by_idx.get(idx, loc)
        ann_count = 0
        mistake_count = 0
        due_count = 0
        occlusion_lapses = 0
        ret_samples: list[float] = []
        exam_ret_samples: list[float] = []
        node_at_risk_ids: list[int] = []
        kc_tags: list[str] = list(node.get("kc_tags") or [])
        misconception_tags: list[str] = []
        top_quote = ""
        for p in range(loc, min(end_loc, loc + 25) + 1):
            p_anns = ann_by_page.get(p) or []
            ann_count += len(p_anns)
            if not top_quote and p_anns:
                first_ann = p_anns[0]
                q = str(getattr(first_ann, "note", "") or getattr(first_ann, "quote", "") or "").strip()
                if q:
                    top_quote = q[:120]
            mistake_count += mistakes_by_page.get(p, 0)
            due_count += due_by_page.get(p, 0)
            occlusion_lapses += occ_by_page.get(p, 0)
            ret_samples.extend(ret_by_page.get(p) or [])
            exam_ret_samples.extend(exam_ret_by_page.get(p) or [])
            for eid in at_risk_by_page.get(p) or []:
                if eid not in node_at_risk_ids and len(node_at_risk_ids) < 20:
                    node_at_risk_ids.append(eid)
            for tag in kcs_by_page.get(p) or []:
                if tag not in kc_tags and len(kc_tags) < 4:
                    kc_tags.append(tag)
            for mtag in misc_by_page.get(p) or []:
                if mtag not in misconception_tags and len(misconception_tags) < 4:
                    misconception_tags.append(mtag)

        avg_ret = round(sum(ret_samples) / len(ret_samples), 4) if ret_samples else None
        avg_exam_ret = (
            round(sum(exam_ret_samples) / len(exam_ret_samples), 4)
            if exam_ret_samples
            else None
        )
        if exam_active and avg_exam_ret is not None:
            if (
                avg_exam_ret < EXAM_RISK_CRITICAL_THRESHOLD
                or bool(misconception_tags)
                or occlusion_lapses >= 2
            ):
                heat_tier = "critical"
            elif (
                avg_exam_ret < EXAM_RISK_WARNING_THRESHOLD
                or due_count > 0
                or occlusion_lapses == 1
            ):
                heat_tier = "warning"
            else:
                heat_tier = "mastered"
        elif (
            (avg_ret is not None and avg_ret < 0.70)
            or bool(misconception_tags)
            or occlusion_lapses >= 2
            or (avg_ret is None and mistake_count >= 2)
        ):
            heat_tier = "critical"
        elif (
            (avg_ret is not None and avg_ret < 0.85)
            or due_count > 0
            or occlusion_lapses == 1
            or (avg_ret is None and mistake_count == 1)
        ):
            heat_tier = "warning"
        elif avg_ret is not None and avg_ret >= 0.85:
            heat_tier = "mastered"
        else:
            heat_tier = "unreviewed"

        enriched.append(
            {
                **node,
                "locator": loc,
                "annotation_count": ann_count,
                "mistake_count": mistake_count,
                "due_count": due_count,
                "avg_retrievability": avg_ret,
                "exam_retrievability": avg_exam_ret,
                "at_risk_entry_ids": node_at_risk_ids,
                "misconception_tags": misconception_tags,
                "occlusion_lapses": occlusion_lapses,
                "heat_tier": heat_tier,
                "kc_tags": kc_tags,
                "summary": str(node.get("summary") or top_quote).strip()[:160],
            }
        )
    return enriched


def _summarize_heatmap(nodes: list[dict[str, Any]]) -> dict[str, int]:
    return {
        "critical_nodes": sum(1 for n in nodes if n.get("heat_tier") == "critical"),
        "warning_nodes": sum(1 for n in nodes if n.get("heat_tier") == "warning"),
        "mastered_nodes": sum(1 for n in nodes if n.get("heat_tier") == "mastered"),
        "unreviewed_nodes": sum(1 for n in nodes if n.get("heat_tier") == "unreviewed"),
        "occlusion_alert_nodes": sum(1 for n in nodes if int(n.get("occlusion_lapses") or 0) > 0),
    }


def export_concept_map(concept_map: dict[str, Any], *, fmt: str = "mermaid") -> str:
    """Export an Auto-Layout Concept Map to Mermaid, Markdown outline, or Obsidian Canvas JSON."""
    nodes = list(concept_map.get("nodes") or [])
    edges = list(concept_map.get("edges") or [])
    title = str(concept_map.get("title") or "Concept Map").strip()
    fmt_clean = (fmt or "mermaid").strip().lower()

    if fmt_clean == "markdown":
        lines = [f"# {title}", ""]
        heat_emoji = {"critical": "🔴", "warning": "🟠", "mastered": "🟢", "unreviewed": "⚪"}
        for n in nodes:
            lvl = max(1, min(4, int(n.get("level") or 1)))
            indent = "  " * (lvl - 1)
            badge = heat_emoji.get(str(n.get("heat_tier") or "unreviewed"), "⚪")
            ret = n.get("avg_retrievability")
            ret_s = f" · R={round(ret * 100)}%" if isinstance(ret, (int, float)) else ""
            misc = n.get("misconception_tags") or []
            misc_s = f" · 误区: {', '.join(misc)}" if misc else ""
            lines.append(f"{indent}- {badge} **{n.get('label', '')}** (`p.{n.get('locator', 1)}`{ret_s}{misc_s})")
        return "\n".join(lines)

    if fmt_clean == "obsidian_canvas":
        canvas_nodes: list[dict[str, Any]] = []
        canvas_edges: list[dict[str, Any]] = []
        color_map = {"critical": "1", "warning": "2", "mastered": "4", "unreviewed": "0"}
        row_by_level: dict[int, int] = {}
        for idx, n in enumerate(nodes):
            lvl = max(1, min(4, int(n.get("level") or 1)))
            row = row_by_level.get(lvl, 0)
            row_by_level[lvl] = row + 1
            nid = str(n.get("id") or f"n_{idx}")
            ret = n.get("avg_retrievability")
            ret_line = f"\nFSRS-6 R={round(ret * 100)}%" if isinstance(ret, (int, float)) else ""
            canvas_nodes.append(
                {
                    "id": nid,
                    "type": "text",
                    "text": f"### {n.get('label', '')}\n[p.{n.get('locator', 1)}]{ret_line}",
                    "x": (lvl - 1) * 340,
                    "y": row * 150,
                    "width": 280,
                    "height": 110,
                    "color": color_map.get(str(n.get("heat_tier") or "unreviewed"), "0"),
                }
            )
        valid_ids = {cn["id"] for cn in canvas_nodes}
        for idx, e in enumerate(edges):
            src = str(e.get("source") or "")
            tgt = str(e.get("target") or "")
            if src in valid_ids and tgt in valid_ids:
                canvas_edges.append(
                    {
                        "id": f"e_{idx}",
                        "fromNode": src,
                        "toNode": tgt,
                        "fromSide": "right",
                        "toSide": "left",
                    }
                )
        return json.dumps({"nodes": canvas_nodes, "edges": canvas_edges}, ensure_ascii=False, indent=2)

    # Default: Mermaid flowchart LR with FSRS-6 heatmap classDefs
    def _safe_id(raw: str) -> str:
        return re.sub(r"[^A-Za-z0-9_]", "_", str(raw or "node"))

    def _safe_label(raw: str) -> str:
        return str(raw or "").replace('"', "'").replace("\n", " ")[:60]

    m_lines = [
        "flowchart LR",
        f'  root["{_safe_label(title)}"]',
        "  classDef critical fill:#fee2e2,stroke:#dc2626,color:#991b1b",
        "  classDef warning fill:#fef3c7,stroke:#d97706,color:#92400e",
        "  classDef mastered fill:#dcfce7,stroke:#16a34a,color:#166534",
    ]
    for n in nodes:
        nid = _safe_id(n.get("id", "n"))
        ret = n.get("avg_retrievability")
        suffix = f" p.{n.get('locator', 1)}" + (f" R={round(ret * 100)}%" if isinstance(ret, (int, float)) else "")
        m_lines.append(f'  {nid}["{_safe_label(str(n.get("label", "")) + suffix)}"]')
        tier = str(n.get("heat_tier") or "unreviewed")
        if tier in {"critical", "warning", "mastered"}:
            m_lines.append(f"  class {nid} {tier}")
    for e in edges:
        src = _safe_id(e.get("source", "root"))
        tgt = _safe_id(e.get("target", ""))
        if tgt:
            m_lines.append(f"  {src} --> {tgt}")
    return "\n".join(m_lines)


def _build_exam_risk_summary(
    nodes: list[dict[str, Any]],
    all_at_risk_entry_ids: list[int],
) -> dict[str, Any]:
    return {
        "threshold": EXAM_RISK_CRITICAL_THRESHOLD,
        "high_risk_nodes": sum(1 for n in nodes if n.get("heat_tier") == "critical"),
        "warning_nodes": sum(1 for n in nodes if n.get("heat_tier") == "warning"),
        "safe_nodes": sum(1 for n in nodes if n.get("heat_tier") == "mastered"),
        "at_risk_entry_count": len(all_at_risk_entry_ids),
        "at_risk_entry_ids": list(all_at_risk_entry_ids[:50]),
    }


def build_material_concept_map(
    store: ReadingStore,
    material_id: str,
    *,
    db_path: Path | None = None,
    language: str = "zh",
    mode: str = "auto",
    exam_date: str | None = None,
) -> dict[str, Any]:
    """Build a traceable interactive concept map (0-token outline mode by default, with optional Exam-Day Risk Lens)."""
    exam_parsed = _parse_exam_target(exam_date)
    exam_iso = exam_parsed[0] if exam_parsed else None
    exam_days_left = exam_parsed[1] if exam_parsed else None
    exam_ts = exam_parsed[2] if exam_parsed else None

    manifest = store.manifest(material_id)
    unit_count = max(1, int(manifest.unit_count or 1))
    title = (manifest.title or manifest.filename or material_id).strip()
    outline = store.outline(material_id)
    annotations = store.annotations(material_id)
    telemetry = _collect_page_learning_telemetry(db_path, material_id, exam_ts=exam_ts)
    mistakes_by_page = telemetry["counts"]
    kcs_by_page = telemetry["kcs"]
    all_at_risk_entry_ids: list[int] = list(telemetry.get("all_at_risk_entry_ids") or [])

    ann_by_page: dict[int, list[Any]] = {}
    for ann in annotations:
        loc = max(1, min(unit_count, int(getattr(ann, "locator", 1) or 1)))
        ann_by_page.setdefault(loc, []).append(ann)

    cache_path = _ai_cache_path(store, material_id)
    has_ai_cache = False
    if cache_path.is_file():
        try:
            cached = json.loads(cache_path.read_text(encoding="utf-8"))
            if (
                isinstance(cached, dict)
                and int(cached.get("revision") or 0) == int(manifest.revision or 1)
                and isinstance(cached.get("nodes"), list)
                and len(cached["nodes"]) > 0
            ):
                has_ai_cache = True
                if mode in {"auto", "ai"}:
                    enriched_ai = _attach_page_metrics(
                        cached["nodes"],
                        unit_count=unit_count,
                        ann_by_page=ann_by_page,
                        mistakes_by_page=mistakes_by_page,
                        kcs_by_page=kcs_by_page,
                        telemetry=telemetry,
                        exam_active=exam_ts is not None,
                    )
                    return {
                        "material_id": material_id,
                        "title": title,
                        "unit": manifest.unit,
                        "unit_count": unit_count,
                        "mode": "ai",
                        "has_ai_cache": True,
                        "exam_date": exam_iso,
                        "exam_days_left": exam_days_left,
                        "exam_risk_summary": (
                            _build_exam_risk_summary(enriched_ai, all_at_risk_entry_ids)
                            if exam_ts is not None
                            else None
                        ),
                        "heatmap_summary": _summarize_heatmap(enriched_ai),
                        "nodes": enriched_ai,
                        "edges": cached.get("edges") or [],
                        "generated_at": cached.get("generated_at") or time.time(),
                    }
        except (OSError, ValueError):
            has_ai_cache = False

    # Zero-token outline / annotation tree builder
    raw_nodes: list[dict[str, Any]] = []
    edges: list[dict[str, str]] = []
    parent_stack: list[tuple[int, str]] = []

    if outline:
        for idx, entry in enumerate(outline[:48], 1):
            nid = f"n_{idx}"
            lvl = max(1, min(4, int(getattr(entry, "level", 1) or 1)))
            loc = max(1, min(unit_count, int(getattr(entry, "locator", 1) or 1)))
            label = str(getattr(entry, "title", "") or f"Section {idx}").strip()[:120]
            while parent_stack and parent_stack[-1][0] >= lvl:
                parent_stack.pop()
            parent_id = parent_stack[-1][1] if parent_stack else "root"
            parent_stack.append((lvl, nid))
            raw_nodes.append(
                {
                    "id": nid,
                    "label": label,
                    "locator": loc,
                    "level": lvl,
                    "parent_id": parent_id,
                    "summary": "",
                    "kc_tags": [],
                }
            )
            edges.append({"source": parent_id, "target": nid, "relation": "contains"})
    else:
        # Fallback when document has no TOC: cluster by annotated/mistake pages or evenly sampled sections
        active_pages = sorted(set(ann_by_page.keys()) | set(mistakes_by_page.keys()))
        if not active_pages:
            step = max(1, unit_count // min(8, unit_count))
            active_pages = list(range(1, unit_count + 1, step))[:8]
        zh = (language or "zh").lower().startswith("zh")
        for idx, page in enumerate(active_pages[:24], 1):
            nid = f"p_{page}"
            p_anns = ann_by_page.get(page) or []
            p_kcs = kcs_by_page.get(page) or []
            if p_kcs:
                label = p_kcs[0]
            elif p_anns:
                first_txt = str(getattr(p_anns[0], "quote", "") or getattr(p_anns[0], "note", "") or "").strip()
                label = first_txt[:42] or (f"第 {page} 页要点" if zh else f"Page {page} Notes")
            else:
                label = f"第 {page} 页" if zh else f"Page {page}"
            raw_nodes.append(
                {
                    "id": nid,
                    "label": label,
                    "locator": page,
                    "level": 1,
                    "parent_id": "root",
                    "summary": "",
                    "kc_tags": list(p_kcs),
                }
            )
            edges.append({"source": "root", "target": nid, "relation": "section"})

    enriched = _attach_page_metrics(
        raw_nodes,
        unit_count=unit_count,
        ann_by_page=ann_by_page,
        mistakes_by_page=mistakes_by_page,
        kcs_by_page=kcs_by_page,
        telemetry=telemetry,
        exam_active=exam_ts is not None,
    )
    return {
        "material_id": material_id,
        "title": title,
        "unit": manifest.unit,
        "unit_count": unit_count,
        "mode": "outline",
        "has_ai_cache": has_ai_cache,
        "exam_date": exam_iso,
        "exam_days_left": exam_days_left,
        "exam_risk_summary": (
            _build_exam_risk_summary(enriched, all_at_risk_entry_ids)
            if exam_ts is not None
            else None
        ),
        "heatmap_summary": _summarize_heatmap(enriched),
        "nodes": enriched,
        "edges": edges,
        "generated_at": time.time(),
    }


def _prepare_ai_concept_map_context(
    store: ReadingStore,
    material_id: str,
    *,
    language: str = "zh",
) -> tuple[int, int, str]:
    manifest = store.manifest(material_id)
    unit_count = max(1, int(manifest.unit_count or 1))
    title = (manifest.title or manifest.filename or material_id).strip()
    outline = store.outline(material_id)
    annotations = store.annotations(material_id)
    zh = (language or "zh").lower().startswith("zh")

    # Prepare compact page-grounded context for the LLM
    outline_lines = [
        f"- [p.{getattr(e, 'locator', 1)}] (L{getattr(e, 'level', 1)}) {getattr(e, 'title', '')}"
        for e in outline[:40]
    ]
    ann_lines = [
        f"- [p.{getattr(a, 'locator', 1)}] {str(getattr(a, 'quote', '') or getattr(a, 'note', ''))[:100]}"
        for a in annotations[:20]
    ]
    sample_units: list[str] = []
    sample_step = max(1, unit_count // min(6, unit_count))
    for loc in list(range(1, unit_count + 1, sample_step))[:6]:
        try:
            txt = (store.unit_text(material_id, loc) or "").strip()
            if txt:
                sample_units.append(f"[p.{loc}] {txt[:350]}")
        except Exception:  # noqa: BLE001
            continue

    prompt = (
        f"You are building a concise, traceable study concept map for '{title}' ({unit_count} pages).\n"
        f"Language: {'Chinese (Simplified)' if zh else 'English'}.\n"
        "Return ONLY valid JSON with shape:\n"
        '{"nodes":[{"id":"c1","label":"...","locator":1,"level":1,"parent_id":"root","summary":"1 concise sentence"}],'
        '"edges":[{"source":"c1","target":"c2","relation":"prereq|derives|contrasts"}]}\n'
        "Rules: 6 to 16 key conceptual nodes; every locator MUST be an integer between 1 and "
        f"{unit_count}; level 1 for major pillars (parent_id='root') and level 2 for sub-concepts.\n\n"
        f"Outline:\n{chr(10).join(outline_lines) or '(none)'}\n\n"
        f"Annotations:\n{chr(10).join(ann_lines) or '(none)'}\n\n"
        f"Excerpts:\n{chr(10).join(sample_units) or '(none)'}"
    )
    return int(manifest.revision or 1), unit_count, prompt


def _finalize_ai_concept_map(
    store: ReadingStore,
    material_id: str,
    *,
    db_path: Path | None,
    language: str,
    revision: int,
    ai_nodes: list[dict[str, Any]],
    ai_edges: list[dict[str, str]],
) -> dict[str, Any]:
    if not ai_nodes:
        # Clean graceful degradation when LLM is unavailable
        return build_material_concept_map(
            store,
            material_id,
            db_path=db_path,
            language=language,
            mode="outline",
        )

    cache_payload = {
        "revision": revision,
        "generated_at": time.time(),
        "nodes": ai_nodes,
        "edges": ai_edges,
    }
    try:
        cache_path = _ai_cache_path(store, material_id)
        cache_path.write_text(json.dumps(cache_payload, ensure_ascii=False, indent=2), encoding="utf-8")
    except OSError:
        pass

    return build_material_concept_map(
        store,
        material_id,
        db_path=db_path,
        language=language,
        mode="ai",
    )


async def synthesize_ai_concept_map(
    store: ReadingStore,
    material_id: str,
    *,
    db_path: Path | None = None,
    language: str = "zh",
) -> dict[str, Any]:
    """Optional 1-click AI concept synthesis grounded to exact locators and cached per revision."""
    revision, unit_count, prompt = await asyncio.to_thread(
        _prepare_ai_concept_map_context,
        store,
        material_id,
        language=language,
    )

    ai_nodes: list[dict[str, Any]] = []
    ai_edges: list[dict[str, str]] = []

    try:
        from deeptutor.services.llm import get_llm_client

        client = get_llm_client()
        raw = await client.complete(
            [{"role": "user", "content": prompt}],
            temperature=0.2,
            max_tokens=1600,
        )
        m = re.search(r"\{.*\}", str(raw or ""), re.DOTALL)
        parsed = json.loads(m.group(0)) if m else {}
        if isinstance(parsed.get("nodes"), list):
            seen_ids: set[str] = set()
            for idx, item in enumerate(parsed["nodes"][:20], 1):
                if not isinstance(item, dict):
                    continue
                nid = str(item.get("id") or f"c_{idx}").strip()[:32]
                label = str(item.get("label") or "").strip()[:120]
                if not label or nid in seen_ids:
                    continue
                seen_ids.add(nid)
                try:
                    loc = max(1, min(unit_count, int(item.get("locator") or 1)))
                except (TypeError, ValueError):
                    loc = 1
                lvl = 1 if int(item.get("level") or 1) <= 1 else 2
                parent_id = str(item.get("parent_id") or "root").strip() or "root"
                ai_nodes.append(
                    {
                        "id": nid,
                        "label": label,
                        "locator": loc,
                        "level": lvl,
                        "parent_id": parent_id,
                        "summary": str(item.get("summary") or "").strip()[:160],
                        "kc_tags": [],
                    }
                )
            valid_ids = {"root"} | seen_ids
            for n in ai_nodes:
                if n["parent_id"] not in valid_ids or n["parent_id"] == n["id"]:
                    n["parent_id"] = "root"
                    n["level"] = 1
            if isinstance(parsed.get("edges"), list):
                for e in parsed["edges"][:32]:
                    if not isinstance(e, dict):
                        continue
                    src = str(e.get("source") or "").strip()
                    tgt = str(e.get("target") or "").strip()
                    if src in valid_ids and tgt in seen_ids and src != tgt:
                        ai_edges.append(
                            {
                                "source": src,
                                "target": tgt,
                                "relation": str(e.get("relation") or "relates").strip()[:24],
                            }
                        )
    except Exception as exc:  # noqa: BLE001
        logger.warning("AI concept map synthesis fell back to outline map: %s", exc)

    return await asyncio.to_thread(
        _finalize_ai_concept_map,
        store,
        material_id,
        db_path=db_path,
        language=language,
        revision=revision,
        ai_nodes=ai_nodes,
        ai_edges=ai_edges,
    )
