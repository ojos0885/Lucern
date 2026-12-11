"""A bounded historical view of the existing ledger, never a second call ledger."""

from contextlib import closing
import json
import sqlite3

from deeptutor.services.llm.usage_ledger import ledger_path


def reference_identity(ref: dict) -> str:
    if ref.get("connection_id"):
        return "connection:" + ref["connection_id"]
    return str(ref.get("service")) + ":" + str(ref.get("profile_id"))


def model_selectors(catalog: dict, identity: str) -> dict:
    selectors = {}
    for service, config in catalog.get("services", {}).items():
        for profile in config.get("profiles", []):
            for model in profile.get("models", []):
                ref = model.get("provider_ref") or profile.get("provider_ref") or (
                    {"connection_id": profile["connection_id"]} if profile.get("connection_id") else
                    {"service": service, "profile_id": profile.get("id")})
                if reference_identity(ref) == identity:
                    selectors[(service, profile.get("id"), model.get("id"))] = model.get("model")
    return selectors


def recent_call(catalog: dict, identity: str, now: float) -> dict:
    result = {"state": "no_history", "record": None, "days": 90, "row_limit": 500,
              "truncated": False, "credential_identity_recorded": False}
    selectors = model_selectors(catalog, identity)
    path = ledger_path()
    if not selectors or not path.exists():
        return result
    try:
        with closing(sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True, timeout=2)) as conn:
            tables = {row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            if "llm_calls" not in tables:
                return result
            rows = list(conn.execute("SELECT started_at, usage_json FROM llm_calls WHERE started_at>=? AND started_at<=? ORDER BY started_at DESC,call_id DESC LIMIT 501", (now - 90 * 86400, now)))
            pending = []
            if "llm_call_starts" in tables:
                pending = list(conn.execute("SELECT s.started_at,s.metadata_json FROM llm_call_starts AS s LEFT JOIN llm_calls AS c ON c.call_id=s.call_id WHERE c.call_id IS NULL AND s.started_at>=? AND s.started_at<=? ORDER BY s.started_at DESC,s.call_id DESC LIMIT 501", (now - 90 * 86400, now)))
        records = sorted([(stamp, raw, False) for stamp, raw in rows] +
                         [(stamp, raw, True) for stamp, raw in pending],
                         key=lambda row: row[0], reverse=True)
        result["truncated"] = len(records) > 500
        candidates = []
        for stamp, raw, unfinished in records[:500]:
            call = json.loads(raw)
            selector = (call.get("service_name"), call.get("profile_id"), call.get("model_id"))
            if selector not in selectors or call.get("requested_model") != selectors[selector]:
                continue
            status = "unconfirmed" if unfinished else call.get("status", "unknown")
            if status not in {"completed", "failed", "interrupted", "unconfirmed"}:
                status = "unknown"
            candidates.append({"observed_at": stamp, "status": status, "model": selectors[selector]})
        if candidates:
            result.update(state="observed", record=max(candidates, key=lambda row: row["observed_at"]))
    except (OSError, sqlite3.Error, ValueError, TypeError, AttributeError):
        result.update(state="unavailable", record=None)
    return result
