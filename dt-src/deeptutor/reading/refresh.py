"""Batch re-extraction for already-ingested reading materials.

Materials ingested before embedded-figure extraction existed still say
``media_count == 0`` in their ``manifest.json`` and have no ``media.json`` beside
it. Fixing that one material at a time used to mean deleting and re-importing,
which throws away the reader's annotations, bookmarks and position. This module
drives the in-place ``ReadingStore.refresh_document`` (extract the raw bytes
again, keep user-owned state) over a set of materials and optionally backfills
image captions.

Re-extraction is **serial on purpose**: each write goes through the store's
per-material lock and a refresh stages a whole directory, so parallel refreshes
only fight for disk against no measurable win.

The CLI wrapper lives in ``scripts/reading_refresh_figures.py``.
"""

from __future__ import annotations

from contextlib import closing
import difflib
import logging
from pathlib import Path
import re
import sqlite3
import time
from typing import Any, Sequence
import uuid

from deeptutor.reading.models import ReadingError
from deeptutor.reading.store import ReadingStore
from deeptutor.services.pdf_backend.types import is_native_pdf_extractor

logger = logging.getLogger(__name__)


def _load_manifests(
    store: ReadingStore, material_ids: Sequence[str] | None
) -> tuple[list[Any], list[dict[str, Any]]]:
    """Return (manifests, missing). *missing* rows carry id + reason."""
    if material_ids is None:
        return list(store.list_materials()), []
    manifests: list[Any] = []
    missing: list[dict[str, Any]] = []
    for material_id in material_ids:
        try:
            manifests.append(store.manifest(material_id))
        except ReadingError as exc:
            missing.append({"material_id": str(material_id), "error": str(exc)})
    return manifests, missing


def _has_raw_pdf(store: ReadingStore, material_id: str) -> bool:
    """Whether the original PDF bytes are still on disk to re-extract from."""
    raw = store.raw_path(material_id)
    return raw is not None and raw.suffix.lower() == ".pdf"


def _select(
    store: ReadingStore, material_ids: Sequence[str] | None
) -> tuple[list[tuple[str, str, int]], int, list[dict[str, Any]]]:
    """Split candidates into (eligible rows, skipped count, missing rows)."""
    manifests, missing = _load_manifests(store, material_ids)
    eligible: list[tuple[str, str, int]] = []
    skipped = 0
    for manifest in manifests:
        if not is_native_pdf_extractor(manifest.extractor) or not _has_raw_pdf(store, manifest.material_id):
            skipped += 1
            continue
        eligible.append((manifest.material_id, manifest.filename, manifest.media_count))
    return eligible, skipped, missing


def pdf_materials(
    store: ReadingStore, *, material_ids: Sequence[str] | None = None
) -> list[tuple[str, str, int]]:
    """PDF materials worth re-extracting: ``(material_id, filename, old_media)``.

    Only native PDF materials whose original bytes are still on disk
    qualify; anything else (DOCX/PPTX/EPUB/OCR text) is skipped and counted
    internally. Pass *material_ids* to restrict the set to specific ids.
    """
    eligible, _, _ = _select(store, material_ids)
    return eligible


def _refresh_document(store: ReadingStore, material_id: str) -> Any:
    """Call the in-place re-extraction, failing clearly when it is missing.

    SYN-23: Silently captures pre/post text and flags affected FSRS cards stale
    whenever a refreshed document changes (e.g. revised legal statute / web doc).
    """
    refresh = getattr(store, "refresh_document", None)
    if refresh is None:
        raise ReadingError(
            "ReadingStore.refresh_document is not available in this build; "
            "cannot re-extract (use --dry-run to inspect without writing)."
        )
    def _snapshot_material_text() -> str:
        try:
            if hasattr(store, "iter_units"):
                parts: list[str] = []
                for idx_u, (_loc, txt) in enumerate(store.iter_units(material_id)):
                    parts.append(str(txt or ""))
                    if idx_u >= 29:
                        break
                return "\n".join(parts)
            if hasattr(store, "read_units"):
                units, _ = store.read_units(material_id, list(range(1, 31)))
                return "\n".join(str(txt or "") for _, txt in units)
        except Exception:
            return ""
        return ""

    old_text = _snapshot_material_text()
    result = refresh(material_id)
    try:
        new_text = _snapshot_material_text()
        if old_text and new_text and old_text != new_text:
            from pathlib import Path

            from deeptutor.services.session import get_sqlite_session_store

            diff_live_document_and_flag_stale_cards(
                Path(get_sqlite_session_store().db_path),
                material_id=material_id,
                old_text=old_text,
                new_text=new_text,
            )
    except Exception:
        pass
    return result


async def _caption_material_media(store: ReadingStore, material_id: str, *, force: bool) -> int:
    """Caption one material's media, importing the captions module lazily.

    Deferred so ``--dry-run`` keeps working before ``captions.py`` lands.
    """
    try:
        from deeptutor.reading.captions import caption_material_media
    except ImportError as exc:  # pragma: no cover - depends on build state
        raise ReadingError(
            "captioning is unavailable: deeptutor.reading.captions is not importable"
        ) from exc
    return int(await caption_material_media(material_id, store=store, force=force, limit=None))


async def refresh_materials(
    store: ReadingStore,
    material_ids: Sequence[str] | None,
    *,
    dry_run: bool,
    caption: bool,
    caption_force: bool,
    limit: int | None,
) -> dict[str, Any]:
    """Re-extract eligible PDFs in place and optionally caption their media.

    One material's failure is recorded and the loop continues. Returns a summary
    dict: ``processed`` / ``skipped`` / ``media_added`` / ``captions`` /
    ``failures`` plus per-material ``rows`` for the caller's table. *dry_run*
    only reads: it prints each material's filename, media count and unit count
    without importing or calling any write path.
    """
    eligible, skipped, missing = _select(store, material_ids)
    selected = eligible if limit is None else eligible[: max(0, int(limit))]

    summary: dict[str, Any] = {
        "dry_run": bool(dry_run),
        "processed": 0,
        "skipped": skipped,
        "media_added": 0,
        "captions": 0,
        "failures": list(missing),
        "rows": [],
    }
    total = len(selected)
    for index, (material_id, filename, old_media) in enumerate(selected, start=1):
        label = f"[{index}/{total}] {material_id} {filename}"
        try:
            if dry_run:
                manifest = store.manifest(material_id)
                suffix = " + captions" if caption else ""
                print(
                    f"{label}: would re-extract — media={old_media} "
                    f"units={manifest.unit_count}{suffix}",
                    flush=True,
                )
                summary["rows"].append(
                    {
                        "material_id": material_id,
                        "filename": filename,
                        "old_media": old_media,
                        "new_media": None,
                        "captions": None,
                    }
                )
            else:
                _refresh_document(store, material_id)
                new_media = len(store.media_items(material_id))
                caption_count = 0
                if caption:
                    caption_count = await _caption_material_media(
                        store, material_id, force=caption_force
                    )
                gained = max(0, new_media - old_media)
                summary["media_added"] += gained
                summary["captions"] += caption_count
                print(
                    f"{label}: media {old_media} -> {new_media} (+{gained}), "
                    f"captions {caption_count}",
                    flush=True,
                )
                summary["rows"].append(
                    {
                        "material_id": material_id,
                        "filename": filename,
                        "old_media": old_media,
                        "new_media": new_media,
                        "captions": caption_count,
                    }
                )
            summary["processed"] = len(summary["rows"])
        except Exception as exc:  # noqa: BLE001 - one bad material must not stop the batch
            print(f"{label}: FAILED — {exc}", flush=True)
            summary["failures"].append(
                {"material_id": material_id, "filename": filename, "error": str(exc)}
            )
    return summary


def diff_live_document_and_flag_stale_cards(
    db_path: Path,
    *,
    material_id: str,
    old_text: str,
    new_text: str,
    section_hint: str = "",
) -> dict[str, Any]:
    """SYN-23: Detect real textual/legal-statute revisions & auto-flag affected FSRS cards stale."""
    old_lines = [line.strip() for line in (old_text or "").splitlines() if line.strip()]
    new_lines = [line.strip() for line in (new_text or "").splitlines() if line.strip()]
    diff_lines = list(difflib.unified_diff(old_lines, new_lines, lineterm="", n=1))
    changed_lines = [
        ln
        for ln in diff_lines
        if (ln.startswith("+") or ln.startswith("-")) and not ln.startswith(("+++", "---"))
    ]

    if not changed_lines:
        return {
            "synergy_id": "SYN-23",
            "material_id": material_id,
            "has_changes": False,
            "changed_line_count": 0,
            "flagged_entry_ids": [],
            "diff_preview": [],
        }

    # Extract significant EN words + CJK 2-char bigrams from modified lines to target matching cards
    changed_blob = " ".join(ln[1:] for ln in changed_lines).casefold()
    diff_tokens: set[str] = set(re.findall(r"[a-z0-9]{3,}", changed_blob))
    for zh_run in re.findall(r"[\u4e00-\u9fff]{2,}", changed_blob):
        if len(zh_run) <= 4:
            diff_tokens.add(zh_run)
        for i in range(len(zh_run) - 1):
            diff_tokens.add(zh_run[i : i + 2])
    diff_summary = " | ".join(changed_lines[:6])[:500]

    db_path.parent.mkdir(parents=True, exist_ok=True)
    flagged_ids: list[int] = []
    with closing(sqlite3.connect(db_path, timeout=8)) as conn, conn:
        conn.row_factory = sqlite3.Row
        conn.execute(
            """
        CREATE TABLE IF NOT EXISTS synergy_stale_cards (
            stale_id TEXT PRIMARY KEY,
            entry_id INTEGER NOT NULL,
            material_id TEXT NOT NULL,
            section_hint TEXT NOT NULL DEFAULT '',
            diff_summary TEXT NOT NULL DEFAULT '',
            status TEXT NOT NULL DEFAULT 'needs_reverification',
            flagged_at REAL NOT NULL
        )
        """
        )
        has_nb = conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='notebook_entries'"
        ).fetchone()
        if has_nb:
            rows = conn.execute(
                """SELECT id, question, correct_answer, explanation
                   FROM notebook_entries
                   WHERE material_id = ?""",
                (material_id,),
            ).fetchall()
            for r in rows:
                card_blob = f"{r['question']} {r['correct_answer']} {r['explanation']}".casefold()
                # Flag if card overlaps modified statute tokens OR if material changed and tokens are empty
                if not diff_tokens or any(tok in card_blob for tok in diff_tokens):
                    eid = int(r["id"])
                    flagged_ids.append(eid)
                    conn.execute(
                        """
                        INSERT INTO synergy_stale_cards(
                            stale_id, entry_id, material_id, section_hint,
                            diff_summary, status, flagged_at
                        ) VALUES (?, ?, ?, ?, ?, 'needs_reverification', ?)
                        """,
                        (
                            f"stale_{uuid.uuid4().hex[:10]}",
                            eid,
                            material_id,
                            section_hint[:120],
                            diff_summary,
                            time.time(),
                        ),
                    )

    return {
        "synergy_id": "SYN-23",
        "material_id": material_id,
        "has_changes": True,
        "changed_line_count": len(changed_lines),
        "flagged_count": len(flagged_ids),
        "flagged_entry_ids": flagged_ids,
        "diff_preview": changed_lines[:10],
    }
