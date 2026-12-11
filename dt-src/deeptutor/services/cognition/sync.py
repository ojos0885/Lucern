"""Account-scoped, sequenced evidence exchange for lucern.sync.v2."""

import json

from .identity import follow_kc, scope_keys
from .schema import ensure_cognition_schema
from .store import EVENT_FIELDS, _rows, append_cognitive_evidence, resolve_or_mint_kc

_MAX_BATCH = 500


def export_cognition_delta(
    conn, *, user_id, workspace_id, allowed_material_ids, after_seq=0, limit=_MAX_BATCH
):
    user, workspace = scope_keys(user_id, workspace_id)
    ensure_cognition_schema(conn)
    if after_seq < 0 or not 1 <= limit <= _MAX_BATCH:
        raise ValueError("Invalid evidence window")
    permitted = None if allowed_material_ids is None else json.dumps(sorted(allowed_material_ids))
    rows = _rows(
        conn.execute(
            """SELECT e.*, k.display_name, k.domain_tag FROM cognitive_evidence_log e
           JOIN cognitive_kcs k ON e.kc_id=k.kc_id AND k.workspace_id=e.workspace_id AND k.user_id=e.user_id
           WHERE e.user_id=? AND e.workspace_id=? AND e.sync_seq>?
             AND (? IS NULL OR e.material_id='' OR e.material_id IN (SELECT value FROM json_each(?)))
           ORDER BY e.sync_seq LIMIT ?""",
            (user, workspace, after_seq, permitted, permitted, limit + 1),
        )
    )
    events, concepts = [], {}
    for row in rows[:limit]:
        item = {key: row[key] for key in EVENT_FIELDS if row[key] is not None}
        # Notebook rowids are device-local. The event keeps its stable source reference.
        item.pop("entry_id", None)
        item["event_id"] = row["event_id"]
        if row["event_kind"] == "undo_reversal":
            item["reverses"] = json.loads(row["payload_json"])["reverses"]
        events.append(item)
        concepts[row["kc_id"]] = {
            "kc_id": row["kc_id"],
            "display_name": row["display_name"],
            "domain_tag": row["domain_tag"],
        }
    return {
        "schema_version": 1,
        "events": events,
        "kcs": list(concepts.values()),
        "next_seq": rows[min(limit, len(rows)) - 1]["sync_seq"] if rows else after_seq,
        "has_more": len(rows) > limit,
    }


def import_cognition_delta(conn, *, user_id, workspace_id, allowed_material_ids, payload):
    user, workspace = scope_keys(user_id, workspace_id)
    if not isinstance(payload, dict) or payload.get("schema_version") != 1:
        raise ValueError("Unsupported cognitive evidence format")
    if set(payload) - {"schema_version", "events", "kcs", "next_seq", "has_more"}:
        raise ValueError("Unexpected cognitive snapshot fields")
    events, kcs = payload.get("events"), payload.get("kcs")
    if (
        not isinstance(events, list)
        or not isinstance(kcs, list)
        or max(len(events), len(kcs)) > _MAX_BATCH
    ):
        raise ValueError("Invalid cognitive batch")
    needed = set()
    for event in events:
        if not isinstance(event, dict) or not {
            "kc_id",
            "event_id",
            "source_brain",
            "event_kind",
            "observed_at",
        } <= set(event):
            raise ValueError("Incomplete evidence")
        if set(event) - set(EVENT_FIELDS) - {"event_id", "reverses"} or "entry_id" in event:
            raise ValueError("Unrecognized or device-local event field")
        if (
            event.get("material_id")
            and allowed_material_ids is not None
            and event["material_id"] not in allowed_material_ids
        ):
            raise PermissionError("A material is outside this account's grant")
        if any(
            not isinstance(event[key], str) or not 1 <= len(event[key]) <= 128
            for key in ("kc_id", "event_id", "source_brain", "event_kind")
        ):
            raise ValueError("Invalid event identity")
        needed.add(event["kc_id"])
    if any(
        not isinstance(row, dict)
        or set(row) != {"kc_id", "display_name", "domain_tag"}
        or not all(isinstance(value, str) and len(value) <= 240 for value in row.values())
        for row in kcs
    ):
        raise ValueError("Invalid canonical concept catalog")
    if needed != {row["kc_id"] for row in kcs} or len(needed) != len(kcs):
        raise ValueError("The evidence batch needs its exact concept catalog")
    ensure_cognition_schema(conn)
    conn.execute("SAVEPOINT import_cognitive_delta")
    try:
        remap = {}
        for row in kcs:
            identity = row["kc_id"]
            remap[identity] = follow_kc(conn, user, workspace, identity) or resolve_or_mint_kc(
                conn,
                user_id=user,
                workspace_id=workspace,
                label=row["display_name"],
                domain_tag=row["domain_tag"],
                canonical_id=identity,
            )
        inserted = 0
        for event in events:
            exists = conn.execute(
                "SELECT 1 FROM cognitive_evidence_log WHERE event_id=?", (event["event_id"],)
            ).fetchone()
            append_cognitive_evidence(
                conn,
                user_id=user,
                workspace_id=workspace,
                event={**event, "kc_id": remap[event["kc_id"]]},
            )
            inserted += int(exists is None)
    except BaseException:
        conn.execute("ROLLBACK TO import_cognitive_delta")
        raise
    finally:
        conn.execute("RELEASE import_cognitive_delta")
    return {"accepted": len(events), "inserted": inserted}
