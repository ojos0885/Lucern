"""Unified external clip ingestion into the Personal Wiki (Contract 4)."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
import json
from pathlib import Path
import sqlite3
import time
from typing import Any
import uuid

from deeptutor.services.cognition.identity import scope_keys
from deeptutor.services.wiki.anchors import create_or_get_anchor, normalize_bbox_01
from deeptutor.services.wiki.paths import book_folder_slug, validate_page_key
from deeptutor.services.wiki.sanitizer import scan_wiki_prompt_injection
from deeptutor.services.wiki.schema import ensure_wiki_schema

CANONICAL_INGEST_SOURCE_KINDS: frozenset[str] = frozenset(
    {
        "ocr_formula",
        "umi_ocr",
        "lecture_asr",
        "web_ai_relay",
        "notebook_clip",
        "co_writer_import",
        "manual_clip",
    }
)

SOURCE_KIND_ALIASES: dict[str, str] = {
    "offline_ocr": "ocr_formula",
    "lecture_transcript": "lecture_asr",
}


@dataclass(slots=True)
class ExternalWikiClipInput:
    source_kind: str
    idempotency_key: str
    title: str = ""
    excerpt_markdown: str = ""
    markdown_body: str = ""
    target_kc_id: str = ""
    material_id: str = ""
    page_1based: int | None = None
    audio_timestamp_sec: float | None = None
    locator_or_timestamp_sec: int | float | str | None = None
    bbox_norm: list[float] | tuple[float, float, float, float] | None = None
    pdf_sha256: str = ""
    reading_collection_id: str = ""
    content_workspace_id: str = ""
    reading_workspace_id: str | None = None
    fallback_quote: str = ""
    metadata: dict[str, Any] | None = None


def normalize_source_kind(raw: str) -> str:
    clean = str(raw or "").strip().lower()
    mapped = SOURCE_KIND_ALIASES.get(clean, clean)
    if mapped not in CANONICAL_INGEST_SOURCE_KINDS:
        raise ValueError(f"Unsupported wiki ingest source_kind: {raw!r}")
    return mapped


def _resolve_target_page_key(target_kc_id: str, material_id: str) -> str:
    clean_kc = str(target_kc_id or "").strip()
    if clean_kc and "." in clean_kc:
        sid = clean_kc.split(".", 1)[0]
        candidate = f"subjects/{sid}/{clean_kc}"
        try:
            validate_page_key(candidate)
            return candidate
        except ValueError:
            pass
    clean_mid = str(material_id or "").strip()
    if clean_mid:
        title = clean_mid
        try:
            from deeptutor.reading.store import ReadingStore

            rstore = ReadingStore()
            if rstore.exists(clean_mid):
                manifest = rstore.manifest(clean_mid)
                title = manifest.title or manifest.filename or clean_mid
        except Exception:
            pass
        candidate = f"books/{book_folder_slug(title, clean_mid)}/_book"
        try:
            validate_page_key(candidate)
            return candidate
        except ValueError:
            pass
    return "index"


def _coerce_payload(payload: ExternalWikiClipInput | Mapping[str, Any]) -> ExternalWikiClipInput:
    if isinstance(payload, ExternalWikiClipInput):
        return payload
    return ExternalWikiClipInput(
        source_kind=str(payload.get("source_kind") or ""),
        idempotency_key=str(payload.get("idempotency_key") or ""),
        title=str(payload.get("title") or ""),
        excerpt_markdown=str(payload.get("excerpt_markdown") or ""),
        markdown_body=str(payload.get("markdown_body") or ""),
        target_kc_id=str(payload.get("target_kc_id") or ""),
        material_id=str(payload.get("material_id") or ""),
        page_1based=payload.get("page_1based"),
        audio_timestamp_sec=payload.get("audio_timestamp_sec"),
        locator_or_timestamp_sec=payload.get("locator_or_timestamp_sec"),
        bbox_norm=payload.get("bbox_norm"),
        pdf_sha256=str(payload.get("pdf_sha256") or ""),
        reading_collection_id=str(payload.get("reading_collection_id") or ""),
        content_workspace_id=str(payload.get("content_workspace_id") or ""),
        reading_workspace_id=payload.get("reading_workspace_id"),
        fallback_quote=str(payload.get("fallback_quote") or ""),
        metadata=dict(payload.get("metadata") or {}) if payload.get("metadata") else None,
    )


def ingest_external_clip(
    conn: sqlite3.Connection,
    payload: ExternalWikiClipInput | Mapping[str, Any],
    *,
    user_id: str | None = None,
    workspace_id: str | None = None,
    wiki_root: Path | None = None,
) -> dict[str, Any]:
    """Ingest an external clip idempotently with Contract 4 enum/alias normalization.

    Never mutates ``cognitive_evidence_log``, ``learner_kc_state``, or ``practice_review_state``.
    """
    del wiki_root
    ensure_wiki_schema(conn)
    inp = _coerce_payload(payload)
    uid, ws = scope_keys(user_id, workspace_id)
    source_kind = normalize_source_kind(inp.source_kind)
    idem_key = str(inp.idempotency_key or "").strip()
    if not idem_key:
        raise ValueError("idempotency_key is required")

    body_raw = str(inp.excerpt_markdown or inp.markdown_body or "").strip()
    if not body_raw:
        raise ValueError("excerpt_markdown (or markdown_body) is required")

    page_1based = int(inp.page_1based) if inp.page_1based is not None else None
    audio_ts = float(inp.audio_timestamp_sec) if inp.audio_timestamp_sec is not None else None
    if inp.locator_or_timestamp_sec is not None:
        raw_loc = inp.locator_or_timestamp_sec
        if source_kind == "lecture_asr":
            if audio_ts is None:
                audio_ts = float(raw_loc)
        else:
            if isinstance(raw_loc, float) and not raw_loc.is_integer():
                if audio_ts is None:
                    audio_ts = raw_loc
            elif page_1based is None:
                try:
                    parsed_int = int(raw_loc)
                    if parsed_int >= 1:
                        page_1based = parsed_int
                except (TypeError, ValueError):
                    if audio_ts is None:
                        try:
                            audio_ts = float(raw_loc)
                        except (TypeError, ValueError):
                            pass

    target_page_key = _resolve_target_page_key(inp.target_kc_id, inp.material_id)

    prev_rf = conn.row_factory
    conn.row_factory = sqlite3.Row
    try:
        existing = conn.execute(
            """SELECT ingest_id, target_kc_id, material_id, anchor_id
               FROM wiki_external_ingest_items
               WHERE user_id = ? AND workspace_id = ? AND source_kind = ? AND idempotency_key = ?
               LIMIT 1""",
            (uid, ws, source_kind, idem_key),
        ).fetchone()
        if existing is not None:
            existing_target = _resolve_target_page_key(
                str(existing["target_kc_id"] or ""), str(existing["material_id"] or "")
            )
            return {
                "ingest_id": str(existing["ingest_id"]),
                "target_page_key": existing_target,
                "deduplicated": True,
                "anchor_id": str(existing["anchor_id"] or ""),
                "injection_sanitized": True,
                "mutates_verified_mastered": False,
                "mutates_fsrs": False,
            }

        san = scan_wiki_prompt_injection(body_raw, workspace_id=ws)
        meta = dict(inp.metadata or {})
        if san.injection_detected:
            meta["injection_blocked"] = True
            meta["matched_injection_rules"] = list(san.matched_rules)
        if san.dropped_urls:
            meta["dropped_urls"] = list(san.dropped_urls)
        if page_1based is not None:
            meta["page_1based"] = page_1based

        anchor_id = ""
        clean_mid = str(inp.material_id or "").strip()
        if clean_mid and page_1based is not None and page_1based >= 1:
            norm_bbox = normalize_bbox_01(inp.bbox_norm)
            anchor_ws = inp.content_workspace_id or inp.reading_workspace_id or ws
            anchor = create_or_get_anchor(
                conn,
                user_id=uid,
                content_workspace_id=anchor_ws,
                reading_collection_id=inp.reading_collection_id,
                reading_workspace_id=inp.reading_workspace_id,
                material_id=clean_mid,
                pdf_sha256=inp.pdf_sha256,
                page_1based=page_1based,
                bbox_norm=norm_bbox,
                fallback_quote=inp.fallback_quote or san.clean_text[:200],
                source_kind="mineru_middle" if norm_bbox is not None else "locator_only",
            )
            anchor_id = anchor["anchor_id"]

        now = time.time()
        ingest_id = f"wi_{uuid.uuid4().hex[:16]}"
        conn.execute(
            """INSERT INTO wiki_external_ingest_items (
                   ingest_id, user_id, workspace_id, source_kind, idempotency_key,
                   target_kc_id, material_id, anchor_id, title, excerpt_markdown,
                   audio_timestamp_sec, unverified_external, injection_sanitized,
                   metadata_json, created_at
               ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 1, 1, ?, ?)""",
            (
                ingest_id,
                uid,
                ws,
                source_kind,
                idem_key,
                str(inp.target_kc_id or "").strip(),
                clean_mid,
                anchor_id,
                str(inp.title or "").strip()[:200],
                san.clean_text,
                audio_ts,
                json.dumps(meta, ensure_ascii=False),
                now,
            ),
        )

        # Mark target page dirty if already tracked and enqueue Track A compile outbox.
        conn.execute(
            "UPDATE wiki_pages SET is_dirty = 1, updated_at = ? WHERE user_id = ? AND workspace_id = ? AND page_key = ?",
            (now, uid, ws, target_page_key),
        )
        conn.execute(
            """INSERT INTO wiki_compile_outbox (
                   job_id, user_id, workspace_id, page_key, mode, trigger_kind,
                   priority, status, attempts, last_error, created_at, updated_at
               ) VALUES (?, ?, ?, ?, 'deterministic', 'external_ingest', 60, 'queued', 0, '', ?, ?)""",
            (f"wjob_{uuid.uuid4().hex[:16]}", uid, ws, target_page_key, now, now),
        )

        return {
            "ingest_id": ingest_id,
            "target_page_key": target_page_key,
            "deduplicated": False,
            "anchor_id": anchor_id,
            "injection_sanitized": True,
            "mutates_verified_mastered": False,
            "mutates_fsrs": False,
        }
    finally:
        conn.row_factory = prev_rf


__all__ = [
    "CANONICAL_INGEST_SOURCE_KINDS",
    "SOURCE_KIND_ALIASES",
    "ExternalWikiClipInput",
    "ingest_external_clip",
    "normalize_source_kind",
]
