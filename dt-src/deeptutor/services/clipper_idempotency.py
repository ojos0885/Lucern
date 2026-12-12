"""Clipper receipts live in the same workspace transaction as pocket captures."""

from __future__ import annotations

import hashlib
import json
from typing import Any

from deeptutor.services.deterministic_sync import DeterministicSyncStore


class ClipConflict(ValueError):
    """One operation identifier was reused with different content."""


def save_clip(
    store: DeterministicSyncStore,
    capture: dict[str, Any],
    *,
    token_id: str,
    operation_id: str,
    payload: dict[str, Any],
) -> tuple[str, int]:
    if not operation_id:
        # Pre-idempotency clients intentionally create a new capture on each POST.
        saved, _, hwm = store.upsert_captures([capture])
        if not saved:
            raise RuntimeError("Clipper did not receive a capture receipt")
        return saved[0].id, hwm

    data = json.dumps(payload, sort_keys=True, separators=(",", ":"), allow_nan=False)
    digest = hashlib.sha256(data.encode("utf-8")).hexdigest()
    with store.write_transaction() as conn:
        conn.execute(
            """CREATE TABLE IF NOT EXISTS clipper_receipts (
                token_id TEXT NOT NULL,
                operation_id TEXT NOT NULL,
                payload_sha256 TEXT NOT NULL,
                capture_id TEXT NOT NULL,
                lamport_hwm INTEGER NOT NULL,
                PRIMARY KEY(token_id, operation_id)
            )"""
        )
        previous = conn.execute(
            """SELECT payload_sha256, capture_id, lamport_hwm FROM clipper_receipts
               WHERE token_id = ? AND operation_id = ?""",
            (token_id, operation_id),
        ).fetchone()
        if previous is not None:
            if previous[0] != digest:
                raise ClipConflict("This clip operation already has different content.")
            return previous[1], previous[2]

        saved, _, hwm = store.upsert_captures([capture], connection=conn)
        if not saved or not saved[0].id:
            raise RuntimeError("Clipper did not receive a capture receipt")
        capture_id = saved[0].id
        conn.execute(
            """INSERT INTO clipper_receipts
               (token_id, operation_id, payload_sha256, capture_id, lamport_hwm)
               VALUES (?, ?, ?, ?, ?)""",
            (token_id, operation_id, digest, capture_id, hwm),
        )
        return capture_id, hwm
