"""M9-B1: PDF Low-Confidence Region VLM Patch Overlay & Non-Destructive Composition.

Provides:
- Class A SQLite overlay persistence (`pdf_page_overlay_bases`, `pdf_region_patches`)
  stored alongside `ReadingCatalogStore` in `reading/_catalog.sqlite3`.
- 0-Token multi-region detection (<3ms clean-page short-circuit):
  - Formula connected-component clustering (`< 0.045` vertical gap + horizontal
    projection overlap, capped at `<= 6` compact regions per page).
  - Multi-column / complex table enclosure detection using visible PDFium
    horizontal rules (`height <= 3.0pt, width/height >= 8.0`) + caption/digit cues.
- Targeted high-DPI (220/260 DPI) crop VLM refinement backed by Class B
  `VisionOcrCache` (`region:{kind}:{dpi}:{bbox}`) with pre-cache quality gating.
- Deterministic baseline composition (`compose_page_from_overlay`), external-OCR
  auto-rebase, independent confirm/revert/dismiss via `apply_page_text` with
  `keep_formula_review`, and 4-way downstream sync (DocumentHub, FTS5, Symbol
  Glossary, and `page_hash`-keyed bilingual cache).
"""

from __future__ import annotations

import asyncio
from collections import Counter
from contextlib import closing
from contextvars import ContextVar
import hashlib
import json
import logging
from pathlib import Path
import re
import sqlite3
import time
from typing import Any, Literal, Sequence
from uuid import uuid4

from deeptutor.reading import vision_ocr as _vision_ocr_mod
from deeptutor.reading.catalog_store import ReadingCatalogStore
from deeptutor.reading.formula_repair import (
    _CID_ESCAPE_RE,
    _PUA_OR_REPLACEMENT_RE,
    _VERTICAL_MATH_RIVER_RE,
    _block_spans,
    _contiguous_span,
    _has_unbalanced_latex_dollars,
    _has_unclosed_latex_env,
    repair_type1_math_text,
    sniff_formula_anomalies,
)
from deeptutor.reading.models import MaterialNotFound, ReadingError, ReadingUpgradeConflict
from deeptutor.reading.ocr_bucket_calibrator import (
    extract_ocr_page_features_22d,
    get_region_review_thresholds,
    predict_ocr_bucket,
)
from deeptutor.reading.page_snapshots import _publish_document_page, apply_page_text, page_identity
from deeptutor.reading.vision_ocr import (
    VisionCaller,
    _cache_for_store,
    _normalize_bbox,
    get_vlm_page_semaphore,
    render_pdf_page_png,
)
from deeptutor.services.pdf_backend import PdfPage, PdfRect, open_pdf
from deeptutor.services.storage.sqlite_conn import connect_sqlite
from deeptutor.services.storage.store_registry import SQLiteStoreRegistry, read_database

logger = logging.getLogger(__name__)
_publishing: ContextVar[str] = ContextVar("region_publication", default="")


def _public_patch(patch: dict[str, Any]) -> dict[str, Any]:
    return {k: v for k, v in patch.items() if k not in {"anchors", "candidate_version"}}


RegionKind = Literal["formula", "table_multicolumn", "mixed"]
PatchStatus = Literal["detected", "pending_review", "confirmed", "reverted", "dismissed", "stale"]
PatchAction = Literal["confirm", "revert", "dismiss"]

MAX_PATCHES_PER_PAGE = 6
DEFAULT_FORMULA_PATCH_DPI = 260
DEFAULT_TABLE_PATCH_DPI = 220
DEFAULT_REGION_REFINE_TIMEOUT_SEC = 25.0
_LOCAL_OCR_FALLBACK_TIMEOUT_SEC = 4.0

_TABLE_CAPTION_RE = re.compile(
    r"(?:\b(?:Table|Tab\.?)\s*\d*(?:[-–.]\d+)?|表\s*\d+(?:[-–.]\d+)?)", re.IGNORECASE
)
_NON_TABLE_BOX_HEADER_RE = re.compile(
    r"(?:^|\b)(?:Abstract|Introduction|Algorithm\s+\d+|Theorem\s*\d*|Lemma\s*\d*|Proof\b|Corollary\s*\d*|Proposition\s*\d*|Definition\s*\d*|Listing\s+\d+|Appendix\b)",
    re.IGNORECASE,
)
_NUMERIC_CELL_RE = re.compile(r"(?:^|\s)[+-]?\d+(?:[.,]\d+)?%?(?:\s|$)")
_SECTION_OR_CAPTION_BREAK_RE = re.compile(
    r"(?:^\s*[（(][一二三四五六七八九十\d]+[）)]|\b(?:Table|Tab\.?)\s*\d+(?:[-–.]\d+)?|表\s*\d+(?:[-–.]\d+)?)",
    re.IGNORECASE,
)
_MD_TABLE_SEP_RE = re.compile(r"(?m)^\|?\s*:?-{2,}:?\s*(?:\|\s*:?-{2,}:?\s*)+\|?\s*$")
_MARKER_START_TMPL = "<!-- lucern-region-patch:{patch_id} -->"
_MARKER_END_TMPL = "<!-- /lucern-region-patch:{patch_id} -->"


def _sha256_text(text: str) -> str:
    return hashlib.sha256((text or "").encode("utf-8")).hexdigest()


def _block_hash(text: str) -> str:
    norm = " ".join((text or "").split())
    return hashlib.sha256(norm.encode("utf-8")).hexdigest()[:16]


def _make_patch_id(
    material_id: str,
    locator: int,
    region_kind: str,
    bbox: Sequence[float],
) -> str:
    x0, y0, x1, y1 = (float(v) for v in bbox)
    raw = f"{material_id}:{int(locator)}:{region_kind}:{x0:.4f},{y0:.4f},{x1:.4f},{y1:.4f}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:24]


def _norm_box(rect: PdfRect, page_w: float, page_h: float) -> tuple[float, float, float, float]:
    x0 = max(0.0, min(1.0, float(rect.x0) / page_w))
    y0 = max(0.0, min(1.0, float(rect.y0) / page_h))
    x1 = max(0.0, min(1.0, float(rect.x1) / page_w))
    y1 = max(0.0, min(1.0, float(rect.y1) / page_h))
    return (x0, y0, x1, y1)


def _boxes_intersect(
    a: tuple[float, float, float, float],
    b: tuple[float, float, float, float],
    tol: float = 0.005,
) -> bool:
    return a[2] + tol >= b[0] and a[0] - tol <= b[2] and a[3] + tol >= b[1] and a[1] - tol <= b[3]


def _iou_smaller(
    a: tuple[float, float, float, float],
    b: tuple[float, float, float, float],
) -> float:
    ix0 = max(a[0], b[0])
    iy0 = max(a[1], b[1])
    ix1 = min(a[2], b[2])
    iy1 = min(a[3], b[3])
    if ix1 <= ix0 or iy1 <= iy0:
        return 0.0
    inter = (ix1 - ix0) * (iy1 - iy0)
    area_a = max(1e-9, (a[2] - a[0]) * (a[3] - a[1]))
    area_b = max(1e-9, (b[2] - b[0]) * (b[3] - b[1]))
    return inter / min(area_a, area_b)


class RegionPatchStore:
    """Class A SQLite store for PDF region patch overlays in ``reading/_catalog.sqlite3``."""

    FEATURE = "pdf_region_patches"
    VERSION = 1

    def __init__(self, store_or_root: Any) -> None:
        from deeptutor.reading.store import ReadingStore

        self.store = (
            store_or_root if hasattr(store_or_root, "manifest") else ReadingStore(store_or_root)
        )
        self.root = Path(self.store.root)
        self.db_path = self.root / "_catalog.sqlite3"
        # Ensure ReadingCatalogStore owns/initializes _catalog.sqlite3 (reading_schema >= 4) FIRST.
        ReadingCatalogStore(self.root)
        SQLiteStoreRegistry.initialize(
            self.db_path,
            self.FEATURE,
            self.VERSION,
            self._init_schema,
            tables=("pdf_page_overlay_bases", "pdf_region_patches"),
        )
        self._ensure_journal()

    def _ensure_journal(self) -> None:
        """Extend an existing v1 catalog atomically, including legacy candidate rows."""
        with closing(self._connect()) as conn, conn:
            exists = (
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='pdf_region_operations'"
            )
            if conn.execute(exists).fetchone():
                return
            conn.execute("BEGIN IMMEDIATE")
            if conn.execute(exists).fetchone():
                return
            conn.execute("ALTER TABLE pdf_page_overlay_bases ADD COLUMN page_identity_json TEXT")
            conn.execute(
                "ALTER TABLE pdf_region_patches ADD COLUMN candidate_version INTEGER NOT NULL DEFAULT 0"
            )
            conn.execute("""
                CREATE TRIGGER pdf_region_candidate_version AFTER UPDATE ON pdf_region_patches
                WHEN OLD.candidate_version = NEW.candidate_version
                BEGIN
                    UPDATE pdf_region_patches SET candidate_version = OLD.candidate_version + 1
                    WHERE patch_id = NEW.patch_id;
                END
            """)
            conn.execute("""
                UPDATE pdf_region_patches SET status='stale'
                WHERE status='confirmed' AND applied_revision <= 0
            """)
            conn.execute("""
                CREATE TABLE pdf_region_operations (
                    operation_id TEXT PRIMARY KEY,
                    material_id TEXT NOT NULL,
                    locator INTEGER NOT NULL,
                    patch_id TEXT NOT NULL,
                    request_hash TEXT NOT NULL UNIQUE,
                    revision INTEGER NOT NULL,
                    phase TEXT NOT NULL CHECK(phase IN ('prepared','published','done')),
                    payload TEXT NOT NULL
                )
            """)
            conn.execute("""
                CREATE INDEX pdf_region_unfinished ON pdf_region_operations(material_id)
                WHERE phase <> 'done'
            """)

    def _connect(self) -> sqlite3.Connection:
        return connect_sqlite(self.db_path, timeout=15.0, row_factory=sqlite3.Row)

    def _init_schema(self) -> None:
        with closing(self._connect()) as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS pdf_page_overlay_bases (
                    material_id TEXT NOT NULL,
                    locator INTEGER NOT NULL,
                    base_revision INTEGER NOT NULL,
                    base_text_sha256 TEXT NOT NULL,
                    last_patch_revision INTEGER NOT NULL DEFAULT 0,
                    updated_at REAL NOT NULL,
                    PRIMARY KEY (material_id, locator)
                );

                CREATE TABLE IF NOT EXISTS pdf_region_patches (
                    patch_id TEXT PRIMARY KEY,
                    material_id TEXT NOT NULL,
                    source_sha256 TEXT NOT NULL,
                    locator INTEGER NOT NULL,
                    region_kind TEXT NOT NULL CHECK(region_kind IN ('formula','table_multicolumn','mixed')),
                    bbox_json TEXT NOT NULL,
                    anchor_block_hashes_json TEXT NOT NULL,
                    original_excerpt TEXT NOT NULL,
                    repaired_markdown TEXT NOT NULL DEFAULT '',
                    anomaly_score_before REAL NOT NULL DEFAULT 0.0,
                    anomaly_score_after REAL NOT NULL DEFAULT 0.0,
                    ocr_bucket TEXT NOT NULL DEFAULT 'formula_review',
                    ocr_bucket_prob REAL NOT NULL DEFAULT 0.0,
                    status TEXT NOT NULL DEFAULT 'detected'
                        CHECK(status IN ('detected','pending_review','confirmed','reverted','dismissed','stale')),
                    model_used TEXT NOT NULL DEFAULT '',
                    applied_revision INTEGER NOT NULL DEFAULT 0,
                    created_at REAL NOT NULL,
                    updated_at REAL NOT NULL
                );

                CREATE INDEX IF NOT EXISTS idx_pdf_region_patches_page
                    ON pdf_region_patches(material_id, locator, status);
                """
            )
            conn.commit()

    @staticmethod
    def _row_to_patch(row: sqlite3.Row) -> dict[str, Any]:
        try:
            bbox = json.loads(str(row["bbox_json"]))
            bbox = [float(v) for v in bbox] if isinstance(bbox, list) else []
        except (TypeError, ValueError):
            bbox = []
        try:
            anchor_hashes = json.loads(str(row["anchor_block_hashes_json"]))
        except ValueError:
            anchor_hashes = []
        anchors = []
        if isinstance(anchor_hashes, dict):
            anchors = anchor_hashes["anchors"]
            anchor_hashes = [a["hash"] for a in anchors]
        return {
            "patch_id": str(row["patch_id"]),
            "material_id": str(row["material_id"]),
            "source_sha256": str(row["source_sha256"]),
            "locator": int(row["locator"]),
            "region_kind": str(row["region_kind"]),
            "bbox": bbox,
            "anchors": anchors,
            "candidate_version": row["candidate_version"]
            if "candidate_version" in row.keys()
            else 0,
            "anchor_block_hashes": [str(h) for h in anchor_hashes],
            "original_excerpt": str(row["original_excerpt"]),
            "repaired_markdown": str(row["repaired_markdown"]),
            "anomaly_score_before": float(row["anomaly_score_before"]),
            "anomaly_score_after": float(row["anomaly_score_after"]),
            "ocr_bucket": str(row["ocr_bucket"]),
            "ocr_bucket_prob": float(row["ocr_bucket_prob"]),
            "status": (
                "stale"
                if row["status"] == "confirmed" and row["applied_revision"] <= 0
                else str(row["status"])
            ),
            "model_used": str(row["model_used"]),
            "applied_revision": int(row["applied_revision"]),
            "created_at": float(row["created_at"]),
            "updated_at": float(row["updated_at"]),
        }

    def get_overlay_base(self, material_id: str, locator: int) -> dict[str, Any] | None:
        self.recover(material_id)
        with closing(self._connect()) as conn:
            row = conn.execute(
                """
                SELECT *
                FROM pdf_page_overlay_bases
                WHERE material_id = ? AND locator = ?
                """,
                (material_id, int(locator)),
            ).fetchone()
        if row is None:
            return None
        return {
            "material_id": str(row["material_id"]),
            "locator": int(row["locator"]),
            "base_revision": int(row["base_revision"]),
            "base_text_sha256": str(row["base_text_sha256"]),
            "last_patch_revision": int(row["last_patch_revision"]),
            "identity": json.loads(row["page_identity_json"] or "null"),
            "updated_at": float(row["updated_at"]),
        }

    def upsert_overlay_base(
        self,
        material_id: str,
        locator: int,
        *,
        base_revision: int,
        base_text_sha256: str,
        last_patch_revision: int = 0,
        identity: dict[str, str] | None = None,
        invalidate: bool = False,
    ) -> dict[str, Any]:
        now = time.time()
        with closing(self._connect()) as conn, conn:
            if invalidate:
                conn.execute(
                    """UPDATE pdf_region_patches SET status='stale', updated_at=?
                       WHERE material_id=? AND locator=? AND status IN ('detected','pending_review')""",
                    (now, material_id, locator),
                )
            conn.execute(
                """
                INSERT INTO pdf_page_overlay_bases
                    (material_id, locator, base_revision, base_text_sha256,
                     last_patch_revision, updated_at, page_identity_json)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(material_id, locator) DO UPDATE SET
                    base_revision = excluded.base_revision,
                    base_text_sha256 = excluded.base_text_sha256,
                    last_patch_revision = excluded.last_patch_revision,
                    page_identity_json = excluded.page_identity_json,
                    updated_at = excluded.updated_at
                """,
                (
                    material_id,
                    int(locator),
                    int(base_revision),
                    base_text_sha256,
                    int(last_patch_revision),
                    now,
                    json.dumps(identity),
                ),
            )
        return {
            "material_id": material_id,
            "locator": int(locator),
            "base_revision": int(base_revision),
            "base_text_sha256": base_text_sha256,
            "last_patch_revision": int(last_patch_revision),
            "identity": identity,
            "updated_at": now,
        }

    def receipt(self, request_hash: str) -> dict[str, Any] | None:
        with closing(self._connect()) as conn:
            row = conn.execute(
                "SELECT payload FROM pdf_region_operations WHERE request_hash=? AND phase='done'",
                (request_hash,),
            ).fetchone()
        return json.loads(row["payload"]) if row else None

    def _prepare(self, op: dict[str, Any]) -> None:
        # Only an intent is visible here. The patch still describes the live page.
        with closing(self._connect()) as conn, conn:
            result = conn.execute(
                """INSERT INTO pdf_region_operations
                   SELECT :operation_id, material_id, locator, patch_id, :request_hash,
                          :revision, 'prepared', :payload
                   FROM pdf_region_patches
                   WHERE material_id=:material_id AND locator=:locator AND patch_id=:patch_id
                     AND candidate_version=:version AND status=:status AND source_sha256=:source""",
                op,
            )
            if not result.rowcount:
                raise ReadingUpgradeConflict("This region changed before publication.")

    def _finish(self, op: dict[str, Any]) -> None:
        """Commit the patch and page identity together, only for the published operation."""
        payload = json.loads(op["payload"])
        mid, locator, rev = op["material_id"], op["locator"], op["revision"]
        if page_identity(self.store, mid, rev, locator) != payload["identity"]:
            raise ReadingUpgradeConflict("The published page does not match this region decision.")
        now = time.time()
        with closing(self._connect()) as conn, conn:
            changed = conn.execute(
                """UPDATE pdf_region_operations SET phase='published'
                   WHERE operation_id=? AND phase='prepared'""",
                (op["operation_id"],),
            )
            if not changed.rowcount:
                return
            status = payload["status"]
            patch = conn.execute(
                """UPDATE pdf_region_patches
                   SET status=?, repaired_markdown=?, applied_revision=?, updated_at=?
                   WHERE material_id=? AND locator=? AND patch_id=? AND candidate_version=?""",
                (
                    status,
                    payload["markdown"],
                    rev if status == "confirmed" else 0,
                    now,
                    mid,
                    locator,
                    op["patch_id"],
                    payload["version"],
                ),
            )
            base = conn.execute(
                """UPDATE pdf_page_overlay_bases
                   SET last_patch_revision=?, page_identity_json=?, updated_at=?
                   WHERE material_id=? AND locator=? AND base_revision=?""",
                (rev, json.dumps(payload["identity"]), now, mid, locator, payload["base_revision"]),
            )
            if not patch.rowcount or not base.rowcount:
                raise ReadingUpgradeConflict("Region metadata changed during publication.")

    def _complete(self, op: dict[str, Any], *, replay: bool = False) -> dict[str, Any]:
        mid, locator = op["material_id"], op["locator"]
        if replay:
            # A crash can occur between manifest replacement and DocumentHub activation.
            # Never project an old revision over a subsequent page edit.
            current = self.store.manifest(mid)
            text = self.store.revision_unit_text(mid, current.revision, locator)
            _publish_document_page(self.store, mid, locator, text)
        fts_ok, count = _sync_downstream_after_commit(self.store, mid)
        with closing(self._connect()) as conn, conn:
            row = conn.execute(
                "SELECT * FROM pdf_region_patches WHERE material_id=? AND patch_id=?",
                (mid, op["patch_id"]),
            ).fetchone()
            result = {
                "ok": True,
                "action": json.loads(op["payload"])["action"],
                "revision": op["revision"],
                "applied": True,
                "fts_reindexed": fts_ok,
                "glossary_entry_count": count,
                "patch": _public_patch(self._row_to_patch(row)),
            }
            conn.execute(
                """UPDATE pdf_region_operations SET phase='done', payload=?
                   WHERE operation_id=? AND phase='published'""",
                (json.dumps(result), op["operation_id"]),
            )
            return result

    def recover(self, material_id: str) -> None:
        """The material lock excludes live writers. Only published snapshots can roll forward."""
        query = "SELECT * FROM pdf_region_operations WHERE material_id=? AND phase <> 'done'"
        with closing(self._connect()) as conn:
            if not conn.execute(query, (material_id,)).fetchone():
                return
        with self.store._locked(material_id):
            with closing(self._connect()) as conn:
                operations = conn.execute(query, (material_id,)).fetchall()
            for row in operations:
                op = dict(row)
                if op["operation_id"] == _publishing.get():
                    continue
                if op["phase"] == "prepared":
                    current = self.store.manifest(material_id)
                    revision = op["revision"]
                    if (
                        revision > current.revision
                        or page_identity(self.store, material_id, revision, op["locator"])["edit"]
                        != op["operation_id"]
                    ):
                        with closing(self._connect()) as conn, conn:
                            conn.execute(
                                "DELETE FROM pdf_region_operations WHERE operation_id=? AND phase='prepared'",
                                (op["operation_id"],),
                            )
                        continue
                    self._finish(op)
                self._complete(op, replay=True)

    def list_page_patches(
        self,
        material_id: str,
        locator: int,
        *,
        include_stale: bool = False,
    ) -> list[dict[str, Any]]:
        self.recover(material_id)
        query = """
            SELECT * FROM pdf_region_patches
            WHERE material_id = ? AND locator = ?
        """
        if not include_stale:
            query += " AND status <> 'stale' AND (status <> 'confirmed' OR applied_revision > 0)"
        query += " ORDER BY created_at ASC, patch_id ASC"
        with closing(self._connect()) as conn:
            rows = conn.execute(query, (material_id, int(locator))).fetchall()
        patches = [self._row_to_patch(r) for r in rows]
        patches.sort(
            key=lambda p: (
                float(p["bbox"][1]) if len(p["bbox"]) == 4 else 0.0,
                float(p["bbox"][0]) if len(p["bbox"]) == 4 else 0.0,
                str(p["patch_id"]),
            )
        )
        return patches

    def get_patch(self, material_id: str, patch_id: str) -> dict[str, Any] | None:
        self.recover(material_id)
        with closing(self._connect()) as conn:
            row = conn.execute(
                "SELECT * FROM pdf_region_patches WHERE material_id = ? AND patch_id = ?",
                (material_id, patch_id),
            ).fetchone()
        return self._row_to_patch(row) if row is not None else None

    def upsert_detected_patches(
        self,
        material_id: str,
        locator: int,
        candidates: Sequence[dict[str, Any]],
    ) -> list[dict[str, Any]]:
        now = time.time()
        with closing(self._connect()) as conn, conn:
            for cand in candidates:
                patch_id = str(cand["patch_id"])
                existing = conn.execute(
                    "SELECT * FROM pdf_region_patches WHERE patch_id = ?",
                    (patch_id,),
                ).fetchone()
                bbox_json = json.dumps([round(float(v), 4) for v in cand["bbox"]])
                anchors_json = json.dumps(
                    {"anchors": cand["anchors"]}
                    if cand.get("anchors")
                    else list(cand.get("anchor_block_hashes") or [])
                )
                if existing is None:
                    conn.execute(
                        """
                        INSERT INTO pdf_region_patches (
                            patch_id, material_id, source_sha256, locator, region_kind,
                            bbox_json, anchor_block_hashes_json, original_excerpt,
                            repaired_markdown, anomaly_score_before, anomaly_score_after,
                            ocr_bucket, ocr_bucket_prob, status, model_used,
                            applied_revision, created_at, updated_at
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, '', ?, 0.0, ?, ?, 'detected', '', 0, ?, ?)
                        """,
                        (
                            patch_id,
                            material_id,
                            str(cand.get("source_sha256") or ""),
                            int(locator),
                            str(cand["region_kind"]),
                            bbox_json,
                            anchors_json,
                            str(cand.get("original_excerpt") or ""),
                            float(cand.get("anomaly_score_before") or 0.0),
                            str(cand.get("ocr_bucket") or "formula_review"),
                            float(cand.get("ocr_bucket_prob") or 0.0),
                            now,
                            now,
                        ),
                    )
                elif str(existing["status"]) in ("detected", "stale"):
                    if (
                        existing["status"] == "detected"
                        and existing["source_sha256"] == cand.get("source_sha256")
                        and existing["bbox_json"] == bbox_json
                        and existing["anchor_block_hashes_json"] == anchors_json
                        and existing["original_excerpt"] == cand.get("original_excerpt")
                    ):
                        continue
                    conn.execute(
                        """
                        UPDATE pdf_region_patches
                        SET source_sha256 = ?,
                            bbox_json = ?,
                            anchor_block_hashes_json = ?,
                            original_excerpt = ?,
                            anomaly_score_before = ?,
                            ocr_bucket = ?,
                            ocr_bucket_prob = ?,
                            status = 'detected',
                            repaired_markdown = '',
                            anomaly_score_after = 0.0,
                            model_used = '',
                            applied_revision = 0,
                            updated_at = ?
                        WHERE patch_id = ? AND material_id = ? AND locator = ?
                          AND status IN ('detected', 'stale')
                        """,
                        (
                            str(cand.get("source_sha256") or ""),
                            bbox_json,
                            anchors_json,
                            str(cand.get("original_excerpt") or ""),
                            float(cand.get("anomaly_score_before") or 0.0),
                            str(cand.get("ocr_bucket") or "formula_review"),
                            float(cand.get("ocr_bucket_prob") or 0.0),
                            now,
                            patch_id,
                            material_id,
                            locator,
                        ),
                    )
        return self.list_page_patches(material_id, locator)

    def create_custom_patch(
        self,
        *,
        patch_id: str,
        material_id: str,
        source_sha256: str,
        locator: int,
        region_kind: RegionKind,
        bbox: Sequence[float],
        anchor_block_hashes: Sequence[str],
        original_excerpt: str,
        anomaly_score_before: float,
        anchors: Sequence[dict[str, Any]] = (),
        ocr_bucket: str = "formula_review",
        ocr_bucket_prob: float = 0.0,
    ) -> dict[str, Any]:
        now = time.time()
        bbox_json = json.dumps([round(float(v), 4) for v in bbox])
        anchors_json = json.dumps({"anchors": anchors} if anchors else list(anchor_block_hashes))
        with closing(self._connect()) as conn, conn:
            result = conn.execute(
                """
                INSERT INTO pdf_region_patches (
                    patch_id, material_id, source_sha256, locator, region_kind,
                    bbox_json, anchor_block_hashes_json, original_excerpt,
                    repaired_markdown, anomaly_score_before, anomaly_score_after,
                    ocr_bucket, ocr_bucket_prob, status, model_used,
                    applied_revision, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, '', ?, 0.0, ?, ?, 'detected', '', 0, ?, ?)
                ON CONFLICT(patch_id) DO NOTHING
                """,
                (
                    patch_id,
                    material_id,
                    source_sha256,
                    int(locator),
                    region_kind,
                    bbox_json,
                    anchors_json,
                    original_excerpt,
                    float(anomaly_score_before),
                    ocr_bucket,
                    float(ocr_bucket_prob),
                    now,
                    now,
                ),
            )
            if not result.rowcount:
                raise ReadingUpgradeConflict("This region already has a candidate.")
        patch = self.get_patch(material_id, patch_id)
        if patch is None:
            raise ReadingError("Failed to create region patch record.")
        return patch

    def mark_unconfirmed_stale(self, material_id: str, locator: int) -> int:
        now = time.time()
        with closing(self._connect()) as conn, conn:
            cur = conn.execute(
                """
                UPDATE pdf_region_patches
                SET status = 'stale', updated_at = ?
                WHERE material_id = ? AND locator = ? AND status IN ('detected', 'pending_review')
                """,
                (now, material_id, int(locator)),
            )
            return int(cur.rowcount or 0)

    def set_patch_pending_review(
        self,
        material_id: str,
        patch_id: str,
        *,
        repaired_markdown: str,
        anomaly_score_after: float,
        model_used: str,
        expected: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        now = time.time()
        expected = expected or self.get_patch(material_id, patch_id)
        if not expected:
            raise MaterialNotFound(f"Region patch {patch_id} not found.")
        with closing(self._connect()) as conn, conn:
            result = conn.execute(
                """
                UPDATE pdf_region_patches
                SET status = 'pending_review',
                    repaired_markdown = ?,
                    anomaly_score_after = ?,
                    model_used = ?,
                    updated_at = ?
                WHERE material_id = ? AND patch_id = ?
                  AND locator = ? AND source_sha256 = ? AND status = ?
                  AND status IN ('detected', 'pending_review')
                  AND candidate_version = ? AND created_at = ?
                """,
                (
                    repaired_markdown,
                    float(anomaly_score_after),
                    model_used,
                    now,
                    material_id,
                    patch_id,
                    expected["locator"],
                    expected["source_sha256"],
                    expected["status"],
                    expected["candidate_version"],
                    expected["created_at"],
                ),
            )
            if not result.rowcount:
                raise ReadingUpgradeConflict("This candidate changed during recognition.")
        patch = self.get_patch(material_id, patch_id)
        if patch is None:
            raise MaterialNotFound(f"Region patch {patch_id} not found.")
        return patch

    def set_patch_decision(
        self,
        material_id: str,
        patch_id: str,
        *,
        status: PatchStatus,
        repaired_markdown: str | None = None,
        applied_revision: int | None = None,
    ) -> dict[str, Any]:
        now = time.time()
        if status == "confirmed":
            prior = self.get_patch(material_id, patch_id)
            if applied_revision is None and prior and prior["status"] == "confirmed":
                applied_revision = prior["applied_revision"]
            if not 0 < (applied_revision or 0) <= self.store.manifest(material_id).revision:
                raise ReadingUpgradeConflict("Confirmation requires a published page revision.")
        fields = ["status = ?", "updated_at = ?"]
        params: list[Any] = [status, now]
        if repaired_markdown is not None:
            fields.append("repaired_markdown = ?")
            params.append(repaired_markdown)
        if applied_revision is not None:
            fields.append("applied_revision = ?")
            params.append(int(applied_revision))
        params.extend([material_id, patch_id])
        with closing(self._connect()) as conn, conn:
            conn.execute(
                f"UPDATE pdf_region_patches SET {', '.join(fields)} WHERE material_id = ? AND patch_id = ?",
                tuple(params),
            )
        patch = self.get_patch(material_id, patch_id)
        if patch is None:
            raise MaterialNotFound(f"Region patch {patch_id} not found.")
        return patch

    def prune_obsolete_detected_patches(
        self,
        material_id: str,
        locator: int,
        keep_patch_ids: Sequence[str] | set[str],
    ) -> int:
        """Delete obsolete status='detected' rows on a page without touching confirmed/reviewed rows."""
        keep = sorted({str(pid) for pid in keep_patch_ids if pid})
        with closing(self._connect()) as conn, conn:
            if not keep:
                cur = conn.execute(
                    """
                    DELETE FROM pdf_region_patches
                    WHERE material_id = ? AND locator = ? AND status = 'detected'
                    """,
                    (material_id, int(locator)),
                )
            else:
                placeholders = ",".join("?" for _ in keep)
                cur = conn.execute(
                    f"""
                    DELETE FROM pdf_region_patches
                    WHERE material_id = ? AND locator = ? AND status = 'detected'
                      AND patch_id NOT IN ({placeholders})
                    """,
                    (material_id, int(locator), *keep),
                )
            return int(cur.rowcount or 0)


def _read_existing_overlay_readonly(
    store: Any, material_id: str, locator: int
) -> tuple[dict[str, Any] | None, list[dict[str, Any]]]:
    """Read overlay base & non-stale patches without creating/writing SQLite if absent."""
    db_path = Path(store.root) / "_catalog.sqlite3"
    if not db_path.is_file():
        return None, []
    try:
        with read_database(db_path) as conn:
            conn.row_factory = sqlite3.Row
            tables = {
                str(r[0])
                for r in conn.execute(
                    "SELECT name FROM sqlite_master WHERE type='table' AND name IN ('pdf_page_overlay_bases','pdf_region_patches')"
                )
            }
            base_row: dict[str, Any] | None = None
            patches: list[dict[str, Any]] = []
            if "pdf_page_overlay_bases" in tables:
                b = conn.execute(
                    """
                    SELECT material_id, locator, base_revision, base_text_sha256, last_patch_revision, updated_at
                    FROM pdf_page_overlay_bases
                    WHERE material_id = ? AND locator = ?
                    """,
                    (material_id, int(locator)),
                ).fetchone()
                if b is not None:
                    base_row = {
                        "material_id": str(b["material_id"]),
                        "locator": int(b["locator"]),
                        "base_revision": int(b["base_revision"]),
                        "base_text_sha256": str(b["base_text_sha256"]),
                        "last_patch_revision": int(b["last_patch_revision"]),
                        "updated_at": float(b["updated_at"]),
                    }
            if "pdf_region_patches" in tables:
                rows = conn.execute(
                    """
                    SELECT * FROM pdf_region_patches
                    WHERE material_id = ? AND locator = ? AND status <> 'stale'
                    ORDER BY created_at ASC, patch_id ASC
                    """,
                    (material_id, int(locator)),
                ).fetchall()
                patches = [RegionPatchStore._row_to_patch(r) for r in rows]
                patches.sort(
                    key=lambda p: (
                        float(p["bbox"][1]) if len(p["bbox"]) == 4 else 0.0,
                        float(p["bbox"][0]) if len(p["bbox"]) == 4 else 0.0,
                        str(p["patch_id"]),
                    )
                )
            return base_row, patches
    except (FileNotFoundError, sqlite3.Error):
        return None, []


def ensure_overlay_base(
    store: Any,
    patch_store: RegionPatchStore,
    material_id: str,
    locator: int,
    *,
    create_if_missing: bool = True,
) -> dict[str, Any] | None:
    """Pin the immutable baseline to the last composition of this physical page."""
    with store._locked(material_id):
        base = patch_store.get_overlay_base(material_id, locator)
        if base is None and not create_if_missing:
            return None
        revision = store.manifest(material_id).revision
        identity = page_identity(store, material_id, revision, locator)
        if base:
            previous = base["identity"]
            if previous is None:
                # v1 bases predate the page fingerprint. Read the archived composition,
                # never the global head, to decide whether this page moved.
                last = base["last_patch_revision"] or base["base_revision"]
                previous = page_identity(store, material_id, last, locator)
                if previous["edit"] == "legacy" and base["last_patch_revision"]:
                    archived = next(
                        (m for m in store.revisions(material_id) if m.revision == last), None
                    )
                    if archived and archived.page_repair_id == identity["edit"]:
                        previous["edit"] = identity["edit"]
            if previous == identity:
                if base["identity"] is None:
                    return patch_store.upsert_overlay_base(
                        material_id,
                        locator,
                        base_revision=base["base_revision"],
                        base_text_sha256=base["base_text_sha256"],
                        last_patch_revision=base["last_patch_revision"],
                        identity=identity,
                    )
                return base
            if any(
                p["status"] == "confirmed" and p["applied_revision"] > base["base_revision"]
                for p in patch_store.list_page_patches(material_id, locator)
            ):
                raise ReadingUpgradeConflict("This page was edited outside the confirmed regions.")
        return patch_store.upsert_overlay_base(
            material_id,
            locator,
            base_revision=revision,
            base_text_sha256=identity["text"],
            identity=identity,
            invalidate=base is not None,
        )


# ---------------------------------------------------------------------------
# 0-Token Multi-Region Detection (<3ms on clean pages)
# ---------------------------------------------------------------------------


def _same_column_or_overlap(
    a: tuple[float, float, float, float],
    b: tuple[float, float, float, float],
) -> bool:
    horiz_overlap = min(a[2], b[2]) - max(a[0], b[0])
    if horiz_overlap <= -0.02:
        return False
    # Prevent separate left/right two-column blocks from merging across a center gutter
    a_left_col = a[2] <= 0.50
    a_right_col = a[0] >= 0.50
    b_left_col = b[2] <= 0.50
    b_right_col = b[0] >= 0.50
    if (a_left_col and b_right_col) or (a_right_col and b_left_col):
        return False
    a_center = 0.5 * (a[0] + a[2])
    b_center = 0.5 * (b[0] + b[2])
    opposite_sides = (a_center < 0.48 and b_center > 0.52) or (b_center < 0.48 and a_center > 0.52)
    if opposite_sides:
        spans_wide = (a[2] - a[0]) >= 0.45 or (b[2] - b[0]) >= 0.45
        if horiz_overlap <= 0.02 or not spans_wide:
            return False
    return True


def _cluster_formula_blocks(
    blocks: Sequence[Any],
    page_w: float,
    page_h: float,
) -> list[dict[str, Any]]:
    bad_entries: list[tuple[tuple[float, float, float, float], str, float]] = []
    for blk in blocks:
        txt = str(getattr(blk, "text", "") or "").strip()
        if not txt:
            continue
        rep = sniff_formula_anomalies(txt)
        repaired_txt, type1_hits = repair_type1_math_text(txt)
        rep_after = sniff_formula_anomalies(repaired_txt) if type1_hits > 0 else rep
        is_bad = rep.corrupted or rep.score >= 0.30 or (type1_hits >= 2 and rep_after.corrupted)
        if not is_bad:
            continue
        box = _norm_box(blk.bbox, page_w, page_h)
        if box[2] <= box[0] or box[3] <= box[1]:
            continue
        bad_entries.append((box, txt, float(rep.score)))

    if not bad_entries:
        return []

    n = len(bad_entries)
    parent = list(range(n))

    def find(i: int) -> int:
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    def union(i: int, j: int) -> None:
        ri, rj = find(i), find(j)
        if ri != rj:
            parent[rj] = ri

    for i in range(n):
        box_a = bad_entries[i][0]
        for j in range(i + 1, n):
            box_b = bad_entries[j][0]
            if not _same_column_or_overlap(box_a, box_b):
                continue
            v_gap = max(0.0, max(box_a[1], box_b[1]) - min(box_a[3], box_b[3]))
            if v_gap < 0.045:
                union(i, j)

    groups: dict[int, list[int]] = {}
    for idx in range(n):
        groups.setdefault(find(idx), []).append(idx)

    all_norm_blocks = [
        (_norm_box(blk.bbox, page_w, page_h), str(getattr(blk, "text", "") or "").strip())
        for blk in blocks
        if str(getattr(blk, "text", "") or "").strip()
    ]

    clusters: list[dict[str, Any]] = []
    pad = 0.02
    for member_idxs in groups.values():
        x0 = max(0.0, min(bad_entries[i][0][0] for i in member_idxs) - pad)
        y0 = max(0.0, min(bad_entries[i][0][1] for i in member_idxs) - pad)
        x1 = min(1.0, max(bad_entries[i][0][2] for i in member_idxs) + pad)
        y1 = min(1.0, max(bad_entries[i][0][3] for i in member_idxs) + pad)
        if (x1 - x0) < 0.05 or (y1 - y0) < 0.025:
            continue
        bbox = (round(x0, 4), round(y0, 4), round(x1, 4), round(y1, 4))
        intersecting = [
            (b_box, b_txt)
            for b_box, b_txt in all_norm_blocks
            if _boxes_intersect(bbox, b_box, tol=0.002)
        ]
        if not intersecting:
            intersecting = [(bad_entries[i][0], bad_entries[i][1]) for i in member_idxs]
        anchor_hashes = [_block_hash(t) for _, t in intersecting]
        excerpt = "\n".join(t for _, t in intersecting)
        max_score = max(bad_entries[i][2] for i in member_idxs)
        excerpt_score = sniff_formula_anomalies(excerpt).score
        clusters.append(
            {
                "region_kind": "formula",
                "bbox": list(bbox),
                "anchor_block_hashes": anchor_hashes,
                "original_excerpt": excerpt,
                "anomaly_score_before": round(max(max_score, excerpt_score), 3),
            }
        )

    clusters.sort(key=lambda c: (c["bbox"][1], c["bbox"][0]))
    return clusters[:MAX_PATCHES_PER_PAGE]


def _has_numeric_multicolumn_traits(
    inside_blocks: Sequence[tuple[tuple[float, float, float, float], str]],
) -> bool:
    if len(inside_blocks) < 2:
        return False
    numeric_blocks = [
        (box, txt)
        for box, txt in inside_blocks
        if _NUMERIC_CELL_RE.search(txt) and len(txt.strip()) <= 40
    ]
    if len(numeric_blocks) >= 2:
        xs = sorted(b[0][0] for b in numeric_blocks)
        if xs[-1] - xs[0] >= 0.12:
            return True
    if any(_NUMERIC_CELL_RE.search(txt) for _, txt in inside_blocks):
        row_bands: list[list[float]] = []
        for box, _ in inside_blocks:
            yc = 0.5 * (box[1] + box[3])
            placed = False
            for band in row_bands:
                if abs(band[0] - yc) <= 0.02:
                    band.append(box[0])
                    placed = True
                    break
            if not placed:
                row_bands.append([yc, box[0]])
        multi_col_rows = sum(
            1 for band in row_bands if len(band) >= 3 and (max(band[1:]) - min(band[1:])) >= 0.15
        )
        if multi_col_rows >= 2:
            return True
    return False


def _detect_multicolumn_tables(
    blocks: Sequence[Any],
    prims: dict[str, list[dict[str, Any]]],
    signals: dict[str, float],
    page_w: float,
    page_h: float,
) -> list[dict[str, Any]]:
    paths = prims.get("paths") or ()
    wide_rules: list[tuple[float, float, float, float]] = []
    for p in paths:
        if not (p.get("filled") or p.get("stroked")):
            continue
        box = p.get("bbox")
        if box is None:
            continue
        if box.width <= 0 or box.height > 3.0:
            continue
        if (box.width / max(float(box.height), 0.05)) < 8.0:
            continue
        nb = _norm_box(box, page_w, page_h)
        nw = nb[2] - nb[0]
        bridges_gutter = nb[0] < 0.44 and nb[2] > 0.56
        if nw >= 0.42 or bridges_gutter:
            wide_rules.append(nb)

    if len(wide_rules) < 2:
        return []

    all_norm_blocks = [
        (_norm_box(blk.bbox, page_w, page_h), str(getattr(blk, "text", "") or "").strip())
        for blk in blocks
        if str(getattr(blk, "text", "") or "").strip()
    ]

    wide_rules.sort(key=lambda r: ((r[1] + r[3]) * 0.5, r[0]))
    rule_groups: list[list[tuple[float, float, float, float]]] = [[wide_rules[0]]]
    for rule in wide_rules[1:]:
        prev = rule_groups[-1][-1]
        gap = ((rule[1] + rule[3]) * 0.5) - ((prev[1] + prev[3]) * 0.5)
        horiz_overlap = min(rule[2], prev[2]) - max(rule[0], prev[0])
        has_intervening_break = any(
            (prev[3] - 0.002) <= ((b_box[1] + b_box[3]) * 0.5) <= (rule[1] + 0.002)
            and _SECTION_OR_CAPTION_BREAK_RE.search(b_txt)
            for b_box, b_txt in all_norm_blocks
        )
        if gap < 0.10 and horiz_overlap >= 0.12 and not has_intervening_break:
            rule_groups[-1].append(rule)
        else:
            rule_groups.append([rule])

    overlap_ratio = float(signals.get("bbox_overlap_ratio", 0.0))
    image_area_ratio = float(signals.get("image_area_ratio", 0.0))
    full_page_image = float(signals.get("full_page_image_flag", 0.0)) >= 0.5
    missing_tounicode = float(signals.get("missing_tounicode_font_ratio", 0.0))
    candidates: list[dict[str, Any]] = []

    for grp in rule_groups:
        if len(grp) < 2:
            continue
        rx0 = min(r[0] for r in grp)
        ry0 = min(r[1] for r in grp)
        rx1 = max(r[2] for r in grp)
        ry1 = max(r[3] for r in grp)
        enc = (
            max(0.0, rx0 - 0.01),
            max(0.0, ry0 - 0.015),
            min(1.0, rx1 + 0.01),
            min(1.0, ry1 + 0.015),
        )
        if (enc[2] - enc[0]) < 0.15 or (enc[3] - enc[1]) < 0.03:
            continue

        # Also check immediate caption band above top rule
        caption_band = (enc[0], max(0.0, enc[1] - 0.045), enc[2], enc[3])
        inside_blocks = [
            (b_box, b_txt)
            for b_box, b_txt in all_norm_blocks
            if _boxes_intersect(enc, b_box, tol=0.005)
        ]
        caption_blocks = [
            (b_box, b_txt)
            for b_box, b_txt in all_norm_blocks
            if _boxes_intersect(caption_band, b_box, tol=0.005) and _TABLE_CAPTION_RE.search(b_txt)
        ]
        if caption_blocks:
            min_cap_y0 = min(b[0][1] for b in caption_blocks)
            enc = (
                enc[0],
                max(0.0, min(enc[1], min_cap_y0 - 0.005)),
                enc[2],
                enc[3],
            )
            seen_texts = {t for _, t in inside_blocks}
            for cb in caption_blocks:
                if cb[1] not in seen_texts:
                    inside_blocks.insert(0, cb)

        combined = "\n".join(t for _, t in inside_blocks)
        if not combined.strip():
            # Detect scanned empty grid without extracted text inside drawn table rules.
            is_scanned_empty_grid = image_area_ratio > 0.05 or full_page_image or len(grp) >= 3
            if not is_scanned_empty_grid:
                continue
            bbox = (round(enc[0], 4), round(enc[1], 4), round(enc[2], 4), round(enc[3], 4))
            candidates.append(
                {
                    "region_kind": "table_multicolumn",
                    "bbox": list(bbox),
                    "anchor_block_hashes": [],
                    "original_excerpt": "",
                    "anomaly_score_before": 0.65,
                }
            )
            continue

        has_table_caption = bool(caption_blocks) or any(
            _TABLE_CAPTION_RE.search(t) for _, t in inside_blocks
        )
        has_numeric_multicolumn = _has_numeric_multicolumn_traits(inside_blocks)
        table_anomaly = sniff_formula_anomalies(combined)
        has_formula_corruption = table_anomaly.corrupted and table_anomaly.score >= 0.30
        has_garble_evidence = bool(
            _PUA_OR_REPLACEMENT_RE.search(combined)
            or _CID_ESCAPE_RE.search(combined)
            or _vision_ocr_mod.is_garbled_vertical_cjk_ocr(combined)
            or _VERTICAL_MATH_RIVER_RE.search(combined)
        )

        # Exclude academic Algorithm/Theorem/Abstract/Listing boxes and thin 2-line header bars
        # lacking table captions or numeric multi-column traits.
        if not has_table_caption and not has_numeric_multicolumn:
            if _NON_TABLE_BOX_HEADER_RE.search(combined):
                continue
            if (
                len(grp) == 2
                and (ry1 - ry0) < 0.08
                and not (has_garble_evidence or has_formula_corruption)
            ):
                continue

        # Require concrete extraction corruption evidence; clean native tables emit 0 patches.
        # Filter short (<20 char) inline math micro-block containment overlaps.
        local_overlap_found = False
        for i in range(len(inside_blocks)):
            ba, txt_i = inside_blocks[i]
            len_i = len(txt_i.strip())
            for j in range(i + 1, len(inside_blocks)):
                bb, txt_j = inside_blocks[j]
                len_j = len(txt_j.strip())
                if len_i < 20 or len_j < 20:
                    same_line = abs(0.5 * (ba[1] + ba[3]) - 0.5 * (bb[1] + bb[3])) <= 0.012
                    if not (
                        has_table_caption
                        and has_numeric_multicolumn
                        and len_i < 20
                        and len_j < 20
                        and same_line
                        and _iou_smaller(ba, bb) > 0.75
                    ):
                        continue
                if _iou_smaller(ba, bb) > 0.15:
                    local_overlap_found = True
                    break
            if local_overlap_found:
                break

        is_clean_native_vector = (
            image_area_ratio <= 0.01
            and not full_page_image
            and missing_tounicode <= 0.01
            and not has_formula_corruption
            and not has_garble_evidence
        )
        overlap_threshold = 0.12 if is_clean_native_vector else 0.05
        has_overlap_corruption = overlap_ratio > overlap_threshold or local_overlap_found
        if not (has_overlap_corruption or has_formula_corruption or has_garble_evidence):
            continue

        bbox = (round(enc[0], 4), round(enc[1], 4), round(enc[2], 4), round(enc[3], 4))
        anchor_hashes = [_block_hash(t) for _, t in inside_blocks]
        evidence_floor = 0.50 if has_overlap_corruption else (0.45 if has_garble_evidence else 0.30)
        score = max(float(table_anomaly.score), evidence_floor)
        candidates.append(
            {
                "region_kind": "table_multicolumn",
                "bbox": list(bbox),
                "anchor_block_hashes": anchor_hashes,
                "original_excerpt": combined,
                "anomaly_score_before": round(score, 3),
            }
        )

    return candidates


def _ordered_anchors(
    blocks: Sequence[Any], width: float, height: float, bbox: Sequence[float]
) -> list[dict[str, Any]]:
    """Keep reading order and multiplicity, including occurrences outside this crop."""
    entries = [
        (_norm_box(block.bbox, width, height), block.text.strip())
        for block in blocks
        if block.text.strip()
    ]
    hashes = [_block_hash(text) for _, text in entries]
    counts = Counter(hashes)
    seen: Counter[str] = Counter()
    anchors = []
    for i, (box, text) in enumerate(entries):
        key = hashes[i]
        occurrence = seen[key]
        seen[key] += 1
        if not _boxes_intersect(tuple(bbox), box, tol=0.002):
            continue
        anchors.append(
            {
                "hash": key,
                "text": text,
                "bbox": list(box),
                "occurrence": occurrence,
                "count": counts[key],
                "previous": " ".join(entries[i - 1][1].split())[-96:] if i else "",
                "next": " ".join(entries[i + 1][1].split())[:96] if i + 1 < len(entries) else "",
            }
        )
    return anchors


def detect_page_low_confidence_regions(
    store: Any,
    material_id: str,
    locator: int,
) -> list[dict[str, Any]]:
    """0-Token multi-region scan for low-confidence formulas & multi-column tables.

    Executes locally in `<3ms` on clean pages with 0 DB writes and 0 VLM calls.
    """
    manifest = store.manifest(material_id)
    if manifest.render_mode != "pdf" or not 1 <= int(locator) <= manifest.unit_count:
        raise ReadingError("Region patch detection requires a valid PDF page locator.")

    raw_pdf = store.render_path(material_id)
    if raw_pdf is None or not raw_pdf.is_file():
        return []

    page_text = store.revision_unit_text(material_id, manifest.revision, locator)
    thresholds = get_region_review_thresholds()

    with open_pdf(raw_pdf) as doc:
        if not 1 <= int(locator) <= len(doc):
            return []
        page: PdfPage = doc[int(locator) - 1]
        rect = page.rect
        if rect.width <= 0 or rect.height <= 0:
            return []
        signals = page.inspect_ocr_signals()
        blocks = page.text_blocks()
        prims = page.inspect_visual_primitives(visible_only=True)

    # Compute 22d bucket probabilities & calibrated threshold context (fail-open)
    feats22 = extract_ocr_page_features_22d(
        page_text,
        image_area_ratio=float(signals.get("image_area_ratio", 0.0)),
        full_page_image_flag=signals.get("full_page_image_flag"),
        drawings_count=int(signals.get("drawings_count", 0)),
        horizontal_rule_ratio=float(signals.get("horizontal_rule_ratio", 0.0)),
        math_font_ratio=float(signals.get("math_font_ratio", 0.0)),
        missing_tounicode_font_ratio=float(signals.get("missing_tounicode_font_ratio", 0.0)),
        bbox_overlap_ratio=float(signals.get("bbox_overlap_ratio", 0.0)),
    )
    bucket_pred = predict_ocr_bucket(feats22)
    ocr_bucket = "clean"
    ocr_bucket_prob = 0.0
    if bucket_pred is not None:
        pred_bucket, probs = bucket_pred
        p_formula = float(probs.get("formula_review", 0.0))
        p_garbled = float(probs.get("garbled_text", 0.0))
        p_scan = float(probs.get("scan_empty", 0.0))
        if p_formula >= thresholds.get("formula_review", 0.55):
            ocr_bucket, ocr_bucket_prob = "formula_review", p_formula
        elif p_garbled >= thresholds.get("garbled_text", 0.50):
            ocr_bucket, ocr_bucket_prob = "garbled_text", p_garbled
        elif p_scan >= thresholds.get("scan_empty", 0.60):
            ocr_bucket, ocr_bucket_prob = "scan_empty", p_scan
        else:
            ocr_bucket = str(pred_bucket)
            ocr_bucket_prob = float(probs.get(pred_bucket, 0.0))

    formula_cands = _cluster_formula_blocks(blocks, rect.width, rect.height)
    table_cands = _detect_multicolumn_tables(blocks, prims, signals, rect.width, rect.height)

    # Clean-page short-circuit: zero candidates -> return [] immediately (0 DB writes, 0 VLM calls)
    if not formula_cands and not table_cands:
        return []

    # Merge overlapping formula + table boxes into 'mixed'
    merged: list[dict[str, Any]] = []
    used_formula: set[int] = set()
    for t_cand in table_cands:
        tb = tuple(float(v) for v in t_cand["bbox"])
        overlapping_formulas: list[int] = []
        for idx, f_cand in enumerate(formula_cands):
            if idx in used_formula:
                continue
            fb = tuple(float(v) for v in f_cand["bbox"])
            if _iou_smaller(tb, fb) > 0.30:
                overlapping_formulas.append(idx)
        if overlapping_formulas:
            ux0, uy0, ux1, uy1 = tb
            anchors = list(t_cand["anchor_block_hashes"])
            excerpts = [t_cand["original_excerpt"]]
            max_score = float(t_cand["anomaly_score_before"])
            for idx in overlapping_formulas:
                used_formula.add(idx)
                fc = formula_cands[idx]
                fb = fc["bbox"]
                ux0 = min(ux0, fb[0])
                uy0 = min(uy0, fb[1])
                ux1 = max(ux1, fb[2])
                uy1 = max(uy1, fb[3])
                for ah in fc["anchor_block_hashes"]:
                    if ah not in anchors:
                        anchors.append(ah)
                if fc["original_excerpt"] and fc["original_excerpt"] not in excerpts[0]:
                    excerpts.append(fc["original_excerpt"])
                max_score = max(max_score, float(fc["anomaly_score_before"]))
            merged.append(
                {
                    "region_kind": "mixed",
                    "bbox": [round(ux0, 4), round(uy0, 4), round(ux1, 4), round(uy1, 4)],
                    "anchor_block_hashes": anchors,
                    "original_excerpt": "\n".join(e for e in excerpts if e),
                    "anomaly_score_before": round(max_score, 3),
                }
            )
        else:
            merged.append(t_cand)

    for idx, f_cand in enumerate(formula_cands):
        if idx not in used_formula:
            merged.append(f_cand)

    merged.sort(key=lambda c: (c["bbox"][1], c["bbox"][0]))
    merged = merged[:MAX_PATCHES_PER_PAGE]

    source_sha = str(manifest.source_hash or manifest.material_id)
    eff_bucket = (
        ocr_bucket
        if ocr_bucket in ("formula_review", "garbled_text", "scan_empty")
        else "formula_review"
    )
    out: list[dict[str, Any]] = []
    for cand in merged:
        bbox = cand["bbox"]
        patch_id = _make_patch_id(material_id, locator, cand["region_kind"], bbox)
        anchors = _ordered_anchors(blocks, rect.width, rect.height, bbox)
        out.append(
            {
                "patch_id": patch_id,
                "material_id": material_id,
                "source_sha256": source_sha,
                "locator": int(locator),
                "region_kind": cand["region_kind"],
                "bbox": bbox,
                "anchors": anchors,
                "anchor_block_hashes": [a["hash"] for a in anchors],
                "original_excerpt": "\n".join(a["text"] for a in anchors),
                "repaired_markdown": "",
                "anomaly_score_before": cand["anomaly_score_before"],
                "anomaly_score_after": 0.0,
                "ocr_bucket": eff_bucket,
                "ocr_bucket_prob": round(ocr_bucket_prob, 4),
                "status": "detected",
                "model_used": "",
                "applied_revision": 0,
            }
        )
    return out


def detect_and_list_page_patches(
    store: Any,
    material_id: str,
    locator: int,
) -> dict[str, Any]:
    """List region patches for a page (0-Token scan + idempotent Class A state hydration)."""
    with store._locked(material_id):
        return _list_page_locked(store, material_id, locator)


def _list_page_locked(store: Any, material_id: str, locator: int) -> dict[str, Any]:
    manifest = store.manifest(material_id)
    if manifest.render_mode != "pdf" or not 1 <= int(locator) <= manifest.unit_count:
        raise ReadingError("Region patches require a valid PDF page locator.")

    base_ro, existing_ro = _read_existing_overlay_readonly(store, material_id, locator)
    candidates = detect_page_low_confidence_regions(store, material_id, locator)
    if not candidates and not existing_ro and base_ro is None:
        # Clean page short-circuit: 0 DB writes, 0 VLM calls
        return {
            "material_id": material_id,
            "locator": int(locator),
            "revision": manifest.revision,
            "base_revision": manifest.revision,
            "patches": [],
        }

    patch_store = RegionPatchStore(store)
    base_row = ensure_overlay_base(store, patch_store, material_id, locator)
    if candidates:
        keep_patch_ids = [str(c["patch_id"]) for c in candidates]
        patch_store.prune_obsolete_detected_patches(material_id, locator, keep_patch_ids)
        patches = patch_store.upsert_detected_patches(material_id, locator, candidates)
    else:
        patch_store.prune_obsolete_detected_patches(material_id, locator, ())
        patches = patch_store.list_page_patches(material_id, locator)

    return {
        "material_id": material_id,
        "locator": int(locator),
        "revision": manifest.revision,
        "base_revision": int(base_row["base_revision"]) if base_row else manifest.revision,
        "patches": [_public_patch(p) for p in patches],
    }


# ---------------------------------------------------------------------------
# Targeted Crop VLM Refinement + Pre-Cache Quality Gate
# ---------------------------------------------------------------------------


def _region_refine_prompts(*, region_kind: RegionKind, language: str) -> tuple[str, str]:
    zh = str(language or "zh").lower().startswith("zh")
    if region_kind == "table_multicolumn":
        if zh:
            return (
                "你是高精度学术论文多栏表格 OCR 引擎。请忠实还原图片中的完整表格结构与所有数字、符号、表头。"
                "必须输出标准 GitHub Flavored Markdown 表格（含表头分隔行 `| --- | --- |`），公式用 `$...$`。"
                "只输出干净 Markdown 表格，不添加多余解释。",
                "请精准转写这张局部高分表格截图为标准 Markdown 表格。",
            )
        return (
            "You are a high-precision academic table OCR engine. Transcribe the table accurately "
            "with all columns, numbers, headers, and `$...$` math symbols into a valid Markdown table "
            "(including header separator `| --- | --- |`). Output ONLY the Markdown table.",
            "Transcribe this cropped multi-column table accurately as a Markdown table.",
        )
    if zh:
        return (
            "你是高精度 STEM 教材与论文局部公式精修引擎。"
            "请严格对照高清局部截图转写文字与数学公式，修正上下标、分式、矩阵和乱码。"
            "行内公式用 `$...$`，独立公式用 `$$...$$`，确保所有 `$` 与 `\\begin`/`\\end` 严格闭合。"
            "只输出修复后的干净 Markdown，不添加解释。",
            "请精准修复并转写该局部高分辨率截图中的数学公式与文字。",
        )
    return (
        "You are a high-precision STEM formula region OCR engine. "
        "Transcribe all text and mathematical formulas from this high-DPI crop, fixing subscripts, "
        "superscripts, fractions, and garbled glyphs. Use balanced `$...$` and `$$...$$` delimiters. "
        "Output ONLY the clean repaired Markdown.",
        "Repair and transcribe all formulas and text in this high-DPI crop.",
    )


def _passes_region_quality_gate(
    markdown: str,
    *,
    region_kind: RegionKind,
    before_corrupted: bool,
    before_score: float,
) -> tuple[bool, float, str]:
    cleaned = (markdown or "").strip()
    if not cleaned:
        return False, 1.0, "empty_output"
    if _has_unbalanced_latex_dollars(cleaned) or _has_unclosed_latex_env(cleaned):
        return False, 1.0, "unbalanced_latex_delimiters"

    after_report = sniff_formula_anomalies(cleaned)
    if region_kind == "table_multicolumn":
        if not _MD_TABLE_SEP_RE.search(cleaned):
            return False, float(after_report.score), "missing_markdown_table_separator"
        if after_report.corrupted and (not before_corrupted or after_report.score >= before_score):
            return False, float(after_report.score), "table_anomaly_not_improved"
        return True, float(after_report.score), ""

    # formula / mixed
    if before_corrupted and (
        after_report.score >= before_score
        or after_report.corrupted
        and after_report.score >= max(0.30, before_score)
    ):
        if after_report.score >= before_score:
            return False, float(after_report.score), "anomaly_score_not_reduced"
    if not before_corrupted and after_report.corrupted:
        return False, float(after_report.score), "introduced_formula_anomaly"
    return True, float(after_report.score), ""


def _checked_bbox(
    bbox: Sequence[float], *, stored: bool = False
) -> tuple[float, float, float, float]:
    try:
        values = [float(v) for v in bbox]
    except (ValueError, TypeError) as exc:
        raise ReadingError("Invalid region coordinates.") from exc
    limit = 1 if stored or max(values, default=0) <= 1.5 else 1000
    if len(values) != 4 or not all(0 <= v <= limit for v in values):
        raise ReadingError("Invalid region coordinates.")
    return _normalize_bbox(values)


async def refine_region_patch(
    store: Any,
    material_id: str,
    locator: int,
    *,
    patch_id: str | None = None,
    bbox: Sequence[float] | None = None,
    region_kind: RegionKind = "formula",
    dpi: int | None = None,
    force: bool = False,
    language: str = "zh",
    vision_caller: VisionCaller | None = None,
    semaphore: asyncio.Semaphore | None = None,
    timeout_sec: float = DEFAULT_REGION_REFINE_TIMEOUT_SEC,
) -> dict[str, Any]:
    """Run targeted 220/260 DPI crop VLM refinement for one region patch (never mutates ReadingStore)."""
    with store._locked(material_id):
        manifest = store.manifest(material_id)
        if manifest.render_mode != "pdf" or not 1 <= int(locator) <= manifest.unit_count:
            raise ReadingError("Region refinement requires a valid PDF page locator.")
        if patch_id is None and bbox is None:
            raise ReadingError("Either patch_id or bbox must be provided.")
        requested = _checked_bbox(bbox) if bbox is not None else None
        eff_patch_id = (
            patch_id
            if patch_id is not None
            else _make_patch_id(material_id, locator, region_kind, requested)
        )
        patch_store = RegionPatchStore(store)
        existing_patch = patch_store.get_patch(material_id, eff_patch_id)
        if patch_id is not None and not existing_patch:
            raise MaterialNotFound(f"Region patch {patch_id} not found.")
        if existing_patch and existing_patch["locator"] != locator:
            raise ReadingUpgradeConflict("The patch belongs to another page.")
        base = ensure_overlay_base(store, patch_store, material_id, locator)
        identity = base["identity"]
        if existing_patch:
            existing_patch = patch_store.get_patch(material_id, eff_patch_id)
            if (
                not existing_patch
                or existing_patch["status"] not in ("detected", "pending_review")
                or existing_patch["source_sha256"] != identity["source"]
                or existing_patch["locator"] != locator
            ):
                raise ReadingUpgradeConflict("The patch is no longer a candidate for this page.")
            eff_kind = existing_patch["region_kind"]
            norm_bbox = _checked_bbox(existing_patch["bbox"], stored=True)
            if requested is not None and norm_bbox != requested:
                raise ReadingUpgradeConflict("The requested crop differs from the patch.")
            if re.fullmatch(r"[0-9a-f]{24}", eff_patch_id) and eff_patch_id != _make_patch_id(
                material_id, locator, eff_kind, norm_bbox
            ):
                raise ReadingUpgradeConflict("The stored region coordinates changed.")
            before_score = float(existing_patch["anomaly_score_before"])
            original_excerpt = str(existing_patch["original_excerpt"])
        else:
            norm_bbox = requested
            eff_kind = region_kind
            before_score = 0.0
            original_excerpt = ""
        before_corrupted = (
            before_score >= 0.30 or sniff_formula_anomalies(original_excerpt).corrupted
        )

    eff_dpi = (
        int(dpi)
        if dpi is not None
        else (
            DEFAULT_TABLE_PATCH_DPI
            if eff_kind == "table_multicolumn"
            else DEFAULT_FORMULA_PATCH_DPI
        )
    )
    eff_dpi = max(150, min(288, eff_dpi))

    raw_pdf = store.render_path(material_id)
    png_bytes = await asyncio.to_thread(
        render_pdf_page_png,
        raw_pdf,
        locator,
        bbox=norm_bbox,
        dpi=eff_dpi,
    )
    page_hash = hashlib.sha256(png_bytes).hexdigest()
    bbox_key = (
        f"region:{eff_kind}:{eff_dpi}:"
        f"{norm_bbox[0]:.4f},{norm_bbox[1]:.4f},{norm_bbox[2]:.4f},{norm_bbox[3]:.4f}"
    )
    content_id = manifest.source_hash or manifest.material_id
    cache = _cache_for_store(store)

    cached = False
    markdown = ""
    model_used = ""
    if not force:
        hit = await asyncio.to_thread(
            cache.get,
            content_id=content_id,
            page_no=locator,
            bbox_key=bbox_key,
            page_hash=page_hash,
        )
        if hit is not None:
            cached = True
            markdown = str(hit["ocr_markdown"] or "").strip()
            model_used = str(hit["model_used"] or "vlm")

    vlm_exc: BaseException | None = None
    if not markdown:
        sys_p, usr_p = _region_refine_prompts(region_kind=eff_kind, language=language)
        sem = semaphore or get_vlm_page_semaphore()
        eff_timeout = max(0.05, float(timeout_sec))
        called: tuple[str, str] | None = None

        async def _acquire_and_call() -> tuple[str, str] | None:
            async with sem:
                if vision_caller is not None:
                    return await vision_caller(png_bytes, sys_p, usr_p)
                return await _vision_ocr_mod._default_vision_call(png_bytes, sys_p, usr_p)

        try:
            called = await asyncio.wait_for(_acquire_and_call(), timeout=eff_timeout)
        except (asyncio.TimeoutError, TimeoutError) as exc:
            vlm_exc = exc
        except Exception as exc:  # noqa: BLE001
            vlm_exc = exc

        if called is None:
            # Quality-gated local offline fallback when VLM is unconfigured or errored/timed out
            local_fallback_md = ""
            local_fallback_model = ""
            try:
                if eff_kind == "table_multicolumn":
                    from deeptutor.services.ocr.umi_ocr import (
                        probe_umi_ocr,
                        recognize_image_via_umi_ocr,
                    )

                    async def _run_umi_fallback() -> tuple[str, str]:
                        if (await probe_umi_ocr()).get("available"):
                            umi_res = await recognize_image_via_umi_ocr(png_bytes)
                            cand_md = str(umi_res.get("markdown") or "").strip()
                            if umi_res.get("ok") and cand_md:
                                ok_gate, _, _ = _passes_region_quality_gate(
                                    cand_md,
                                    region_kind=eff_kind,
                                    before_corrupted=before_corrupted,
                                    before_score=before_score,
                                )
                                if ok_gate:
                                    return cand_md, "umi_ocr"
                        return "", ""

                    local_fallback_md, local_fallback_model = await asyncio.wait_for(
                        _run_umi_fallback(),
                        timeout=_LOCAL_OCR_FALLBACK_TIMEOUT_SEC,
                    )
                else:
                    from deeptutor.services.ocr.formula_onnx import (
                        is_local_formula_ocr_available,
                        recognize_formula_png,
                    )

                    async def _run_formula_fallback() -> tuple[str, str]:
                        if is_local_formula_ocr_available():
                            onnx_res = await recognize_formula_png(png_bytes)
                            cand_md = str(onnx_res.get("markdown") or "").strip()
                            if onnx_res.get("ok") and cand_md:
                                ok_gate, _, _ = _passes_region_quality_gate(
                                    cand_md,
                                    region_kind=eff_kind,
                                    before_corrupted=before_corrupted,
                                    before_score=before_score,
                                )
                                if ok_gate:
                                    return cand_md, str(
                                        onnx_res.get("engine") or "rapid_latex_onnx"
                                    )
                        return "", ""

                    local_fallback_md, local_fallback_model = await asyncio.wait_for(
                        _run_formula_fallback(),
                        timeout=_LOCAL_OCR_FALLBACK_TIMEOUT_SEC,
                    )
            except Exception:  # noqa: BLE001
                local_fallback_md = ""

            if local_fallback_md:
                markdown = local_fallback_md
                model_used = local_fallback_model
            else:
                zh = str(language or "zh").lower().startswith("zh")
                if vlm_exc is not None:
                    is_timeout = isinstance(vlm_exc, (asyncio.TimeoutError, TimeoutError))
                    return {
                        "ok": False,
                        "cached": False,
                        "vision_required": False,
                        "reason": "timeout" if is_timeout else "provider_error",
                        "detail": str(vlm_exc) or type(vlm_exc).__name__,
                        "patch": None,
                        "message": (
                            (
                                "局部识别超时，请重试或在设置中启用本地离线 OCR / 检查视觉模型响应速度。"
                                if is_timeout
                                else "视觉识别服务暂时异常，请稍后重试或启用本地离线 OCR。"
                            )
                            if zh
                            else (
                                "Region refinement timed out. Please retry or enable local offline OCR."
                                if is_timeout
                                else "Vision provider failed during region refinement. Please retry or enable local offline OCR."
                            )
                        ),
                    }
                return {
                    "ok": False,
                    "cached": False,
                    "vision_required": True,
                    "reason": "vision_required",
                    "patch": _public_patch(existing_patch) if existing_patch else None,
                    "message": (
                        "尚未配置支持视觉理解的模型（VLM）。请前往「设置 → 模型与视觉」绑定视觉模型后再试。"
                        if zh
                        else "No vision-capable model (VLM) is configured yet. Configure one in Settings -> Models & Vision."
                    ),
                }
        else:
            markdown, model_used = called
            markdown = (markdown or "").strip()

    passed, after_score, reject_reason = _passes_region_quality_gate(
        markdown,
        region_kind=eff_kind,
        before_corrupted=before_corrupted,
        before_score=before_score,
    )
    if not passed:
        return {
            "ok": False,
            "cached": False,
            "vision_required": False,
            "reason": "repair_quality_rejected",
            "detail": reject_reason,
            "patch": _public_patch(existing_patch) if existing_patch else None,
            "message": f"Region repair rejected by quality gate ({reject_reason}).",
        }

    def save_candidate() -> dict[str, Any]:
        with store._locked(material_id):
            try:
                latest = ensure_overlay_base(store, patch_store, material_id, locator)
                if latest["identity"] != identity:
                    raise ReadingUpgradeConflict("The source page changed during recognition.")
                expected = existing_patch
                if expected is None:
                    with open_pdf(raw_pdf) as document:
                        page = document[locator - 1]
                        anchors = _ordered_anchors(
                            page.text_blocks(), page.rect.width, page.rect.height, norm_bbox
                        )
                    expected = patch_store.create_custom_patch(
                        patch_id=eff_patch_id,
                        material_id=material_id,
                        source_sha256=identity["source"],
                        locator=locator,
                        region_kind=eff_kind,
                        bbox=norm_bbox,
                        anchors=anchors,
                        anchor_block_hashes=[],
                        original_excerpt="\n".join(a["text"] for a in anchors),
                        anomaly_score_before=before_score,
                    )
                updated = patch_store.set_patch_pending_review(
                    material_id,
                    eff_patch_id,
                    expected=expected,
                    repaired_markdown=markdown,
                    anomaly_score_after=after_score,
                    model_used=model_used or "vlm",
                )
            except ReadingUpgradeConflict:
                fresh = patch_store.get_patch(material_id, eff_patch_id)
                return {
                    "ok": False,
                    "cached": cached,
                    "vision_required": False,
                    "applied": False,
                    "stale": True,
                    "reason": "stale_candidate",
                    "markdown": markdown,
                    "patch": _public_patch(fresh) if fresh else None,
                }
            if not cached:
                cache.put(
                    content_id=content_id,
                    page_no=locator,
                    bbox_key=bbox_key,
                    page_hash=page_hash,
                    ocr_markdown=markdown,
                    model_used=model_used or "vlm",
                )
            return {
                "ok": True,
                "cached": cached,
                "vision_required": False,
                "patch": _public_patch(updated),
            }

    return await asyncio.to_thread(save_candidate)


# ---------------------------------------------------------------------------
# Deterministic Composition, Confirm / Revert / Dismiss & 4-Way Sync
# ---------------------------------------------------------------------------


def _anchor_span(text: str, anchor: dict[str, Any]) -> tuple[int, int] | None:
    raw = anchor["text"]
    repaired, _ = repair_type1_math_text(raw)
    variants = {raw, repaired, raw.replace("■", "\ufffd")}
    hits = sorted({span for variant in variants for span in _block_spans(text, variant)})
    if not hits:
        return None
    if len(hits) != anchor["count"]:
        raise ReadingUpgradeConflict("The number of matching blocks changed.")
    if len(hits) == 1:
        return hits[0]
    # An ordinal alone cannot distinguish a reordered column or a repeated table header.
    previous, following = anchor["previous"], anchor["next"]
    if not {previous, following} - {"", " ".join(raw.split())}:
        raise ReadingUpgradeConflict("No distinct context identifies this occurrence.")
    matches = [
        span
        for span in hits
        if (not previous or " ".join(text[: span[0]].split()).endswith(previous))
        and (not following or " ".join(text[span[1] :].split()).startswith(following))
    ]
    if len(matches) != 1 or matches[0] != hits[anchor["occurrence"]]:
        raise ReadingUpgradeConflict("Repeated region text needs an unambiguous context.")
    return matches[0]


def _legacy_spans(text: str, patch: dict[str, Any]) -> list[tuple[int, int]]:
    """Legacy hashes carry no occurrence or geometry. Require unique, ordered blocks."""
    hashes = patch.get("anchor_block_hashes") or []
    excerpt = str(patch.get("original_excerpt") or "").strip()
    if not hashes:
        return _block_spans(text, excerpt)
    blocks = [*text.splitlines(), *re.split(r"\n\s*\n", text)]
    if excerpt:
        blocks.extend([excerpt, *excerpt.splitlines()])
    by_hash = {_block_hash(block): block for block in blocks if block.strip()}
    spans = []
    for key in hashes:
        hits = _block_spans(text, by_hash.get(key, ""))
        if len(hits) != 1:
            raise ReadingUpgradeConflict("A legacy anchor is missing or ambiguous.")
        spans.append(hits[0])
    return spans


def _plan_patch(text: str, patch: dict[str, Any]) -> tuple[int, int, str]:
    markdown = patch["repaired_markdown"].strip()
    start = _MARKER_START_TMPL.format(patch_id=patch["patch_id"])
    end = _MARKER_END_TMPL.format(patch_id=patch["patch_id"])
    bounded = f"{start}\n{markdown}\n{end}"
    if start in text or end in text:
        if text.count(start) != 1 or text.count(end) != 1 or text.index(end) < text.index(start):
            raise ReadingUpgradeConflict("Ambiguous region markers.")
        return text.index(start), text.index(end) + len(end), bounded

    anchors = patch.get("anchors")
    if anchors:
        spans = []
        for anchor in anchors:
            if _block_hash(anchor["text"]) != anchor["hash"] or not _boxes_intersect(
                tuple(patch["bbox"]), tuple(anchor["bbox"]), tol=0.002
            ):
                raise ReadingUpgradeConflict("Region anchors no longer match the crop.")
            hit = _anchor_span(text, anchor)
            if hit is not None:
                spans.append(hit)
        if len(spans) != len(anchors) and (spans or patch["region_kind"] != "table_multicolumn"):
            raise ReadingUpgradeConflict("The full region is no longer present.")
    else:
        spans = _legacy_spans(text, patch)
        if len(spans) > 1 and not patch.get("anchor_block_hashes"):
            raise ReadingUpgradeConflict("The original excerpt occurs more than once.")
        if not spans and patch.get("original_excerpt"):
            raise ReadingUpgradeConflict("Missing original region text.")
    if not spans:
        # Image-only crop or a table entirely absent from full-page OCR. Keep the
        # explicit, non-destructive annotation path; never use it for a partial hit.
        return len(text), len(text), ("\n\n" if text else "") + bounded
    span = _contiguous_span(text, spans)
    if span is None:
        raise ReadingUpgradeConflict("Region blocks no longer form one ordered interval.")
    return span[0], span[1], markdown


def _apply_patch_to_text(page_text: str, patch: dict[str, Any]) -> str:
    if not str(patch.get("repaired_markdown") or "").strip():
        return page_text
    start, end, markdown = _plan_patch(page_text, patch)
    return page_text[:start] + markdown + page_text[end:]


def compose_page_from_overlay(
    store: Any,
    patch_store: RegionPatchStore,
    material_id: str,
    locator: int,
    *,
    decision: dict[str, Any] | None = None,
) -> tuple[str, bool]:
    """Plan every replacement against one immutable page, then splice right to left."""
    with store._locked(material_id):
        base = ensure_overlay_base(store, patch_store, material_id, locator)
        revision = base["base_revision"]
        text = store.revision_unit_text(material_id, revision, locator)
        if _sha256_text(text) != base["base_text_sha256"]:
            raise ReadingUpgradeConflict("The original page baseline changed.")
        changes = []
        unconfirmed = False
        for patch in patch_store.list_page_patches(material_id, locator):
            if decision and decision["patch_id"] == patch["patch_id"]:
                patch = decision
            elif patch["status"] == "confirmed" and not (
                revision < patch["applied_revision"] <= base["last_patch_revision"]
            ):
                continue
            if patch["status"] == "confirmed":
                if patch["source_sha256"] != base["identity"]["source"]:
                    raise ReadingUpgradeConflict("The region source changed.")
                changes.append(_plan_patch(text, patch))
            elif patch["status"] in ("detected", "pending_review"):
                unconfirmed = True
        boundary = len(text)
        for start, end, replacement in sorted(changes, key=lambda item: item[0], reverse=True):
            if end > boundary:
                raise ReadingUpgradeConflict("Confirmed regions overlap.")
            text = text[:start] + replacement + text[end:]
            boundary = start
        return text, unconfirmed


def _sync_downstream_after_commit(store: Any, material_id: str) -> tuple[bool, int]:
    fts_reindexed = False
    glossary_entry_count = 0
    try:
        from deeptutor.reading.fts_index import ReadingFtsIndex

        fts = ReadingFtsIndex(db_path=Path(store.root) / "reading_fts.sqlite3")
        fts.sync_from_reading_store(store, allowed_material_ids={material_id})
        fts_reindexed = True
    except Exception:  # noqa: BLE001
        logger.debug("Post-region-patch FTS5 refresh skipped", exc_info=True)

    try:
        from deeptutor.reading.symbol_glossary import get_symbol_glossary

        glossary = get_symbol_glossary(store, material_id, force_rebuild=True)
        glossary_entry_count = len(glossary.get("entries") or [])
    except Exception:  # noqa: BLE001
        logger.debug("Post-region-patch Symbol Glossary refresh skipped", exc_info=True)

    return fts_reindexed, glossary_entry_count


def decide_region_patch(
    store: Any,
    material_id: str,
    locator: int,
    patch_id: str,
    *,
    action: PatchAction,
    expected_revision: int,
    edited_markdown: str | None = None,
) -> dict[str, Any]:
    """Confirm, revert, or dismiss a single region patch with CAS & 4-way downstream sync."""
    if action not in ("confirm", "revert", "dismiss"):
        raise ReadingError(f"Unsupported patch decision action: {action}")

    with store._locked(material_id):
        manifest = store.manifest(material_id)
        if manifest.render_mode != "pdf" or not 1 <= int(locator) <= manifest.unit_count:
            raise ReadingError("Region patch decision requires a valid PDF page locator.")
        patches = RegionPatchStore(store)
        patches.recover(material_id)
        source = manifest.source_hash or manifest.material_id
        request_hash = _sha256_text(
            json.dumps(
                [
                    material_id,
                    source,
                    locator,
                    patch_id,
                    action,
                    expected_revision,
                    edited_markdown,
                ]
            )
        )
        receipt = patches.receipt(request_hash)
        if receipt:
            return receipt
        if expected_revision != manifest.revision and page_identity(
            store, material_id, expected_revision, locator
        ) != page_identity(store, material_id, manifest.revision, locator):
            raise ReadingUpgradeConflict("The page changed. Refresh patches before applying.")

        patch = patches.get_patch(material_id, patch_id)
        if not patch or patch["locator"] != locator:
            raise MaterialNotFound(f"Region patch {patch_id} not found.")
        base = ensure_overlay_base(store, patches, material_id, locator)
        patch = patches.get_patch(material_id, patch_id)
        if not patch or patch["status"] == "stale" or patch["source_sha256"] != source:
            raise ReadingUpgradeConflict("This region no longer belongs to the current page.")
        if patch["status"] != "confirmed":
            if action == "dismiss":
                updated = patches.set_patch_decision(material_id, patch_id, status="dismissed")
                return {
                    "ok": True,
                    "action": action,
                    "revision": manifest.revision,
                    "applied": False,
                    "fts_reindexed": False,
                    "glossary_entry_count": 0,
                    "patch": _public_patch(updated),
                }
            if action == "revert":
                raise ReadingUpgradeConflict("Only a confirmed region can be reverted.")

        status = {"confirm": "confirmed", "dismiss": "dismissed", "revert": "reverted"}[action]
        markdown = patch["repaired_markdown"]
        if action == "confirm":
            markdown = (edited_markdown if edited_markdown is not None else markdown).strip()
            # Snapshot readers use universal newlines. Hash the same text they will see.
            markdown = markdown.replace("\r\n", "\n").replace("\r", "\n")
            if not markdown or len(markdown) > 50_000:
                raise ReadingError("Repaired markdown must be non-empty and <= 50,000 characters.")
        composed, unconfirmed = compose_page_from_overlay(
            store,
            patches,
            material_id,
            locator,
            decision={**patch, "status": status, "repaired_markdown": markdown},
        )
        operation_id = uuid4().hex
        op = {
            "operation_id": operation_id,
            "request_hash": request_hash,
            "material_id": material_id,
            "locator": locator,
            "patch_id": patch_id,
            "revision": manifest.revision + 1,
            "version": patch["candidate_version"],
            "source": source,
            "status": patch["status"],
            "payload": json.dumps(
                {
                    "action": action,
                    "status": status,
                    "markdown": markdown,
                    "version": patch["candidate_version"],
                    "base_revision": base["base_revision"],
                    "identity": {
                        **base["identity"],
                        "edit": operation_id,
                        "text": _sha256_text(composed),
                    },
                }
            ),
        }
        token = _publishing.set(operation_id)
        try:
            patches._prepare(op)
            apply_page_text(
                store,
                material_id,
                locator=locator,
                text=composed,
                expected_revision=manifest.revision,
                repair_id=operation_id,
                keep_formula_review=unconfirmed,
            )
            patches._finish(op)
            return patches._complete(op)
        finally:
            _publishing.reset(token)


__all__ = [
    "DEFAULT_FORMULA_PATCH_DPI",
    "DEFAULT_REGION_REFINE_TIMEOUT_SEC",
    "DEFAULT_TABLE_PATCH_DPI",
    "MAX_PATCHES_PER_PAGE",
    "RegionPatchStore",
    "compose_page_from_overlay",
    "decide_region_patch",
    "detect_and_list_page_patches",
    "detect_page_low_confidence_regions",
    "ensure_overlay_base",
    "refine_region_patch",
]
