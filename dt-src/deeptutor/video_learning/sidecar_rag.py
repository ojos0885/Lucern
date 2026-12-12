"""ADR-VID-200 V2-P2 §5.2 & D-VID-4: Four-Layer Cross-Material Workspace RAG for Video Sidecar.

Security invariants:
1. Every cross-material query MUST be pre-filtered by `assigned_reading_material_ids()` ACL
   intersected with the active `rag_mode` (`workspace` | `library` | `off`).
2. Every retrieved textbook snippet, transcript excerpt, or board OCR text MUST be wrapped
   with `wrap_untrusted_document()` before prompt assembly.
3. Learner margin notes MUST be wrapped via `format_epistemic_margin_notes()` with
   `role="learner_hypothesis_verify_against_source"` so the tutor verifies them against source.
4. Cognition weaknesses & symbol glossary are strictly budgeted to `<= 300 tokens` (~900 chars).
"""

from __future__ import annotations

import asyncio
from concurrent.futures import ThreadPoolExecutor
import contextvars
import threading
import logging
from pathlib import Path
import re
from typing import Any, Literal

from deeptutor.core.document_boundary import wrap_untrusted_document
from deeptutor.reading.fts_index import ReadingFtsIndex, format_epistemic_margin_notes
from deeptutor.services.rag.doc_fts import FTS_DB_FILENAME
from deeptutor.video_learning.lecture_workbench import format_clock
from deeptutor.video_learning.workbench.transcript_store import (
    TRANSCRIPTS_DB_FILENAME,
    list_transcript_cues,
)

logger = logging.getLogger(__name__)

RagMode = Literal["auto", "workspace", "library", "off"]


def _extract_query_terms(question: str, board_ocr: str = "", recent_subs: str = "") -> str:
    combined = f"{question} {board_ocr[:300]} {recent_subs[:200]}".strip()
    tokens = re.findall(r"[A-Za-z][A-Za-z0-9_+-]{2,24}|[\u4e00-\u9fff]{2,8}", combined)
    seen: list[str] = []
    for tok in tokens:
        low = tok.lower()
        if low not in seen:
            seen.append(low)
        if len(seen) >= 12:
            break
    return " ".join(seen) or question[:160]


def _resolve_scope_material_ids(
    *,
    rag_mode: RagMode,
    workspace_id: str,
    current_material_id: str,
    catalog: Any,
    acl_allowed_ids: set[str] | None,
) -> set[str] | None:
    """Compute final ACL-safe allowed material IDs for L2/L3 cross-material retrieval."""
    if rag_mode == "off":
        return set()

    if rag_mode in {"auto", "workspace"} and workspace_id and catalog is not None:
        ws_ids: set[str] = set()
        try:
            ws = catalog.get_workspace(workspace_id)
            if ws is not None:
                direct = getattr(ws, "material_ids", None) or ()
                tabs = getattr(ws, "tabs", None) or ()
                ws_ids = {str(m) for m in direct if str(m)}
                for tab in tabs:
                    mat_obj = (
                        getattr(tab, "material", None)
                        if not isinstance(tab, dict)
                        else tab.get("material")
                    )
                    tid = (
                        getattr(tab, "material_id", None)
                        if not isinstance(tab, dict)
                        else tab.get("material_id")
                    ) or (
                        getattr(mat_obj, "material_id", None)
                        if mat_obj is not None and not isinstance(mat_obj, dict)
                        else (mat_obj.get("material_id") if isinstance(mat_obj, dict) else None)
                    )
                    if tid:
                        ws_ids.add(str(tid))
        except Exception:
            ws_ids = set()
        if acl_allowed_ids is not None:
            ws_ids = ws_ids & acl_allowed_ids
        if current_material_id:
            ws_ids.discard(current_material_id)
        return ws_ids

    # `library` mode: all ACL-authorized reading materials excluding current video
    if acl_allowed_ids is not None:
        out = set(acl_allowed_ids)
        if current_material_id:
            out.discard(current_material_id)
        return out
    return None  # Admin/single-user full library


def _sync_assemble_four_layer_context(
    *,
    question: str,
    timestamp_seconds: int,
    recent_subtitles: str,
    board_ocr: str,
    workspace_id: str,
    material_id: str,
    rag_mode: RagMode,
    include_cognition: bool,
    reading_store: Any,
    catalog: Any,
    session_db_path: Path | None,
    acl_allowed_ids: set[str] | None,
) -> dict[str, Any]:
    """Assemble L1-L4 context synchronously (run inside thread with <=1.2s guard)."""
    query_terms = _extract_query_terms(question, board_ocr, recent_subtitles)
    sections: list[str] = []
    citations: list[dict[str, Any]] = []
    stats = {"textbook_hits": 0, "margin_note_hits": 0, "weakness_hits": 0, "transcript_hits": 0}

    # ── L1: Active lecture ±45s transcript + early-lecture SQLite cue recall ──
    l1_lines: list[str] = []
    if recent_subtitles.strip():
        l1_lines.append(recent_subtitles.strip()[:2400])
    if reading_store is not None and material_id:
        tx_db = reading_store.root / TRANSCRIPTS_DB_FILENAME
        if tx_db.is_file():
            try:
                hits = list_transcript_cues(tx_db, material_id, limit=3, query=question[:64])
                extra = [
                    f"[{format_clock(c['start_ms'] / 1000.0)}] {c['text']}"
                    for c in hits.get("cues") or []
                    if abs(c["start_ms"] / 1000.0 - timestamp_seconds) > 45.0
                ]
                if extra:
                    stats["transcript_hits"] = len(extra)
                    l1_lines.append("Earlier lecture mentions:\n" + "\n".join(extra[:3]))
            except Exception:
                pass
    if l1_lines:
        sections.append(wrap_untrusted_document("\n\n".join(l1_lines), source="lecture_transcript"))

    if rag_mode == "off":
        return {"context_block": "\n\n".join(sections), "citations": citations, "stats": stats}

    scope_ids = _resolve_scope_material_ids(
        rag_mode=rag_mode,
        workspace_id=workspace_id,
        current_material_id=material_id,
        catalog=catalog,
        acl_allowed_ids=acl_allowed_ids,
    )

    # ── L2: Cross-material Textbook / PPT / Archived Lecture Guide FTS (<15ms) ──
    if reading_store is not None and (scope_ids is None or len(scope_ids) > 0):
        try:
            fts = ReadingFtsIndex(reading_store.root / FTS_DB_FILENAME)
            scoped = fts.scoped(scope_ids)
            unit_hits = scoped.search_units_fts(
                query=query_terms,
                exclude_material_id=material_id,
                limit=4,
                diversity_mode="balanced",
            )
            source_lines: list[str] = []
            for idx, hit in enumerate(unit_hits[:4], start=1):
                sid = f"S{idx}"
                mid = str(hit.get("material_id") or "")
                loc = max(1, int(hit.get("locator") or 1))
                mtitle = str(hit.get("material_title") or hit.get("title") or mid)
                snippet = str(hit.get("snippet") or hit.get("text") or "").strip()[:480]
                if not mid or not snippet:
                    continue
                citations.append(
                    {
                        "source_id": sid,
                        "material_id": mid,
                        "workspace_id": workspace_id,
                        "locator": loc,
                        "title": mtitle[:120],
                        "snippet": snippet[:220],
                        "kind": "material",
                    }
                )
                source_lines.append(f"[{sid} p.{loc}] ({mtitle})\n{snippet}")
            if source_lines:
                stats["textbook_hits"] = len(citations)
                sections.append(
                    wrap_untrusted_document("\n\n".join(source_lines), source="workspace_materials")
                )

            # ── L3: Epistemic-isolated learner margin notes ──
            if hasattr(fts, "search_annotations_fts"):
                note_hits = fts.search_annotations_fts(
                    query=query_terms,
                    allowed_material_ids=scope_ids,
                    limit=3,
                )
                epistemic = format_epistemic_margin_notes(note_hits)
                if epistemic:
                    stats["margin_note_hits"] = len(note_hits)
                    sections.append(epistemic)
        except Exception as exc:  # noqa: BLE001
            logger.debug("Sidecar L2/L3 FTS retrieval skipped: %s", exc)

    # ── L4: Learner cognition weaknesses & textbook symbol glossary (<=300 tokens) ──
    if include_cognition and session_db_path is not None and session_db_path.is_file():
        try:
            from deeptutor.services.practice.chapter_checkpoint import compute_top_roi_weaknesses
            from deeptutor.tarn_core.cognition import build_learner_cognition_snapshot

            q_tokens = {tok.lower() for tok in re.findall(r"[A-Za-z0-9_]{2,}|[\u4e00-\u9fff]{2,}", query_terms)}
            cog_lines: list[str] = []

            weaknesses = compute_top_roi_weaknesses(
                session_db_path,
                limit=5,
                allowed_material_ids=acl_allowed_ids,
            )
            matched_w = [
                w
                for w in weaknesses
                if any(tok in str(w.get("kc_label") or "").lower() for tok in q_tokens)
            ] or weaknesses[:2]
            for w in matched_w[:3]:
                cog_lines.append(
                    f"- Weak KC: {w.get('kc_label')} (mastery {w.get('mastery_pct')}%, lapses {w.get('lapses')})"
                )
            stats["weakness_hits"] = len(matched_w[:3])

            snap = build_learner_cognition_snapshot(
                db_path=session_db_path,
                query=query_terms,
                material_id=material_id,
                allowed_material_ids=acl_allowed_ids,
            )
            for sym in list(snap.book_symbols or ())[:4]:
                if isinstance(sym, dict) and sym.get("symbol"):
                    cog_lines.append(f"- Symbol {sym['symbol']}: {str(sym.get('meaning') or '')[:60]}")

            if cog_lines:
                budgeted = "\n".join(cog_lines)[:900]
                sections.append(wrap_untrusted_document(budgeted, source="learner_cognition"))
        except Exception as exc:  # noqa: BLE001
            logger.debug("Sidecar L4 cognition snapshot skipped: %s", exc)

    return {
        "context_block": "\n\n".join(sections),
        "citations": citations,
        "stats": stats,
    }


_RETRIEVAL_LIMIT = 3
_retrieval_pool = ThreadPoolExecutor(max_workers=_RETRIEVAL_LIMIT, thread_name_prefix="sidecar-rag")
_retrieval_slots = threading.BoundedSemaphore(_RETRIEVAL_LIMIT)


async def assemble_sidecar_rag_context(
    *,
    question: str,
    timestamp_seconds: int = 0,
    recent_subtitles: str = "",
    board_ocr: str = "",
    workspace_id: str = "",
    material_id: str = "",
    rag_mode: RagMode = "workspace",
    include_cognition: bool = True,
    reading_store: Any = None,
    catalog: Any = None,
    session_db_path: Path | None = None,
    acl_allowed_ids: set[str] | None = None,
    timeout_seconds: float = 1.2,
) -> dict[str, Any]:
    """Hard-bounded (<=1.2s) 4-layer cross-material RAG context assembly for Sidecar Ask."""
    def fallback(reason: str) -> dict[str, Any]:
        context = (
            wrap_untrusted_document(recent_subtitles.strip()[:2400], source="lecture_transcript")
            if recent_subtitles.strip() else ""
        )
        return {
            "context_block": context, "citations": [],
            "stats": {"textbook_hits": 0, "margin_note_hits": 0, "weakness_hits": 0,
                      "transcript_hits": 0, "timed_out": reason == "timeout", "degraded": reason},
        }

    if rag_mode == "off":
        return fallback("off")
    if not _retrieval_slots.acquire(blocking=False):
        return fallback("busy")
    try:
        future = _retrieval_pool.submit(
            contextvars.copy_context().run, _sync_assemble_four_layer_context,
            question=question, timestamp_seconds=timestamp_seconds,
            recent_subtitles=recent_subtitles, board_ocr=board_ocr,
            workspace_id=workspace_id, material_id=material_id, rag_mode=rag_mode,
            include_cognition=include_cognition, reading_store=reading_store,
            catalog=catalog, session_db_path=session_db_path, acl_allowed_ids=acl_allowed_ids,
        )
    except Exception:
        _retrieval_slots.release()
        raise
    # A caller timeout does not stop a running thread. Only the real future
    # releases capacity, including when the awaiting task has been cancelled.
    future.add_done_callback(lambda _: _retrieval_slots.release())
    try:
        return await asyncio.wait_for(asyncio.wrap_future(future), timeout=max(0.01, timeout_seconds))
    except TimeoutError:
        return fallback("timeout")
