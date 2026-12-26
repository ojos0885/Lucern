"""Unified Card Inbox (SAQUET atomic gate + soft daily cap + Leech Sweeper) — R82-B1.

Design invariants:
1. Every candidate flashcard from Chat, Reading, Paper Mode, Image Occlusion, or
   Video passes through ``practice_staged_cards`` (Card Inbox) before entering the
   formal FSRS-6 review queue, preventing AI card-bloat & Day-14 deck burnout.
2. Pre-staging runs ``card_quality.audit_card_candidate`` (SAQUET / Minimum
   Information Principle) and computes a deterministic dedup fingerprint so the
   same concept is never spammed twice.
3. Soft daily cap (``DAILY_SOFT_CAP = 15``): tracks cards accepted today and
   surfaces a gentle "Less is more" advisory without hard-locking power users.
4. Leech Sweeper: surfaces active cards with ``lapses >= 4`` (or ``wrong_count >= 4``)
   offering 1-click **Suspend** or **Split into 2 Atomic Cards** (100% deterministic
   0-Token clause/premise split routed cleanly back into Card Inbox).
"""

from __future__ import annotations

from contextlib import closing
import hashlib
import json
from pathlib import Path
import re
import sqlite3
import time
from typing import Any, Literal
import unicodedata
import uuid

from deeptutor.services.practice.card_quality import (
    audit_card_candidate,
    set_card_suspended,
)
from deeptutor.services.practice.closed_loop_engine.pedagogy import (
    ensure_closed_loop_tables,
)
from deeptutor.services.practice.scheduler import DAY
from deeptutor.services.practice.storage import initialize_practice

DAILY_SOFT_CAP = 15
LEECH_LAPSE_THRESHOLD = 4
SourceKind = Literal[
    "chat",
    "reading",
    "paper",
    "image_occlusion",
    "video",
    "leech_split",
    "web_ai_bridge",
    "synergy",
    "goal_graded_planner",
    "knowledge_sheet",
]
MAX_OCCLUSION_IMAGE_CHARS = 1_500_000
MAX_OCCLUSION_BOXES = 24


def _card_fingerprint(
    question: str,
    answer: str,
    material_id: str,
    source_kind: str,
    *,
    question_type: str = "fill_in_blank",
    locator: int = 0,
    occlusion: dict[str, Any] | None = None,
) -> str:
    """Identity precedes display condensation. Source is provenance, not identity."""
    def normalize(text: str) -> str:
        return unicodedata.normalize("NFC", re.sub(r"\s+", " ", (text or "").strip()))

    region = [int(locator or 0), occlusion] if occlusion else None
    raw = json.dumps(
        [(material_id or "").strip(), question_type, normalize(question), normalize(answer), region],
        ensure_ascii=False, sort_keys=True, separators=(",", ":"),
    )
    return "v2:" + hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _record_source(conn: sqlite3.Connection, draft_id: str, source: dict[str, Any]) -> None:
    fields = (
        source["source_kind"], (source.get("session_id") or "card_inbox_session").strip(),
        (source.get("turn_id") or "").strip(), (source.get("material_id") or "").strip(),
        (source.get("material_title") or "").strip()[:240], max(0, int(source.get("locator") or 0)),
        (source.get("source_excerpt") or "").strip()[:2000],
    )
    key = hashlib.sha256(json.dumps(fields, ensure_ascii=False).encode("utf-8")).hexdigest()
    conn.execute(
        """INSERT INTO practice_staged_card_sources (
               draft_id, source_key, source_kind, session_id, turn_id, material_id,
               material_title, locator, source_excerpt, created_at
           ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
           ON CONFLICT(draft_id, source_key) DO NOTHING""",
        (draft_id, key, *fields, source["created_at"]),
    )


def _find_active_card(
    conn: sqlite3.Connection, fp: str, material_id: str, question_type: str,
) -> sqlite3.Row | None:
    row = conn.execute(
        """SELECT * FROM practice_staged_cards
           WHERE fingerprint=? AND substr(fingerprint, 1, 3) = 'v2:'
             AND status IN ('pending','accepted','auto_enqueued')""", (fp,),
    ).fetchone()
    if row is not None:
        return row
    # Compare actual legacy content under the writer lock. A truncated legacy hash is
    # never enough to merge cards. Promote only the matching row, leaving history intact.
    for row in conn.execute(
        """SELECT * FROM practice_staged_cards
           WHERE (fingerprint='' OR length(fingerprint)=24) AND material_id=? AND question_type=?
             AND status IN ('pending','accepted','auto_enqueued') ORDER BY created_at DESC""",
        (material_id.strip(), question_type),
    ):
        try:
            region = json.loads(row["occlusion_json"] or "null")
        except ValueError:
            continue
        if fp == _card_fingerprint(
            row["question"], row["correct_answer"], row["material_id"], row["source_kind"],
            question_type=question_type, locator=row["locator"], occlusion=region,
        ):
            conn.execute("UPDATE practice_staged_cards SET fingerprint=? WHERE draft_id=?",
                         (fp, row["draft_id"]))
            _record_source(conn, row["draft_id"], dict(row))
            return row
    return None


def _has_unclosed_latex(text: str) -> bool:
    """Return True if *text* ends inside an unclosed `$...$` or `$$...$$` math span."""
    idx = 0
    n = len(text)
    in_display = False
    in_inline = False
    while idx < n:
        ch = text[idx]
        if ch == "\\" and idx + 1 < n:
            idx += 2
            continue
        if ch == "$":
            if idx + 1 < n and text[idx + 1] == "$" and not in_inline:
                in_display = not in_display
                idx += 2
                continue
            if not in_display:
                in_inline = not in_inline
                idx += 1
                continue
        idx += 1
    return in_inline or in_display


def _safe_latex_truncate(text: str, max_len: int = 120, hard_cap: int = 240) -> str:
    """Truncate *text* near *max_len* without ever splitting a `$...$` or `$$...$$` formula."""
    from deeptutor.utils.latex.text_safe import truncate_math_safe

    return truncate_math_safe(
        text or "",
        max_len,
        suffix="",
        overflow_budget=max(48, hard_cap - max_len),
    ).rstrip()


def _condense_atomic_answer(answer: str, *, is_occlusion: bool = False) -> str:
    cleaned = re.sub(r"\s+", " ", (answer or "").strip())
    if is_occlusion or len(cleaned) <= 120:
        return cleaned
    # Keep first complete sentence/clause when a raw answer is overly verbose,
    # never slicing inside `$...$` / `$$...$$` LaTeX delimiters (V2-P2 §4.3).
    parts = re.split(r"(?<=[。！？.!?;；])\s*", cleaned)
    first = (parts[0] or cleaned).strip()
    if len(first) >= 6 and not _has_unclosed_latex(first):
        return _safe_latex_truncate(first, max_len=120)
    return _safe_latex_truncate(cleaned, max_len=120)


def _normalize_occlusion_payload(occlusion: dict[str, Any] | None) -> dict[str, Any] | None:
    if not isinstance(occlusion, dict):
        return None
    image_data_url = str(occlusion.get("image_data_url") or "").strip()
    if not image_data_url or not image_data_url.startswith("data:image/"):
        raise ValueError("Image occlusion requires a valid data:image/* crop.")
    if len(image_data_url) > MAX_OCCLUSION_IMAGE_CHARS:
        raise ValueError("Image occlusion crop exceeds size limit.")
    raw_boxes = occlusion.get("boxes")
    if not isinstance(raw_boxes, list) or not raw_boxes:
        raise ValueError("Image occlusion requires at least one mask box.")
    boxes: list[dict[str, Any]] = []
    for idx, raw in enumerate(raw_boxes[:MAX_OCCLUSION_BOXES]):
        if not isinstance(raw, dict):
            continue
        try:
            x0 = max(0.0, min(1.0, float(raw.get("x0", 0.0))))
            y0 = max(0.0, min(1.0, float(raw.get("y0", 0.0))))
            x1 = max(0.0, min(1.0, float(raw.get("x1", 0.0))))
            y1 = max(0.0, min(1.0, float(raw.get("y1", 0.0))))
        except (TypeError, ValueError):
            continue
        x0, x1 = sorted((x0, x1))
        y0, y1 = sorted((y0, y1))
        if (x1 - x0) < 0.01 or (y1 - y0) < 0.01:
            continue
        boxes.append(
            {
                "id": str(raw.get("id") or f"mask_{idx + 1}")[:40],
                "x0": round(x0, 4),
                "y0": round(y0, 4),
                "x1": round(x1, 4),
                "y1": round(y1, 4),
                "label": str(raw.get("label") or "").strip()[:120],
            }
        )
    if not boxes:
        raise ValueError("No valid mask boxes provided for image occlusion.")
    mode = str(occlusion.get("mode") or "hide_all_guess_one").strip()
    if mode not in {"hide_all_guess_one", "hide_one_guess_one", "hide_all_guess_all"}:
        mode = "hide_all_guess_one"
    raw_bbox = occlusion.get("bbox")
    bbox = (
        [int(v) for v in raw_bbox[:4]]
        if isinstance(raw_bbox, list) and len(raw_bbox) == 4
        else None
    )
    active_box_id = str(occlusion.get("active_box_id") or boxes[0]["id"])[:40]
    return {
        "image_data_url": image_data_url,
        "boxes": boxes,
        "active_box_id": active_box_id,
        "mode": mode,
        "bbox": bbox,
        "locator": int(occlusion.get("locator") or 0),
        "material_id": str(occlusion.get("material_id") or "").strip(),
    }


def stage_card_to_inbox(
    db_path: Path,
    *,
    question: str,
    correct_answer: str,
    explanation: str = "",
    source_excerpt: str = "",
    source_kind: SourceKind = "chat",
    question_type: str = "fill_in_blank",
    session_id: str = "",
    turn_id: str = "",
    material_id: str = "",
    material_title: str = "",
    locator: int = 0,
    knowledge_point_id: str = "",
    occlusion: dict[str, Any] | None = None,
    previous_outline_pair: tuple[str, str] | None = None,
) -> dict[str, Any]:
    """Validate via SAQUET, deduplicate, and stage one candidate card into Card Inbox."""
    q_clean = (question or "").strip()
    is_occlusion = source_kind == "image_occlusion" or occlusion is not None
    a_clean = _condense_atomic_answer(correct_answer, is_occlusion=is_occlusion)
    if not q_clean or not a_clean:
        raise ValueError("Both question and answer are required to stage a card.")

    norm_occlusion = _normalize_occlusion_payload(occlusion) if occlusion is not None else None
    if norm_occlusion is not None:
        question_type = "image_occlusion"
        source_kind = "image_occlusion"

    # SAQUET pre-ingestion quality audit (for occlusion cards, skip verbatim-copy penalty)
    audit = audit_card_candidate(
        question=q_clean,
        correct_answer=a_clean,
        source_excerpt="" if is_occlusion else (source_excerpt or ""),
    )
    quality_score = int(audit.get("score") or 80)
    quality_issues = list(audit.get("issues") or [])
    if is_occlusion:
        quality_score = max(85, quality_score)

    fp = _card_fingerprint(
        q_clean,
        correct_answer,
        material_id,
        source_kind,
        question_type=question_type,
        locator=int(locator or 0),
        occlusion=norm_occlusion,
    )
    now = time.time()
    draft_id = f"inbox_{uuid.uuid4().hex[:14]}"
    occ_json = (
        json.dumps(norm_occlusion, ensure_ascii=False, separators=(",", ":"))
        if norm_occlusion is not None
        else ""
    )

    db_path.parent.mkdir(parents=True, exist_ok=True)
    from deeptutor.services.storage.sqlite_conn import connect_sqlite

    with closing(connect_sqlite(db_path, timeout=8.0, row_factory=sqlite3.Row)) as conn, conn:
        ensure_closed_loop_tables(conn)
        conn.execute("BEGIN IMMEDIATE")
        source = {
            "source_kind": source_kind, "session_id": session_id, "turn_id": turn_id,
            "material_id": material_id, "material_title": material_title, "locator": locator,
            "source_excerpt": source_excerpt, "created_at": now,
        }
        existing = _find_active_card(conn, fp, material_id, question_type)
        if existing is None and source_kind == "outline_bilink" and previous_outline_pair:
            old_fp = _card_fingerprint(*previous_outline_pair, material_id, source_kind)
            existing = _find_active_card(conn, old_fp, material_id, "fill_in_blank")
        if existing is not None:
            _record_source(conn, existing["draft_id"], source)
            return {
                "draft_id": str(existing["draft_id"]),
                "deduplicated": True,
                "status": str(existing["status"]),
                "quality_score": int(existing["quality_score"] or quality_score),
                "quality_issues": quality_issues,
                "source_kind": str(existing["source_kind"] or source_kind),
            }

        conn.execute(
            """INSERT INTO practice_staged_cards(
                draft_id, session_id, turn_id, material_id, material_title, locator,
                knowledge_point_id, question, question_type, correct_answer,
                explanation, source_excerpt, status, committed_entry_id, created_at, decided_at,
                source_kind, quality_score, quality_issues_json, occlusion_json, fingerprint
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'pending', NULL, ?, NULL, ?, ?, ?, ?, ?)""",
            (
                draft_id,
                (session_id or "card_inbox_session").strip(),
                (turn_id or "").strip(),
                (material_id or "").strip(),
                (material_title or "").strip()[:240],
                max(0, int(locator or 0)),
                (knowledge_point_id or "").strip()[:120],
                q_clean[:2000],
                question_type[:32],
                a_clean[:600],
                (explanation or "").strip()[:3000],
                (source_excerpt or "").strip()[:2000],
                now,
                source_kind,
                quality_score,
                json.dumps(quality_issues, ensure_ascii=False),
                occ_json,
                fp,
            ),
        )
        _record_source(conn, draft_id, source)

    return {
        "draft_id": draft_id,
        "deduplicated": False,
        "status": "pending",
        "source_kind": source_kind,
        "question_type": question_type,
        "question": q_clean[:2000],
        "correct_answer": a_clean[:600],
        "quality_score": quality_score,
        "quality_issues": quality_issues,
        "occlusion": norm_occlusion,
        "created_at": now,
    }


def stage_image_occlusion_set(
    db_path: Path,
    *,
    image_data_url: str,
    boxes: list[dict[str, Any]],
    mode: str = "hide_all_guess_one",
    title: str = "",
    material_id: str = "",
    material_title: str = "",
    locator: int = 0,
    bbox: list[int] | None = None,
    language: str = "zh",
) -> dict[str, Any]:
    """Create atomic Hide-All-Guess-One (or single combined) occlusion cards in Card Inbox."""
    zh = (language or "zh").lower().startswith("zh")
    norm_base = _normalize_occlusion_payload(
        {
            "image_data_url": image_data_url,
            "boxes": boxes,
            "mode": mode,
            "bbox": bbox,
            "locator": locator,
            "material_id": material_id,
        }
    )
    assert norm_base is not None
    valid_boxes = norm_base["boxes"]
    base_label = (title or material_title or ("图解遮挡记忆" if zh else "Diagram Occlusion")).strip()[:120]

    created: list[dict[str, Any]] = []
    if mode == "hide_all_guess_all":
        labels = [b["label"] or f"#{idx + 1}" for idx, b in enumerate(valid_boxes)]
        q_text = (
            f"【图像遮挡】补全「{base_label}」中被遮挡的全部 {len(valid_boxes)} 处标注"
            if zh
            else f"[Image Occlusion] Recall all {len(valid_boxes)} masked labels in '{base_label}'"
        )
        ans_text = " / ".join(labels)[:400]
        created.append(
            stage_card_to_inbox(
                db_path,
                question=q_text,
                correct_answer=ans_text,
                explanation=(
                    f"共 {len(valid_boxes)} 处遮挡区域（点击遮挡块核对）"
                    if zh
                    else f"{len(valid_boxes)} occluded regions (click masks to reveal)"
                ),
                source_kind="image_occlusion",
                question_type="image_occlusion",
                material_id=material_id,
                material_title=material_title or base_label,
                locator=locator,
                occlusion=norm_base,
            )
        )
    else:
        # Hide-All-Guess-One / Hide-One-Guess-One: 1 atomic card per masked target box (cap 12 per snip)
        for idx, target in enumerate(valid_boxes[:12]):
            target_label = target["label"] or (f"遮挡区域 #{idx + 1}" if zh else f"Masked region #{idx + 1}")
            q_text = (
                f"【图像遮挡 #{idx + 1}/{min(len(valid_boxes), 12)}】回忆「{base_label}」高亮遮挡处的名称/公式"
                if zh
                else f"[Image Occlusion #{idx + 1}/{min(len(valid_boxes), 12)}] Recall the highlighted masked label in '{base_label}'"
            )
            occ_item = dict(norm_base)
            occ_item["active_box_id"] = target["id"]
            created.append(
                stage_card_to_inbox(
                    db_path,
                    question=q_text,
                    correct_answer=target_label,
                    explanation=(
                        f"原图坐标定位 p.{locator} · 点击高亮遮挡块即可核对答案"
                        if zh and locator > 0
                        else f"Grounded at p.{locator} · click the highlighted mask to reveal"
                    ),
                    source_kind="image_occlusion",
                    question_type="image_occlusion",
                    material_id=material_id,
                    material_title=material_title or base_label,
                    locator=locator,
                    occlusion=occ_item,
                )
            )
    return {
        "created_count": sum(1 for item in created if not item.get("deduplicated")),
        "total_cards": len(created),
        "cards": created,
    }


def list_active_leeches(
    db_path: Path,
    *,
    lapse_threshold: int = LEECH_LAPSE_THRESHOLD,
    limit: int = 20,
    allowed_material_ids: set[str] | None = None,
) -> list[dict[str, Any]]:
    """Return active non-suspended cards with >= lapse_threshold lapses or wrong attempts."""
    if not db_path.exists():
        return []
    from deeptutor.multi_user.learning_access import (
        assigned_reading_material_ids,
        notebook_entry_acl_sql,
        notebook_entry_material_sql,
    )

    threshold = max(2, int(lapse_threshold))
    allowed = (
        allowed_material_ids
        if allowed_material_ids is not None
        else assigned_reading_material_ids()
    )
    acl_sql, acl_params = notebook_entry_acl_sql(allowed, alias="n")
    with closing(sqlite3.connect(db_path, timeout=6)) as conn:
        conn.row_factory = sqlite3.Row
        has_state = bool(
            conn.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='practice_review_state'"
            ).fetchone()
        )
        has_nb = bool(
            conn.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='notebook_entries'"
            ).fetchone()
        )
        if not (has_state and has_nb):
            return []
        initialize_practice(conn)
        from deeptutor.services.practice.learner_model import paper_digest_entry_sql

        paper_digest_sql = paper_digest_entry_sql(conn, alias="n")
        rows = conn.execute(
            f"""SELECT
                   n.id AS entry_id,
                   n.question,
                   n.correct_answer,
                   n.explanation,
                   ({notebook_entry_material_sql()}) AS material_id,
                   n.material_title,
                   n.knowledge_point_id,
                   COALESCE(r.lapses, 0) AS lapses,
                   COALESCE(r.review_count, 0) AS review_count,
                   COALESCE(r.stability, 1.0) AS stability,
                   COALESCE(r.suspended, 0) AS suspended
               FROM notebook_entries n
               JOIN practice_review_state r ON r.entry_id = n.id
               WHERE COALESCE(r.suspended, 0) = 0
                 AND NOT ({paper_digest_sql})
                 AND COALESCE(r.lapses, 0) >= ?
                 {acl_sql}
               ORDER BY r.lapses DESC, r.review_count DESC
               LIMIT ?""",  # nosec B608 - fixed scope SQL; values bound
            (threshold, *acl_params, max(1, min(50, int(limit)))),
        ).fetchall()
    return [
        {
            "entry_id": int(r["entry_id"]),
            "question": str(r["question"] or ""),
            "correct_answer": str(r["correct_answer"] or ""),
            "explanation": str(r["explanation"] or ""),
            "material_id": str(r["material_id"] or ""),
            "material_title": str(r["material_title"] or ""),
            "knowledge_point_id": str(r["knowledge_point_id"] or ""),
            "lapses": int(r["lapses"] or 0),
            "review_count": int(r["review_count"] or 0),
            "stability": round(float(r["stability"] or 1.0), 2),
        }
        for r in rows
    ]


def get_card_inbox_overview(
    db_path: Path,
    *,
    limit: int = 25,
    language: str = "zh",
    allowed_material_ids: set[str] | None = None,
) -> dict[str, Any]:
    """Return unified Card Inbox payload: pending items, soft daily cap stats, and active Leeches."""
    zh = (language or "zh").lower().startswith("zh")
    if not db_path.exists():
        return {
            "items": [],
            "pending_count": 0,
            "accepted_today_count": 0,
            "daily_soft_cap": DAILY_SOFT_CAP,
            "over_daily_soft_cap": False,
            "advisory": "",
            "leeches": [],
            "leech_count": 0,
        }

    from deeptutor.services.practice.material_scope import staged_predicate

    now = time.time()
    day_start = now - DAY
    with closing(sqlite3.connect(db_path, timeout=6)) as conn:
        conn.row_factory = sqlite3.Row
        ensure_closed_loop_tables(conn)
        condition, acl_params = staged_predicate(allowed_material_ids, connection=conn)
        rows = conn.execute(
            f"""SELECT * FROM practice_staged_cards c
               WHERE status = 'pending'
                  AND ({condition})
               ORDER BY created_at DESC LIMIT ?""",  # nosec B608 - fixed scope SQL; values bound
            (*acl_params, max(1, min(100, int(limit)))),
        ).fetchall()
        sources: dict[str, list[dict[str, Any]]] = {}
        if rows:
            ids = [row["draft_id"] for row in rows]
            placeholders = ",".join("?" for _ in ids)
            for source in conn.execute(
                f"""SELECT draft_id, source_kind, session_id, turn_id, locator, created_at
                    FROM practice_staged_card_sources WHERE draft_id IN ({placeholders})
                    ORDER BY created_at""", ids,
            ):
                sources.setdefault(source["draft_id"], []).append(dict(source))
        pending_count = int(
            conn.execute(
                f"SELECT COUNT(*) FROM practice_staged_cards c WHERE status = 'pending' AND ({condition})",  # nosec B608
                acl_params,
            ).fetchone()[0]
            or 0
        )
        accepted_today = int(
            conn.execute(
                f"""SELECT COUNT(*) FROM practice_staged_cards c
                   WHERE status IN ('accepted', 'auto_enqueued')
                     AND COALESCE(decided_at, created_at) >= ?
                      AND ({condition})""",  # nosec B608 - fixed scope SQL; values bound
                (day_start, *acl_params),
            ).fetchone()[0]
            or 0
        )

    items: list[dict[str, Any]] = []
    for row in rows:
        d = dict(row)
        d["sources"] = sources.get(d["draft_id"], [])
        try:
            d["quality_issues"] = json.loads(d.get("quality_issues_json") or "[]")
        except ValueError:
            d["quality_issues"] = []
        occ_raw = d.get("occlusion_json") or ""
        try:
            d["occlusion"] = json.loads(occ_raw) if occ_raw else None
        except ValueError:
            d["occlusion"] = None
        items.append(d)

    leeches = list_active_leeches(db_path, limit=15, allowed_material_ids=allowed_material_ids)
    over_cap = accepted_today >= DAILY_SOFT_CAP
    advisory = ""
    if over_cap:
        advisory = (
            f"今日已收卡 {accepted_today} 张（建议上限 {DAILY_SOFT_CAP} 张）。少即是多，优先留存最关键的原子卡，避免复习队列堆积。"
            if zh
            else f"Accepted {accepted_today} cards in the last 24h (recommended soft cap: {DAILY_SOFT_CAP}). Less is more — keep only high-value atomic cards."
        )
    return {
        "items": items,
        "pending_count": pending_count,
        "accepted_today_count": accepted_today,
        "daily_soft_cap": DAILY_SOFT_CAP,
        "over_daily_soft_cap": over_cap,
        "advisory": advisory,
        "leeches": leeches,
        "leech_count": len(leeches),
    }


def suspend_leech_card(db_path: Path, entry_id: int) -> dict[str, Any]:
    """1-click suspend a stubborn Leech card so it stops draining review energy."""
    res = set_card_suspended(db_path, int(entry_id), suspended=True)
    return {"entry_id": int(entry_id), "suspended": True, **res}
