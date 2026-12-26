from __future__ import annotations

from contextlib import closing
from pathlib import Path
import re
import sqlite3
import time
from typing import Any
from urllib.parse import quote

from deeptutor.services.practice.card_inbox import stage_card_to_inbox
from deeptutor.services.storage.sqlite_conn import connect_sqlite

_WIKILINK_RE = re.compile(r"\[\[([^\]|#\r\n]+?)(?:#[pP]\.?(\d+))?(?:\|([^\]\r\n]+))?\]\]")


_PAGE_REF_RE = re.compile(r"(?:\[(?:p\.?|page\s*)(\d+)\]|第\s*(\d+)\s*页)", re.IGNORECASE)


_COWRITER_LINK_RE = re.compile(r"/co-writer/([A-Za-z0-9_-]{4,80})")


_LATEX_CITE_RE = re.compile(
    r"\\(?:paren|text|auto|foot|full|super|no)?cite[a-zA-Z*]*\s*(?:\[[^\]]*\])*\s*\{([^}]+)\}"
)
_PANDOC_BRACKET_RE = re.compile(r"(?<!\[)\[([^\]\n]{2,180})\](?!\()")
_PANDOC_KEY_RE = re.compile(r"(?:^|[\s;,\-])@([A-Za-z][A-Za-z0-9_.:-]{1,64})")


_OUTLINE_CARD_RE = re.compile(
    r"^\s*(?:[-*+•]|\d+[.)、])?\s*([^\r\n`]{2,120}?)(?:\s+(?:::|>>)\s+|：：)\s*([^\r\n]{2,500})\s*$"
)


_HEADING_RE = re.compile(r"^\s{0,3}(#{1,4})\s+(.+?)\s*$")


def _norm_key(raw: str) -> str:
    return re.sub(r"\s+", " ", str(raw or "").strip()).casefold()


def ensure_outline_bilink_tables(conn: sqlite3.Connection) -> None:
    """Create idempotent SQLite table for unified bi-directional outline & [[WikiLink]] indexing."""
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS synergy_outline_bilinks (
            link_id INTEGER PRIMARY KEY AUTOINCREMENT,
            source_kind TEXT NOT NULL,
            source_id TEXT NOT NULL,
            source_title TEXT NOT NULL DEFAULT '',
            heading_context TEXT NOT NULL DEFAULT '',
            target_raw TEXT NOT NULL,
            target_norm TEXT NOT NULL,
            target_kind TEXT NOT NULL DEFAULT 'wikilink',
            target_locator INTEGER NOT NULL DEFAULT 0,
            snippet TEXT NOT NULL DEFAULT '',
            updated_at REAL NOT NULL
        )
        """
    )
    conn.execute(
        """
        CREATE INDEX IF NOT EXISTS idx_outline_bilinks_source
        ON synergy_outline_bilinks(source_kind, source_id)
        """
    )
    conn.execute(
        """
        CREATE INDEX IF NOT EXISTS idx_outline_bilinks_target
        ON synergy_outline_bilinks(target_norm, target_kind)
        """
    )


_CTRL_CHAR_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f\ufffd]+")


def _strip_ctrl(text: str) -> str:
    return _CTRL_CHAR_RE.sub(" ", text or "")


def _clean_sentence(text: str, limit: int = 180) -> str:
    compact = re.sub(r"\s+", " ", _strip_ctrl(text).strip())
    if len(compact) <= limit:
        return compact
    return compact[: limit - 1].rstrip() + "…"


def extract_outline_links_and_cards(markdown_text: str) -> dict[str, Any]:
    """Deterministically extract [[WikiLinks]], [p.X] anchors, /co-writer/ links, and :: / >> outline cards."""
    text = str(markdown_text or "")
    links: list[dict[str, Any]] = []
    inline_cards: list[dict[str, Any]] = []
    current_heading = ""
    seen_link_keys: set[tuple[str, str, int]] = set()
    in_fenced_code = False

    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        if line.startswith("```") or line.startswith("~~~"):
            in_fenced_code = not in_fenced_code
            continue
        if in_fenced_code:
            continue
        hm = _HEADING_RE.match(line)
        if hm:
            current_heading = hm.group(2).strip()[:120]

        # 1. [[WikiLink]], [[Material#p.42]], [[Title|Alias]]
        for wm in _WIKILINK_RE.finditer(line):
            target = wm.group(1).strip()
            loc = int(wm.group(2)) if wm.group(2) else 0
            # Handle direct [[p.42]] syntax
            if not loc:
                p_only = re.match(r"^[pP]\.?\s*(\d+)$", target)
                if p_only:
                    loc = int(p_only.group(1))
            if re.match(r"^lab:lab_[0-9A-HJKMNP-TV-Z]{26}$", target, re.IGNORECASE):
                kind = "lab_snapshot"
            elif loc > 0 and re.match(r"^[pP]\.?\s*\d+$", target):
                kind = "page_ref"
            else:
                kind = "wikilink"
            norm = _norm_key(target)
            sig = (kind, norm, loc)
            if norm and sig not in seen_link_keys:
                seen_link_keys.add(sig)
                links.append(
                    {
                        "target_raw": target,
                        "target_norm": norm,
                        "target_kind": kind,
                        "target_locator": loc,
                        "heading_context": current_heading,
                        "snippet": _clean_sentence(line, 140),
                    }
                )

        # 2. Explicit [p.42] / 第42页 references
        for pm in _PAGE_REF_RE.finditer(line):
            loc = int(pm.group(1) or pm.group(2) or 0)
            if loc > 0:
                sig = ("page_ref", f"p.{loc}", loc)
                if sig not in seen_link_keys:
                    seen_link_keys.add(sig)
                    links.append(
                        {
                            "target_raw": f"p.{loc}",
                            "target_norm": f"p.{loc}",
                            "target_kind": "page_ref",
                            "target_locator": loc,
                            "heading_context": current_heading,
                            "snippet": _clean_sentence(line, 140),
                        }
                    )

        # 3. Direct /co-writer/{doc_id} references
        for cm in _COWRITER_LINK_RE.finditer(line):
            tid = cm.group(1).strip()
            sig = ("doc_ref", tid.casefold(), 0)
            if tid and sig not in seen_link_keys:
                seen_link_keys.add(sig)
                links.append(
                    {
                        "target_raw": tid,
                        "target_norm": tid.casefold(),
                        "target_kind": "doc_ref",
                        "target_locator": 0,
                        "heading_context": current_heading,
                        "snippet": _clean_sentence(line, 140),
                    }
                )

        # 3.5 Pandoc [@citekey] and LaTeX \cite{key1, key2} citation keys
        for lm in _LATEX_CITE_RE.finditer(line):
            for raw_k in lm.group(1).split(","):
                key = raw_k.strip()
                norm = _norm_key(key)
                sig = ("citation_key", norm, 0)
                if key and norm and sig not in seen_link_keys:
                    seen_link_keys.add(sig)
                    links.append(
                        {
                            "target_raw": key,
                            "target_norm": norm,
                            "target_kind": "citation_key",
                            "target_locator": 0,
                            "heading_context": current_heading,
                            "snippet": _clean_sentence(line, 140),
                        }
                    )
        for pm_br in _PANDOC_BRACKET_RE.finditer(line):
            bracket_inner = pm_br.group(1)
            if bracket_inner.startswith("["):
                continue
            for km in _PANDOC_KEY_RE.finditer(bracket_inner):
                key = km.group(1).strip()
                norm = _norm_key(key)
                sig = ("citation_key", norm, 0)
                if key and norm and sig not in seen_link_keys:
                    seen_link_keys.add(sig)
                    links.append(
                        {
                            "target_raw": key,
                            "target_norm": norm,
                            "target_kind": "citation_key",
                            "target_locator": 0,
                            "heading_context": current_heading,
                            "snippet": _clean_sentence(line, 140),
                        }
                    )

        # 4. RemNote-style outline flashcard bullet: "- Concept :: Definition" or "- Concept >> Definition"
        if "http://" not in line and "https://" not in line:
            om = _OUTLINE_CARD_RE.match(line)
            if om:
                front = om.group(1).strip()
                back = om.group(2).strip()
                if front and back and not front.startswith("```"):
                    # Pull optional [p.X] locator from the same line
                    loc_m = _PAGE_REF_RE.search(line)
                    loc_val = int(loc_m.group(1) or loc_m.group(2)) if loc_m else 0
                    inline_cards.append(
                        {
                            "front": front,
                            "back": back,
                            "heading_context": current_heading,
                            "locator": loc_val,
                        }
                    )

    return {"links": links, "inline_cards": inline_cards}


def sync_note_outline_bilinks(
    db_path: Path,
    *,
    doc_id: str,
    title: str,
    content: str,
) -> dict[str, Any]:
    """Silently persist outgoing [[WikiLinks]], [p.X] anchors & outline cards for a note on save."""
    parsed = extract_outline_links_and_cards(content)
    now = time.time()
    db_path.parent.mkdir(parents=True, exist_ok=True)
    with closing(connect_sqlite(db_path, timeout=6)) as conn, conn:
        ensure_outline_bilink_tables(conn)
        conn.execute(
            "DELETE FROM synergy_outline_bilinks WHERE source_kind = 'note' AND source_id = ?",
            (doc_id,),
        )
        for lk in parsed["links"]:
            conn.execute(
                """
                INSERT INTO synergy_outline_bilinks(
                    source_kind, source_id, source_title, heading_context,
                    target_raw, target_norm, target_kind, target_locator, snippet, updated_at
                ) VALUES ('note', ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    doc_id,
                    title or doc_id,
                    lk["heading_context"],
                    lk["target_raw"],
                    lk["target_norm"],
                    lk["target_kind"],
                    int(lk["target_locator"] or 0),
                    lk["snippet"],
                    now,
                ),
            )
    return {
        "doc_id": doc_id,
        "links_indexed": len(parsed["links"]),
        "inline_cards_detected": len(parsed["inline_cards"]),
    }


def query_unified_bilinks(
    db_path: Path,
    *,
    doc_id: str = "",
    doc_title: str = "",
    content: str = "",
    material_id: str = "",
    material_title: str = "",
    concept_query: str = "",
    locator: int = 0,
    co_writer_storage: Any | None = None,
    fts_index: Any | None = None,
    allowed_material_ids: set[str] | None = None,
) -> dict[str, Any]:
    """Query unified bi-directional backlinks across Notes <-> PDF Outline/Pages <-> FSRS-6 Cards."""
    t0 = time.perf_counter()
    parsed = (
        extract_outline_links_and_cards(content) if content else {"links": [], "inline_cards": []}
    )

    # Build lookup map of all Co-Writer documents (for live title <-> doc_id resolution!)
    docs_by_id: dict[str, dict[str, Any]] = {}
    docs_by_norm_title: dict[str, dict[str, Any]] = {}
    if co_writer_storage is not None:
        try:
            for summary in co_writer_storage.list_documents():
                d = summary.model_dump() if hasattr(summary, "model_dump") else dict(summary)
                sid = str(d.get("id") or "")
                stitle = str(d.get("title") or "").strip()
                if sid:
                    docs_by_id[sid] = d
                if stitle:
                    docs_by_norm_title[_norm_key(stitle)] = d
        except Exception:
            pass

    # 1. Resolve outgoing [[WikiLinks]] & [p.X] anchors from current note
    outgoing_links: list[dict[str, Any]] = []
    search_terms: list[str] = []
    if doc_title.strip():
        search_terms.append(doc_title.strip())
    if concept_query.strip():
        search_terms.append(concept_query.strip())
    if material_title.strip():
        search_terms.append(material_title.strip())

    for lk in parsed["links"]:
        resolved_href = ""
        resolved_kind = lk["target_kind"]
        if lk["target_kind"] == "doc_ref" and lk["target_raw"] in docs_by_id:
            resolved_href = f"/co-writer/{lk['target_raw']}"
        elif lk["target_kind"] == "wikilink":
            matched_doc = docs_by_norm_title.get(lk["target_norm"])
            if matched_doc:
                resolved_href = f"/co-writer/{matched_doc['id']}"
                resolved_kind = "note"
            else:
                search_terms.append(lk["target_raw"])
        outgoing_links.append(
            {
                "target": lk["target_raw"],
                "kind": resolved_kind,
                "locator": lk["target_locator"],
                "heading_context": lk["heading_context"],
                "snippet": lk["snippet"],
                "href": resolved_href,
            }
        )

    # 2. Incoming Note Backlinks (from SQLite index + live Co-Writer scan for [[title]] and /co-writer/{doc_id})
    # Codex v19 #05: Strictly scope `incoming_notes` to the requested material & locator when `locator > 0`.
    # Separate other-page backlinks (`book_wide_notes`), cross-book concept hits (`concept_echo_notes`),
    # and unanchored `[p.X]` notes (`unbound_page_notes`) so current-page view NEVER mixes pages or books!
    incoming_notes: list[dict[str, Any]] = []
    book_wide_notes: list[dict[str, Any]] = []
    concept_echo_notes: list[dict[str, Any]] = []
    unbound_page_notes: list[dict[str, Any]] = []
    seen_incoming_ids: set[str] = set()
    seen_book_wide_ids: set[str] = set()
    seen_concept_ids: set[str] = set()

    material_keys: set[str] = set()
    for cand in (doc_id, doc_title, material_id, material_title):
        nk = _norm_key(cand)
        if nk and len(nk) >= 2:
            material_keys.add(nk)
    concept_keys: set[str] = set()
    ck = _norm_key(concept_query)
    if ck and len(ck) >= 2 and ck not in material_keys:
        concept_keys.add(ck)

    def _row_to_note(r: sqlite3.Row) -> dict[str, Any]:
        sid = str(r["source_id"])
        skind = str(r["source_kind"] or "note") if "source_kind" in r.keys() else "note"
        href = (
            f"/sheet-print/{sid}?materialId={material_id}"
            if skind == "knowledge_sheet"
            else f"/co-writer/{sid}"
        )
        return {
            "doc_id": sid,
            "title": str(r["source_title"] or sid),
            "heading_context": str(r["heading_context"] or ""),
            "matched_link": str(r["target_raw"] or ""),
            "locator": int(r["target_locator"] or 0),
            "snippet": str(r["snippet"] or ""),
            "href": href,
        }

    synced_rows_exist = False
    if db_path.exists() and (material_keys or concept_keys or locator > 0):
        with closing(connect_sqlite(db_path, timeout=5)) as conn:
            conn.row_factory = sqlite3.Row
            ensure_outline_bilink_tables(conn)
            synced_rows_exist = bool(
                conn.execute(
                    "SELECT 1 FROM synergy_outline_bilinks WHERE source_kind = 'note' LIMIT 1"
                ).fetchone()
            )
            exact_rows: list[sqlite3.Row] = []
            other_page_rows: list[sqlite3.Row] = []
            concept_rows: list[sqlite3.Row] = []

            if locator > 0 and material_keys:
                placeholders = ",".join("?" for _ in material_keys)
                # Strict current-page matches for THIS material only
                exact_rows = conn.execute(
                    f"""SELECT DISTINCT source_kind, source_id, source_title, heading_context, target_raw, target_norm, target_kind, target_locator, snippet
                        FROM synergy_outline_bilinks
                        WHERE source_kind IN ('note', 'knowledge_sheet') AND target_locator = ? AND target_norm IN ({placeholders})
                        ORDER BY updated_at DESC LIMIT 20""",  # nosec B608 - fixed placeholder list, values bound
                    (int(locator), *tuple(material_keys)),
                ).fetchall()
                # Other-page / book-wide references to THIS material -> separate `book_wide_notes` bucket
                other_page_rows = conn.execute(
                    f"""SELECT DISTINCT source_kind, source_id, source_title, heading_context, target_raw, target_norm, target_kind, target_locator, snippet
                        FROM synergy_outline_bilinks
                        WHERE source_kind IN ('note', 'knowledge_sheet') AND target_locator != ? AND target_norm IN ({placeholders})
                        ORDER BY updated_at DESC LIMIT 20""",  # nosec B608 - fixed placeholder list, values bound
                    (int(locator), *tuple(material_keys)),
                ).fetchall()
                # Unbound bare `[p.X]` notes -> separate `unbound_page_notes` bucket
                bare_rows = conn.execute(
                    """SELECT DISTINCT source_kind, source_id, source_title, heading_context, target_raw, target_locator, snippet
                       FROM synergy_outline_bilinks
                       WHERE source_kind = 'note' AND target_kind = 'page_ref' AND target_locator = ?
                       ORDER BY updated_at DESC LIMIT 10""",
                    (int(locator),),
                ).fetchall()
                for br in bare_rows:
                    bsid = str(br["source_id"])
                    if bsid != doc_id:
                        unbound_page_notes.append(_row_to_note(br))
            elif material_keys:
                placeholders = ",".join("?" for _ in material_keys)
                exact_rows = conn.execute(
                    f"""SELECT DISTINCT source_kind, source_id, source_title, heading_context, target_raw, target_norm, target_kind, target_locator, snippet
                        FROM synergy_outline_bilinks
                        WHERE source_kind IN ('note', 'knowledge_sheet') AND target_norm IN ({placeholders})
                        ORDER BY updated_at DESC LIMIT 30""",  # nosec B608 - fixed placeholder list, values bound
                    tuple(material_keys),
                ).fetchall()
            elif locator > 0:
                exact_rows = conn.execute(
                    """SELECT DISTINCT source_kind, source_id, source_title, heading_context, target_raw, target_norm, target_kind, target_locator, snippet
                       FROM synergy_outline_bilinks
                       WHERE source_kind = 'note' AND target_kind = 'page_ref' AND target_locator = ?
                       ORDER BY updated_at DESC LIMIT 20""",
                    (int(locator),),
                ).fetchall()

            if concept_keys:
                c_placeholders = ",".join("?" for _ in concept_keys)
                concept_rows = conn.execute(
                    f"""SELECT DISTINCT source_kind, source_id, source_title, heading_context, target_raw, target_norm, target_kind, target_locator, snippet
                        FROM synergy_outline_bilinks
                        WHERE source_kind IN ('note', 'knowledge_sheet') AND target_norm IN ({c_placeholders})
                        ORDER BY updated_at DESC LIMIT 20""",  # nosec B608 - fixed placeholder list, values bound
                    tuple(concept_keys),
                ).fetchall()

            for r in exact_rows:
                sid = str(r["source_id"])
                if sid == doc_id or sid in seen_incoming_ids:
                    continue
                seen_incoming_ids.add(sid)
                incoming_notes.append(_row_to_note(r))

            for r in other_page_rows:
                sid = str(r["source_id"])
                if sid == doc_id or sid in seen_incoming_ids or sid in seen_book_wide_ids:
                    continue
                seen_book_wide_ids.add(sid)
                book_wide_notes.append(_row_to_note(r))

            for r in concept_rows:
                sid = str(r["source_id"])
                if sid == doc_id or sid in seen_concept_ids:
                    continue
                seen_concept_ids.add(sid)
                if not material_keys and locator <= 0:
                    if sid not in seen_incoming_ids:
                        seen_incoming_ids.add(sid)
                        incoming_notes.append(_row_to_note(r))
                elif sid not in seen_incoming_ids:
                    concept_echo_notes.append(_row_to_note(r))

    # R13-LOW-04: Only fallback to scanning Co-Writer disk docs if SQLite index is empty (eliminates O(N) disk reads!)
    if (
        not synced_rows_exist
        and co_writer_storage is not None
        and (doc_id or doc_title or material_title)
    ):
        doc_title_norm = _norm_key(doc_title)
        mat_title_norm = _norm_key(material_title)
        for sid, meta in docs_by_id.items():
            if sid == doc_id or sid in seen_incoming_ids:
                continue
            try:
                body = str(co_writer_storage.load_document(sid).content or "")
            except Exception:
                continue
            matched_via = ""
            if doc_id and f"/co-writer/{doc_id}" in body:
                matched_via = f"/co-writer/{doc_id}"
            elif doc_title_norm and len(doc_title_norm) >= 2:
                for wm in _WIKILINK_RE.finditer(body):
                    if _norm_key(wm.group(1)) == doc_title_norm:
                        matched_via = f"[[{wm.group(1).strip()}]]"
                        break
            elif mat_title_norm and len(mat_title_norm) >= 2:
                for wm in _WIKILINK_RE.finditer(body):
                    if _norm_key(wm.group(1)) == mat_title_norm:
                        matched_via = f"[[{wm.group(1).strip()}]]"
                        break
            if matched_via:
                seen_incoming_ids.add(sid)
                incoming_notes.append(
                    {
                        "doc_id": sid,
                        "title": str(meta.get("title") or sid),
                        "heading_context": "",
                        "matched_link": matched_via,
                        "locator": 0,
                        "snippet": _clean_sentence(body, 120),
                        "href": f"/co-writer/{sid}",
                    }
                )

    # 3. Linked Textbook / PDF Passages via ReadingFtsIndex (0 LLM tokens)
    linked_passages: list[dict[str, Any]] = []
    if fts_index is not None and search_terms:
        q_str = " ".join(dict.fromkeys(search_terms[:4]))[:160]
        try:
            if hasattr(fts_index, "search_units_fts"):
                hits = (
                    fts_index.search_units_fts(query=q_str, limit=6, diversity_mode="lookup") or []
                )
            elif hasattr(fts_index, "search"):
                hits = fts_index.search(q_str, limit=6) or []
            else:
                hits = []
            from deeptutor.services.workspace.context import current_workspace_id

            raw_ws = str(current_workspace_id() or "").strip()
            dt_ws = "" if raw_ws in ("", "default") else raw_ws
            seen_p: set[tuple[str, int]] = set()
            for h in hits:
                mid = str(h.get("material_id") or "")
                loc = int(h.get("locator") or h.get("page") or 1)
                if (mid, loc) in seen_p:
                    continue
                seen_p.add((mid, loc))
                href = (
                    f"/learning/reading/materials?material={quote(mid, safe='')}&unit={loc}&dt_workspace={quote(dt_ws, safe='')}"
                    if mid
                    else f"/learning/reading/materials?dt_workspace={quote(dt_ws, safe='')}"
                )
                linked_passages.append(
                    {
                        "material_id": mid,
                        "material_title": str(h.get("material_title") or h.get("title") or mid),
                        "locator": loc,
                        "snippet": _clean_sentence(
                            str(h.get("snippet") or h.get("text") or ""), 130
                        ),
                        "href": href,
                    }
                )
        except Exception:
            linked_passages = []

    # 4. Linked FSRS-6 Practice & Mistake Cards (by material_id or keyword match)
    allowed_card_materials = (
        allowed_material_ids
        if allowed_material_ids is not None
        else getattr(fts_index, "allowed_material_ids", None)
    )
    linked_cards: list[dict[str, Any]] = []
    if db_path.exists():
        try:
            with closing(connect_sqlite(db_path, timeout=5)) as conn:
                conn.row_factory = sqlite3.Row
                has_ne = conn.execute(
                    "SELECT 1 FROM sqlite_master WHERE type='table' AND name='notebook_entries'"
                ).fetchone()
                if has_ne:
                    if material_id:
                        rows = conn.execute(
                            """SELECT id, question, correct_answer, material_id, material_title, knowledge_point_id
                               FROM notebook_entries
                               WHERE material_id = ?
                               ORDER BY id DESC LIMIT 12""",
                            (material_id,),
                        ).fetchall()
                    elif search_terms:
                        kw = f"%{search_terms[0][:40]}%"
                        rows = conn.execute(
                            """SELECT id, question, correct_answer, material_id, material_title, knowledge_point_id
                               FROM notebook_entries
                               WHERE question LIKE ? OR correct_answer LIKE ? OR knowledge_point_id LIKE ?
                               ORDER BY id DESC LIMIT 10""",
                            (kw, kw, kw),
                        ).fetchall()
                    else:
                        rows = []
                    for r in rows:
                        card_mid = str(r["material_id"] or "")
                        if (
                            allowed_card_materials is not None
                            and card_mid
                            and card_mid not in allowed_card_materials
                        ):
                            continue
                        linked_cards.append(
                            {
                                "entry_id": int(r["id"]),
                                "question": _clean_sentence(str(r["question"] or ""), 110),
                                "material_id": card_mid,
                                "material_title": str(r["material_title"] or ""),
                                "kc_id": str(r["knowledge_point_id"] or ""),
                                "href": "/learning/practice",
                            }
                        )
        except Exception:
            linked_cards = []

    return {
        "feature_id": "outline_bidirectional_links",
        "doc_id": doc_id,
        "material_id": material_id,
        "outgoing_links": outgoing_links,
        "incoming_notes": incoming_notes,
        "book_wide_notes": book_wide_notes,
        "concept_echo_notes": concept_echo_notes,
        "unbound_page_notes": unbound_page_notes,
        "linked_passages": linked_passages,
        "linked_cards": linked_cards,
        "inline_outline_cards": parsed["inline_cards"],
        "inline_outline_cards_count": len(parsed["inline_cards"]),
        "zero_llm_tokens": True,
        "elapsed_ms": round((time.perf_counter() - t0) * 1000.0, 2),
    }


def stage_outline_node_to_fsrs_card(
    db_path: Path,
    *,
    heading: str,
    summary: str = "",
    verified_quote: str = "",
    material_id: str = "",
    material_title: str = "",
    locator: int = 1,
    source_doc_id: str = "",
    language: str = "zh",
) -> dict[str, Any]:
    """RemNote-style 1-click Outline Node -> page-anchored FSRS-6 flashcard in CardInbox (0 LLM tokens)."""
    zh = (language or "zh").lower().startswith("zh")
    clean_heading = str(heading or "").strip()
    if not clean_heading:
        raise ValueError("Outline heading is required.")
    clean_summary = str(summary or "").strip()
    loc = max(1, int(locator or 1))
    src_label = f"{material_title} p.{loc}".strip() if material_title else f"p.{loc}"
    # Keep existing drafts and accepted cards addressable across the wording change.
    previous_question = (
        f"【大纲主干 · {src_label}】请用自己的话复述「{clean_heading}」的核心定义与关键结论："
        if zh
        else f"[Outline · {src_label}] Recall the core definition and key takeaway of '{clean_heading}':"
    )
    previous_answer = clean_summary or (
        f"参见原文 {src_label}（{clean_heading}）"
        if zh
        else f"See source {src_label} ({clean_heading})"
    )
    question = (
        f"第 {loc} 页的「{clean_heading}」讲了什么？用一句话概括，再说一个文中的细节。"
        if zh
        else f"What's the main idea of '{clean_heading}' on page {loc}? Give one detail from the text."
    )
    answer = clean_summary or (
        f"对照第 {loc} 页，检查你的概括是否符合原意，再找出能支持它的细节。只记得标题时，合上书再试一次。"
        if zh
        else f"Check page {loc}. Does your summary match the text? Find one detail that supports it."
    )
    if verified_quote:
        explanation = (
            f"第 {loc} 页原文摘录\n{verified_quote}"
            if zh
            else f"Excerpt from page {loc}\n{verified_quote}"
        )
    else:
        explanation = f"原文 · {src_label}" if zh else f"Source · {src_label}"
    if source_doc_id:
        explanation += f" · /co-writer/{source_doc_id}"
    from deeptutor.services.practice.learner_model import outline_topic_tag

    staged = stage_card_to_inbox(
        db_path,
        question=question,
        knowledge_point_id=outline_topic_tag(clean_heading, material_title),
        correct_answer=answer[:500],
        explanation=explanation[:800],
        source_excerpt=verified_quote,
        source_kind="outline_bilink",
        question_type="free_response",
        previous_outline_pair=(previous_question, previous_answer[:500]),
        material_id=material_id,
        material_title=material_title or clean_heading,
        locator=loc,
    )
    return {
        "feature_id": "outline_node_to_card",
        "draft_id": str(staged.get("draft_id") or ""),
        "deduplicated": bool(staged.get("deduplicated", False)),
        "locator": loc,
        "heading": clean_heading,
        "zero_llm_tokens": True,
    }


def stage_note_inline_outline_cards(
    db_path: Path,
    *,
    doc_id: str,
    doc_title: str,
    content: str,
    material_id: str = "",
    language: str = "zh",
) -> dict[str, Any]:
    """RemNote-style 1-click batch conversion of all `Concept :: Definition` / `Concept >> Definition` lines in a Note."""
    parsed = extract_outline_links_and_cards(content)
    cards = parsed["inline_cards"]
    created = 0
    deduplicated = 0
    draft_ids: list[str] = []
    for item in cards[:40]:
        loc = int(item.get("locator") or 1)
        heading_ctx = f" ({item['heading_context']})" if item.get("heading_context") else ""
        q = f"{item['front']}{heading_ctx}"
        staged = stage_card_to_inbox(
            db_path,
            question=q,
            correct_answer=item["back"][:500],
            explanation=f"From note '{doc_title}' (/co-writer/{doc_id})"
            + (f" · p.{loc}" if item.get("locator") else ""),
            source_kind="outline_bilink",
            material_id=material_id,
            material_title=doc_title or doc_id,
            locator=loc,
        )
        did = str(staged.get("draft_id") or "")
        if did:
            draft_ids.append(did)
        if staged.get("deduplicated"):
            deduplicated += 1
        else:
            created += 1

    # Also keep bi-link index fresh silently
    sync_note_outline_bilinks(db_path, doc_id=doc_id, title=doc_title, content=content)
    return {
        "feature_id": "note_outline_cards_extract",
        "doc_id": doc_id,
        "detected_count": len(cards),
        "created_count": created,
        "deduplicated_count": deduplicated,
        "draft_ids": draft_ids,
        "zero_llm_tokens": True,
    }


def sync_knowledge_sheet_bilinks(
    db_path: Path,
    *,
    deck_id: str,
    title: str,
    material_id: str,
    material_title: str,
    pages: list[dict[str, Any]] | tuple[dict[str, Any], ...] | Any,
    outcome_id: str = "",
) -> dict[str, Any]:
    """Index Knowledge Sheet node/matrix page anchors into synergy_outline_bilinks."""
    now = time.time()
    seen_anchors: set[tuple[int, str]] = set()
    rows_to_insert: list[tuple[str, str, str, str, str, str, int, str]] = []

    norm_keys: list[str] = []
    for cand in (material_id, material_title):
        nk = _norm_key(cand)
        if nk and nk not in norm_keys:
            norm_keys.append(nk)

    label_title = (material_title or material_id or "").strip()

    for page in pages or ():
        if not isinstance(page, dict):
            continue
        page_title = str(page.get("title") or "").strip()
        for node in page.get("nodes") or ():
            if not isinstance(node, dict):
                continue
            nid = str(node.get("id") or "").strip()
            ntitle = str(node.get("title") or "").strip()
            if not nid:
                continue
            heading_ctx = f"{page_title} · {ntitle}".strip(" ·")[:120]
            for anchor in node.get("sourceAnchors") or ():
                if not isinstance(anchor, dict):
                    continue
                loc = anchor.get("locator")
                if not isinstance(loc, int) or isinstance(loc, bool) or loc < 1:
                    continue
                if anchor.get("groundingType") not in {"verbatim_source", "user_note", "mistake_record"} and loc < 1:
                    continue
                sig = (loc, nid)
                if sig in seen_anchors:
                    continue
                seen_anchors.add(sig)
                target_raw = f"[[{label_title}#p.{loc}]]"
                snippet = _clean_sentence(str(anchor.get("quote") or ntitle or page_title), 140)
                for tnorm in norm_keys:
                    rows_to_insert.append(
                        (
                            deck_id,
                            title or deck_id,
                            heading_ctx,
                            target_raw,
                            tnorm,
                            "knowledge_sheet_anchor",
                            loc,
                            snippet,
                        )
                    )

        cm = page.get("contrastMatrix")
        if isinstance(cm, dict):
            for grp in cm.get("groups") or ():
                if not isinstance(grp, dict):
                    continue
                for row in grp.get("rows") or ():
                    if not isinstance(row, dict):
                        continue
                    loc = row.get("sourceLocator")
                    if not isinstance(loc, int) or isinstance(loc, bool) or loc < 1:
                        continue
                    rnid = str(row.get("nodeId") or row.get("rowId") or "").strip()
                    if not rnid:
                        continue
                    sig = (loc, rnid)
                    if sig in seen_anchors:
                        continue
                    seen_anchors.add(sig)
                    item_lbl = str(row.get("itemLabel") or "").strip()
                    heading_ctx = f"{page_title} · {item_lbl}".strip(" ·")[:120]
                    target_raw = f"[[{label_title}#p.{loc}]]"
                    snippet = _clean_sentence(item_lbl or page_title, 140)
                    for tnorm in norm_keys:
                        rows_to_insert.append(
                            (
                                deck_id,
                                title or deck_id,
                                heading_ctx,
                                target_raw,
                                tnorm,
                                "knowledge_sheet_anchor",
                                loc,
                                snippet,
                            )
                        )

    db_path.parent.mkdir(parents=True, exist_ok=True)
    with closing(connect_sqlite(db_path, timeout=6)) as conn, conn:
        ensure_outline_bilink_tables(conn)
        conn.execute(
            "DELETE FROM synergy_outline_bilinks WHERE source_kind = 'knowledge_sheet' AND source_id = ?",
            (deck_id,),
        )
        for src_id, src_title, hctx, traw, tnorm, tkind, tloc, snip in rows_to_insert:
            conn.execute(
                """
                INSERT INTO synergy_outline_bilinks(
                    source_kind, source_id, source_title, heading_context,
                    target_raw, target_norm, target_kind, target_locator, snippet, updated_at
                ) VALUES ('knowledge_sheet', ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (src_id, src_title, hctx, traw, tnorm, tkind, tloc, snip, now),
            )

    return {
        "deck_id": deck_id,
        "outcome_id": outcome_id,
        "links_indexed": len(seen_anchors),
    }
