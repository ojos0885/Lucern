"""Persistence, workspace/material isolation, and live FSRS-6 hydration for Knowledge Sheet Engine."""

from __future__ import annotations

import copy
from datetime import datetime, timezone
import json
from pathlib import Path
import re
import shutil
import time
from typing import Any, Mapping, Sequence

from deeptutor.reading.catalog_store import ReadingCatalogStore
from deeptutor.reading.concept_map import (
    EXAM_RISK_CRITICAL_THRESHOLD,
    EXAM_RISK_WARNING_THRESHOLD,
    _collect_page_learning_telemetry,
    _parse_exam_target,
)
from deeptutor.reading.models import MaterialNotFound, ReadingError
from deeptutor.reading.store import ReadingStore
from deeptutor.services.file_io import atomic_write_text
from deeptutor.services.workspace.context import current_workspace_id

DECK_ID_RE = re.compile(r"^[A-Za-z0-9_-]{4,64}$")
SCHEMA_VERSION = "1.0.0"

_DEFAULT_OVERRIDES: dict[str, Any] = {
    "version": 1,
    "nodes": {},
    "detachedOverrides": [],
}


def resolve_workspace_id(workspace_id: str | None = None) -> str:
    """Normalize empty workspace context to SQLite default 'default'."""
    raw = current_workspace_id() if workspace_id is None else workspace_id
    cleaned = str(raw or "").strip()
    return cleaned if cleaned else "default"


def validate_deck_id(deck_id: str) -> str:
    candidate = str(deck_id or "").strip()
    if not DECK_ID_RE.fullmatch(candidate):
        raise ReadingError(f"invalid deck id: {deck_id!r}")
    return candidate


def _deck_dir(store: ReadingStore, primary_material_id: str, deck_id: str) -> Path:
    mid = store._validate_id(primary_material_id)
    did = validate_deck_id(deck_id)
    content_id = store._content_id(mid)
    return store.root / content_id / "knowledge_sheets" / mid / did


def _storage_rel_path(store: ReadingStore, primary_material_id: str, deck_id: str) -> str:
    mid = store._validate_id(primary_material_id)
    did = validate_deck_id(deck_id)
    content_id = store._content_id(mid)
    return f"{content_id}/knowledge_sheets/{mid}/{did}"


def strip_fsrs_metrics(deck: Mapping[str, Any]) -> dict[str, Any]:
    """Return a deep copy of *deck* with dynamic FSRS telemetry stripped from ai_base."""
    cleaned = copy.deepcopy(dict(deck))
    for page in cleaned.get("pages") or []:
        if not isinstance(page, dict):
            continue
        for node in page.get("nodes") or []:
            if isinstance(node, dict):
                node.pop("fsrsMetrics", None)
        cm = page.get("contrastMatrix")
        if isinstance(cm, dict):
            for grp in cm.get("groups") or []:
                if not isinstance(grp, dict):
                    continue
                for row in grp.get("rows") or []:
                    if isinstance(row, dict):
                        row.pop("heatTier", None)
    return cleaned


def _strip_none_optional_fields(obj: Any) -> Any:
    """Recursively remove None values except for schema-permitted nullable properties."""
    if isinstance(obj, list):
        return [_strip_none_optional_fields(item) for item in obj]
    if isinstance(obj, dict):
        # Nullable keys explicitly allowed by knowledge_sheet.schema.json:
        nullable_keys = {
            "atlasOverviewPageId",
            "parentId",
            "locator",
            "bboxNorm",
            "fromMistakeEntryId",
            "avgRetrievability",
            "examRetrievability",
            "titleOverride",
            "subtitleOverride",
            "collapsed",
            "hidden",
            "orderIndex",
            "editedSlots",
            "redlineOverride",
            "customNote",
            "figureOverride",
            "pinnedMistakeIds",
            "migratedFrom",
        }
        out: dict[str, Any] = {}
        for k, v in obj.items():
            if v is None and k not in nullable_keys:
                continue
            out[k] = _strip_none_optional_fields(v)
        return out
    return obj


def save_deck(
    store: ReadingStore,
    primary_material_id: str,
    deck: Mapping[str, Any],
    *,
    workspace_id: str | None = None,
    status: str = "ready",
    scope_hash: str = "",
) -> dict[str, Any]:
    """Persist ai_base.v{rev}.json, meta.json, user_overrides.json (if absent), snapshots/, and SQLite index."""
    mid = store._validate_id(primary_material_id)
    did = validate_deck_id(str(deck.get("deckId") or ""))
    ws_id = resolve_workspace_id(workspace_id)
    if status not in {"ready", "partial"}:
        raise ReadingError(f"invalid deck status: {status!r}")

    sanitized_deck = _strip_none_optional_fields(strip_fsrs_metrics(deck))
    if not sanitized_deck.get("generatedAt"):
        sanitized_deck["generatedAt"] = datetime.now(timezone.utc).isoformat()

    manifest = store.manifest(mid)
    material_revision = int(sanitized_deck.get("materialRevision") or manifest.revision or 1)
    ai_rev = max(1, int(sanitized_deck.get("aiBaseRev") or 1))
    sanitized_deck["aiBaseRev"] = ai_rev
    sanitized_deck["materialRevision"] = material_revision

    source_ids: list[str] = []
    for src in sanitized_deck.get("sources") or []:
        if isinstance(src, Mapping) and src.get("materialId"):
            sid = str(src["materialId"])
            if sid not in source_ids:
                source_ids.append(sid)
    if mid not in source_ids:
        source_ids.insert(0, mid)

    now = time.time()
    deck_dir = _deck_dir(store, mid, did)
    rel_path = _storage_rel_path(store, mid, did)

    with store._locked(mid):
        deck_dir.mkdir(parents=True, exist_ok=True)
        (deck_dir / "snapshots").mkdir(parents=True, exist_ok=True)

        existing_meta: dict[str, Any] = {}
        meta_path = deck_dir / "meta.json"
        if meta_path.is_file():
            try:
                loaded_meta = json.loads(meta_path.read_text(encoding="utf-8"))
                if isinstance(loaded_meta, dict):
                    existing_meta = loaded_meta
            except (OSError, ValueError):
                existing_meta = {}

        # Determine next active revision when overwriting/rebuilding an existing deck
        prev_rev = int(existing_meta.get("active_ai_rev") or 0)
        if prev_rev >= ai_rev and (deck_dir / f"ai_base.v{ai_rev}.json").exists():
            ai_rev = prev_rev + 1
            sanitized_deck["aiBaseRev"] = ai_rev

        ai_base_path = deck_dir / f"ai_base.v{ai_rev}.json"
        atomic_write_text(
            ai_base_path,
            json.dumps(sanitized_deck, ensure_ascii=False, indent=2),
        )

        overrides_path = deck_dir / "user_overrides.json"
        has_overrides = False
        if not overrides_path.is_file():
            atomic_write_text(
                overrides_path,
                json.dumps(_DEFAULT_OVERRIDES, ensure_ascii=False, indent=2),
            )
        else:
            try:
                ov_data = json.loads(overrides_path.read_text(encoding="utf-8"))
                if isinstance(ov_data, dict):
                    has_overrides = bool(ov_data.get("nodes") or ov_data.get("detachedOverrides"))
            except (OSError, ValueError):
                has_overrides = False

        created_at = float(existing_meta.get("created_at") or now)
        pages = sanitized_deck.get("pages") or []
        meta_payload: dict[str, Any] = {
            "deck_id": did,
            "workspace_id": ws_id,
            "primary_material_id": mid,
            "source_material_ids": source_ids,
            "title": str(sanitized_deck.get("title") or manifest.title or mid)[:160],
            "subtitle": str(sanitized_deck.get("subtitle") or "")[:240],
            "subject_id": str(sanitized_deck.get("subjectId") or "general"),
            "language": str(sanitized_deck.get("language") or "zh"),
            "active_ai_rev": ai_rev,
            "material_revision": material_revision,
            "status": status,
            "page_count": len(pages),
            "scope_hash": scope_hash,
            "schema_version": SCHEMA_VERSION,
            "created_at": created_at,
            "updated_at": now,
        }
        atomic_write_text(
            meta_path,
            json.dumps(meta_payload, ensure_ascii=False, indent=2),
        )

    catalog = ReadingCatalogStore(store.root)
    with catalog._lock, catalog._connect() as conn:
        conn.execute(
            """
            INSERT INTO knowledge_sheet_decks (
                deck_id, workspace_id, primary_material_id, source_material_ids_json,
                title, subject_id, page_count, active_ai_rev, material_revision,
                has_user_overrides, storage_rel_path, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(deck_id) DO UPDATE SET
                workspace_id = excluded.workspace_id,
                primary_material_id = excluded.primary_material_id,
                source_material_ids_json = excluded.source_material_ids_json,
                title = excluded.title,
                subject_id = excluded.subject_id,
                page_count = excluded.page_count,
                active_ai_rev = excluded.active_ai_rev,
                material_revision = excluded.material_revision,
                has_user_overrides = excluded.has_user_overrides,
                storage_rel_path = excluded.storage_rel_path,
                updated_at = excluded.updated_at
            """,
            (
                did,
                ws_id,
                mid,
                json.dumps(source_ids, ensure_ascii=False),
                meta_payload["title"],
                meta_payload["subject_id"],
                meta_payload["page_count"],
                ai_rev,
                material_revision,
                1 if has_overrides else 0,
                rel_path,
                created_at,
                now,
            ),
        )

    return meta_payload


def _read_meta_for_row(store: ReadingStore, row: Mapping[str, Any]) -> dict[str, Any]:
    rel = str(row["storage_rel_path"] or "").strip()
    meta_path = store.root / rel / "meta.json"
    if meta_path.is_file():
        try:
            loaded = json.loads(meta_path.read_text(encoding="utf-8"))
            if isinstance(loaded, dict):
                return loaded
        except (OSError, ValueError):
            pass
    try:
        src_ids = json.loads(row["source_material_ids_json"] or "[]")
    except ValueError:
        src_ids = [row["primary_material_id"]]
    return {
        "deck_id": row["deck_id"],
        "workspace_id": row["workspace_id"],
        "primary_material_id": row["primary_material_id"],
        "source_material_ids": src_ids if isinstance(src_ids, list) else [row["primary_material_id"]],
        "title": row["title"],
        "subtitle": "",
        "subject_id": row["subject_id"],
        "language": "zh",
        "active_ai_rev": int(row["active_ai_rev"]),
        "material_revision": int(row["material_revision"]),
        "status": "ready",
        "page_count": int(row["page_count"]),
        "scope_hash": "",
        "created_at": float(row["created_at"]),
        "updated_at": float(row["updated_at"]),
    }


def list_material_decks(
    store: ReadingStore,
    material_id: str,
    *,
    workspace_id: str | None = None,
    limit: int = 20,
) -> list[dict[str, Any]]:
    mid = store._validate_id(material_id)
    ws_id = resolve_workspace_id(workspace_id)
    capped_limit = max(1, min(int(limit), 100))

    catalog = ReadingCatalogStore(store.root)
    with catalog._lock, catalog._connect() as conn:
        rows = conn.execute(
            """
            SELECT * FROM knowledge_sheet_decks
            WHERE workspace_id = ? AND primary_material_id = ?
            ORDER BY updated_at DESC, deck_id DESC
            LIMIT ?
            """,
            (ws_id, mid, capped_limit),
        ).fetchall()

    return [_read_meta_for_row(store, dict(r)) for r in rows]


def get_deck_index(
    store: ReadingStore,
    deck_id: str,
    *,
    workspace_id: str | None = None,
) -> dict[str, Any] | None:
    did = validate_deck_id(deck_id)
    ws_id = resolve_workspace_id(workspace_id)
    catalog = ReadingCatalogStore(store.root)
    with catalog._lock, catalog._connect() as conn:
        row = conn.execute(
            """
            SELECT * FROM knowledge_sheet_decks
            WHERE workspace_id = ? AND deck_id = ?
            LIMIT 1
            """,
            (ws_id, did),
        ).fetchone()
    if row is None:
        return None
    return _read_meta_for_row(store, dict(row))


def find_reusable_deck(
    store: ReadingStore,
    material_id: str,
    *,
    workspace_id: str | None = None,
    scope_hash: str,
    material_revision: int,
) -> dict[str, Any] | None:
    """Return latest ready non-stale deck matching (workspace_id, material_id, material_revision, scope_hash)."""
    for meta in list_material_decks(store, material_id, workspace_id=workspace_id, limit=20):
        if (
            meta.get("status") == "ready"
            and str(meta.get("scope_hash") or "") == scope_hash
            and int(meta.get("material_revision") or 0) == int(material_revision)
        ):
            return meta
    return None


def delete_deck(
    store: ReadingStore,
    material_id: str,
    deck_id: str,
    *,
    workspace_id: str | None = None,
) -> bool:
    mid = store._validate_id(material_id)
    did = validate_deck_id(deck_id)
    ws_id = resolve_workspace_id(workspace_id)

    catalog = ReadingCatalogStore(store.root)
    with catalog._lock, catalog._connect() as conn:
        row = conn.execute(
            """
            SELECT storage_rel_path FROM knowledge_sheet_decks
            WHERE workspace_id = ? AND primary_material_id = ? AND deck_id = ?
            """,
            (ws_id, mid, did),
        ).fetchone()
        if row is None:
            return False
        conn.execute(
            """
            DELETE FROM knowledge_sheet_decks
            WHERE workspace_id = ? AND primary_material_id = ? AND deck_id = ?
            """,
            (ws_id, mid, did),
        )
        rel_path = str(row["storage_rel_path"] or "")

    with store._locked(mid):
        target_dir = store.root / rel_path if rel_path else _deck_dir(store, mid, did)
        if target_dir.is_dir():
            shutil.rmtree(target_dir, ignore_errors=True)
    return True


def _compute_metrics_for_pages(
    pages: Sequence[int],
    telemetry: Mapping[str, Any],
    *,
    exam_active: bool,
) -> dict[str, Any]:
    counts: dict[int, int] = telemetry.get("counts") or {}
    ret_by_page: dict[int, list[float]] = telemetry.get("retrievabilities") or {}
    exam_ret_by_page: dict[int, list[float]] = telemetry.get("exam_retrievabilities") or {}
    due_by_page: dict[int, int] = telemetry.get("due") or {}
    misc_by_page: dict[int, list[str]] = telemetry.get("misconceptions") or {}
    occ_by_page: dict[int, int] = telemetry.get("occlusion_lapses") or {}

    mistake_count = 0
    due_count = 0
    occlusion_lapses = 0
    ret_samples: list[float] = []
    exam_ret_samples: list[float] = []
    misconception_tags: list[str] = []

    for p in pages:
        mistake_count += int(counts.get(p, 0) or 0)
        due_count += int(due_by_page.get(p, 0) or 0)
        occlusion_lapses += int(occ_by_page.get(p, 0) or 0)
        ret_samples.extend(ret_by_page.get(p) or ())
        exam_ret_samples.extend(exam_ret_by_page.get(p) or ())
        for mtag in misc_by_page.get(p) or ():
            if mtag not in misconception_tags and len(misconception_tags) < 6:
                misconception_tags.append(mtag)

    avg_ret = round(sum(ret_samples) / len(ret_samples), 4) if ret_samples else None
    avg_exam_ret = (
        round(sum(exam_ret_samples) / len(exam_ret_samples), 4)
        if exam_ret_samples
        else None
    )

    if exam_active and avg_exam_ret is not None:
        if (
            avg_exam_ret < EXAM_RISK_CRITICAL_THRESHOLD
            or bool(misconception_tags)
            or occlusion_lapses >= 2
        ):
            heat_tier = "critical"
        elif (
            avg_exam_ret < EXAM_RISK_WARNING_THRESHOLD
            or due_count > 0
            or occlusion_lapses == 1
        ):
            heat_tier = "warning"
        else:
            heat_tier = "mastered"
    elif (
        (avg_ret is not None and avg_ret < 0.70)
        or bool(misconception_tags)
        or occlusion_lapses >= 2
        or (avg_ret is None and mistake_count >= 2)
    ):
        heat_tier = "critical"
    elif (
        (avg_ret is not None and avg_ret < 0.85)
        or due_count > 0
        or occlusion_lapses == 1
        or (avg_ret is None and mistake_count == 1)
    ):
        heat_tier = "warning"
    elif avg_ret is not None and avg_ret >= 0.85:
        heat_tier = "mastered"
    else:
        heat_tier = "unreviewed"

    metrics: dict[str, Any] = {
        "heatTier": heat_tier,
        "avgRetrievability": avg_ret,
        "examRetrievability": avg_exam_ret,
        "mistakeCount": int(mistake_count),
        "dueCount": int(due_count),
        "occlusionLapses": int(occlusion_lapses),
    }
    if misconception_tags:
        metrics["misconceptionTags"] = misconception_tags
    return metrics


def summarize_deck_heatmap(deck: Mapping[str, Any]) -> dict[str, int]:
    critical = 0
    warning = 0
    mastered = 0
    unreviewed = 0
    occ_alerts = 0

    for page in deck.get("pages") or []:
        if not isinstance(page, Mapping):
            continue
        for node in page.get("nodes") or []:
            if not isinstance(node, Mapping):
                continue
            fsrs = node.get("fsrsMetrics")
            if not isinstance(fsrs, Mapping):
                continue
            tier = str(fsrs.get("heatTier") or "unreviewed")
            if tier == "critical":
                critical += 1
            elif tier == "warning":
                warning += 1
            elif tier == "mastered":
                mastered += 1
            else:
                unreviewed += 1
            if int(fsrs.get("occlusionLapses") or 0) > 0:
                occ_alerts += 1

    return {
        "critical_nodes": critical,
        "warning_nodes": warning,
        "mastered_nodes": mastered,
        "unreviewed_nodes": unreviewed,
        "occlusion_alert_nodes": occ_alerts,
    }


def hydrate_deck_fsrs(
    deck: Mapping[str, Any],
    *,
    db_path: Path | None,
    material_id: str,
    exam_date: str | None = None,
) -> tuple[dict[str, Any], dict[str, int], str | None, int | None]:
    """Attach live FSRS-6 metrics to all SheetNodes and ContrastMatrix rows."""
    exam_parsed = _parse_exam_target(exam_date)
    exam_iso = exam_parsed[0] if exam_parsed else None
    exam_days_left = exam_parsed[1] if exam_parsed else None
    exam_ts = exam_parsed[2] if exam_parsed else None

    telemetry = _collect_page_learning_telemetry(db_path, material_id, exam_ts=exam_ts)
    hydrated = strip_fsrs_metrics(deck)

    for page in hydrated.get("pages") or []:
        if not isinstance(page, dict):
            continue
        page_span = page.get("pageSpan")
        fallback_pages: list[int] = []
        if isinstance(page_span, list) and len(page_span) == 2:
            try:
                s = max(1, int(page_span[0]))
                e = max(s, int(page_span[1]))
                fallback_pages = list(range(s, min(e, s + 25) + 1))
            except (TypeError, ValueError):
                fallback_pages = []

        for node in page.get("nodes") or []:
            if not isinstance(node, dict):
                continue
            anchor_pages: list[int] = []
            for anchor in node.get("sourceAnchors") or []:
                if not isinstance(anchor, Mapping):
                    continue
                loc = anchor.get("locator")
                if isinstance(loc, int) and not isinstance(loc, bool) and loc >= 1:
                    if loc not in anchor_pages:
                        anchor_pages.append(loc)

            target_pages = anchor_pages or (fallback_pages if node.get("tier") != "root" else [])
            if target_pages:
                node["fsrsMetrics"] = _compute_metrics_for_pages(
                    target_pages,
                    telemetry,
                    exam_active=exam_ts is not None,
                )
            elif node.get("sourceAnchors"):
                node["fsrsMetrics"] = _compute_metrics_for_pages(
                    [],
                    telemetry,
                    exam_active=exam_ts is not None,
                )

        cm = page.get("contrastMatrix")
        if isinstance(cm, dict):
            for grp in cm.get("groups") or []:
                if not isinstance(grp, dict):
                    continue
                for row in grp.get("rows") or []:
                    if not isinstance(row, dict):
                        continue
                    loc = row.get("sourceLocator")
                    if isinstance(loc, int) and not isinstance(loc, bool) and loc >= 1:
                        row_metrics = _compute_metrics_for_pages(
                            [loc],
                            telemetry,
                            exam_active=exam_ts is not None,
                        )
                        row["heatTier"] = row_metrics["heatTier"]

    summary = summarize_deck_heatmap(hydrated)
    return hydrated, summary, exam_iso, exam_days_left


def load_hydrated_deck(
    store: ReadingStore,
    db_path: Path | None,
    material_id: str,
    deck_id: str,
    *,
    workspace_id: str | None = None,
    exam_date: str | None = None,
) -> tuple[dict[str, Any], dict[str, Any], dict[str, int], str | None, int | None]:
    """Load deck from disk under workspace+material isolation and hydrate live FSRS metrics."""
    mid = store._validate_id(material_id)
    did = validate_deck_id(deck_id)
    ws_id = resolve_workspace_id(workspace_id)

    # Parse exam_date eagerly so invalid/past dates fail fast with ValueError -> 422
    _parse_exam_target(exam_date)

    catalog = ReadingCatalogStore(store.root)
    with catalog._lock, catalog._connect() as conn:
        row = conn.execute(
            """
            SELECT * FROM knowledge_sheet_decks
            WHERE workspace_id = ? AND primary_material_id = ? AND deck_id = ?
            LIMIT 1
            """,
            (ws_id, mid, did),
        ).fetchone()

    if row is None:
        raise MaterialNotFound(f"knowledge sheet {did!r} not found for material {mid!r}")

    meta = _read_meta_for_row(store, dict(row))
    rel_path = str(row["storage_rel_path"] or "")
    deck_dir = store.root / rel_path if rel_path else _deck_dir(store, mid, did)
    active_rev = max(1, int(meta.get("active_ai_rev") or row["active_ai_rev"] or 1))
    ai_base_path = deck_dir / f"ai_base.v{active_rev}.json"
    if not ai_base_path.is_file():
        raise MaterialNotFound(f"knowledge sheet snapshot v{active_rev} missing for {did!r}")

    try:
        raw_deck = json.loads(ai_base_path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise ReadingError(f"knowledge sheet snapshot is unreadable: {exc}") from exc
    if not isinstance(raw_deck, dict):
        raise ReadingError("knowledge sheet snapshot has invalid structure")

    hydrated, summary, exam_iso, exam_days_left = hydrate_deck_fsrs(
        raw_deck,
        db_path=db_path,
        material_id=mid,
        exam_date=exam_date,
    )
    return hydrated, meta, summary, exam_iso, exam_days_left
