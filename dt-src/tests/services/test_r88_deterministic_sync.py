"""Unit & API tests for R88 Three-Tier Deterministic Sync, SHA-256 Blobs & Pocket Capture Inbox."""

from __future__ import annotations

from fastapi.testclient import TestClient
import pytest

from deeptutor.api import main as api_main
from deeptutor.services.deterministic_sync import DeterministicSyncStore

_TINY_PNG = (
    b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01"
    b"\x08\x06\x00\x00\x00\x1f\x15\xc4\x89\x00\x00\x00\x0bIDATx\x9cc`\x00"
    b"\x00\x00\x02\x00\x01\xe2!\xbc3\x00\x00\x00\x00IEND\xaeB`\x82"
)


def test_deterministic_sync_store_blobs_dedup_and_security(tmp_path) -> None:
    store = DeterministicSyncStore(
        db_path=tmp_path / "sync.sqlite3",
        blobs_dir=tmp_path / "blobs",
    )

    first = store.put_blob(_TINY_PNG)
    assert first["deduplicated"] is False
    assert first["mime"] == "image/png"
    assert len(first["sha256"]) == 64

    second = store.put_blob(_TINY_PNG)
    assert second["deduplicated"] is True
    assert second["sha256"] == first["sha256"]

    found = store.get_blob(first["sha256"])
    assert found is not None and found[0] == _TINY_PNG

    # Reject non-image / script payloads & path traversal hex strings.
    with pytest.raises(ValueError, match="Unsupported media blob format"):
        store.put_blob(b"<script>alert(1)</script>")
    with pytest.raises(ValueError, match="Invalid SHA-256"):
        store.get_blob("../../etc/passwd")


def test_pocket_captures_lww_tombstones_and_xss_url_guard(tmp_path) -> None:
    store = DeterministicSyncStore(
        db_path=tmp_path / "sync.sqlite3",
        blobs_dir=tmp_path / "blobs",
    )

    # Block javascript: XSS URL in Web-Clipper!
    with pytest.raises(ValueError, match="http:// or https://"):
        store.upsert_captures(
            [{"kind": "web_clip", "title": "Bad", "source_url": "javascript:alert(1)"}]
        )

    saved, applied, hwm1 = store.upsert_captures(
        [
            {
                "id": "cap-1",
                "kind": "web_clip",
                "title": "FSRS-5 Paper",
                "content": "Power-law forgetting curve",
                "source_url": "https://example.org/fsrs",
                "lamport_ts": 2,
                "updated_at": 2000,
            }
        ]
    )
    assert applied == 1
    assert saved[0].source_url == "https://example.org/fsrs"

    deleted, hwm2 = store.tombstone_capture("cap-1")
    assert deleted is True and hwm2 > hwm1

    # Stale replay must NOT resurrect tombstoned capture.
    _, replayed, _ = store.upsert_captures(
        [{"id": "cap-1", "kind": "web_clip", "title": "Zombie", "lamport_ts": 1, "updated_at": 1000}]
    )
    assert replayed == 0
    active, _ = store.list_captures()
    assert active == []


def test_sync_router_blobs_captures_and_unified_delta(tmp_path, monkeypatch) -> None:
    sync_store = DeterministicSyncStore(
        db_path=tmp_path / "sync.sqlite3",
        blobs_dir=tmp_path / "blobs",
    )

    monkeypatch.setattr("deeptutor.api.routers.sync_engine.DeterministicSyncStore", lambda: sync_store)
    monkeypatch.setattr("deeptutor.api.routers.sync_engine.assert_learning_material", lambda _mid: None)

    client = TestClient(api_main.app)

    # Tier 3 blob upload + HEAD + GET with strict sandbox CSP
    r_up = client.post(
        "/api/sync/blobs",
        files={"file": ("board.png", _TINY_PNG, "image/png")},
    )
    assert r_up.status_code == 200
    sha = r_up.json()["sha256"]

    r_head = client.head(f"/api/sync/blobs/{sha}")
    assert r_head.status_code == 200

    r_get = client.get(f"/api/sync/blobs/{sha}")
    assert r_get.status_code == 200
    assert r_get.content == _TINY_PNG
    assert "sandbox" in r_get.headers.get("content-security-policy", "")

    # Unified Delta Sync push & pull (captures + blobs; ink/mindmap stripped to side branch)
    r_delta = client.post(
        "/api/sync/delta",
        json={
            "device_id": "ipad-pro-13",
            "capture_cursor": 0,
            "captures": [
                {
                    "id": "cap-photo-1",
                    "kind": "photo",
                    "title": "Whiteboard Proof",
                    "blob_sha256": sha,
                    "blob_mime": "image/png",
                }
            ],
        },
    )
    assert r_delta.status_code == 200
    body = r_delta.json()
    assert "ink" not in body and "mindmap" not in body
    assert body["schema"] == "lucern.sync.v2"
    assert body["deleted_sync_keys"] == [] and body["tombstone_hwm"] == 0
    assert body["cognition"]["events"] == []
    assert body["captures"]["applied"] == 1
    assert body["blobs"]["blob_count"] == 1


def test_delete_capture_enforces_material_authorization_no_idor(tmp_path, monkeypatch) -> None:
    from fastapi import HTTPException

    sync_store = DeterministicSyncStore(
        db_path=tmp_path / "idor_sync.sqlite3",
        blobs_dir=tmp_path / "idor_blobs",
    )
    sync_store.upsert_captures(
        [
            {
                "id": "cap-victim-1",
                "kind": "quick_note",
                "title": "Private Note",
                "material_id": "victim-mat-9",
            }
        ]
    )
    monkeypatch.setattr("deeptutor.api.routers.sync_engine.DeterministicSyncStore", lambda: sync_store)

    def _deny(material_id: str) -> None:
        raise HTTPException(status_code=403, detail=f"forbidden: {material_id}")

    monkeypatch.setattr("deeptutor.api.routers.sync_engine.assert_learning_material", _deny)

    client = TestClient(api_main.app)
    resp = client.delete("/api/sync/captures/cap-victim-1")
    assert resp.status_code == 403
    remaining, _ = sync_store.list_captures()
    assert [c.id for c in remaining] == ["cap-victim-1"]
