"""Atomic import of ACL-checked learning deltas into the active workspace database."""

from base64 import b64decode
from hashlib import sha256
from math import isfinite

from deeptutor.multi_user.learning_access import notebook_entry_material_sql
from deeptutor.services.deterministic_sync import (
    MAX_CAPTURE_BATCH,
    capture_batch_key,
    capture_retry_metadata,
    check_sync_scope,
    current_sync_scope,
    detect_allowed_blob_type,
)
from deeptutor.services.practice.sync_identity import ensure_tombstones, mark_tombstone

SCHEMA = "lucern.sync.v2"


def _rows(bundle, name):
    rows = bundle.get(name, [])
    if not isinstance(rows, list) or not all(isinstance(row, dict) for row in rows):
        raise ValueError(f"Invalid {name} stream")
    return rows


def _require_source(allowed_ids, material):
    if material and allowed_ids is not None and material not in allowed_ids:
        raise PermissionError("A sync item references an unassigned material")


def export_cognition(store, *, user_id, workspace_id, allowed_ids, after_seq=0, full=False):
    from contextlib import closing

    from deeptutor.services.cognition.schema import ensure_cognition_schema

    with closing(store._connect()) as conn:
        ensure_cognition_schema(conn)
        conn.commit()
        conn.execute("BEGIN")
        return cognition_pages(
            conn,
            user_id=user_id,
            workspace_id=workspace_id,
            allowed_ids=allowed_ids,
            after_seq=after_seq,
            full=full,
        )


def cognition_pages(conn, *, user_id, workspace_id, allowed_ids, after_seq=0, full=True):
    from deeptutor.services.cognition.sync import export_cognition_delta

    pages = []
    cursor = after_seq
    while True:
        page = export_cognition_delta(
            conn,
            user_id=user_id,
            workspace_id=workspace_id,
            allowed_material_ids=allowed_ids,
            after_seq=cursor,
        )
        pages.append(page)
        if not full or not page["has_more"]:
            return pages
        if page["next_seq"] <= cursor:
            raise ValueError("Cognitive export cursor stalled")
        cursor = page["next_seq"]


def export_tombstones(store, allowed_ids, *, after_seq=0, limit=None):
    from contextlib import closing

    from deeptutor.services.practice.material_scope import material_scope_bindings

    bindings = material_scope_bindings(allowed_ids)
    with closing(store._connect()) as conn:
        ensure_tombstones(conn)
        conn.commit()
        return [
            dict(row)
            for row in conn.execute(
                "SELECT sync_key, material_id, deleted_at, sync_seq FROM sync_card_tombstones WHERE (:unrestricted OR COALESCE(material_id, '')='' OR material_id IN (SELECT value FROM json_each(:permitted))) AND sync_seq>:cursor ORDER BY sync_seq LIMIT :page_size",
                {**bindings, "cursor": after_seq, "page_size": -1 if limit is None else limit},
            )
        ]


def merge_bundle(store, bundle, *, allowed_ids, user_id, workspace_id):
    if bundle.get("schema") not in {SCHEMA, "lucern-sync-4stream-v2", "lucern-sync-4stream-v1"}:
        raise ValueError("Unsupported sync schema")
    captures, reviews, papers, blobs, deleted, cognitive = (
        _rows(bundle, name)
        for name in (
            "captures",
            "fsrs_revlog",
            "paper_meta",
            "blobs",
            "deleted_sync_keys",
            "cognition",
        )
    )
    scope = current_sync_scope(user_id, workspace_id)
    check_sync_scope(bundle.get("scope"), scope)
    for item in (*reviews, *captures):
        check_sync_scope(item.get("scope"), scope)
    batch_key = capture_batch_key(bundle)
    retry = capture_retry_metadata(captures, batch_key)
    for row in (*captures, *papers, *deleted, *reviews):
        _require_source(allowed_ids, row.get("material_id"))
    digests = {item.get("blob_sha256") for item in captures if item.get("blob_sha256")}
    attachments = {}
    for blob in blobs:
        data = b64decode(blob["data_b64"], validate=True)
        digest = sha256(data).hexdigest()
        if digest != blob.get("sha256") or digest not in digests:
            raise ValueError("Invalid capture attachment manifest")
        mime, _ = detect_allowed_blob_type(data)
        if mime != blob.get("mime", mime):
            raise ValueError("Capture attachment format mismatch")
        attachments[digest] = data

    cards = _rows(bundle, "cards")
    if cards:
        from deeptutor.services.practice.storage import PracticeStore, initialize_practice
        from deeptutor.services.session.sqlite_store import SQLiteSessionStore

        for card in cards:
            _require_source(allowed_ids, card.get("material_id"))
        SQLiteSessionStore(store.db_path)
        with PracticeStore(store.db_path).connect() as prepared:
            initialize_practice(prepared)
    card_stats = {}

    saved, rev_count, paper_count = 0, 0, 0
    with store.write_transaction() as conn:
        store.preflight_review_events(reviews, connection=conn, allowed_material_ids=allowed_ids)
        captures, replay = store.prepare_capture_batch(conn, captures, batch_key, scope)
        for item in captures:
            if existing := conn.execute(
                "SELECT material_id FROM pocket_captures WHERE id=?", (item.get("id"),)
            ).fetchone():
                _require_source(allowed_ids, existing["material_id"])
        if cards:
            from deeptutor.services.practice.webdav_sync import merge_sync_snapshot

            card_stats = merge_sync_snapshot(
                store.db_path, {"entries": cards}, connection=conn, allowed_ids=allowed_ids
            )
        if cognitive:
            from deeptutor.services.cognition.sync import import_cognition_delta

            for page in cognitive:
                import_cognition_delta(
                    conn,
                    user_id=user_id,
                    workspace_id=workspace_id,
                    allowed_material_ids=allowed_ids,
                    payload=page,
                )
        if deleted:
            ensure_tombstones(conn)
            _, key_to_id = store._build_entry_sync_key_maps(conn)
            for item in deleted:
                key = item.get("sync_key")
                stamp = float(item["deleted_at"])
                if (
                    not isinstance(key, str)
                    or not key
                    or len(key) > 256
                    or not isfinite(stamp)
                    or stamp < 0
                ):
                    raise ValueError("Invalid card deletion receipt")
                material = item.get("material_id") or ""
                card = (
                    conn.execute(
                        # The material expression uses a fixed table alias. The lookup key is bound.
                        f"SELECT {notebook_entry_material_sql('n')} AS material_id, n.updated_at "
                        "FROM notebook_entries n WHERE n.id=?",  # nosec B608
                        (key_to_id.get(key),),
                    ).fetchone()
                    if key in key_to_id
                    else None
                )
                if card is not None:
                    material = card["material_id"] or ""
                    _require_source(allowed_ids, material)
                    if stamp >= float(card["updated_at"] or 0):
                        conn.execute(
                            "DELETE FROM practice_review_events WHERE entry_id=?", (key_to_id[key],)
                        )
                        conn.execute(
                            "DELETE FROM practice_review_state WHERE entry_id=?", (key_to_id[key],)
                        )
                        conn.execute("DELETE FROM notebook_entries WHERE id=?", (key_to_id[key],))
                mark_tombstone(conn, key, stamp, material)
        rev_count, rev_acks = store.replay_fsrs_revlog_idempotent(
            reviews,
            session_db_path=store.db_path,
            allowed_material_ids=allowed_ids,
            connection=conn,
        )
        paper_count, _ = (
            store.upsert_paper_meta_deltas(papers, connection=conn) if papers else (0, 0)
        )
        if not replay:
            for offset in range(0, len(captures), MAX_CAPTURE_BATCH):
                batch = captures[offset : offset + MAX_CAPTURE_BATCH]
                _, count, _ = store.upsert_captures(batch, connection=conn)
                saved += count
        for data in attachments.values():
            store.put_blob(data, connection=conn)
    return {
        "ok": True,
        "schema": SCHEMA,
        "captures_applied": saved,
        "capture_acked_ids": [item["id"] for item in captures],
        "capture_retry": retry,
        "cards_inserted": card_stats.get("inserted_cards", 0),
        "cards_updated": card_stats.get("updated_cards", 0),
        "revlog_applied": rev_count,
        "revlog_acked_ids": rev_acks,
        "paper_meta_applied": paper_count,
        "blobs_restored": len(attachments),
        "cognition_pages": len(cognitive),
    }
