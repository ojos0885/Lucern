"""Provider funds/status views, keyed by saved source identity and credential revision."""

from __future__ import annotations

from copy import deepcopy
import hashlib
import json
import time
from uuid import uuid4

from deeptutor.services.config.model_catalog import get_model_catalog_service
from deeptutor.services.config.provider_links import provider_source
from . import provider_funds_adapters as adapters
from .provider_funds_store import FundsConflict, entry_for, read_store, store_path, update_store
from .provider_funds_usage import recent_call, reference_identity


def load_source(ref: dict) -> tuple[dict, dict, str, str, dict]:
    catalog = get_model_catalog_service().load()
    source, _ = provider_source(catalog, ref)
    identity = reference_identity(ref)
    # The opaque revision prevents old observations or in-flight replies from
    # being assigned to a replacement key, endpoint or connection definition.
    identity_fields = {k: source.get(k) for k in ("provider", "binding", "base_url", "api_key", "api_version", "extra_headers", "api_format", "proxy", "service_overrides", "app_id")}
    revision = hashlib.sha256(json.dumps(identity_fields, sort_keys=True, ensure_ascii=False).encode()).hexdigest()
    return catalog, source, identity, revision, adapters.descriptor(source)


def assert_revision(ref: dict, expected: str) -> tuple:
    resolved = load_source(ref)
    if resolved[3] != expected:
        raise FundsConflict("provider_changed")
    return resolved


def confirmed_view(ref: dict, revision: str) -> dict:
    result = view(ref)
    if result["connection_revision"] != revision:
        raise FundsConflict("provider_changed")
    return result


def view(ref: dict) -> dict:
    now = time.time()
    catalog, source, identity, revision, spec = load_source(ref)
    stored = read_store(store_path())
    previous = stored["entries"].get(identity)
    entry = deepcopy(entry_for(stored, identity, revision))
    attempt, official = entry.get("attempt"), entry.get("official")
    if attempt and attempt.get("status") == "checking" and now - attempt["checked_at"] > 30:
        attempt = {**attempt, "status": "unknown", "connection": "unknown", "authentication": "unknown"}
    if official:
        official["stale"] = now >= official["expires_at"] or not attempt or attempt.get("status") != "ok"
    manual = {}
    for kind in ("snapshot", "budget"):
        record = entry.get(kind)
        if record:
            manual[kind] = {**record, "stale": now >= record["expires_at"]}
        else:
            manual[kind] = None
    return {"schema_version": 1, "provider_id": identity, "connection_revision": revision,
            "version": entry["version"], "observed_at": now,
            "configuration_changed": bool(previous and previous.get("revision") != revision),
            "support": {k: v for k, v in spec.items() if k != "query_url"},
            "attempt": attempt, "official": official, **manual,
            "retry_at": (attempt["checked_at"] + 60) if attempt else None,
            "recent_call": recent_call(catalog, identity, now)}


async def refresh(ref: dict, expected_revision: str) -> dict:
    _, source, identity, revision, spec = assert_revision(ref, expected_revision)
    if not spec["query_supported"]:
        return confirmed_view(ref, revision)
    path = store_path()
    now, claim = time.time(), uuid4().hex
    claimed = False

    def claim_attempt(value):
        nonlocal claimed
        assert_revision(ref, expected_revision)
        entry = entry_for(value, identity, revision)
        last = entry.get("attempt")
        if last and now < last["checked_at"] + 60:
            return
        entry["attempt"] = {"claim": claim, "checked_at": now, "status": "checking", "connection": "unknown", "authentication": "unknown"}
        entry["version"] += 1
        value["entries"][identity] = entry
        claimed = True

    update_store(path, claim_attempt)
    if not claimed:
        return confirmed_view(ref, revision)
    result = await adapters.query_official(source, spec)
    finished = time.time()

    def finish(value):
        assert_revision(ref, expected_revision)
        entry = entry_for(value, identity, revision)
        if not entry.get("attempt") or entry["attempt"].get("claim") != claim:
            raise FundsConflict("observation_replaced")
        entry["attempt"] = {"checked_at": now, "completed_at": finished, **{k: v for k, v in result.items() if k not in {"amounts", "provider_available", "free_model_daily_requests"}}}
        if result["status"] == "ok":
            entry["official"] = {"observed_at": finished, "expires_at": finished + adapters.OBSERVATION_TTL_SECONDS,
                                 "amounts": result["amounts"], "provider_available": result["provider_available"], "source": "official_api"}
            daily = adapters.free_request_snapshot(result.get("free_model_daily_requests"), now, finished)
            if daily is not None:
                entry["official"]["free_model_daily_requests"] = daily
        entry["version"] += 1
        value["entries"][identity] = entry

    update_store(path, finish)
    return confirmed_view(ref, revision)


def save_manual(ref: dict, expected_revision: str, expected_version: int, kind: str,
                record: dict | None, request_id: str) -> dict:
    _, _, identity, revision, _ = assert_revision(ref, expected_revision)
    now = time.time()
    if record is not None:
        record = {**record, "amount": adapters.amount(record["amount"], manual=True)}
        if record["observed_at"] > now + 60 or record["observed_at"] < 946684800 or record["expires_at"] <= record["observed_at"] or record["expires_at"] > now + 5 * 366 * 86400:
            raise ValueError("invalid_record_time")
        record["source"] = "manual_snapshot" if kind == "snapshot" else "personal_budget"
    signature = hashlib.sha256(json.dumps({"kind": kind, "record": record}, sort_keys=True).encode()).hexdigest()

    def mutate(value):
        assert_revision(ref, expected_revision)
        entry = entry_for(value, identity, revision)
        for receipt in entry.get("receipts", []):
            if receipt["request_id"] == request_id:
                if receipt["signature"] != signature:
                    raise FundsConflict("request_changed")
                return
        if entry["version"] != expected_version:
            raise FundsConflict("funds_changed")
        entry[kind] = {**record, "saved_at": now} if record else None
        entry["version"] += 1
        entry["receipts"] = [*entry.get("receipts", [])[-19:], {"request_id": request_id, "signature": signature}]
        value["entries"][identity] = entry

    update_store(store_path(), mutate)
    result = confirmed_view(ref, revision)
    current = result[kind]
    if (record is None and current is not None) or (record is not None and (current is None or any(current.get(k) != v for k, v in record.items()))):
        raise FundsConflict("record_changed_after_save")
    return result
