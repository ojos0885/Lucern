"""Apply one provider editor without migrating or replacing the catalog."""

from copy import deepcopy
from typing import Any

from deeptutor.core.errors import AccessError
from deeptutor.services.config.model_catalog import CatalogEdit, merge_provider_record


def _find(items: list[dict[str, Any]], item_id: str) -> dict[str, Any] | None:
    return next((item for item in items if item.get("id") == item_id), None)


def merge_provider_edit(
    current: dict[str, Any],
    service: str,
    profile: dict[str, Any],
    *,
    connection: dict[str, Any] | None = None,
    active_model_id: str | None = None,
    activate: bool = False,
    stored_draft: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Keep existing IDs, other providers, defaults, and extension fields.

    Masked keys resolve from the saved draft first, then live settings. Shared
    credentials are updated by their existing connection ID, never by vendor.
    """
    profile_id = profile.get("id")
    if not isinstance(profile_id, str) or not profile_id:
        raise ValueError("A provider ID is required.")
    # Freeze only the caller's fields and the two potential mask sources. The
    # router also uses this preview to advance a draft; it is never a write base.
    fields = deepcopy(profile)
    link = deepcopy(connection)
    was_saved = _find(current["services"][service]["profiles"], profile_id) is not None
    had_link = bool(link and _find(current.get("connections", []), link.get("id")))
    draft = stored_draft or {}
    draft_profiles = draft.get("services", {}).get(service, {}).get("profiles", [])
    draft_profile = deepcopy(_find(draft_profiles, profile_id))
    draft_link = (
        deepcopy(_find(draft.get("connections", []), link["id"]))
        if link and link.get("id")
        else None
    )

    def apply_to(result: dict[str, Any]) -> None:
        bucket = result["services"][service]
        profiles = bucket["profiles"]
        previous = _find(profiles, profile_id)
        if was_saved and previous is None:
            raise ValueError("The edited provider was removed.")
        updated = merge_provider_record(fields, previous, draft_profile, service_name=service)
        if previous is None:
            profiles.append(updated)
        else:
            profiles[profiles.index(previous)] = updated
        if link is not None:
            connection_id = link.get("id")
            if not connection_id or connection_id != updated.get("connection_id"):
                raise ValueError("The connection must belong to the provider being saved.")
            connections = result.setdefault("connections", [])
            prior_link = _find(connections, connection_id)
            if had_link and prior_link is None:
                raise ValueError("The edited connection was removed.")
            new_link = merge_provider_record(
                link, prior_link, draft_link, service_name=link.get("source_service") or service
            )
            if prior_link is None:
                connections.append(new_link)
            else:
                connections[connections.index(prior_link)] = new_link
        if activate:
            _activate(result, bucket, service, updated, active_model_id)

    preview = deepcopy(current)
    apply_to(preview)

    def commit(latest: dict[str, Any]) -> None:
        try:
            apply_to(latest)
        except ValueError as exc:
            raise AccessError(409, "Provider settings changed. Reload and retry.") from exc

    return CatalogEdit(preview, commit)


def _activate(
    result: dict[str, Any],
    bucket: dict[str, Any],
    service: str,
    profile: dict[str, Any],
    active_model_id: str | None,
) -> None:
    if service == "task":
        bucket["mode"] = "profiles"
    models = profile.get("models", [])
    if service != "search" and not any(
        item.get("id") == active_model_id and item.get("model") for item in models
    ):
        raise ValueError("Choose a model before making this provider active.")
    bucket["active_profile_id"] = profile["id"]
    if service != "search":
        bucket["active_model_id"] = active_model_id
    # Mirror primary LLM into services.task when task has no explicit active profile yet
    # so session titles, flashcards, and quick study helpers work out of the box.
    if service == "llm":
        task_bucket = result.get("services", {}).get("task")
        if isinstance(task_bucket, dict) and not task_bucket.get("active_profile_id"):
            task_bucket["mode"] = "follow_main"
            task_bucket["active_profile_id"] = None
            task_bucket["active_model_id"] = None
