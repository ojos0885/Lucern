"""Cross-device sync and source-grounded lecture workflows."""

import re
import sqlite3
from unittest.mock import AsyncMock

import pytest

from deeptutor.services.cognition.schema import ensure_cognition_schema
from deeptutor.services.cognition.store import (
    append_cognitive_evidence,
    list_kc_snapshot,
    resolve_or_mint_kc,
)
from deeptutor.services.deterministic_sync import DeterministicSyncStore
from deeptutor.services.practice.sync_identity import ensure_tombstones, mark_tombstone
from deeptutor.services.practice.webdav_sync import export_sync_snapshot, merge_sync_snapshot
from deeptutor.services.session.sqlite_store import SQLiteSessionStore
from deeptutor.services.sync_bundle import SCHEMA, export_tombstones, merge_bundle
from deeptutor.services.sync_crypto import decrypt_sync_pack, encrypt_sync_pack


def test_cognitive_evidence_and_ungraded_cards_travel_as_one_unit(tmp_path):
    from deeptutor.multi_user.context import current_account_id
    from deeptutor.services.workspace.context import current_workspace_id

    source = tmp_path / "desktop.db"
    destination = tmp_path / "tablet.db"
    scope = dict(user_id=current_account_id(), workspace_id=current_workspace_id())
    SQLiteSessionStore(source)
    with sqlite3.connect(source) as db:
        ensure_cognition_schema(db)
        for label, material in [("Optics", "book"), ("Sound", "other")]:
            kc = resolve_or_mint_kc(db, **scope, label=label)
            append_cognitive_evidence(
                db,
                **scope,
                event=dict(
                    event_id="review-" + material,
                    kc_id=kc,
                    material_id=material,
                    source_brain="practice",
                    event_kind="quiz_attempt",
                    observed_at=123456,
                    is_correct=1,
                ),
            )
    packet = export_sync_snapshot(source, allowed_ids={"book"})
    assert [[e["material_id"] for e in page["events"]] for page in packet["cognition"]] == [
        ["book"]
    ]
    packed = encrypt_sync_pack(dict(schema=SCHEMA, cognition=packet["cognition"]), "practice-sync")
    assert packed.startswith(b"LUCERN2")
    receiving = DeterministicSyncStore(db_path=destination, blobs_dir=tmp_path / "attachments")
    restored = decrypt_sync_pack(packed, "practice-sync")
    merge_bundle(receiving, restored, allowed_ids={"book"}, **scope)
    merge_sync_snapshot(destination, packet, allowed_ids={"book"})
    with sqlite3.connect(destination) as db:
        assert db.execute("SELECT COUNT(*) FROM cognitive_evidence_log").fetchone()[0] == 1
        assert len(list_kc_snapshot(db, **scope, now=123457)) == 1

    with pytest.raises(PermissionError):
        merge_bundle(receiving, restored, allowed_ids=set(), **scope)


def test_tombstone_cursor_respects_grants_and_revised_time(tmp_path):
    store = DeterministicSyncStore(db_path=tmp_path / "sync.db", blobs_dir=tmp_path / "blobs")
    with store.write_transaction() as db:
        ensure_tombstones(db)
        mark_tombstone(db, "aaa", 2.0, "private")
        mark_tombstone(db, "bbb", 3.0, "book")
    first = export_tombstones(store, {"book"}, limit=1)
    assert [r["sync_key"] for r in first] == ["bbb"]
    with store.write_transaction() as db:
        mark_tombstone(db, "bbb", 4.0, "book")
    next_page = export_tombstones(store, {"book"}, after_seq=first[0]["sync_seq"])
    assert len(next_page) == 1 and next_page[0]["deleted_at"] == 4.0


@pytest.mark.asyncio
async def test_lecture_qa_sends_history_with_system_and_source(monkeypatch):
    from deeptutor.api.routers.reading_browser_sidecar_routes import (
        BrowserSidecarAskRequest,
        ask_browser_sidecar,
    )

    complete = AsyncMock(return_value="A new answer")
    monkeypatch.setattr("deeptutor.services.llm.complete", complete)
    req = BrowserSidecarAskRequest(
        question="What follows?",
        recent_subtitles="Source line",
        history=[
            {"role": "user", "content": "First question"},
            {"role": "assistant", "content": "Previous reply"},
        ],
    )
    assert (await ask_browser_sidecar(req))["answer"] == "A new answer"
    wire = complete.await_args.kwargs["messages"]
    assert [m["role"] for m in wire] == ["system", "user", "assistant", "user"]
    assert wire[2]["content"] == "Previous reply"
    assert re.search(
        r'<untrusted_document nonce="[0-9a-f]+" source="subtitles">',
        wire[-1]["content"],
    )
