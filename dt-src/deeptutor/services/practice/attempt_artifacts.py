"""Private scratchpad image persistence, rich attempt artifact archive & orphan GC (M8-Review §4.1 & Patch #24).

Security & Sync Invariants:
- Handwritten scratchpad images are NEVER placed in `/files/attachments` (single-tenant);
  they live exclusively in `<db_dir>/practice_scratchpads/{entry_id}/{artifact_id}_{idx}.{ext}`
  and are served ONLY after `_entry(entry_id)` multi-user ACL verification.
- Rich step verdicts, rubric items, transcribed steps, and scratchpad image metadata are
  stored in `practice_attempt_artifacts`, keeping `practice_review_events.outcome_json`
  strictly `< 1.5 KB` and immune to `deterministic_sync.py[:8000]` truncation.
"""

from __future__ import annotations

import base64
from contextlib import closing
import json
import logging
from pathlib import Path
import re
import shutil
import sqlite3
import threading
import time
from typing import Any, Sequence
import uuid

from deeptutor.services.storage.sqlite_conn import connect_sqlite, open_sqlite

logger = logging.getLogger(__name__)

MAX_SCRATCHPAD_IMAGE_BYTES = 8 * 1024 * 1024  # 8 MB
_ARTIFACT_ID_RE = re.compile(r"^[A-Za-z0-9_-]{4,64}$")
_IMAGE_ID_RE = re.compile(r"^[A-Za-z0-9_.-]{1,64}$")
_DATA_URI_PREFIX_RE = re.compile(r"^data:image/[A-Za-z0-9.+-]+;base64,", re.I)

_PRUNE_LOCK = threading.Lock()
_LAST_PRUNE_AT: dict[str, float] = {}
_HOURLY_THROTTLE_SECONDS = 3600.0


def scratchpad_root(db_path: Path) -> Path:
    """Return the private scratchpad directory co-located with the workspace DB."""
    return Path(db_path).resolve().parent / "practice_scratchpads"


def _detect_image_magic(raw: bytes) -> tuple[str, str] | None:
    """Validate image magic bytes strictly (never trust client filename or MIME header)."""
    if raw.startswith(b"\x89PNG\r\n\x1a\n"):
        return "png", "image/png"
    if raw.startswith(b"\xff\xd8\xff"):
        return "jpg", "image/jpeg"
    if len(raw) >= 12 and raw[:4] == b"RIFF" and raw[8:12] == b"WEBP":
        return "webp", "image/webp"
    if raw.startswith((b"GIF87a", b"GIF89a")):
        return "gif", "image/gif"
    return None


def _decode_image_base64(image_base64: str) -> tuple[bytes, str, str]:
    raw_str = str(image_base64 or "").strip()
    if not raw_str:
        raise ValueError("Empty scratchpad image payload")
    b64_body = _DATA_URI_PREFIX_RE.sub("", raw_str)
    try:
        raw_bytes = base64.b64decode(b64_body, validate=True)
    except Exception:
        try:
            raw_bytes = base64.b64decode(b64_body, validate=False)
        except Exception as exc:
            raise ValueError("Invalid base64 image payload") from exc
    if not raw_bytes:
        raise ValueError("Decoded scratchpad image is empty")
    if len(raw_bytes) > MAX_SCRATCHPAD_IMAGE_BYTES:
        raise ValueError("Scratchpad image exceeds 8 MB limit")
    magic = _detect_image_magic(raw_bytes)
    if magic is None:
        raise ValueError("Unsupported scratchpad image format (expected PNG, JPEG, WEBP, or GIF)")
    return raw_bytes, magic[0], magic[1]


def save_scratchpad_image(
    db_path: Path,
    *,
    entry_id: int,
    artifact_id: str,
    idx: int,
    image_base64: str,
) -> dict[str, Any]:
    """Validate magic bytes + size <= 8 MB and write privately to `practice_scratchpads/{entry_id}/`."""
    if not _ARTIFACT_ID_RE.fullmatch(str(artifact_id or "")):
        raise ValueError("Invalid artifact_id")
    eid = int(entry_id)
    if eid <= 0:
        raise ValueError("Invalid entry_id")
    raw_bytes, ext, mime_type = _decode_image_base64(image_base64)
    root = scratchpad_root(db_path)
    entry_dir = (root / str(eid)).resolve()
    if not entry_dir.is_relative_to(root.resolve()):
        raise ValueError("Invalid scratchpad target directory")
    entry_dir.mkdir(parents=True, exist_ok=True)

    filename = f"{artifact_id}_{int(idx)}.{ext}"
    target = (entry_dir / filename).resolve()
    if not target.is_relative_to(entry_dir):
        raise ValueError("Invalid scratchpad image filename")
    target.write_bytes(raw_bytes)

    image_id = f"img_{int(idx)}"
    return {
        "id": image_id,
        "filename": filename,
        "mime_type": mime_type,
        "size_bytes": len(raw_bytes),
        "url": f"/api/question-notebook/practice/artifacts/{artifact_id}/image/{image_id}",
    }


def persist_attempt_artifact(
    db_path: Path,
    *,
    entry_id: int,
    grading_mode: str,
    score_earned: float | None = None,
    score_max: float | None = None,
    score_ratio: float | None = None,
    earliest_error_step: int | None = None,
    earliest_error_text: str = "",
    error_category: str = "",
    bug_tag: str = "",
    misconception_code: str = "",
    feedback_summary: str = "",
    transcribed_steps: Sequence[str] = (),
    step_verdicts: Sequence[dict[str, Any]] = (),
    rubric_items: Sequence[dict[str, Any]] = (),
    scratchpad_images: Sequence[dict[str, Any]] = (),
    owner_id: str = "local",
    workspace_id: str = "",
    artifact_id: str = "",
    request_id: str = "",
    now: float | None = None,
) -> str:
    """Persist rich grading/handwriting metadata into `practice_attempt_artifacts`."""
    from .storage import initialize_practice

    aid = artifact_id.strip() or f"art_{uuid.uuid4().hex[:20]}"
    ts = time.time() if now is None else float(now)
    with open_sqlite(db_path, timeout=10) as conn:
        initialize_practice(conn)
        conn.execute("BEGIN IMMEDIATE")
        conn.execute(
            """
            INSERT OR REPLACE INTO practice_attempt_artifacts(
                artifact_id, entry_id, request_id, owner_id, workspace_id,
                grading_mode, score_earned, score_max, score_ratio,
                earliest_error_step, earliest_error_text, error_category,
                bug_tag, misconception_code, feedback_summary,
                transcribed_steps_json, step_verdicts_json,
                rubric_items_json, scratchpad_images_json, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                aid,
                int(entry_id),
                str(request_id or "").strip(),
                str(owner_id or "local").strip(),
                str(workspace_id or "").strip(),
                str(grading_mode or "").strip(),
                score_earned,
                score_max,
                score_ratio,
                earliest_error_step,
                str(earliest_error_text or "")[:1000],
                str(error_category or "")[:64],
                str(bug_tag or "")[:120],
                str(misconception_code or "")[:128],
                str(feedback_summary or "")[:2000],
                json.dumps(list(transcribed_steps), ensure_ascii=False),
                json.dumps(list(step_verdicts), ensure_ascii=False),
                json.dumps(list(rubric_items), ensure_ascii=False),
                json.dumps(list(scratchpad_images), ensure_ascii=False),
                ts,
            ),
        )
        _maybe_prune_orphan_attempt_artifacts(conn, db_path, now=ts)
        conn.commit()
    return aid


def bind_artifact_to_request(
    conn: sqlite3.Connection,
    *,
    artifact_id: str,
    entry_id: int,
    request_id: str,
) -> str:
    """Bind a pre-review graded artifact to its committed `practice_review_events.request_id`."""
    aid = str(artifact_id or "").strip()
    if not aid:
        return ""
    has_tbl = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='practice_attempt_artifacts'"
    ).fetchone()
    if not has_tbl:
        return ""
    conn.execute(
        """
        UPDATE practice_attempt_artifacts
        SET request_id = ?
        WHERE artifact_id = ? AND entry_id = ?
        """,
        (str(request_id), aid, int(entry_id)),
    )
    row = conn.execute(
        "SELECT misconception_code FROM practice_attempt_artifacts WHERE artifact_id = ? AND entry_id = ?",
        (aid, int(entry_id)),
    ).fetchone()
    return str(row[0] or "").strip() if row else ""


def resolve_artifact_image_path(
    db_path: Path,
    *,
    artifact_id: str,
    image_id: str,
) -> tuple[int, Path, str]:
    """Locate `(entry_id, disk_path, mime_type)` with strict traversal prevention.

    Raises `LookupError` if not found or `ValueError` on invalid identifiers.
    Callers MUST authorize `entry_id` via `_entry(entry_id)` before reading bytes!
    """
    aid = str(artifact_id or "").strip()
    iid = str(image_id or "").strip()
    if not _ARTIFACT_ID_RE.fullmatch(aid):
        raise ValueError("Invalid artifact_id")
    if not _IMAGE_ID_RE.fullmatch(iid) or ".." in iid or "/" in iid or "\\" in iid:
        raise ValueError("Invalid image_id")
    if not db_path.exists():
        raise LookupError("Artifact not found")

    with closing(connect_sqlite(db_path, timeout=6, row_factory=sqlite3.Row)) as conn:
        has_tbl = conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='practice_attempt_artifacts'"
        ).fetchone()
        if not has_tbl:
            raise LookupError("Artifact not found")
        row = conn.execute(
            "SELECT entry_id, scratchpad_images_json FROM practice_attempt_artifacts WHERE artifact_id = ?",
            (aid,),
        ).fetchone()
    if row is None:
        raise LookupError("Artifact not found")

    entry_id = int(row["entry_id"])
    try:
        images = json.loads(row["scratchpad_images_json"] or "[]")
    except ValueError:
        images = []
    if not isinstance(images, list):
        images = []

    matched = None
    for item in images:
        if not isinstance(item, dict):
            continue
        if str(item.get("id") or "") == iid or str(item.get("filename") or "") == iid:
            matched = item
            break
    if matched is None:
        raise LookupError("Artifact image not found")

    filename = str(matched.get("filename") or "").strip()
    if not filename or ".." in filename or "/" in filename or "\\" in filename:
        raise LookupError("Artifact image unavailable")

    root = scratchpad_root(db_path).resolve()
    entry_dir = (root / str(entry_id)).resolve()
    target = (entry_dir / filename).resolve()
    if not entry_dir.is_relative_to(root) or not target.is_relative_to(entry_dir):
        raise LookupError("Invalid artifact image path")
    if not target.is_file():
        raise LookupError("Artifact image file missing")
    mime_type = str(matched.get("mime_type") or "image/png")
    return entry_id, target, mime_type


def cleanup_entry_scratchpads(db_path: Path, entry_ids: Sequence[int]) -> int:
    """Patch #24: Remove private scratchpad directories after entry deletion."""
    root = scratchpad_root(db_path)
    if not root.is_dir():
        return 0
    root_resolved = root.resolve()
    removed = 0
    for eid in entry_ids:
        try:
            clean_id = int(eid)
        except (TypeError, ValueError):
            continue
        if clean_id <= 0:
            continue
        target_dir = (root_resolved / str(clean_id)).resolve()
        if not target_dir.is_relative_to(root_resolved) or target_dir == root_resolved:
            continue
        if target_dir.is_dir():
            shutil.rmtree(target_dir, ignore_errors=True)
            removed += 1
    return removed


def _prune_orphan_attempt_artifacts_in_conn(
    conn: sqlite3.Connection,
    db_path: Path,
    *,
    max_age_sec: float = 86400.0,
    limit: int = 100,
    now: float | None = None,
) -> dict[str, int]:
    """Patch #24: Clean expired unbound artifact rows and orphan disk images."""
    moment = time.time() if now is None else float(now)
    cutoff = moment - max(60.0, float(max_age_sec))
    cap = max(1, min(int(limit), 500))
    root = scratchpad_root(db_path)

    rows_deleted = 0
    files_deleted = 0

    has_tbl = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='practice_attempt_artifacts'"
    ).fetchone()
    if has_tbl:
        stale_rows = conn.execute(
            """
            SELECT artifact_id, entry_id, scratchpad_images_json
            FROM practice_attempt_artifacts
            WHERE COALESCE(request_id, '') = '' AND created_at < ?
            ORDER BY created_at ASC
            LIMIT ?
            """,
            (cutoff, cap),
        ).fetchall()
        stale_ids: list[str] = []
        for r in stale_rows:
            aid = str(r[0])
            eid = int(r[1])
            stale_ids.append(aid)
            try:
                imgs = json.loads(r[2] or "[]")
            except ValueError:
                imgs = []
            if isinstance(imgs, list) and root.is_dir():
                entry_dir = (root / str(eid)).resolve()
                if entry_dir.is_relative_to(root.resolve()) and entry_dir.is_dir():
                    for img in imgs:
                        fname = str((img or {}).get("filename") or "").strip() if isinstance(img, dict) else ""
                        if not fname or "/" in fname or "\\" in fname or ".." in fname:
                            continue
                        fpath = (entry_dir / fname).resolve()
                        if fpath.is_relative_to(entry_dir) and fpath.is_file():
                            fpath.unlink(missing_ok=True)
                            files_deleted += 1
                    try:
                        if not any(entry_dir.iterdir()):
                            entry_dir.rmdir()
                    except OSError:
                        pass
        if stale_ids:
            ph = ",".join("?" for _ in stale_ids)
            cur = conn.execute(
                f"DELETE FROM practice_attempt_artifacts WHERE artifact_id IN ({ph})",
                stale_ids,
            )
            rows_deleted = int(cur.rowcount or 0)

    # Also sweep orphan disk files not referenced by any surviving artifact row
    if root.is_dir():
        known_files: set[tuple[str, str]] = set()
        if has_tbl:
            for r in conn.execute(
                "SELECT entry_id, scratchpad_images_json FROM practice_attempt_artifacts WHERE scratchpad_images_json != '[]'"
            ).fetchall():
                eid_str = str(int(r[0]))
                try:
                    imgs = json.loads(r[1] or "[]")
                except ValueError:
                    imgs = []
                if isinstance(imgs, list):
                    for img in imgs:
                        if isinstance(img, dict) and img.get("filename"):
                            known_files.add((eid_str, str(img["filename"])))
        root_res = root.resolve()
        orphan_budget = cap
        for entry_dir in sorted(root_res.iterdir()):
            if orphan_budget <= 0:
                break
            if not entry_dir.is_dir():
                continue
            eid_str = entry_dir.name
            for fpath in sorted(entry_dir.iterdir()):
                if orphan_budget <= 0:
                    break
                if not fpath.is_file():
                    continue
                if (eid_str, fpath.name) in known_files:
                    continue
                try:
                    st = fpath.stat()
                except OSError:
                    continue
                if st.st_mtime < cutoff:
                    fpath.unlink(missing_ok=True)
                    files_deleted += 1
                    orphan_budget -= 1
            try:
                if not any(entry_dir.iterdir()):
                    entry_dir.rmdir()
            except OSError:
                pass

    return {"deleted_rows": rows_deleted, "deleted_files": files_deleted}


def prune_orphan_attempt_artifacts(
    db_path: Path | str,
    *,
    conn: sqlite3.Connection | None = None,
    max_age_sec: float = 86400.0,
    limit: int = 100,
    now: float | None = None,
) -> dict[str, int]:
    """Patch #24: Clean expired unbound artifact rows and orphan disk images."""
    target_db = Path(db_path)
    if conn is not None:
        return _prune_orphan_attempt_artifacts_in_conn(
            conn, target_db, max_age_sec=max_age_sec, limit=limit, now=now
        )
    if not target_db.exists():
        return {"deleted_rows": 0, "deleted_files": 0}
    with open_sqlite(target_db) as own_conn:
        own_conn.execute("BEGIN IMMEDIATE")
        res = _prune_orphan_attempt_artifacts_in_conn(
            own_conn, target_db, max_age_sec=max_age_sec, limit=limit, now=now
        )
        own_conn.commit()
        return res


def _maybe_prune_orphan_attempt_artifacts(
    conn: sqlite3.Connection,
    db_path: Path,
    *,
    now: float | None = None,
) -> None:
    moment = time.time() if now is None else float(now)
    key = str(Path(db_path).resolve())
    with _PRUNE_LOCK:
        last = _LAST_PRUNE_AT.get(key, 0.0)
        if moment - last < _HOURLY_THROTTLE_SECONDS:
            return
        _LAST_PRUNE_AT[key] = moment
    try:
        _prune_orphan_attempt_artifacts_in_conn(
            conn, db_path, max_age_sec=86400.0, limit=100, now=moment
        )
    except Exception as exc:  # noqa: BLE001
        logger.debug("Lazy orphan artifact prune skipped: %s", exc)
