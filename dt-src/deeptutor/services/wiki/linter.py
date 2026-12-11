"""4-Rule Deterministic Reverse Memory Linter (0 LLM, < 5 ms/page)."""

from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import re
import sqlite3
import time
from typing import Any
import uuid

from deeptutor.capabilities.obsidian.vault import _WIKILINK_RE
from deeptutor.services.cognition.identity import scope_keys
from deeptutor.services.cognition.memory_claims import classify as classify_memory_claim
from deeptutor.services.cognition.memory_claims import evidence_conflict
from deeptutor.services.cognition.store import retention_and_mastery
from deeptutor.services.wiki.compiler import _read_kc_honest_state, _table_exists
from deeptutor.services.wiki.paths import ALLOWED_SUBJECT_IDS, validate_page_key
from deeptutor.services.wiki.schema import ensure_wiki_schema

VALID_LINT_STATUSES: frozenset[str] = frozenset({"acknowledged", "resolved", "dismissed"})
_SENTENCE_SPLIT_RE = re.compile(r"[。！？.!?\n]+")
_EVIDENCE_REF_RE = re.compile(r"(?:\[p\.\d+\]|evidence_id|ev_[A-Za-z0-9_]+|\[\[[^\]]+\]\])")


def _upsert_finding(
    conn: sqlite3.Connection,
    *,
    user_id: str,
    workspace_id: str,
    page_key: str,
    atlas_kc_id: str,
    rule_code: str,
    severity: str,
    summary: str,
    payload: dict[str, Any],
    dedup_key: str,
    now: float,
) -> tuple[bool, str]:
    existing = conn.execute(
        """SELECT finding_id, status FROM wiki_lint_findings
           WHERE user_id = ? AND workspace_id = ? AND dedup_key = ?""",
        (user_id, workspace_id, dedup_key),
    ).fetchone()
    payload_json = json.dumps(payload, ensure_ascii=False)
    if existing is not None:
        fid = str(existing[0])
        conn.execute(
            """UPDATE wiki_lint_findings
               SET page_key = ?, atlas_kc_id = ?, severity = ?, summary = ?,
                   payload_json = ?, updated_at = ?
               WHERE finding_id = ?""",
            (page_key, atlas_kc_id, severity, summary, payload_json, now, fid),
        )
        return False, fid

    fid = f"wlf_{uuid.uuid4().hex[:16]}"
    conn.execute(
        """INSERT INTO wiki_lint_findings (
               finding_id, user_id, workspace_id, page_key, atlas_kc_id,
               rule_code, severity, status, summary, payload_json,
               dedup_key, created_at, updated_at
           ) VALUES (?, ?, ?, ?, ?, ?, ?, 'open', ?, ?, ?, ?, ?)""",
        (
            fid,
            user_id,
            workspace_id,
            page_key,
            atlas_kc_id,
            rule_code,
            severity,
            summary,
            payload_json,
            dedup_key,
            now,
            now,
        ),
    )
    return True, fid


def _build_pitfall_card_preview(
    conn: sqlite3.Connection,
    *,
    user_id: str,
    workspace_id: str,
    kc_id: str,
    retention: float,
    lapses: int,
) -> str:
    parts: list[str] = [f"保持率 R={round(retention * 100)}%"]
    if lapses >= 2:
        parts.append(f"连续遗忘{lapses}次")

    if _table_exists(conn, "mistake_triage_tags"):
        row = conn.execute(
            """SELECT reason_dim, COUNT(*) AS c FROM mistake_triage_tags
               WHERE user_id = ? AND workspace_id = ? AND kc_id = ?
               GROUP BY reason_dim ORDER BY c DESC LIMIT 1""",
            (user_id, workspace_id, kc_id),
        ).fetchone()
        if row:
            dim_zh = {
                "formula_theorem_gap": "公式定理漏洞",
                "reasoning_derail_step_k": "思路偏航",
                "calculation_slip": "计算失误",
            }.get(str(row[0]), str(row[0]))
            parts.append(f"高频:{dim_zh}")

    if _table_exists(conn, "notebook_entries"):
        m_row = conn.execute(
            """SELECT question, confidence FROM notebook_entries
               WHERE knowledge_point_id = ? AND is_correct = 0
               ORDER BY COALESCE(confidence, 0) DESC, updated_at DESC LIMIT 1""",
            (kc_id,),
        ).fetchone()
        if m_row:
            q_snippet = " ".join(str(m_row[0] or "").split())[:60]
            if m_row[1] is not None and float(m_row[1]) >= 0.75:
                parts.append(f"高把握盲区:{q_snippet}")
            elif q_snippet:
                parts.append(q_snippet)

    card = " · ".join(parts)
    if len(card) > 180:
        card = card[:177].rstrip() + "..."
    return card


def _lint_fsrs_decay(
    conn: sqlite3.Connection,
    *,
    user_id: str,
    workspace_id: str,
    target_kc: str | None,
    now: float,
) -> list[dict[str, Any]]:
    if not _table_exists(conn, "learner_kc_state"):
        return []
    params: list[Any] = [user_id, workspace_id]
    kc_filter = ""
    if target_kc:
        kc_filter = " AND s.kc_id = ?"
        params.append(target_kc)
    rows = conn.execute(
        f"""SELECT s.*, COALESCE(k.display_name, s.kc_id) AS display_name
            FROM learner_kc_state s
            LEFT JOIN cognitive_kcs k ON k.kc_id = s.kc_id
            WHERE s.user_id = ? AND s.workspace_id = ?{kc_filter}""",  # nosec B608
        tuple(params),
    ).fetchall()

    results: list[dict[str, Any]] = []
    has_evidence = _table_exists(conn, "cognitive_evidence_log")
    for r in rows:
        d = dict(r)
        kc_id = str(d["kc_id"])
        if "." not in kc_id or kc_id.split(".", 1)[0] not in ALLOWED_SUBJECT_IDS:
            continue
        page_key = f"subjects/{kc_id.split('.', 1)[0]}/{kc_id}"
        try:
            validate_page_key(page_key)
        except ValueError:
            continue

        try:
            ret, m_live = retention_and_mastery(d, now)
        except Exception:
            ret, m_live = 1.0, float(d.get("bkt_p_known") or 0.0)
        lapses = int(d.get("fsrs_consecutive_lapses") or 0)
        verified_n = int(d.get("verified_attempts") or 0)
        epistemic_tier = str(d.get("epistemic_tier") or "unseen")

        transfer_relapse = False
        if has_evidence and (
            epistemic_tier in {"mastered_fresh", "mastered_decaying"}
            or int(d.get("transfer_verified") or 0) == 1
        ):
            t_row = conn.execute(
                """SELECT 1 FROM cognitive_evidence_log
                   WHERE user_id = ? AND workspace_id = ? AND kc_id = ?
                     AND voided_at IS NULL AND is_transfer = 1 AND is_correct = 0
                   ORDER BY observed_at DESC LIMIT 1""",
                (user_id, workspace_id, kc_id),
            ).fetchone()
            transfer_relapse = t_row is not None

        if verified_n <= 0 and lapses <= 0 and not transfer_relapse and epistemic_tier in {"", "unseen"}:
            continue

        if ret < 0.78 or lapses >= 2 or transfer_relapse:
            preview = _build_pitfall_card_preview(
                conn,
                user_id=user_id,
                workspace_id=workspace_id,
                kc_id=kc_id,
                retention=ret,
                lapses=lapses,
            )
            severity = "critical" if (lapses >= 2 or transfer_relapse or ret < 0.6) else "warning"
            results.append(
                {
                    "page_key": page_key,
                    "atlas_kc_id": kc_id,
                    "rule_code": "fsrs_decay_pitfall",
                    "severity": severity,
                    "summary": f"{d['display_name']} 记忆衰减或连续失误，已生成防坑卡",
                    "payload": {
                        "retrievability": round(float(ret), 4),
                        "m_live": round(float(m_live), 4),
                        "fsrs_consecutive_lapses": lapses,
                        "transfer_relapse": transfer_relapse,
                        "pitfall_card_preview": preview,
                    },
                    "dedup_key": f"fsrs_decay:{kc_id}",
                    "lint_status": "needs_review",
                }
            )
    return results


def _lint_contradictions(
    conn: sqlite3.Connection,
    *,
    user_id: str,
    workspace_id: str,
    pages: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    results: list[dict[str, Any]] = []
    for p in pages:
        user_md = str(p.get("user_section_md") or "")
        kc_id = str(p.get("atlas_kc_id") or "")
        if not user_md.strip():
            continue
        state = _read_kc_honest_state(conn, user_id=user_id, workspace_id=workspace_id, kc_id=kc_id)
        polarities_seen: set[str] = set()
        for raw_sent in _SENTENCE_SPLIT_RE.split(user_md):
            sent = raw_sent.strip()
            if not (4 <= len(sent) <= 240):
                continue
            claim = classify_memory_claim(sent, "L2", "wiki_user")
            if claim.polarity in {"positive_mastery", "negative_weakness"}:
                polarities_seen.add(claim.polarity)
            if kc_id and state.get("verified_attempts", 0) > 0:
                conflict = evidence_conflict(claim.polarity, state)
                if conflict in {"superseded_by_breakthrough", "superseded_by_decay"}:
                    digest = hashlib.sha256(sent.encode("utf-8")).hexdigest()[:12]
                    results.append(
                        {
                            "page_key": p["page_key"],
                            "atlas_kc_id": kc_id,
                            "rule_code": "contradiction_detected",
                            "severity": "warning",
                            "summary": f"个人笔记表述与最新掌握态冲突 ({conflict})",
                            "payload": {
                                "conflict_kind": conflict,
                                "sentence": sent,
                                "epistemic_tier": state["epistemic_tier"],
                                "m_live": state["m_live"],
                            },
                            "dedup_key": f"contradiction:{p['page_key']}:{digest}",
                            "lint_status": "contradiction_warning",
                        }
                    )
        if {"positive_mastery", "negative_weakness"} <= polarities_seen:
            results.append(
                {
                    "page_key": p["page_key"],
                    "atlas_kc_id": kc_id,
                    "rule_code": "contradiction_detected",
                    "severity": "info",
                    "summary": "个人笔记中同时存在「已掌握」与「仍薄弱」表述，建议核对修订",
                    "payload": {"conflict_kind": "intra_note_polarity"},
                    "dedup_key": f"contradiction_polarity:{p['page_key']}",
                    "lint_status": "contradiction_warning",
                }
            )
    return results


def _lint_cross_subject_elevation(
    conn: sqlite3.Connection,
    *,
    user_id: str,
    workspace_id: str,
) -> list[dict[str, Any]]:
    if not _table_exists(conn, "learner_kc_state"):
        return []
    from deeptutor.learning.atlas.offline_tutor_store import _load_bridges

    mastered_kcs = {
        str(r[0])
        for r in conn.execute(
            """SELECT kc_id FROM learner_kc_state
               WHERE user_id = ? AND workspace_id = ?
                 AND epistemic_tier IN ('provisional_mastered', 'mastered_fresh')""",
            (user_id, workspace_id),
        ).fetchall()
    }
    if not mastered_kcs:
        return []

    results: list[dict[str, Any]] = []
    for br in _load_bridges().values():
        k_high = str(br.get("local_sub_kc_id") or "").strip()
        if k_high not in mastered_kcs:
            continue
        for k_low_raw in br.get("target_sub_kc_ids") or ():
            k_low = str(k_low_raw or "").strip()
            if "." not in k_low:
                continue
            sid_low = k_low.split(".", 1)[0]
            if sid_low not in ALLOWED_SUBJECT_IDS:
                continue
            target_key = f"subjects/{sid_low}/{k_low}"
            try:
                validate_page_key(target_key)
            except ValueError:
                continue
            hook = str(br.get("bridge_hook_zh") or "").strip()
            trap = str(br.get("common_transfer_trap_zh") or "").strip()
            results.append(
                {
                    "page_key": target_key,
                    "atlas_kc_id": k_low,
                    "rule_code": "cross_subject_elevation",
                    "severity": "info",
                    "summary": f"高阶知识点 [[{k_high}]] 已掌握，可为当前前置页补充高阶升维视角",
                    "payload": {
                        "high_kc_id": k_high,
                        "wikilink": f"[[{k_high}]]",
                        "bridge_hook_zh": hook,
                        "common_transfer_trap_zh": trap,
                    },
                    "dedup_key": f"bridge_elev:{k_high}->{k_low}",
                    "lint_status": None,
                }
            )
    return results


def _lint_orphans_and_broken_links(
    conn: sqlite3.Connection,
    *,
    user_id: str,
    workspace_id: str,
    pages: list[dict[str, Any]],
    known_pages: set[str] | None = None,
) -> list[dict[str, Any]]:
    results: list[dict[str, Any]] = []
    if known_pages is None:
        known_pages = {p["page_key"] for p in pages} | {"index", "errors/index", "log"}

    for p in pages:
        user_md = str(p.get("user_section_md") or "")
        # (a) Broken [[wikilink]] targets (avoid noisy alerts on ordinary free-form study notes)
        for wm in _WIKILINK_RE.finditer(user_md):
            target = str(wm.group(1) or "").strip()
            if not target:
                continue
            target_exists = False
            if target in known_pages:
                target_exists = True
            elif "." in target:
                sid = target.split(".", 1)[0]
                if f"subjects/{sid}/{target}" in known_pages:
                    target_exists = True
                else:
                    try:
                        from deeptutor.learning.atlas.loader import get_atlas_registry

                        target_exists = get_atlas_registry().get_kc_or_none(target) is not None
                    except Exception:
                        pass
            if not target_exists:
                results.append(
                    {
                        "page_key": p["page_key"],
                        "atlas_kc_id": str(p.get("atlas_kc_id") or ""),
                        "rule_code": "orphan_or_broken_link",
                        "severity": "warning",
                        "summary": f"双链 [[{target}]] 未找到对应 Wiki 页或知识点",
                        "payload": {"kind": "broken_wikilink", "target": target},
                        "dedup_key": f"broken_link:{p['page_key']}:{target}",
                        "lint_status": "broken_link",
                    }
                )

    # (c) PdfPreciseAnchor drift / missing material
    if _table_exists(conn, "pdf_precise_anchors"):
        try:
            from deeptutor.reading.store import ReadingStore

            rstore = ReadingStore()
        except Exception:
            rstore = None
        if rstore is not None:
            for ar in conn.execute(
                """SELECT anchor_id, material_id, pdf_sha256, page_1based
                   FROM pdf_precise_anchors
                   WHERE user_id = ? AND (content_workspace_id = ? OR ? = 'default')
                   LIMIT 200""",
                (user_id, workspace_id, workspace_id),
            ).fetchall():
                aid, mid, sha = str(ar[0]), str(ar[1]), str(ar[2] or "")
                pg = int(ar[3])
                missing = not rstore.exists(mid)
                sha_mismatch = False
                if not missing and sha:
                    try:
                        m_sha = str(rstore.manifest(mid).source_hash or "")
                        if m_sha and not (
                            m_sha.lower().startswith(sha.lower())
                            or sha.lower().startswith(m_sha.lower())
                        ):
                            sha_mismatch = True
                    except Exception:
                        pass
                if missing or sha_mismatch:
                    reason = "missing_material" if missing else "pdf_sha256_mismatch"
                    results.append(
                        {
                            "page_key": "index",
                            "atlas_kc_id": "",
                            "rule_code": "orphan_or_broken_link",
                            "severity": "warning",
                            "summary": f"PDF 精确锚点 {aid} 失效 ({reason})",
                            "payload": {
                                "kind": reason,
                                "anchor_id": aid,
                                "material_id": mid,
                                "page_1based": pg,
                            },
                            "dedup_key": f"anchor_broken:{aid}",
                            "lint_status": "broken_link",
                        }
                    )

    return results


def list_lint_findings(
    conn: sqlite3.Connection,
    *,
    user_id: str | None = None,
    workspace_id: str | None = None,
    status: str | None = None,
    rule_code: str | None = None,
    page_key: str | None = None,
) -> list[dict[str, Any]]:
    """List persisted ``wiki_lint_findings`` scoped by ``(user_id, workspace_id)``."""
    ensure_wiki_schema(conn)
    uid, ws = scope_keys(user_id, workspace_id)
    clauses = ["user_id = ?", "workspace_id = ?"]
    params: list[Any] = [uid, ws]
    if status:
        clauses.append("status = ?")
        params.append(status)
    if rule_code:
        clauses.append("rule_code = ?")
        params.append(rule_code)
    if page_key:
        clauses.append("page_key = ?")
        params.append(page_key)
    where = " AND ".join(clauses)
    prev_rf = conn.row_factory
    conn.row_factory = sqlite3.Row
    try:
        rows = conn.execute(
            f"""SELECT finding_id, page_key, atlas_kc_id, rule_code, severity, status,
                       summary, payload_json, dedup_key, created_at, updated_at
                FROM wiki_lint_findings
                WHERE {where}
                ORDER BY updated_at DESC LIMIT 200""",  # nosec B608
            tuple(params),
        ).fetchall()
        out: list[dict[str, Any]] = []
        for r in rows:
            d = dict(r)
            try:
                d["payload"] = json.loads(d.pop("payload_json") or "{}")
            except (TypeError, ValueError):
                d["payload"] = {}
            out.append(d)
        return out
    finally:
        conn.row_factory = prev_rf


def run_wiki_lint(
    conn: sqlite3.Connection,
    *,
    user_id: str | None = None,
    workspace_id: str | None = None,
    wiki_root: Path | None = None,
    page_key: str | None = None,
) -> dict[str, Any]:
    """Run all 4 deterministic Lint rules and update ``wiki_lint_findings`` + ``wiki_pages.lint_status``."""
    del wiki_root
    ensure_wiki_schema(conn)
    uid, ws = scope_keys(user_id, workspace_id)
    now = time.time()

    target_kc: str | None = None
    if page_key:
        parsed = validate_page_key(page_key)
        target_kc = parsed.atlas_kc_id or None

    prev_rf = conn.row_factory
    conn.row_factory = sqlite3.Row
    try:
        all_pages = [
            dict(r)
            for r in conn.execute(
                "SELECT * FROM wiki_pages WHERE user_id = ? AND workspace_id = ?",
                (uid, ws),
            ).fetchall()
        ]
        all_known_pages = {str(p["page_key"]) for p in all_pages} | {
            "index",
            "errors/index",
            "log",
        }
        if page_key:
            pages = [p for p in all_pages if p["page_key"] == page_key]
        else:
            pages = all_pages

        candidates: list[dict[str, Any]] = []
        candidates.extend(
            _lint_fsrs_decay(conn, user_id=uid, workspace_id=ws, target_kc=target_kc, now=now)
        )
        candidates.extend(
            _lint_contradictions(conn, user_id=uid, workspace_id=ws, pages=pages)
        )
        candidates.extend(
            _lint_cross_subject_elevation(conn, user_id=uid, workspace_id=ws)
        )
        candidates.extend(
            _lint_orphans_and_broken_links(
                conn,
                user_id=uid,
                workspace_id=ws,
                pages=pages,
                known_pages=all_known_pages,
            )
        )

        created = 0
        updated = 0
        page_lint_priority = {
            "needs_review": 3,
            "contradiction_warning": 2,
            "broken_link": 1,
            "clean": 0,
        }
        page_status_updates: dict[str, str] = {}

        for cand in candidates:
            is_new, _ = _upsert_finding(
                conn,
                user_id=uid,
                workspace_id=ws,
                page_key=cand["page_key"],
                atlas_kc_id=cand["atlas_kc_id"],
                rule_code=cand["rule_code"],
                severity=cand["severity"],
                summary=cand["summary"],
                payload=cand["payload"],
                dedup_key=cand["dedup_key"],
                now=now,
            )
            if is_new:
                created += 1
            else:
                updated += 1
            desired_status = cand.get("lint_status")
            if desired_status:
                pk = cand["page_key"]
                cur = page_status_updates.get(pk, "clean")
                if page_lint_priority.get(desired_status, 0) > page_lint_priority.get(cur, 0):
                    page_status_updates[pk] = desired_status

        for pk, new_status in page_status_updates.items():
            conn.execute(
                """UPDATE wiki_pages
                   SET lint_status = ?, updated_at = ?
                   WHERE user_id = ? AND workspace_id = ? AND page_key = ?""",
                (new_status, now, uid, ws, pk),
            )
        conn.execute(
            """UPDATE wiki_pages
               SET is_dirty = 1, updated_at = ?
               WHERE user_id = ? AND workspace_id = ? AND page_key = 'index'""",
            (now, uid, ws),
        )

        all_open = list_lint_findings(
            conn, user_id=uid, workspace_id=ws, status="open", page_key=page_key
        )
        by_rule: dict[str, int] = {}
        for item in all_open:
            rc = str(item["rule_code"])
            by_rule[rc] = by_rule.get(rc, 0) + 1

        return {
            "checked_pages": len(pages),
            "findings_created": created,
            "findings_updated": updated,
            "open_count": len(all_open),
            "by_rule": by_rule,
            "findings": all_open,
        }
    finally:
        conn.row_factory = prev_rf


def update_lint_finding_status(
    conn: sqlite3.Connection,
    finding_id: str,
    *,
    status: str,
    user_id: str | None = None,
    workspace_id: str | None = None,
) -> dict[str, Any]:
    """Update a lint finding status to ``acknowledged``, ``resolved``, or ``dismissed``."""
    ensure_wiki_schema(conn)
    uid, ws = scope_keys(user_id, workspace_id)
    clean_status = str(status or "").strip().lower()
    if clean_status not in VALID_LINT_STATUSES:
        raise ValueError(f"Invalid lint status: {status!r}")

    now = time.time()
    prev_rf = conn.row_factory
    conn.row_factory = sqlite3.Row
    try:
        row = conn.execute(
            """SELECT * FROM wiki_lint_findings
               WHERE finding_id = ? AND user_id = ? AND workspace_id = ?""",
            (str(finding_id or "").strip(), uid, ws),
        ).fetchone()
        if row is None:
            raise KeyError(f"Lint finding not found: {finding_id!r}")
        conn.execute(
            "UPDATE wiki_lint_findings SET status = ?, updated_at = ? WHERE finding_id = ?",
            (clean_status, now, row["finding_id"]),
        )
        pk = str(row["page_key"])
        remaining = conn.execute(
            """SELECT COUNT(*) FROM wiki_lint_findings
               WHERE user_id = ? AND workspace_id = ? AND page_key = ? AND status = 'open'""",
            (uid, ws, pk),
        ).fetchone()
        if remaining and int(remaining[0]) == 0:
            conn.execute(
                "UPDATE wiki_pages SET lint_status = 'clean', updated_at = ? WHERE user_id = ? AND workspace_id = ? AND page_key = ?",
                (now, uid, ws, pk),
            )
        conn.execute(
            """UPDATE wiki_pages
               SET is_dirty = 1, updated_at = ?
               WHERE user_id = ? AND workspace_id = ? AND page_key = 'index'""",
            (now, uid, ws),
        )
        updated = conn.execute(
            "SELECT * FROM wiki_lint_findings WHERE finding_id = ?",
            (row["finding_id"],),
        ).fetchone()
        assert updated is not None
        d = dict(updated)
        d["payload"] = json.loads(d.pop("payload_json") or "{}")
        return d
    finally:
        conn.row_factory = prev_rf


__all__ = [
    "VALID_LINT_STATUSES",
    "list_lint_findings",
    "run_wiki_lint",
    "update_lint_finding_status",
]
