"""Task-local, allowlisted LLM attribution. Never retain prompts or configuration secrets."""

from __future__ import annotations

from collections.abc import Iterator, Mapping
from contextlib import contextmanager
from contextvars import ContextVar, Token
from copy import deepcopy
import re
from typing import Any

CONTEXT_FIELDS = frozenset(
    {
        "operation_id",
        "task_kind",
        "profile_id",
        "model_id",
        "service_name",
        "selection_origin",
        "fallback_reason",
        "prompt_version",
        "source_reference",
        "requested_model",
        "billing_identity",
        "tier",
        "modality",
    }
)
ATTRIBUTION_FIELDS = CONTEXT_FIELDS | {"requested_model", "reported_model", "selected_model"}
SELECTION_FIELDS = frozenset(
    {"profile_id", "model_id", "service_name", "selection_origin", "fallback_reason"}
)
SELECTION_ORIGINS = frozenset(
    {
        "explicit_selection",
        "active_default",
        "explicit_config",
        "explicit_override",
        "task_override",
        "task_default",
        "task_inherit",
        "task_fallback",
        "model_router",
    }
)
FALLBACK_REASONS = frozenset(
    {
        "task_catalog_unavailable",
        "task_selection_unavailable",
        "task_activation_failed",
        "task_override_invalid",
        "free_model_failover",
        "provider_cooldown",
        "budget_downgrade",
        "provider_retry",
    }
)
_IDENTIFIER = re.compile(r"[\w.-][\w./:@+~-]{0,255}\Z")
_current: ContextVar[dict[str, Any] | None] = ContextVar("llm_call_attribution", default=None)


def safe_identifier(value: Any) -> str | None:
    """Accept bounded identifiers, never URLs, paths, free text, or token-like secrets."""
    if not isinstance(value, str):
        return None
    value = value.strip()
    if not _IDENTIFIER.fullmatch(value) or "://" in value or re.match(r"^[A-Za-z]:[/\\]", value):
        return None
    if value.casefold().startswith(("sk-", "pk-", "bearer:", "bearer-")):
        return None
    return value


def sanitize_source_reference(value: Any) -> dict[str, Any] | None:
    if not isinstance(value, Mapping):
        return None
    result: dict[str, Any] = {}
    for key in ("material_id", "workspace_id", "mastery_path_id", "knowledge_point_id"):
        if identifier := safe_identifier(value.get(key)):
            result[key] = identifier
    for key in ("locator", "revision"):
        number = value.get(key)
        if type(number) is int and 0 <= number <= 2**63 - 1:
            result[key] = number
    entry_id = value.get("entry_id")
    if type(entry_id) is int and 1 <= entry_id <= 2**63 - 1:
        result["entry_id"] = entry_id
    hint_level = value.get("hint_level")
    if type(hint_level) is int and hint_level in (1, 2, 3):
        result["hint_level"] = hint_level
    return result or None


def sanitize_attribution(value: Mapping[str, Any]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key in ATTRIBUTION_FIELDS & value.keys():
        item = value[key]
        if key == "billing_identity":
            from .billing_identity import safe_identity
            result[key] = safe_identity(item)
        elif key == "source_reference":
            result[key] = sanitize_source_reference(item)
        elif key == "selection_origin":
            result[key] = item if isinstance(item, str) and item in SELECTION_ORIGINS else None
        elif key == "fallback_reason":
            result[key] = item if isinstance(item, str) and item in FALLBACK_REASONS else None
        else:
            result[key] = safe_identifier(item)
    return result


def current_call_attribution() -> dict[str, Any]:
    return deepcopy(_current.get() or {})


def set_call_attribution(**fields: Any) -> Token:
    merged = current_call_attribution()
    merged.update({key: value for key, value in fields.items() if key in CONTEXT_FIELDS})
    return _current.set(sanitize_attribution(merged))


def reset_call_attribution(token: Token) -> None:
    _current.reset(token)


@contextmanager
def call_attribution_scope(**fields: Any) -> Iterator[dict[str, Any]]:
    token = set_call_attribution(**fields)
    try:
        yield current_call_attribution()
    finally:
        reset_call_attribution(token)


def attribution_for_config(config: Any) -> dict[str, Any]:
    """Use the resolved config's identity, never reverse-match a model display name."""
    values = {key: getattr(config, key, None) for key in SELECTION_FIELDS}
    values["requested_model"] = getattr(config, "model", None)
    from .billing_identity import transport_identity
    values["billing_identity"] = transport_identity(config)
    values["selection_origin"] = values["selection_origin"] or "explicit_config"
    current = current_call_attribution()
    if (
        current.get("selection_origin") == "model_router"
        and current.get("requested_model") == values["requested_model"]
        and current.get("profile_id") == values.get("profile_id")
        and current.get("model_id") == values.get("model_id")
    ):
        values.update(
            selection_origin="model_router", fallback_reason=current.get("fallback_reason")
        )
    if values["selection_origin"] in {"explicit_selection", "active_default"}:
        if current.get("selection_origin") in {"task_inherit", "task_fallback"}:
            values["selection_origin"] = current["selection_origin"]
            values["fallback_reason"] = current.get("fallback_reason")
    return sanitize_attribution(values)


def reported_model(value: Any) -> str | None:
    """Read provider-reported metadata; normalized responses explicitly distinguish it."""
    if isinstance(value, Mapping):
        return safe_identifier(
            value.get("reported_model") if "reported_model" in value else value.get("model")
        )
    if hasattr(value, "reported_model"):
        return safe_identifier(value.reported_model)
    return safe_identifier(getattr(value, "model", None))
