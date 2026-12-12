"""Class A SQLite snapshot store for Interactive Learning Lab 2.0 (ADR-LAB-2.0).

Stores immutable `lucern.lab_snapshot/v1` records inside the workspace's existing
`chat_history.db` via `connect_sqlite` + `SQLiteStoreRegistry` (zero extra DB files,
full ADR-A2 upgrade backup, cloud-sync WAL downgrade, recovery, and readonly-schema
protection). Enforces server-side SVG second-pass validation and reference-protected
500-item LRU eviction so note-linked snapshots (`synergy_outline_bilinks`) never break.
"""

from __future__ import annotations

import hashlib
import json
import math
from pathlib import Path
import re
import sqlite3
import time
from typing import Any
from xml.etree import ElementTree as ET

from deeptutor.services.storage.sqlite_conn import is_readonly_schema_mode, open_sqlite
from deeptutor.services.storage.store_registry import SQLiteStoreRegistry

LAB_SNAPSHOT_FEATURE = "lab_snapshots"
LAB_SNAPSHOT_SCHEMA_VERSION = 1
MAX_SNAPSHOTS_PER_WORKSPACE = 500
MAX_STATE_DEPTH = 32
MAX_STATE_JSON_BYTES = 128 * 1024
MAX_SUMMARY_JSON_BYTES = 8 * 1024
MAX_STDOUT_EXCERPT_BYTES = 4 * 1024
MAX_SVG_PREVIEW_BYTES = 64 * 1024
MAX_TOTAL_WRITE_BYTES = 200 * 1024

_VALID_MODES = frozenset({"math", "reactive", "pyodide"})
_SNAPSHOT_ID_RE = re.compile(r"^lab_[0-9A-HJKMNP-TV-Z]{26}$")

_FORBIDDEN_SVG_TAGS = frozenset(
    {
        "script",
        "foreignobject",
        "iframe",
        "object",
        "embed",
        "animate",
        "animatemotion",
        "animatetransform",
        "set",
        "feimage",
        "style",
    }
)
_DANGEROUS_SVG_PATTERN = re.compile(
    r"(?:<\s*(?:script|foreignobject|iframe|object|embed)\b"
    r"|\bon[a-z]+\s*="
    r"|javascript\s*:"
    r"|vbscript\s*:"
    r"|data\s*:\s*text/html"
    r"|data\s*:\s*image/svg\+xml)",
    re.IGNORECASE,
)


class LabSnapshotError(ValueError):
    """Domain error for Lab snapshot persistence & validation."""

    def __init__(self, message: str, status_code: int = 400) -> None:
        super().__init__(message)
        self.status_code = status_code


def _db_path() -> Path:
    from deeptutor.services.path_service import get_path_service

    return Path(get_path_service().get_chat_history_db())


def _create_schema(db_path: Path) -> None:
    with open_sqlite(db_path) as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS lab_snapshots (
              snapshot_id TEXT PRIMARY KEY,
              mode TEXT NOT NULL CHECK(mode IN ('math','reactive','pyodide')),
              title TEXT NOT NULL,
              origin_json TEXT NOT NULL DEFAULT '{}',
              state_json TEXT NOT NULL,
              summary_json TEXT NOT NULL DEFAULT '[]',
              stdout_excerpt TEXT NOT NULL DEFAULT '',
              svg_preview TEXT NOT NULL DEFAULT '',
              fingerprint_sha256 TEXT NOT NULL,
              created_at REAL NOT NULL
            )
            """
        )
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_lab_snapshots_created ON lab_snapshots(created_at DESC)"
        )
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_lab_snapshots_mode ON lab_snapshots(mode, created_at DESC)"
        )


def _ensure_store(db_path: Path, *, write: bool = False) -> None:
    if write and is_readonly_schema_mode():
        raise LabSnapshotError(
            "Database is currently in read-only schema safety mode.",
            status_code=423,
        )
    if not write and is_readonly_schema_mode() and not db_path.is_file():
        return
    try:
        SQLiteStoreRegistry.initialize(
            db_path,
            LAB_SNAPSHOT_FEATURE,
            LAB_SNAPSHOT_SCHEMA_VERSION,
            lambda: _create_schema(db_path),
            tables=("lab_snapshots",),
        )
    except sqlite3.OperationalError as exc:
        if "readonly" in str(exc).lower():
            raise LabSnapshotError(
                "Database is currently in read-only schema safety mode.",
                status_code=423,
            ) from exc
        raise


def validate_and_sanitize_lab_svg(raw_svg: str) -> str:
    """Server-side second-pass SVG security validation (ADR-LAB-2.0).

    Rejects any SVG exceeding 64 KiB or containing scripts, foreignObject,
    event handlers, javascript:/data:text/html URIs, or invalid XML structure.
    """
    cleaned = str(raw_svg or "").strip()
    if not cleaned:
        return ""
    if len(cleaned.encode("utf-8")) > MAX_SVG_PREVIEW_BYTES:
        raise LabSnapshotError(
            f"svg_preview exceeds {MAX_SVG_PREVIEW_BYTES} byte limit.",
            status_code=413,
        )
    if _DANGEROUS_SVG_PATTERN.search(cleaned):
        raise LabSnapshotError(
            "svg_preview contains disallowed active content or URI scheme.",
            status_code=400,
        )
    try:
        root = ET.fromstring(cleaned)
    except ET.ParseError as exc:
        raise LabSnapshotError("svg_preview is not valid XML/SVG.", status_code=400) from exc

    root_tag = root.tag.split("}")[-1].lower()
    if root_tag != "svg":
        raise LabSnapshotError("svg_preview root element must be <svg>.", status_code=400)

    for elem in root.iter():
        tag_name = elem.tag.split("}")[-1].lower()
        if tag_name in _FORBIDDEN_SVG_TAGS:
            raise LabSnapshotError(
                f"svg_preview contains disallowed element <{tag_name}>.",
                status_code=400,
            )
        for attr_name, attr_val in elem.attrib.items():
            lname = attr_name.split("}")[-1].lower()
            val_s = str(attr_val or "").strip()
            if lname.startswith("on") or lname == "style":
                raise LabSnapshotError(
                    f"svg_preview contains disallowed attribute '{lname}'.",
                    status_code=400,
                )
            if lname == "href":
                if not val_s.startswith("#"):
                    raise LabSnapshotError(
                        "svg_preview external or non-fragment href is not allowed.",
                        status_code=400,
                    )
            if _DANGEROUS_SVG_PATTERN.search(val_s):
                raise LabSnapshotError(
                    "svg_preview attribute contains disallowed scheme.",
                    status_code=400,
                )
    return cleaned


def _referenced_snapshot_ids(conn: sqlite3.Connection, db_path: Path) -> set[str]:
    """Collect snapshot IDs referenced by `synergy_outline_bilinks` (`target_kind='lab_snapshot'`)."""
    protected: set[str] = set()

    def _collect_from(cursor_conn: sqlite3.Connection) -> None:
        has_tbl = cursor_conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='synergy_outline_bilinks'"
        ).fetchone()
        if not has_tbl:
            return
        rows = cursor_conn.execute(
            "SELECT target_raw, target_norm FROM synergy_outline_bilinks WHERE target_kind = 'lab_snapshot'"
        ).fetchall()
        for raw, norm in rows:
            for candidate in (str(raw or ""), str(norm or "")):
                token = candidate.strip()
                if token.lower().startswith("lab:"):
                    token = token[4:]
                token_upper = "lab_" + token[4:].upper() if token.lower().startswith("lab_") else token
                if _SNAPSHOT_ID_RE.match(token_upper):
                    protected.add(token_upper)

    _collect_from(conn)

    # Missing optional stores are normal. An inaccessible store cannot prove
    # that any particular snapshot is safe to discard.
    from deeptutor.services.path_service import get_path_service

    reading_dir = Path(get_path_service().get_reading_dir())
    for candidate in {
        reading_dir / "cognition.sqlite3",
        reading_dir / "reading_outline.sqlite3",
        db_path.parent / "cognition.sqlite3",
    }:
        try:
            candidate.lstat()
        except FileNotFoundError:
            continue
        resolved = candidate.resolve(strict=True)
        if resolved != db_path.resolve():
            with open_sqlite(resolved.as_uri() + "?mode=ro", uri=True) as ro_conn:
                _collect_from(ro_conn)
    return protected


def _count_backlinks(conn: sqlite3.Connection, db_path: Path, snapshot_id: str) -> int:
    """Count references to `snapshot_id` in `synergy_outline_bilinks`."""
    norm_a = f"lab:{snapshot_id}".casefold()
    norm_b = snapshot_id.casefold()
    total = 0

    def _count_in(cursor_conn: sqlite3.Connection) -> int:
        has_tbl = cursor_conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='synergy_outline_bilinks'"
        ).fetchone()
        if not has_tbl:
            return 0
        row = cursor_conn.execute(
            """
            SELECT COUNT(*) FROM synergy_outline_bilinks
            WHERE target_kind = 'lab_snapshot' AND target_norm IN (?, ?)
            """,
            (norm_a, norm_b),
        ).fetchone()
        return int(row[0]) if row else 0

    total += _count_in(conn)
    try:
        from deeptutor.services.path_service import get_path_service

        reading_dir = Path(get_path_service().get_reading_dir())
        for candidate_db in (
            reading_dir / "cognition.sqlite3",
            reading_dir / "reading_outline.sqlite3",
            db_path.parent / "cognition.sqlite3",
        ):
            if candidate_db.is_file() and candidate_db.resolve() != db_path.resolve():
                try:
                    with open_sqlite(candidate_db.as_uri() + "?mode=ro", uri=True) as ro_conn:
                        total += _count_in(ro_conn)
                except sqlite3.Error:
                    continue
    except Exception:
        pass
    return total


def _evict_unreferenced_lru(
    conn: sqlite3.Connection,
    db_path: Path,
    *,
    inserted_id: str,
    max_items: int = MAX_SNAPSHOTS_PER_WORKSPACE,
) -> int:
    """Enforce quota by evicting oldest snapshots NOT referenced by notes."""
    row = conn.execute("SELECT COUNT(*) FROM lab_snapshots").fetchone()
    total = int(row[0]) if row else 0
    if total <= max_items:
        return 0

    excess = total - max_items
    try:
        protected = _referenced_snapshot_ids(conn, db_path)
    except Exception as exc:
        raise LabSnapshotError(
            "Snapshot quota reached and note references could not be verified.", status_code=409
        ) from exc
    candidates = conn.execute(
        "SELECT snapshot_id FROM lab_snapshots WHERE snapshot_id <> ? ORDER BY created_at, rowid",
        (inserted_id,),
    ).fetchall()

    to_delete: list[str] = []
    for (snap_id,) in candidates:
        if len(to_delete) >= excess:
            break
        if snap_id in protected:
            continue
        to_delete.append(snap_id)

    if len(to_delete) < excess:
        raise LabSnapshotError("Snapshot quota reached. No safe eviction available.", status_code=409)
    if to_delete:
        placeholders = ",".join("?" for _ in to_delete)
        conn.execute(
            f"DELETE FROM lab_snapshots WHERE snapshot_id IN ({placeholders})",
            to_delete,
        )
    return len(to_delete)


def _number(value: Any) -> bool:
    return type(value) in (int, float) and math.isfinite(value)


def _text(value: Any) -> bool:
    return isinstance(value, str) and bool(value.strip())


def _valid_controls(controls: Any) -> bool:
    return isinstance(controls, list) and all(
        isinstance(c, dict) and _text(c.get("name"))
        and all(_number(c.get(k)) for k in ("min", "max", "step", "initial"))
        and c["min"] <= c["initial"] <= c["max"] and c["step"] > 0
        for c in controls
    )


def _replayable(mode: str, state: dict[str, Any]) -> bool:
    if mode == "pyodide":
        return isinstance(state.get("code"), str)
    if mode == "reactive":
        cells = state.get("cells")
        return (
            _valid_controls(state.get("controls")) and isinstance(cells, list) and bool(cells)
            and all(
                isinstance(c, dict) and _text(c.get("id")) and _text(c.get("outputVar"))
                and (
                    (c.get("kind", "expr") == "expr" and _text(c.get("expr")))
                    or (c.get("kind") == "pyodide" and (_text(c.get("pyCode")) or _text(c.get("expr"))))
                )
                for c in cells
            )
            and len({c["id"] for c in cells}) == len(cells)
        )
    if mode != "math":
        return False
    # Step-only v1 records are valid empty plots, never a request for a preset.
    if set(state) == {"step"} and _number(state["step"]):
        return True
    view = state.get("view")
    if not (
        isinstance(view, dict)
        and all(_number(view.get(k)) for k in ("x_min", "x_max", "y_min", "y_max"))
        and view["x_min"] < view["x_max"] and view["y_min"] < view["y_max"]
        and _valid_controls(state.get("params", []))
    ):
        return False
    for name, keys in (
        ("functions", ("expr",)), ("parametric", ("x_expr", "y_expr")), ("polar", ("r_expr",)),
    ):
        items = state.get(name, [])
        if not isinstance(items, list) or not all(
            isinstance(item, dict) and all(isinstance(item.get(k), str) for k in keys)
            for item in items
        ):
            return False
    for name, keys in (
        ("tangent", ("initial_x", "func_index", "secant_h")),
        ("integral", ("from", "to", "func_index", "riemann_n")),
        ("series", ("order", "center", "period", "func_index")),
    ):
        spec = state.get(name, {})
        if not isinstance(spec, dict) or any(
            not _number(spec[k]) for k in keys if k in spec and not (k == "secant_h" and spec[k] is None)
        ):
            return False
    vectors = state.get("vectors", [])
    if not isinstance(vectors, list) or not all(
        isinstance(v, dict) and all(isinstance(v.get(k), str) or _number(v.get(k)) for k in ("x", "y"))
        for v in vectors
    ):
        return False
    if "matrix" in state:
        matrix = state["matrix"]
        entries = matrix.get("entries") if isinstance(matrix, dict) else None
        if not isinstance(entries, list) or len(entries) != 2 or not all(
            isinstance(row, list) and len(row) == 2
            and all(isinstance(value, str) or _number(value) for value in row)
            for row in entries
        ):
            return False
    return True


def _reject_constant(value: str) -> None:
    raise ValueError(f"Invalid numeric constant {value}")


def _validated_state(mode: str, raw: str) -> str:
    try:
        if not isinstance(raw, str):
            raise ValueError("Expected JSON text")
        if len(raw.encode("utf-8")) > MAX_STATE_JSON_BYTES:
            raise LabSnapshotError("state_json exceeds 128 KiB limit.", status_code=413)
        state = json.loads(raw, parse_constant=_reject_constant)
        stack = [(state, 1)]
        while stack:
            value, depth = stack.pop()
            if isinstance(value, (list, dict)):
                if depth > MAX_STATE_DEPTH:
                    raise ValueError("Too deeply nested")
                children = value.values() if isinstance(value, dict) else value
                stack.extend((child, depth + 1) for child in children)
            elif type(value) in (float, int) and not _number(value):
                raise ValueError("Non-finite number")
        if not isinstance(state, dict) or not _replayable(mode, state):
            raise ValueError("Invalid replay structure")
    except LabSnapshotError:
        raise
    except (ValueError, OverflowError, RecursionError) as exc:
        raise LabSnapshotError(f"Invalid {mode} snapshot state_json.", status_code=400) from exc
    return raw.strip()


def create_lab_snapshot(
    *,
    mode: str,
    title: str,
    origin: dict[str, Any],
    state_json: str,
    summary_metrics: list[dict[str, Any]],
    stdout_excerpt: str = "",
    svg_preview: str = "",
    max_items: int = MAX_SNAPSHOTS_PER_WORKSPACE,
) -> dict[str, Any]:
    """Persist an immutable Lab snapshot and enforce byte caps & reference-protected LRU."""
    if mode not in _VALID_MODES:
        raise LabSnapshotError(f"Unsupported lab mode '{mode}'.", status_code=400)
    if is_readonly_schema_mode():
        raise LabSnapshotError("Database is currently in read-only schema safety mode.", status_code=423)
    clean_title = str(title or "").strip()[:160] or f"Lab ({mode})"
    clean_state = _validated_state(mode, state_json)

    origin_json = json.dumps(origin or {}, ensure_ascii=False, separators=(",", ":"))
    summary_json = json.dumps(summary_metrics or [], ensure_ascii=False, separators=(",", ":"))
    clean_stdout = str(stdout_excerpt or "")
    clean_svg = validate_and_sanitize_lab_svg(svg_preview)

    state_bytes = len(clean_state.encode("utf-8"))
    summary_bytes = len(summary_json.encode("utf-8"))
    stdout_bytes = len(clean_stdout.encode("utf-8"))
    svg_bytes = len(clean_svg.encode("utf-8"))
    total_bytes = state_bytes + summary_bytes + stdout_bytes + svg_bytes + len(origin_json.encode("utf-8"))

    if summary_bytes > MAX_SUMMARY_JSON_BYTES:
        raise LabSnapshotError("summary_metrics exceeds 8 KiB limit.", status_code=413)
    if stdout_bytes > MAX_STDOUT_EXCERPT_BYTES:
        raise LabSnapshotError("stdout_excerpt exceeds 4 KiB limit.", status_code=413)
    if total_bytes > MAX_TOTAL_WRITE_BYTES:
        raise LabSnapshotError("Lab snapshot payload exceeds 200 KiB write limit.", status_code=413)

    db_path = _db_path()
    _ensure_store(db_path, write=True)

    from deeptutor.services.memory.ids import new_ulid

    snapshot_id = f"lab_{new_ulid()}"
    created_at = time.time()
    fingerprint = hashlib.sha256(f"{mode}\n{clean_state}".encode("utf-8")).hexdigest()

    try:
        with open_sqlite(db_path) as conn:
            conn.execute("BEGIN IMMEDIATE")
            conn.execute(
                """
                INSERT INTO lab_snapshots (
                  snapshot_id, mode, title, origin_json, state_json,
                  summary_json, stdout_excerpt, svg_preview,
                  fingerprint_sha256, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    snapshot_id,
                    mode,
                    clean_title,
                    origin_json,
                    clean_state,
                    summary_json,
                    clean_stdout,
                    clean_svg,
                    fingerprint,
                    created_at,
                ),
            )
            _evict_unreferenced_lru(conn, db_path, inserted_id=snapshot_id, max_items=max_items)
            if not conn.execute(
                "SELECT 1 FROM lab_snapshots WHERE snapshot_id = ?", (snapshot_id,)
            ).fetchone():
                raise LabSnapshotError("Snapshot did not survive quota enforcement.", status_code=409)
    except sqlite3.OperationalError as exc:
        if "readonly" in str(exc).lower():
            raise LabSnapshotError(
                "Database is currently in read-only schema safety mode.",
                status_code=423,
            ) from exc
        raise

    return {
        "snapshot_id": snapshot_id,
        "mode": mode,
        "title": clean_title,
        "created_at": created_at,
        "fingerprint_sha256": fingerprint,
        "replay_url": f"/learning/lab?mode={mode}&snapshot={snapshot_id}",
    }


def list_lab_snapshots(
    *,
    mode: str | None = None,
    limit: int = 40,
    offset: int = 0,
) -> dict[str, Any]:
    """List Lab snapshot summaries (omits large `svg_preview` & `state_json`)."""
    db_path = _db_path()
    if not db_path.is_file():
        return {"items": [], "total": 0}
    _ensure_store(db_path, write=False)

    safe_limit = max(1, min(100, int(limit)))
    safe_offset = max(0, int(offset))

    with open_sqlite(db_path) as conn:
        has_tbl = conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='lab_snapshots'"
        ).fetchone()
        if not has_tbl:
            return {"items": [], "total": 0}

        if mode and mode in _VALID_MODES:
            total_row = conn.execute(
                "SELECT COUNT(*) FROM lab_snapshots WHERE mode = ?",
                (mode,),
            ).fetchone()
            rows = conn.execute(
                """
                SELECT snapshot_id, mode, title, summary_json, fingerprint_sha256, created_at
                FROM lab_snapshots
                WHERE mode = ?
                ORDER BY created_at DESC
                LIMIT ? OFFSET ?
                """,
                (mode, safe_limit, safe_offset),
            ).fetchall()
        else:
            total_row = conn.execute("SELECT COUNT(*) FROM lab_snapshots").fetchone()
            rows = conn.execute(
                """
                SELECT snapshot_id, mode, title, summary_json, fingerprint_sha256, created_at
                FROM lab_snapshots
                ORDER BY created_at DESC
                LIMIT ? OFFSET ?
                """,
                (safe_limit, safe_offset),
            ).fetchall()

        items = []
        for snap_id, m, title, summary_raw, fp, ts in rows:
            try:
                metrics = json.loads(summary_raw) if summary_raw else []
            except json.JSONDecodeError:
                metrics = []
            items.append(
                {
                    "snapshot_id": snap_id,
                    "mode": m,
                    "title": title,
                    "summary_metrics": metrics if isinstance(metrics, list) else [],
                    "fingerprint_sha256": fp,
                    "created_at": float(ts),
                    "replay_url": f"/learning/lab?mode={m}&snapshot={snap_id}",
                }
            )
        return {"items": items, "total": int(total_row[0]) if total_row else 0}


def get_lab_snapshot(snapshot_id: str) -> dict[str, Any]:
    """Fetch a full Lab snapshot including `state_json`, sanitized `svg_preview`, and `backlink_count`."""
    clean_id = str(snapshot_id or "").strip()
    if not _SNAPSHOT_ID_RE.match(clean_id):
        raise LabSnapshotError("Invalid lab snapshot ID format.", status_code=400)

    db_path = _db_path()
    if not db_path.is_file():
        raise LabSnapshotError("Lab snapshot not found.", status_code=404)
    _ensure_store(db_path, write=False)

    with open_sqlite(db_path) as conn:
        has_tbl = conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='lab_snapshots'"
        ).fetchone()
        if not has_tbl:
            raise LabSnapshotError("Lab snapshot not found.", status_code=404)
        row = conn.execute(
            """
            SELECT snapshot_id, mode, title, origin_json, state_json,
                   summary_json, stdout_excerpt, svg_preview,
                   fingerprint_sha256, created_at
            FROM lab_snapshots
            WHERE snapshot_id = ?
            """,
            (clean_id,),
        ).fetchone()
        if not row:
            raise LabSnapshotError("Lab snapshot not found.", status_code=404)

        snap_id, m, title, origin_raw, state_json, summary_raw, stdout_excerpt, svg_preview, fp, ts = row
        try:
            origin = json.loads(origin_raw) if origin_raw else {}
        except json.JSONDecodeError:
            origin = {}
        try:
            metrics = json.loads(summary_raw) if summary_raw else []
        except json.JSONDecodeError:
            metrics = []

        backlinks = _count_backlinks(conn, db_path, snap_id)

    return {
        "snapshot_id": snap_id,
        "schema_version": "lucern.lab_snapshot/v1",
        "mode": m,
        "title": title,
        "origin": origin if isinstance(origin, dict) else {"source": "direct"},
        "state_json": state_json,
        "summary_metrics": metrics if isinstance(metrics, list) else [],
        "stdout_excerpt": stdout_excerpt,
        "svg_preview": svg_preview,
        "fingerprint_sha256": fp,
        "created_at": float(ts),
        "backlink_count": backlinks,
    }


def delete_lab_snapshot(snapshot_id: str) -> dict[str, Any]:
    """Delete a Lab snapshot by ID (enforces readonly-schema 423 safety)."""
    clean_id = str(snapshot_id or "").strip()
    if not _SNAPSHOT_ID_RE.match(clean_id):
        raise LabSnapshotError("Invalid lab snapshot ID format.", status_code=400)

    db_path = _db_path()
    _ensure_store(db_path, write=True)

    try:
        with open_sqlite(db_path) as conn:
            cur = conn.execute(
                "DELETE FROM lab_snapshots WHERE snapshot_id = ?",
                (clean_id,),
            )
            deleted = cur.rowcount > 0
    except sqlite3.OperationalError as exc:
        if "readonly" in str(exc).lower():
            raise LabSnapshotError(
                "Database is currently in read-only schema safety mode.",
                status_code=423,
            ) from exc
        raise

    return {"deleted": deleted, "snapshot_id": clean_id}
