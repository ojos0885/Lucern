"""Reserve one hosted-relay request in the current account's durable usage ledger."""

from contextlib import closing
from contextvars import ContextVar
import hmac
import os
import sqlite3

from deeptutor.services.llm.usage_ledger import ledger_path


class TrialQuotaExceeded(PermissionError):
    pass


_reserved = ContextVar("hosted_trial_request_reserved", default=False)


def reserve_trial_request(config) -> bool:
    trial_profile = "lucern-hosted-trial"
    key = str(getattr(config, "api_key", "") or "")
    operator_key = os.environ.get("LUCERN_TRIAL_RELAY_KEY", "").strip()
    selected = trial_profile in {
        getattr(config, "profile_id", None),
        getattr(config, "linked_provider_id", None),
    }
    if not selected and not (
        key and operator_key and hmac.compare_digest(key.encode(), operator_key.encode())
    ):
        return False
    from .zero_key_onboarding import get_hosted_trial_config

    relay = get_hosted_trial_config()
    if relay is None:
        raise TrialQuotaExceeded("Hosted trial is unavailable.")
    if (
        not hmac.compare_digest(key.encode(), relay["api_key"].encode())
        or str(getattr(config, "base_url", "")).rstrip("/") != relay["base_url"]
    ):
        raise TrialQuotaExceeded("Hosted trial configuration has changed.")

    path = ledger_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(path, timeout=5)) as conn, conn:
        conn.execute("BEGIN IMMEDIATE")
        conn.execute(
            "CREATE TABLE IF NOT EXISTS hosted_trial_usage (id INTEGER PRIMARY KEY CHECK (id=1), attempts INTEGER NOT NULL)"
        )
        conn.execute("INSERT OR IGNORE INTO hosted_trial_usage VALUES (1,0)")
        if not conn.execute(
            "UPDATE hosted_trial_usage SET attempts=attempts+1 WHERE id=1 AND attempts < ?",
            (relay["quota_limit"],),
        ).rowcount:
            raise TrialQuotaExceeded("This account has used its hosted trial allowance.")
    return True


async def invoke_with_trial_quota(config, invoke, *args, **kwargs):
    if _reserved.get() or not reserve_trial_request(config):
        return await invoke(*args, **kwargs)
    marker = _reserved.set(True)
    try:
        return await invoke(*args, **kwargs)
    finally:
        _reserved.reset(marker)
