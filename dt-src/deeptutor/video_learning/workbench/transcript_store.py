"""Unlimited SQLite transcript cue store & overlap-seam stitcher (ADR-VID-200 §2.1–2.2).

Replaces in-memory `.slice(-240)` and `subtitles[-400:]` truncation with durable,
paginated SQLite storage (`reading/_media_transcripts.sqlite3`) managed strictly
through `open_sqlite()` / `connect_sqlite()` (ADR-A2 WAL 64MB cap + cloud-sync safe).
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
import re
import sqlite3
import time
from typing import Any, Sequence

from deeptutor.services.storage.sqlite_conn import open_sqlite

TRANSCRIPTS_DB_FILENAME = "_media_transcripts.sqlite3"
_CJK_OR_WORD_RE = re.compile(r"[\u4e00-\u9fff]|[A-Za-z0-9]+")


def ensure_transcript_cues_table(conn: sqlite3.Connection) -> None:
    """Create the unlimited per-material transcript cues table if missing."""
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS media_transcript_cues (
            material_id TEXT NOT NULL,
            seq INTEGER NOT NULL,
            start_ms INTEGER NOT NULL,
            end_ms INTEGER NOT NULL,
            text TEXT NOT NULL,
            translated_text TEXT NOT NULL DEFAULT '',
            source TEXT NOT NULL DEFAULT 'cc',
            confidence REAL NOT NULL DEFAULT 1.0,
            updated_at REAL NOT NULL,
            PRIMARY KEY (material_id, seq)
        )
        """
    )
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_mtc_mat_time ON media_transcript_cues(material_id, start_ms)"
    )

    conn.execute(
        """CREATE TABLE IF NOT EXISTS media_transcript_receipts (
               material_id TEXT NOT NULL, chunk_key TEXT NOT NULL,
               PRIMARY KEY (material_id, chunk_key)
           ) WITHOUT ROWID"""
    )


def transcript_parent(store, material_id: str) -> tuple[Any, ...]:
    """Capture the parent generation before inference, without holding a lock during ASR."""
    from deeptutor.reading.catalog_store import ReadingCatalogStore
    from deeptutor.reading.models import MaterialNotFound

    manifest = store.manifest(material_id)
    catalog = ReadingCatalogStore(store.root)
    record = catalog.get_material(material_id)
    # A deleted material that owned the original content id can still resolve
    # a sibling's shared manifest. Only accept catalog-less legacy content
    # when that directory is not backing another material.
    if record is None and catalog.count_materials_for_content(material_id):
        raise MaterialNotFound(f"material {material_id!r} not found")
    return (manifest.created_at, manifest.source_hash,
            (record.content_id, record.created_at) if record else None)


def append_material_cues(store, material_id, cues, *, parent=None, **options):
    """Share the material lease with deletion through publication and FTS projection."""
    from deeptutor.reading.models import ReadingUpgradeConflict

    with store._locked(material_id):
        actual = transcript_parent(store, material_id)
        if parent is not None and actual != parent:
            raise ReadingUpgradeConflict("The transcript material was replaced.")
        return append_transcript_cues(
            store.root / TRANSCRIPTS_DB_FILENAME, material_id, cues, **options
        )


def delete_transcript_cues(root: Path, material_id: str) -> None:
    path = root / TRANSCRIPTS_DB_FILENAME
    if not path.is_file():
        return
    with open_sqlite(path, timeout=15.0) as conn:
        conn.execute("BEGIN IMMEDIATE")
        ensure_transcript_cues_table(conn)
        conn.execute("DELETE FROM media_transcript_cues WHERE material_id = ?", (material_id,))
        conn.execute("DELETE FROM media_transcript_receipts WHERE material_id = ?", (material_id,))


def _tokenize_seam(text: str) -> list[str]:
    return [m.group(0).casefold() for m in _CJK_OR_WORD_RE.finditer(text or "")]


def _tokens_match_fuzzy(a: list[str], b: list[str], *, max_edits: int = 1) -> bool:
    if len(a) != len(b):
        return False
    mismatches = 0
    for x, y in zip(a, b, strict=False):
        if x != y:
            mismatches += 1
            if mismatches > max_edits:
                return False
    return True


def _strip_overlapping_prefix(prev_text: str, next_text: str) -> str:
    """Trim duplicated prefix from `next_text` overlapping suffix of `prev_text` (<=1 token edit)."""
    prev_toks = _tokenize_seam(prev_text)
    next_toks = _tokenize_seam(next_text)
    if not prev_toks or not next_toks:
        return next_text.strip()

    max_k = min(len(prev_toks), len(next_toks), 18)
    best_k = 0
    for k in range(max_k, 1, -1):
        # Never erase a whole sentence when a single digit/keyword differs (e.g. "第 0 句" vs "第 1 句")
        if k == len(prev_toks) and prev_toks != next_toks[:k]:
            continue
        allowed_edits = 1 if k >= 5 else 0
        if _tokens_match_fuzzy(prev_toks[-k:], next_toks[:k], max_edits=allowed_edits):
            best_k = k
            break

    if best_k == 0:
        if len(next_toks) <= len(prev_toks) and prev_toks == next_toks:
            return ""
        return next_text.strip()

    if best_k >= len(next_toks):
        return ""

    # Slice original `next_text` right after the `best_k`-th token match
    matches = list(_CJK_OR_WORD_RE.finditer(next_text))
    if best_k <= len(matches):
        cut_pos = matches[best_k - 1].end()
        return next_text[cut_pos:].lstrip(" ,，。、;；:：-—")
    return next_text.strip()


def stitch_overlapping_segments(
    existing_tail: Sequence[dict[str, Any]],
    incoming: Sequence[dict[str, Any]],
    *,
    overlap_window_ms: int = 1800,
) -> list[dict[str, Any]]:
    """Deduplicate & cleanly stitch overlapping audio-chunk cues across `[prev_end-1800ms, next_start+500ms]`."""
    out: list[dict[str, Any]] = []
    tail = list(existing_tail or [])
    for seg in incoming or []:
        text = str(seg.get("text") or "").strip()
        if not text:
            continue
        start_ms = int(
            seg["start_ms"]
            if "start_ms" in seg and seg["start_ms"] is not None
            else round(float(seg.get("start") or 0.0) * 1000)
        )
        end_ms_raw = seg.get("end_ms")
        if end_ms_raw is not None:
            end_ms = int(end_ms_raw)
        elif seg.get("end") is not None:
            end_ms = int(round(float(seg["end"]) * 1000))
        else:
            end_ms = start_ms + 4000
        end_ms = max(start_ms + 200, end_ms)

        # Check overlap against recent tail cues inside the overlap window
        window_prev = [
            p
            for p in (tail[-4:] + out[-2:])
            if int(p.get("end_ms", 0)) >= start_ms - overlap_window_ms
            and int(p.get("start_ms", 0)) <= start_ms + 500
        ]
        if window_prev:
            combined_prev = " ".join(str(p.get("text") or "") for p in window_prev)
            trimmed = _strip_overlapping_prefix(combined_prev, text)
            if not trimmed:
                continue
            text = trimmed

        item = {
            "start_ms": max(0, start_ms),
            "end_ms": max(start_ms + 200, end_ms),
            "text": text,
            "translated_text": str(seg.get("translated_text") or "").strip(),
            "source": str(seg.get("source") or "live_asr").strip()[:32] or "live_asr",
            "confidence": float(seg.get("confidence") if seg.get("confidence") is not None else 1.0),
        }
        out.append(item)
    return out


def _normalize_raw_cue(seg: dict[str, Any]) -> dict[str, Any] | None:
    text = str(seg.get("text") or "").strip()
    if not text:
        return None
    start_ms = int(
        seg["start_ms"]
        if "start_ms" in seg and seg["start_ms"] is not None
        else round(float(seg.get("start") or 0.0) * 1000)
    )
    end_ms_raw = seg.get("end_ms")
    if end_ms_raw is not None:
        end_ms = int(end_ms_raw)
    elif seg.get("end") is not None:
        end_ms = int(round(float(seg["end"]) * 1000))
    else:
        end_ms = start_ms + 4000
    return {
        "start_ms": max(0, start_ms),
        "end_ms": max(max(0, start_ms) + 200, end_ms),
        "text": text,
        "translated_text": str(seg.get("translated_text") or "").strip(),
        "source": str(seg.get("source") or "live_asr").strip()[:32] or "live_asr",
        "confidence": float(seg.get("confidence") if seg.get("confidence") is not None else 1.0),
    }


def append_transcript_cues(
    db_path: Path,
    material_id: str,
    cues: Sequence[dict[str, Any]],
    *,
    stitch: bool = True,
    fts_index: Any | None = None,
    material_title: str = "",
    chunk_key: str | None = None,
) -> dict[str, Any]:
    """Append timed cues into SQLite without truncation, stitching overlap seams automatically."""
    mat = (material_id or "").strip()
    if not mat:
        raise ValueError("material_id is required")
    db_path.parent.mkdir(parents=True, exist_ok=True)
    now = time.time()
    inserted: list[dict[str, Any]] = []
    incoming = [c for c in map(_normalize_raw_cue, cues) if c is not None]
    incoming.sort(key=lambda cue: cue["start_ms"])
    # WAV retries may produce different text. The WAV digest + timeline position
    # identifies that batch. For manual cues, allow rebatching on replay.
    batches = [(chunk_key, incoming)] if chunk_key else [
        (hashlib.sha256(json.dumps(
            [cue["start_ms"], cue["end_ms"], cue["source"], cue["text"]],
            ensure_ascii=False,
        ).encode()).hexdigest(), [cue])
        for cue in incoming
    ]
    with open_sqlite(db_path, timeout=15.0, row_factory=sqlite3.Row) as conn:
        conn.execute("BEGIN IMMEDIATE")
        ensure_transcript_cues_table(conn)
        fresh = []
        for key, batch in batches:
            cursor = conn.execute(
                "INSERT OR IGNORE INTO media_transcript_receipts VALUES (?, ?)", (mat, key)
            )
            if cursor.rowcount:
                fresh.extend(batch)
        max_seq = conn.execute(
            "SELECT COALESCE(MAX(seq), 0) FROM media_transcript_cues WHERE material_id = ?", (mat,)
        ).fetchone()[0]
        tail_rows = conn.execute(
            """
            SELECT seq, start_ms, end_ms, text
            FROM media_transcript_cues
            WHERE material_id = ? AND start_ms <= ?
            ORDER BY start_ms DESC, seq DESC
            LIMIT 6
            """,
            (mat, fresh[0]["start_ms"] if fresh else -1),
        ).fetchall()
        tail = [dict(r) for r in reversed(tail_rows)]
        to_write = stitch_overlapping_segments(tail, fresh) if stitch else fresh
        for item in to_write:
            max_seq += 1
            conn.execute(
                """
                INSERT INTO media_transcript_cues(
                    material_id, seq, start_ms, end_ms, text, translated_text, source, confidence, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    mat,
                    max_seq,
                    item["start_ms"],
                    item["end_ms"],
                    item["text"],
                    item["translated_text"],
                    item["source"],
                    item["confidence"],
                    now,
                ),
            )
            inserted.append({"seq": max_seq, **item})
        total_count = int(
            conn.execute(
                "SELECT COUNT(*) FROM media_transcript_cues WHERE material_id = ?",
                (mat,),
            ).fetchone()[0]
        )

    # Periodic FTS5 projection every 25 cues (or when explicitly provided) so online lectures are full-text searchable
    if fts_index is not None and inserted and (total_count % 25 < len(inserted) or total_count <= 25):
        try:
            all_cues = list_transcript_cues(db_path, mat, offset=0, limit=5000)["cues"]
            units = [(idx, c["text"]) for idx, c in enumerate(all_cues, start=1)]
            if units and hasattr(fts_index, "index_material_units"):
                fts_index.index_material_units(
                    material_id=mat,
                    title=material_title or mat,
                    revision=str(total_count),
                    units=units,
                )
        except Exception:  # noqa: BLE001
            pass

    return {
        "material_id": mat,
        "inserted_count": len(inserted),
        "total_count": total_count,
        "cues": inserted,
    }


def list_transcript_cues(
    db_path: Path,
    material_id: str,
    *,
    offset: int = 0,
    limit: int = 200,
    query: str = "",
) -> dict[str, Any]:
    """Read paginated (or search-filtered) cues for a material from SQLite."""
    mat = (material_id or "").strip()
    if not mat or not db_path.is_file():
        return {"material_id": mat, "total_count": 0, "offset": offset, "limit": limit, "cues": []}
    safe_offset = max(0, int(offset))
    safe_limit = max(1, min(5000, int(limit)))
    q = (query or "").strip()
    with open_sqlite(db_path, timeout=15.0, row_factory=sqlite3.Row) as conn:
        ensure_transcript_cues_table(conn)
        if q:
            like = f"%{q}%"
            total = int(
                conn.execute(
                    """
                    SELECT COUNT(*) FROM media_transcript_cues
                    WHERE material_id = ? AND (text LIKE ? OR translated_text LIKE ?)
                    """,
                    (mat, like, like),
                ).fetchone()[0]
            )
            rows = conn.execute(
                """
                SELECT seq, start_ms, end_ms, text, translated_text, source, confidence, updated_at
                FROM media_transcript_cues
                WHERE material_id = ? AND (text LIKE ? OR translated_text LIKE ?)
                ORDER BY start_ms ASC, seq ASC
                LIMIT ? OFFSET ?
                """,
                (mat, like, like, safe_limit, safe_offset),
            ).fetchall()
        else:
            total = int(
                conn.execute(
                    "SELECT COUNT(*) FROM media_transcript_cues WHERE material_id = ?",
                    (mat,),
                ).fetchone()[0]
            )
            rows = conn.execute(
                """
                SELECT seq, start_ms, end_ms, text, translated_text, source, confidence, updated_at
                FROM media_transcript_cues
                WHERE material_id = ?
                ORDER BY start_ms ASC, seq ASC
                LIMIT ? OFFSET ?
                """,
                (mat, safe_limit, safe_offset),
            ).fetchall()
    return {
        "material_id": mat,
        "total_count": total,
        "offset": safe_offset,
        "limit": safe_limit,
        "cues": [dict(r) for r in rows],
    }
