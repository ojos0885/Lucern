"""Three-Tier Deterministic Sync, SHA-256 Blob & Pocket Capture Router (``/api/sync``) (R88 · M5)."""

from __future__ import annotations

import asyncio
from functools import wraps
import sqlite3
from typing import Any, Literal

from fastapi import APIRouter, File, Form, HTTPException, Query, UploadFile, status
from fastapi.responses import Response
from pydantic import BaseModel, Field

from deeptutor.api.contracts.media import WireResponse, media_response
from deeptutor.api.contracts.responses import identity as identity_responses
from deeptutor.multi_user.context import current_account_id
from deeptutor.multi_user.learning_access import (
    assert_learning_material,
    assert_learning_surface,
    assigned_reading_material_ids,
)
from deeptutor.services import sync_bundle
from deeptutor.services.deterministic_sync import (
    MAX_BLOB_BYTES,
    MAX_CAPTURE_BATCH,
    DeterministicSyncStore,
    SyncStreamReadError,
    capture_batch_key,
    check_sync_scope,
    current_sync_scope,
)
from deeptutor.services.workspace.context import current_workspace_id

router = APIRouter()


def _unavailable():
    return HTTPException(
        status_code=503,
        detail="Sync stream unavailable. Retry with the same cursor and operation IDs.",
        headers={"Retry-After": "1"},
    )


def _sync_errors(endpoint):
    """Do not turn a locked database, failed page or decode error into EOF."""
    @wraps(endpoint)
    async def checked(*args, **kwargs):
        try:
            return await endpoint(*args, **kwargs)
        except PermissionError as exc:
            if exc.errno is not None:
                raise _unavailable() from exc
            raise HTTPException(status_code=403, detail=str(exc)) from exc
        except (SyncStreamReadError, sqlite3.Error, OSError, ValueError, OverflowError, TypeError) as exc:
            raise _unavailable() from exc

    return checked


def _enforce_reading_surface() -> None:
    try:
        assert_learning_surface("reading")
    except PermissionError as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc


def _enforce_material_access(material_id: str) -> None:
    if not material_id:
        return
    try:
        assert_learning_material(material_id)
    except PermissionError as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc


class PocketCaptureIn(BaseModel):
    idempotency_key: str | None = Field(default=None, max_length=160)
    batch_id: str | None = Field(default=None, max_length=160)
    scope: dict[str, Any] | None = None
    id: str = Field(default="", max_length=96)
    kind: Literal["photo", "web_clip", "quick_note"] = "quick_note"
    title: str = Field(default="", max_length=200)
    content: str = Field(default="", max_length=8000)
    source_url: str = Field(default="", max_length=2048)
    blob_sha256: str = Field(default="", max_length=64)
    blob_mime: str = Field(default="", max_length=64)
    material_id: str = Field(default="", max_length=160)
    locator: int = Field(default=0, ge=0, le=50_000)
    tags: list[str] = Field(default_factory=list, max_length=10)
    device_id: str = Field(default="", max_length=64)
    created_at: int | None = None
    updated_at: int | None = None
    lamport_ts: int = Field(default=0, ge=0)
    deleted: bool = False
    restore_of: str | None = Field(default=None, max_length=64)
    delete_version: str | None = Field(default=None, max_length=64)


class UnifiedDeltaSyncRequest(BaseModel):
    idempotency_key: str | None = Field(default=None, max_length=160)
    batch_id: str | None = Field(default=None, max_length=160)
    scope: dict[str, Any] | None = None
    device_id: str = Field(default="", max_length=64)
    capture_cursor: int = Field(default=0, ge=0)
    captures: list[PocketCaptureIn] = Field(default_factory=list, max_length=MAX_CAPTURE_BATCH)
    # Tier 2C (R91 · RT-05): 4th sync stream — FSRS revlog idempotent replay + Paper Meta LWW
    revlog_cursor: float = Field(default=0.0, ge=0.0)
    revlog_seq_cursor: int | None = Field(default=None, ge=0)
    fsrs_revlog: list[dict[str, Any]] = Field(default_factory=list, max_length=500)
    cognition_cursor: int = Field(default=0, ge=0)
    tombstone_cursor: int = Field(default=0, ge=0)
    cognition: list[dict[str, Any]] = Field(default_factory=list, max_length=4)
    deleted_sync_keys: list[dict[str, Any]] = Field(default_factory=list, max_length=500)
    paper_meta_cursor: int = Field(default=0, ge=0)
    paper_meta: list[dict[str, Any]] = Field(default_factory=list, max_length=200)


def _validate_opt_int(value: Any, field: str) -> None:
    if value is None or value == "":
        return
    if isinstance(value, bool):
        raise ValueError(f"Invalid integer field {field}")
    if isinstance(value, float) and not value.is_integer():
        raise ValueError(f"Invalid integer field {field}")
    number = int(value)
    if number < -(2**63) or number >= 2**63:
        raise ValueError(f"Integer field out of range: {field}")


def _validate_opt_float(value: Any, field: str) -> None:
    from math import isfinite

    if value is None or value == "":
        return
    if isinstance(value, bool) or not isfinite(float(value)):
        raise ValueError(f"Invalid numeric field {field}")


def _validate_wire_streams(bundle: dict[str, Any], store: DeterministicSyncStore) -> None:
    from deeptutor.services.deterministic_sync import validate_safe_http_url, validate_sha256_hex

    for name in ("captures", "fsrs_revlog", "paper_meta"):
        rows = bundle.get(name, [])
        if not isinstance(rows, list) or any(not isinstance(row, dict) for row in rows):
            raise ValueError(f"Invalid {name} stream")
        for row in rows:
            _enforce_material_access(str(row.get("material_id") or "").strip())
            if name == "captures":
                for field in ("created_at", "updated_at", "lamport_ts", "locator"):
                    _validate_opt_int(row.get(field), field)
                capture = PocketCaptureIn.model_validate(row)
                if capture.id:
                    _enforce_material_access(store.get_capture_material_id(capture.id) or "")
                validate_safe_http_url(capture.source_url)
                if capture.blob_sha256:
                    validate_sha256_hex(capture.blob_sha256)
            elif name == "paper_meta":
                for field in ("lamport_ts", "updated_at", "pass_stage"):
                    _validate_opt_int(row.get(field), field)
                _validate_opt_float(row.get("retraction_checked_at"), "retraction_checked_at")
            else:
                _validate_opt_int(row.get("entry_id"), "entry_id")
                _validate_opt_float(row.get("reviewed_at"), "reviewed_at")


class EncryptedSyncExportRequest(BaseModel):
    passphrase: str = Field(min_length=6, max_length=256)


@router.post(
    "/blobs",
    response_model=identity_responses.UploadSyncBlobResponse,
    response_model_exclude_unset=True,
)
async def upload_sync_blob(file: UploadFile = File(...)) -> dict[str, Any]:
    _enforce_reading_surface()
    raw = await file.read(MAX_BLOB_BYTES + 1)
    if len(raw) > MAX_BLOB_BYTES:
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail="Media blob exceeds 12 MB limit.",
        )
    store = DeterministicSyncStore()
    try:
        return store.put_blob(raw)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc


@router.head("/blobs/{sha256}", response_class=WireResponse)
def check_sync_blob(sha256: str) -> Response:
    _enforce_reading_surface()
    store = DeterministicSyncStore()
    try:
        meta = store.has_blob(sha256)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    if meta is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Blob not found.")
    return Response(
        status_code=status.HTTP_200_OK,
        headers={
            "Content-Type": meta["mime"],
            "Content-Length": str(meta["size_bytes"]),
            "Cache-Control": "private, max-age=31536000, immutable",
            "X-Content-Type-Options": "nosniff",
        },
    )


@router.get("/blobs/{sha256}", response_class=WireResponse, responses=media_response("*/*"))
def get_sync_blob(sha256: str) -> Response:
    _enforce_reading_surface()
    store = DeterministicSyncStore()
    try:
        found = store.get_blob(sha256)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    if found is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Blob not found.")
    data, mime = found
    return Response(
        content=data,
        media_type=mime,
        headers={
            "Cache-Control": "private, max-age=31536000, immutable",
            "X-Content-Type-Options": "nosniff",
            "Content-Security-Policy": "default-src 'none'; sandbox",
        },
    )


@router.get(
    "/captures",
    response_model=identity_responses.ListPocketCapturesResponse,
    response_model_exclude_unset=True,
)
def list_pocket_captures(
    since_lamport: int | None = Query(default=None, ge=0),
    include_deleted: bool = Query(default=False),
    limit: int = Query(default=100, ge=1, le=500),
) -> dict[str, Any]:
    _enforce_reading_surface()
    try:
        store = DeterministicSyncStore()
        items, hwm = store.list_captures(
            since_lamport=since_lamport,
            include_deleted=include_deleted,
            limit=limit,
            allowed_material_ids=assigned_reading_material_ids(),
        )
        return {
            "captures": [c.to_wire() for c in items],
            "lamport_hwm": hwm,
            "blobs": store.blob_stats(),
        }
    except (SyncStreamReadError, sqlite3.Error, OSError) as exc:
        raise _unavailable() from exc


@router.post(
    "/captures",
    response_model=identity_responses.CreatePocketCaptureResponse,
    response_model_exclude_unset=True,
)
@_sync_errors
async def create_pocket_capture(payload: PocketCaptureIn) -> dict[str, Any]:
    def _create_sync() -> dict[str, Any]:
        _enforce_reading_surface()
        scope = current_sync_scope(current_account_id(), current_workspace_id())
        check_sync_scope(payload.scope, scope)
        if payload.material_id:
            _enforce_material_access(payload.material_id)
        store = DeterministicSyncStore()
        row = payload.model_dump(exclude={"scope", "idempotency_key", "batch_id"})
        try:
            return store.create_capture(
                row, key=capture_batch_key(payload.model_dump()), scope=scope,
                authorize=_enforce_material_access,
            )
        except ValueError as exc:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    return await asyncio.to_thread(_create_sync)


@router.delete(
    "/captures/{capture_id}",
    response_model=identity_responses.DeletePocketCaptureResponse,
    response_model_exclude_unset=True,
)
async def delete_pocket_capture(capture_id: str) -> dict[str, Any]:
    def _delete_sync() -> dict[str, Any]:
        _enforce_reading_surface()
        store = DeterministicSyncStore()
        mat_id = store.get_capture_material_id(capture_id)
        if mat_id:
            _enforce_material_access(mat_id)
        deleted, hwm = store.tombstone_capture(capture_id)
        return {"deleted": deleted, "capture_id": capture_id, "lamport_hwm": hwm}

    return await asyncio.to_thread(_delete_sync)


@router.post(
    "/delta",
    response_model=identity_responses.UnifiedDeltaSyncResponse,
    response_model_exclude_unset=True,
)
@_sync_errors
async def unified_delta_sync(payload: UnifiedDeltaSyncRequest) -> dict[str, Any]:
    """Deterministic delta sync (Pocket Captures + FSRS revlog + Paper metadata + Tier 3 Blob stats)."""
    _enforce_reading_surface()
    principal = current_sync_scope(current_account_id(), current_workspace_id())
    check_sync_scope(payload.scope, principal)
    for item in payload.fsrs_revlog:
        check_sync_scope(item.get("scope"), principal)
    for capture in payload.captures:
        check_sync_scope(capture.scope, principal)
    sync_store = DeterministicSyncStore()

    # Tier 2B: Pocket Captures push + delta pull (with explicit acked_ids for RT-28 safe outbox pruning)
    allowed_ids = assigned_reading_material_ids()
    scope = dict(
        allowed_ids=allowed_ids, user_id=principal["owner_id"], workspace_id=principal["workspace_id"]
    )
    bundle = {
        "schema": sync_bundle.SCHEMA,
        "scope": payload.scope,
        "idempotency_key": payload.idempotency_key,
        "batch_id": payload.batch_id,
        "captures": [c.model_dump(exclude_none=True) for c in payload.captures],
        "fsrs_revlog": payload.fsrs_revlog,
        "paper_meta": payload.paper_meta,
        "cognition": payload.cognition,
        "deleted_sync_keys": payload.deleted_sync_keys,
    }
    try:
        await asyncio.to_thread(_validate_wire_streams, bundle, sync_store)
        applied = await asyncio.to_thread(sync_bundle.merge_bundle, sync_store, bundle, **scope)
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except (ValueError, KeyError, TypeError, OverflowError) as exc:
        raise HTTPException(status_code=400, detail="Invalid learning delta") from exc
    cap_applied, cap_acked_ids = applied["captures_applied"], applied["capture_acked_ids"]
    cap_recs, cap_hwm = sync_store.list_captures(
        since_lamport=payload.capture_cursor,
        allowed_material_ids=allowed_ids,
    )

    # Tier 2C (R91 · RT-05): 4th sync stream — FSRS revlog idempotent replay + Paper Meta LWW
    revlog_applied, revlog_acked_ids = applied["revlog_applied"], applied["revlog_acked_ids"]
    revlog_deltas, revlog_hwm = sync_store.pull_fsrs_revlog_deltas(
        since_reviewed_at=payload.revlog_cursor,
        since_seq=payload.revlog_seq_cursor,
        allowed_material_ids=allowed_ids,
    )
    revlog_seq_hwm = (
        int(revlog_hwm) if payload.revlog_seq_cursor is not None
        else int(revlog_deltas[-1]["server_seq"]) if revlog_deltas else 0
    )

    meta_applied = applied["paper_meta_applied"]
    meta_deltas, meta_hwm = sync_store.list_paper_meta_deltas(
        since_lamport=payload.paper_meta_cursor,
        allowed_material_ids=allowed_ids,
    )

    deletions = await asyncio.to_thread(
        sync_bundle.export_tombstones,
        sync_store,
        allowed_ids,
        after_seq=payload.tombstone_cursor,
        limit=501,
    )
    return {
        "schema": sync_bundle.SCHEMA,
        "cognition": (
            await asyncio.to_thread(
                sync_bundle.export_cognition,
                sync_store,
                after_seq=payload.cognition_cursor,
                **scope,
            )
        )[0],
        "deleted_sync_keys": deletions[:500],
        "tombstone_hwm": deletions[min(499, len(deletions) - 1)]["sync_seq"]
        if deletions
        else payload.tombstone_cursor,
        "tombstones_has_more": len(deletions) > 500,
        "captures": {
            "applied": cap_applied,
            "acked_ids": cap_acked_ids,
            **applied["capture_retry"],
            "lamport_hwm": cap_hwm,
            "deltas": [c.to_wire() for c in cap_recs],
        },
        "fsrs_and_meta": {
            "revlog_applied": revlog_applied,
            "revlog_acked_ids": revlog_acked_ids,
            "revlog_hwm": revlog_hwm,
            "revlog_seq_hwm": revlog_seq_hwm,
            "revlog_deltas": revlog_deltas,
            "paper_meta_applied": meta_applied,
            "paper_meta_hwm": meta_hwm,
            "paper_meta_deltas": meta_deltas,
        },
        "blobs": sync_store.blob_stats(),
    }


@router.post(
    "/encrypted-pack/export",
    response_class=WireResponse,
    responses=media_response("application/octet-stream"),
)
@_sync_errors
async def export_encrypted_sync_pack(payload: EncryptedSyncExportRequest) -> Response:
    """R91 (RT-05): Export all 4 deterministic sync streams encrypted with AES-256-GCM (`.lucern-sync`)."""
    _enforce_reading_surface()
    from deeptutor.services.sync_crypto import encrypt_sync_pack

    import asyncio
    import base64

    sync_store = DeterministicSyncStore()
    allowed_ids = assigned_reading_material_ids()

    captures, cap_hwm = sync_store.export_all_captures(
        include_deleted=True,
        allowed_material_ids=allowed_ids,
    )
    # Page through the durable sequence. Fail the whole export on any unreadable page.
    revlog_rows: list[dict[str, Any]] = []
    seq_cursor = 0
    revlog_hwm = 0.0
    while True:
        batch, _seq_hwm = sync_store.pull_fsrs_revlog_deltas(
            since_seq=seq_cursor,
            require_existing=bool(seq_cursor),
            limit=1000,
            allowed_material_ids=allowed_ids,
        )
        if not batch:
            break
        revlog_rows.extend(batch)
        next_seq = int(batch[-1]["server_seq"])
        if next_seq <= seq_cursor:
            raise SyncStreamReadError("Review export cursor stalled")
        seq_cursor = next_seq
        revlog_hwm = max(revlog_hwm, max(float(r.get("reviewed_at") or 0.0) for r in batch))
        if len(batch) < 1000:
            break
    paper_meta_rows, meta_hwm = sync_store.export_all_paper_meta(
        allowed_material_ids=allowed_ids,
    )

    # Bundle referenced Tier-3 SHA-256 media blobs with explicit manifest accounting if >16 MiB cap is hit (H01).
    max_blob_budget = 16 * 1024 * 1024
    bundled_blobs: list[dict[str, str]] = []
    omitted_blobs: list[dict[str, Any]] = []
    seen_shas: set[str] = set()
    bundled_bytes = 0
    for cap in captures:
        sha = str(cap.blob_sha256 or "").strip().lower()
        if not sha or sha in seen_shas:
            continue
        seen_shas.add(sha)
        found = sync_store.get_blob(sha)
        if not found:
            omitted_blobs.append({"sha256": sha, "bytes": 0, "reason": "blob_missing_on_source"})
            continue
        raw_blob, blob_mime = found
        if bundled_bytes + len(raw_blob) > max_blob_budget:
            omitted_blobs.append(
                {
                    "sha256": sha,
                    "bytes": len(raw_blob),
                    "reason": "blob_budget_exceeded",
                }
            )
            continue
        bundled_bytes += len(raw_blob)
        bundled_blobs.append(
            {
                "sha256": sha,
                "mime": blob_mime,
                "data_b64": base64.b64encode(raw_blob).decode("ascii"),
            }
        )

    from deeptutor.services.practice.webdav_sync import export_sync_snapshot

    cards = await asyncio.to_thread(
        export_sync_snapshot, sync_store.db_path, allowed_ids=allowed_ids, include_cognition=False
    )
    partial_export = len(omitted_blobs) > 0
    bundle = {
        "schema": sync_bundle.SCHEMA,
        "cards": cards["entries"],
        "cognition": await asyncio.to_thread(
            sync_bundle.export_cognition,
            sync_store,
            user_id=current_account_id(),
            workspace_id=current_workspace_id(),
            allowed_ids=allowed_ids,
            full=True,
        ),
        "deleted_sync_keys": await asyncio.to_thread(
            sync_bundle.export_tombstones, sync_store, allowed_ids
        ),
        "captures": [c.to_wire() for c in captures],
        "capture_hwm": cap_hwm,
        "fsrs_revlog": revlog_rows,
        "revlog_hwm": revlog_hwm,
        "revlog_seq_hwm": seq_cursor,
        "paper_meta": paper_meta_rows,
        "paper_meta_hwm": meta_hwm,
        "blobs": bundled_blobs,
        "partial_export": partial_export,
        "omitted_blobs": omitted_blobs,
        "manifest": {
            "cards_count": len(cards["entries"]),
            "captures_count": len(captures),
            "fsrs_revlog_count": len(revlog_rows),
            "paper_meta_count": len(paper_meta_rows),
            "blobs_referenced": len(seen_shas),
            "blobs_bundled": len(bundled_blobs),
            "blobs_omitted": len(omitted_blobs),
            "blobs_bundled_bytes": bundled_bytes,
            "partial_export": partial_export,
        },
    }
    try:
        encrypted = await asyncio.to_thread(encrypt_sync_pack, bundle, payload.passphrase)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    return Response(
        content=encrypted,
        media_type="application/octet-stream",
        headers={
            "Content-Disposition": 'attachment; filename="lucern-delta.lucern-sync"',
            "X-Content-Type-Options": "nosniff",
            "Cache-Control": "no-store",
            "X-Lucern-Sync-Partial": "true" if partial_export else "false",
            "X-Lucern-Sync-Captures": str(len(captures)),
            "X-Lucern-Sync-Revlog": str(len(revlog_rows)),
        },
    )


@router.post(
    "/encrypted-pack/import",
    response_model=identity_responses.ImportEncryptedSyncPackResponse,
    response_model_exclude_unset=True,
)
async def import_encrypted_sync_pack(
    passphrase: str = Form(..., min_length=6, max_length=256),
    file: UploadFile = File(...),
) -> dict[str, Any]:
    """R91 (RT-05) / WP-03: Authenticate, decrypt off-loop, and chunked-merge a `.lucern-sync` pack."""
    import asyncio

    _enforce_reading_surface()
    from deeptutor.services.sync_crypto import decrypt_sync_pack

    raw = await file.read(32 * 1024 * 1024 + 1)
    if len(raw) > 32 * 1024 * 1024:
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail="Encrypted sync pack exceeds 32 MB limit.",
        )
    try:
        bundle = await asyncio.to_thread(decrypt_sync_pack, raw, passphrase)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    sync_store = DeterministicSyncStore()

    try:
        await asyncio.to_thread(_validate_wire_streams, bundle, sync_store)
        return await asyncio.to_thread(
            sync_bundle.merge_bundle,
            sync_store,
            bundle,
            user_id=current_account_id(),
            workspace_id=current_workspace_id(),
            allowed_ids=assigned_reading_material_ids(),
        )
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except (ValueError, KeyError, TypeError, OverflowError) as exc:
        raise HTTPException(status_code=400, detail="Invalid learning sync pack") from exc
