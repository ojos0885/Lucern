"""Resolve usable owner-bound models from the current account catalog.

Legacy subscription profiles stay on disk for migration. Their retired
bindings are excluded from selections and grants.
"""

from __future__ import annotations

from typing import Any

from deeptutor.services.config.model_catalog import ModelCatalogService

from .paths import get_owner_path_service


def owner_catalog_service() -> ModelCatalogService:
    """Model catalog of the account that owns the current scope.

    For an administrator — and for any scope with no request context, i.e.
    CLI runs and background jobs — this is the shared deployment catalog, so
    administrator behaviour is exactly what it was. For an ordinary user it
    is their own file; for a partner, its owner's.
    """
    return ModelCatalogService.get_instance(
        get_owner_path_service().get_settings_file("model_catalog")
    )


def _personal_catalog_profiles() -> list[dict[str, Any]]:
    """Owner-bound LLM profiles from the owner's own catalog.

    Empty for an administrator: their owner-bound profiles already live in
    the shared catalog they manage, and overlaying them would duplicate
    every model in their own option list.
    """
    from .context import get_current_user_or_none
    from .model_access import is_owner_bound

    user = get_current_user_or_none()
    if user is None or user.is_admin:
        return []
    service = owner_catalog_service()
    # Checked rather than loaded blind: ``load()`` writes a default catalog
    # when the file is absent, and a user who never touched Codex should not
    # get a settings file created on every options request.
    if not service.path.exists():
        return []
    catalog = service.load()
    profiles = catalog.get("services", {}).get("llm", {}).get("profiles", []) or []
    from deeptutor.services.provider_registry import retired_model_binding

    return [
        profile
        for profile in profiles
        if isinstance(profile, dict)
        and is_owner_bound(profile)
        and not retired_model_binding(profile.get("binding"))
    ]


def personal_llm_rows() -> list[dict[str, Any]]:
    """Redacted rows for the current owner’s available models."""
    rows: list[dict[str, Any]] = []
    for profile in _personal_catalog_profiles():
        profile_id = str(profile.get("id") or "")
        for model in profile.get("models", []) or []:
            if not isinstance(model, dict):
                continue
            model_id = str(model.get("id") or "")
            if not model_id:
                continue
            rows.append(
                {
                    "profile_id": profile_id,
                    "model_id": model_id,
                    "name": model.get("name") or model_id,
                    "model": model.get("model") or "",
                    "provider": profile.get("binding") or "",
                    "reasoning_effort": model.get("reasoning_effort"),
                    "supported_reasoning_efforts": model.get("codex_supported_reasoning_levels"),
                    **{
                        f"declared_{key}": value
                        for key, value in (model.get("capabilities") or {}).items()
                        if key in {"reasoning", "vision"} and type(value) is bool
                    },
                    "source": "personal",
                    "available": True,
                }
            )
    return rows


def merge_personal_llm_profiles(catalog: dict[str, Any]) -> dict[str, Any]:
    """``catalog`` plus the current owner's personal LLM profiles.

    Used on the resolution path so a personal selection resolves to a real
    profile: the runtime otherwise looks the selection up in the shared
    catalog, where a per-user profile deliberately does not exist. Returns
    the input untouched when there is nothing to add, and never mutates it.

    A personal profile *replaces* a shared one of the same id rather than
    being skipped. Managed profile ids are per-provider constants, so an
    administrator who also signed in to Codex holds a profile under the same
    id — and that one lists the administrator's models, which the user's plan
    may not include. The owner's own profile is the authority inside their
    own scope; the token is resolved per owner regardless.
    """
    personal = _personal_catalog_profiles()
    if not personal:
        return catalog
    personal_ids = {str(profile.get("id") or "") for profile in personal}
    merged = dict(catalog)
    services = dict(merged.get("services") or {})
    llm = dict(services.get("llm") or {})
    shared = [
        profile
        for profile in llm.get("profiles") or []
        if not (isinstance(profile, dict) and str(profile.get("id") or "") in personal_ids)
    ]
    llm["profiles"] = shared + personal
    services["llm"] = llm
    merged["services"] = services
    return merged


__all__ = [
    "merge_personal_llm_profiles",
    "owner_catalog_service",
    "personal_llm_rows",
]
