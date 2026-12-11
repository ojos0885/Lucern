"""Record media attempts against the same owner, operation and budget as chat."""

from contextlib import contextmanager, suppress
from pathlib import Path
import re
import stat
from time import time
from uuid import uuid4

from deeptutor.services.llm.attribution import current_call_attribution, safe_identifier
from deeptutor.services.llm.billing_identity import transport_identity
from deeptutor.services.llm.billing_prices import begin_billing, settle_billing
from deeptutor.services.llm.usage_ledger import ledger_path, record_call, record_call_started
from deeptutor.services.settings.billing_policy import read_policy

_UNITS = {"characters", "bytes", "images", "videos", "documents", "items"}
_TIERS = {"embedding": "M_EMBED", "rerank": "M_RERANK", "ocr": "T4_VISION"}


def safe_media_usage(value):
    if not isinstance(value, dict) or value.get("unit") not in _UNITS:
        return None
    n = value.get("quantity")
    if type(n) is int and 0 <= n <= 2**53 - 1:
        return {"quantity": n, "unit": value["unit"]}
    return None


@contextmanager
def media_attempt(modality, config, quantity, unit):
    """Non-token media use stays unpriced until a matching unit price is available."""
    from deeptutor.services.llm.metrics import current_usage

    facts = safe_media_usage({"quantity": quantity, "unit": unit})
    if facts is None:
        raise ValueError("Invalid media usage quantity")
    path = ledger_path()
    stamp = time()
    context = current_call_attribution()
    model = safe_identifier(getattr(config, "model", "")) or "unclassified"
    provider = (
        safe_identifier(getattr(config, "provider_name", "") or getattr(config, "binding", ""))
        or "unclassified"
    )
    billing = begin_billing(transport_identity(config), model, stamp)
    if (billing.get("identity") or {}).get("channel") != "local" and modality != "embedding":
        billing.update(price=None, reason="media_unit_price_unknown")
    call = {
        **context,
        "call_id": uuid4().hex,
        "modality": modality,
        "tier": _TIERS.get(modality, "M_MEDIA"),
        "task_kind": context.get("task_kind") or modality,
        "model": model,
        "provider": provider,
        "billing": billing,
        "media_usage": facts,
    }
    collector = current_usage.get()
    location = dict(
        started_at=stamp,
        session_id=getattr(collector, "session_id", "") or "",
        turn_id=getattr(collector, "turn_id", "") or "",
        source=modality,
    )
    # A text embedding's input bytes bound its token count. Other modalities
    # retain their native units and are never treated as language tokens.
    forecast = quantity if modality == "embedding" and unit == "bytes" else 0
    record_call_started(
        path, {**call, "_budget": (read_policy().get("budget"), forecast, 0)}, **location
    )
    usage = {}
    try:
        yield usage
    except BaseException:
        call["status"] = "interrupted"
        raise
    else:
        call["status"] = "completed"
    finally:
        tokens = usage.get("total_tokens")
        reported = type(tokens) is int and tokens >= 0
        call.update(
            estimated=not reported,
            finished_at=time(),
            total_tokens=tokens if reported else None,
            prompt_tokens=tokens if reported else 0,
            completion_tokens=0,
        )
        call["billing"] = settle_billing(billing, call, not reported)
        record_call(path, call, **location)


def _cache_entries(directory):
    """Count only local audio files and the application's immediate workspace folders."""
    for item in directory.iterdir():
        with suppress(FileNotFoundError):
            info = item.lstat()
            if getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT:
                continue
            if stat.S_ISREG(info.st_mode) and item.suffix in {".mp3", ".wav"}:
                yield info.st_mtime, info.st_size, item
            elif (
                stat.S_ISDIR(info.st_mode)
                and directory.name == "audio_brief_cache"
                and re.fullmatch(r"[a-f0-9]{24}", item.name)
            ):
                yield from _cache_entries(item)


def audio_cache_prune(directory, *, max_bytes=500 * 1024 * 1024, max_age=7 * 86400, now=None):
    now = time() if now is None else now
    root = (
        directory.parent
        if directory.parent.name == "audio_brief_cache"
        and re.fullmatch(r"[a-f0-9]{24}", directory.name)
        else directory
    )
    entries = list(_cache_entries(root))
    total = sum(size for _, size, _ in entries)
    for modified, size, f in sorted(entries):
        if modified + max_age >= now and total <= max_bytes:
            break
        with suppress(FileNotFoundError, PermissionError):
            f.unlink()
            total -= size


def publish_audio(path, data):
    import os
    import tempfile

    if len(data) > 500 * 1024 * 1024:
        raise ValueError("Audio exceeds the per-account cache limit")
    fd, temporary = tempfile.mkstemp(dir=path.parent, suffix=".tmp")
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, path)
        audio_cache_prune(path.parent)
    finally:
        Path(temporary).unlink(missing_ok=True)
