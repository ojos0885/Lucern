"""Site-wide PdfPreciseAnchor CRUD and 4-level resolution (L1 bbox -> L2 text -> L3 PDFium -> L4 page)."""

from __future__ import annotations

from collections.abc import Sequence
import hashlib
import json
import math
from pathlib import Path
import sqlite3
import time
from typing import Any
import uuid

from deeptutor.services.cognition.identity import scope_keys
from deeptutor.services.wiki.schema import ensure_wiki_schema

MAX_FALLBACK_QUOTE_CHARS = 200
VALID_ANCHOR_SOURCE_KINDS: frozenset[str] = frozenset(
    {"mineru_middle", "pdf_text_layer", "user_selection", "locator_only"}
)


def normalize_workspace_wire_id(workspace_id: str | None) -> str:
    """Normalize General workspace (``""`` / ``"default"``) to ``""`` for wire & fragments."""
    raw = str(workspace_id or "").strip()
    return "" if raw in {"", "default"} else raw


def normalize_workspace_db_id(workspace_id: str | None) -> str:
    """Normalize General workspace (``""`` / ``"default"``) to ``"default"`` for SQLite."""
    raw = str(workspace_id or "").strip()
    return "default" if raw in {"", "default"} else raw


def clamp_fallback_quote(quote: str | None, max_len: int = MAX_FALLBACK_QUOTE_CHARS) -> str:
    return str(quote or "").strip()[:max_len]


def compute_quote_hash(quote: str | None) -> str:
    normalized = " ".join(str(quote or "").split())
    if not normalized:
        return ""
    return hashlib.sha256(normalized.encode("utf-8")).hexdigest()[:16]


def normalize_bbox_01(
    bbox: Sequence[float] | None,
) -> tuple[float, float, float, float] | None:
    """Normalize a 4-element bbox (``[0..1]`` or ``0..1000``) into strictly ``[0..1]``."""
    if not bbox or len(bbox) != 4:
        return None
    try:
        vals = [float(v) for v in bbox]
    except (TypeError, ValueError):
        return None
    if not all(math.isfinite(v) for v in vals):
        return None
    if max(abs(v) for v in vals) > 1.0 and max(vals) <= 1000.0 and min(vals) >= 0.0:
        vals = [v / 1000.0 for v in vals]
    clamped = [max(0.0, min(1.0, v)) for v in vals]
    x0, x1 = sorted((clamped[0], clamped[2]))
    y0, y1 = sorted((clamped[1], clamped[3]))
    if x1 <= x0 or y1 <= y0:
        return None
    return (round(x0, 6), round(y0, 6), round(x1, 6), round(y1, 6))


def bbox_01_to_grid_1000(
    bbox: Sequence[float] | None,
) -> list[float] | None:
    norm = normalize_bbox_01(bbox)
    if norm is None:
        return None
    return [round(v * 1000.0, 2) for v in norm]


def _normalize_bboxes_list(
    bboxes: Sequence[Sequence[float]] | None,
) -> list[list[float]]:
    if not bboxes:
        return []
    out: list[list[float]] = []
    for item in bboxes:
        norm = normalize_bbox_01(item)
        if norm is not None:
            out.append(list(norm))
    return out


def _lookup_reading_collection_id(material_id: str, workspace_id: str) -> str:
    """Best-effort lookup of ``reading_collection_id`` via ``ReadingCatalogStore``."""
    clean_mid = str(material_id or "").strip()
    if not clean_mid:
        return ""
    try:
        from deeptutor.reading.catalog_store import ReadingCatalogStore

        store = ReadingCatalogStore()
        with store._connect() as rconn:
            row = rconn.execute(
                """SELECT workspace_id FROM reading_workspace_materials
                   WHERE material_id = ?
                   ORDER BY added_at DESC LIMIT 1""",
                (clean_mid,),
            ).fetchone()
            if row and row[0]:
                return str(row[0])
    except Exception:
        pass
    del workspace_id
    return ""


def _resolve_pdf_source_and_sha(material_id: str) -> tuple[Path | None, str]:
    clean_mid = str(material_id or "").strip()
    if not clean_mid:
        return None, ""
    try:
        from deeptutor.reading.store import ReadingStore

        rstore = ReadingStore()
        if not rstore.exists(clean_mid):
            return None, ""
        manifest = rstore.manifest(clean_mid)
        raw = rstore.render_path(clean_mid)
        return raw, str(manifest.source_hash or "")
    except Exception:
        return None, ""


def _row_to_anchor_dict(row: sqlite3.Row | dict[str, Any]) -> dict[str, Any]:
    d = dict(row)
    bbox_norm: list[float] | None = None
    if (
        d.get("bbox_x0") is not None
        and d.get("bbox_y0") is not None
        and d.get("bbox_x1") is not None
        and d.get("bbox_y1") is not None
    ):
        bbox_norm = [
            round(float(d["bbox_x0"]), 6),
            round(float(d["bbox_y0"]), 6),
            round(float(d["bbox_x1"]), 6),
            round(float(d["bbox_y1"]), 6),
        ]
    try:
        raw_bboxes = json.loads(d.get("bboxes_json") or "[]")
        bboxes = _normalize_bboxes_list(raw_bboxes) if isinstance(raw_bboxes, list) else []
    except (TypeError, ValueError):
        bboxes = []
    sha_val = str(d.get("pdf_sha256") or "")
    wire_ws = normalize_workspace_wire_id(d.get("content_workspace_id"))
    quote = clamp_fallback_quote(d.get("fallback_quote") or "")
    return {
        "schema_version": 1,
        "anchor_id": str(d["anchor_id"]),
        "content_workspace_id": wire_ws,
        "reading_collection_id": str(d.get("reading_collection_id") or ""),
        "material_id": str(d["material_id"]),
        "sha256": sha_val,
        "pdf_sha256": sha_val,
        "page_1based": int(d["page_1based"]),
        "bbox_norm": bbox_norm,
        "bbox_grid_1000": bbox_01_to_grid_1000(bbox_norm),
        "bboxes": bboxes,
        "quote_hash": str(d.get("quote_hash") or ""),
        "fallback_quote": quote,
        "source_kind": str(d.get("source_kind") or "locator_only"),
        "created_at": float(d.get("created_at") or 0.0),
        "updated_at": float(d.get("updated_at") or 0.0),
    }


def create_or_get_anchor(
    conn: sqlite3.Connection,
    *,
    user_id: str | None = None,
    content_workspace_id: str = "",
    reading_collection_id: str = "",
    reading_workspace_id: str | None = None,
    material_id: str,
    pdf_sha256: str = "",
    page_1based: int,
    bbox_norm: Sequence[float] | None = None,
    bboxes: Sequence[Sequence[float]] | None = None,
    fallback_quote: str = "",
    source_kind: str = "mineru_middle",
) -> dict[str, Any]:
    """Create or retrieve an idempotent ``PdfPreciseAnchor`` record."""
    ensure_wiki_schema(conn)
    raw_ws = content_workspace_id or reading_workspace_id or ""
    db_ws = normalize_workspace_db_id(raw_ws)
    uid, db_ws = scope_keys(user_id, db_ws)
    clean_mid = str(material_id or "").strip()
    if not clean_mid:
        raise ValueError("material_id is required")
    page_num = max(1, int(page_1based))

    norm_bbox = normalize_bbox_01(bbox_norm)
    norm_bboxes = _normalize_bboxes_list(bboxes)
    if norm_bbox is None and norm_bboxes:
        norm_bbox = tuple(norm_bboxes[0])  # type: ignore[assignment]

    clamped_quote = clamp_fallback_quote(fallback_quote)
    qhash = compute_quote_hash(clamped_quote)
    clean_sha = str(pdf_sha256 or "").strip()
    if not clean_sha:
        _, manifest_sha = _resolve_pdf_source_and_sha(clean_mid)
        clean_sha = manifest_sha

    clean_collection = str(reading_collection_id or "").strip()
    if not clean_collection:
        clean_collection = _lookup_reading_collection_id(clean_mid, db_ws)

    clean_kind = str(source_kind or "").strip()
    if clean_kind not in VALID_ANCHOR_SOURCE_KINDS:
        clean_kind = "mineru_middle" if norm_bbox is not None else "locator_only"
    if norm_bbox is None and clean_kind == "mineru_middle":
        clean_kind = "locator_only"

    prev_rf = conn.row_factory
    conn.row_factory = sqlite3.Row
    try:
        if norm_bbox is not None:
            existing = conn.execute(
                """SELECT * FROM pdf_precise_anchors
                   WHERE user_id = ? AND content_workspace_id = ? AND material_id = ?
                     AND page_1based = ? AND quote_hash = ?
                     AND ABS(COALESCE(bbox_x0, -1) - ?) < 1e-5
                     AND ABS(COALESCE(bbox_y0, -1) - ?) < 1e-5
                     AND ABS(COALESCE(bbox_x1, -1) - ?) < 1e-5
                     AND ABS(COALESCE(bbox_y1, -1) - ?) < 1e-5
                   LIMIT 1""",
                (
                    uid,
                    db_ws,
                    clean_mid,
                    page_num,
                    qhash,
                    norm_bbox[0],
                    norm_bbox[1],
                    norm_bbox[2],
                    norm_bbox[3],
                ),
            ).fetchone()
        else:
            existing = conn.execute(
                """SELECT * FROM pdf_precise_anchors
                   WHERE user_id = ? AND content_workspace_id = ? AND material_id = ?
                     AND page_1based = ? AND quote_hash = ? AND bbox_x0 IS NULL
                   LIMIT 1""",
                (uid, db_ws, clean_mid, page_num, qhash),
            ).fetchone()

        if existing is not None:
            return _row_to_anchor_dict(existing)

        now = time.time()
        anchor_id = f"pa_{uuid.uuid4().hex[:16]}"
        bx0, by0, bx1, by1 = norm_bbox if norm_bbox is not None else (None, None, None, None)
        conn.execute(
            """INSERT INTO pdf_precise_anchors (
                   anchor_id, user_id, content_workspace_id, reading_collection_id,
                   material_id, pdf_sha256, page_1based,
                   bbox_x0, bbox_y0, bbox_x1, bbox_y1, bboxes_json,
                   quote_hash, fallback_quote, source_kind, created_at, updated_at
               ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                anchor_id,
                uid,
                db_ws,
                clean_collection,
                clean_mid,
                clean_sha,
                page_num,
                bx0,
                by0,
                bx1,
                by1,
                json.dumps(norm_bboxes),
                qhash,
                clamped_quote,
                clean_kind,
                now,
                now,
            ),
        )
        created = conn.execute(
            "SELECT * FROM pdf_precise_anchors WHERE anchor_id = ?",
            (anchor_id,),
        ).fetchone()
        assert created is not None
        return _row_to_anchor_dict(created)
    finally:
        conn.row_factory = prev_rf


def get_anchor(
    conn: sqlite3.Connection,
    anchor_id: str,
    *,
    user_id: str | None = None,
) -> dict[str, Any] | None:
    """Fetch one ``PdfPreciseAnchor`` scoped by ``user_id``."""
    ensure_wiki_schema(conn)
    uid, _ = scope_keys(user_id, "default")
    prev_rf = conn.row_factory
    conn.row_factory = sqlite3.Row
    try:
        row = conn.execute(
            "SELECT * FROM pdf_precise_anchors WHERE anchor_id = ? AND user_id = ?",
            (str(anchor_id or "").strip(), uid),
        ).fetchone()
        return _row_to_anchor_dict(row) if row is not None else None
    finally:
        conn.row_factory = prev_rf


def _sha_compatible(stored_sha: str, query_sha: str) -> bool:
    a = str(stored_sha or "").strip().lower()
    b = str(query_sha or "").strip().lower()
    if not a or not b:
        return True
    return a == b or a.startswith(b) or b.startswith(a)


def resolve_anchor(
    conn: sqlite3.Connection,
    *,
    anchor_id: str | None = None,
    material_id: str | None = None,
    page_1based: int | None = None,
    fallback_quote: str = "",
    bbox_norm: Sequence[float] | None = None,
    pdf_sha256: str = "",
    content_workspace_id: str = "",
    reading_collection_id: str = "",
    reading_workspace_id: str | None = None,
    pdf_path: Path | None = None,
    user_id: str | None = None,
) -> dict[str, Any]:
    """4-level resolution: L1 bbox -> L2 text_layer -> L3 PDFium text_lines -> L4 page_only."""
    ensure_wiki_schema(conn)
    uid, _ = scope_keys(user_id, "default")
    stored: dict[str, Any] | None = None
    if anchor_id:
        stored = get_anchor(conn, anchor_id, user_id=uid)

    eff_mid = str(material_id or (stored["material_id"] if stored else "") or "").strip()
    eff_page = max(1, int(page_1based or (stored["page_1based"] if stored else 1) or 1))
    eff_quote = clamp_fallback_quote(
        fallback_quote or (stored["fallback_quote"] if stored else "")
    )
    eff_qhash = compute_quote_hash(eff_quote) or (stored["quote_hash"] if stored else "")
    raw_caller_ws = normalize_workspace_wire_id(content_workspace_id or reading_workspace_id)
    eff_ws_wire = normalize_workspace_wire_id(
        raw_caller_ws
        or (stored["content_workspace_id"] if stored else "")
    )
    eff_collection = str(
        reading_collection_id or (stored["reading_collection_id"] if stored else "") or ""
    ).strip()
    if not eff_collection and eff_mid:
        eff_collection = _lookup_reading_collection_id(
            eff_mid, normalize_workspace_db_id(eff_ws_wire)
        )

    eff_sha = str(pdf_sha256 or (stored["pdf_sha256"] if stored else "") or "").strip()
    stored_sha = str(stored["pdf_sha256"] if stored else "").strip()
    sha_matches = _sha_compatible(stored_sha, pdf_sha256) if stored else True

    candidate_bbox = normalize_bbox_01(bbox_norm)
    if candidate_bbox is None and stored and stored.get("bbox_norm") and sha_matches:
        candidate_bbox = normalize_bbox_01(stored["bbox_norm"])

    # L1: Exact persisted normalized bbox + compatible SHA-256
    if candidate_bbox is not None and sha_matches:
        return {
            "schema_version": 1,
            "anchor_id": stored["anchor_id"] if stored else (anchor_id or ""),
            "content_workspace_id": eff_ws_wire,
            "reading_collection_id": eff_collection,
            "material_id": eff_mid,
            "sha256": eff_sha,
            "pdf_sha256": eff_sha,
            "page_1based": eff_page,
            "bbox_norm": list(candidate_bbox),
            "bbox_grid_1000": bbox_01_to_grid_1000(candidate_bbox),
            "bboxes": stored.get("bboxes", []) if stored else [],
            "quote_hash": eff_qhash,
            "fallback_quote": eff_quote,
            "source_kind": (stored["source_kind"] if stored else "mineru_middle"),
            "resolution_level": "L1_bbox",
        }

    # L3: Server-side PDFium line-level fuzzy match (strictly via services/pdf_backend/ facade)
    resolved_pdf_path = Path(pdf_path) if pdf_path is not None else None
    if resolved_pdf_path is None and eff_mid:
        resolved_pdf_path, manifest_sha = _resolve_pdf_source_and_sha(eff_mid)
        if not eff_sha:
            eff_sha = manifest_sha

    if resolved_pdf_path is not None and resolved_pdf_path.is_file() and eff_quote:
        from deeptutor.services.pdf_backend.pdfium_engine import resolve_quote_bbox_norm

        l3_bbox = resolve_quote_bbox_norm(resolved_pdf_path, eff_page, eff_quote)
        if l3_bbox is not None:
            return {
                "schema_version": 1,
                "anchor_id": stored["anchor_id"] if stored else (anchor_id or ""),
                "content_workspace_id": eff_ws_wire,
                "reading_collection_id": eff_collection,
                "material_id": eff_mid,
                "sha256": eff_sha,
                "pdf_sha256": eff_sha,
                "page_1based": eff_page,
                "bbox_norm": list(l3_bbox),
                "bbox_grid_1000": bbox_01_to_grid_1000(l3_bbox),
                "bboxes": [],
                "quote_hash": eff_qhash,
                "fallback_quote": eff_quote,
                "source_kind": "pdf_text_layer",
                "resolution_level": "L3_pdfium",
            }

    # L2: Quote exists for client DOM TextLayer match
    if eff_quote:
        return {
            "schema_version": 1,
            "anchor_id": stored["anchor_id"] if stored else (anchor_id or ""),
            "content_workspace_id": eff_ws_wire,
            "reading_collection_id": eff_collection,
            "material_id": eff_mid,
            "sha256": eff_sha,
            "pdf_sha256": eff_sha,
            "page_1based": eff_page,
            "bbox_norm": None,
            "bbox_grid_1000": None,
            "bboxes": [],
            "quote_hash": eff_qhash,
            "fallback_quote": eff_quote,
            "source_kind": "pdf_text_layer",
            "resolution_level": "L2_text_layer",
        }

    # L4: Honest page-only fallback
    return {
        "schema_version": 1,
        "anchor_id": stored["anchor_id"] if stored else (anchor_id or ""),
        "content_workspace_id": eff_ws_wire,
        "reading_collection_id": eff_collection,
        "material_id": eff_mid,
        "sha256": eff_sha,
        "pdf_sha256": eff_sha,
        "page_1based": eff_page,
        "bbox_norm": None,
        "bbox_grid_1000": None,
        "bboxes": [],
        "quote_hash": eff_qhash,
        "fallback_quote": eff_quote,
        "source_kind": "locator_only",
        "resolution_level": "L4_page_only",
    }


__all__ = [
    "MAX_FALLBACK_QUOTE_CHARS",
    "VALID_ANCHOR_SOURCE_KINDS",
    "bbox_01_to_grid_1000",
    "clamp_fallback_quote",
    "compute_quote_hash",
    "create_or_get_anchor",
    "get_anchor",
    "normalize_bbox_01",
    "normalize_workspace_db_id",
    "normalize_workspace_wire_id",
    "resolve_anchor",
]
