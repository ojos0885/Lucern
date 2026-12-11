"""Read reference tariffs without performing network I/O on the inference path."""

from decimal import Decimal, InvalidOperation
from functools import lru_cache
import json
from time import time

from deeptutor.runtime.home import get_runtime_data_root
from deeptutor.services.file_io import atomic_write_json


def _cache_path():
    return get_runtime_data_root() / "cache" / "models_dev_tariffs.json"


def _rate(value):
    if type(value) not in (float, int):
        return None
    try:
        number = Decimal(str(value))
        if not number.is_finite() or not 0 <= number <= 10**12:
            return None
        amount = format(number, "f")
        return [amount, amount]
    except InvalidOperation:
        return None


def write_reference_prices(raw, providers):
    tariffs = {}
    for provider, aliases in providers.items():
        for alias in aliases:
            models = (raw.get(alias) or {}).get("models", {})
            for model, info in models.items():
                cost = info.get("cost") if isinstance(info, dict) else None
                if not isinstance(cost, dict):
                    continue
                rates = {
                    category: _rate(cost.get(category))
                    for category in ("input", "output", "cache_read", "cache_write")
                }
                if rates["input"] is not None and rates["output"] is not None:
                    tariffs.setdefault(provider, {}).setdefault(model, rates)
    if tariffs:
        atomic_write_json(
            _cache_path(), {"observed_at": time(), "providers": tariffs, "currency": "USD"}
        )


@lru_cache(maxsize=2)
def _read(path, mtime):
    return json.loads(path.read_text(encoding="utf8"))


def reference_price(channel, model, stamp):
    path = _cache_path()
    try:
        data = _read(path, path.stat().st_mtime_ns)
        rates = data["providers"][channel][model]
        observed = data["observed_at"]
    except (KeyError, TypeError, ValueError, OSError):
        return None
    if stamp < observed:
        return None
    return {
        "schema_version": 1,
        "source": "models_dev_reference",
        "price_id": "models-dev-usd",
        "source_url": "https://models.dev",
        "observed_at": observed,
        "valid_from": observed,
        "expires_at": observed + 7 * 86400,
        "currency": "USD",
        "model": model,
        "channel": channel,
        "rates": rates,
        "range_reason": "stale_reference" if stamp >= observed + 7 * 86400 else "reference_price",
    }
