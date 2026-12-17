from __future__ import annotations

from collections.abc import Callable
from copy import deepcopy
import json
from pathlib import Path
import stat
import threading
from typing import Any
from uuid import uuid4

from deeptutor.core.errors import AccessError
from deeptutor.services.path_service import get_path_service
from deeptutor.services.provider_registry import (
    api_format_for_provider,
    api_format_from_legacy,
    find_by_name,
    wire_api_for_provider,
    wire_api_from_api_format,
)
from deeptutor.utils.secret_files import checked_private_path, write_private_text
from deeptutor.utils.secrets_vault import VaultIntegrityError
from deeptutor.utils.vault_fields import (
    CredentialTree,
    CredentialWrite,
    credential_file_lock,
    opaque,
)

from .embedding_endpoint import (
    is_gemini_native_embedding_endpoint,
    normalize_embedding_endpoint_for_display,
)

# Fallback only — frozen at admin scope at import time. Production code should
# enter through ``get_model_catalog_service()`` so the path is resolved from the
# current user's PathService on every call.
CATALOG_PATH = get_path_service().get_settings_file("model_catalog")

# A fixed placeholder is returned to settings clients instead of provider
# credentials. It is also accepted on write as "keep the stored value", so a
# load/edit/save round trip never sends a real secret to the browser.
CATALOG_SECRET_MASK = "***"
_SECRET_FIELD_HINTS = ("api_key", "apikey", "token", "secret", "password")


def _is_secret_field(name: str) -> bool:
    normalized = name.lower()
    return any(hint in normalized for hint in _SECRET_FIELD_HINTS) or normalized in {
        "webhook_url",
        "send_key",
    }


def private_catalog_field(path: tuple[str, ...], value: str) -> bool:
    if any(
        (key == "extra_headers" or _is_secret_field(key)) for key in path if not key.startswith("[")
    ):
        return True
    # Staff can add provider-specific names to drafts. A URL with embedded userinfo
    # is a credential regardless of its property name.
    return bool(
        isinstance(value, str)
        and "://" in value
        and "@" in value.partition("://")[2].split("/")[0].split("?")[0].split("#")[0]
    )


def transform_stored_credentials(
    catalog: dict[str, Any], transform: Callable[[str], str]
) -> dict[str, Any]:
    """Transform credential strings including nested header maps without changing catalog shape."""

    def walk(value: Any, private: bool = False) -> Any:
        if isinstance(value, dict):
            return {
                key: walk(item, private or key == "extra_headers" or _is_secret_field(key))
                for key, item in value.items()
            }
        if isinstance(value, list):
            return [walk(item, private) for item in value]
        return (
            transform(value)
            if isinstance(value, str)
            and value
            and (private or private_catalog_field((), value) or opaque(value))
            else value
        )

    return walk(catalog)


def redact_catalog_secrets(catalog: dict[str, Any]) -> dict[str, Any]:
    """Return an API-safe catalog without mutating stored configuration."""

    return transform_stored_credentials(catalog, lambda value: CATALOG_SECRET_MASK)


def _has_secret_value(value: Any) -> bool:
    if isinstance(value, str):
        return bool(value)
    if isinstance(value, list):
        return any(_has_secret_value(item) for item in value)
    if isinstance(value, dict):
        return any(_has_secret_value(item) for item in value.values())
    return bool(value)


def _restore_secret_value(
    proposed: Any, current: Any, *, preserve_empty_mask: bool = False
) -> Any:
    if proposed == CATALOG_SECRET_MASK:
        if preserve_empty_mask and not _has_secret_value(current):
            return CATALOG_SECRET_MASK
        return deepcopy(current)
    if isinstance(proposed, dict) and isinstance(current, dict):
        return {
            key: _restore_secret_value(
                value, current.get(key), preserve_empty_mask=preserve_empty_mask
            )
            for key, value in proposed.items()
        }
    if isinstance(proposed, list) and isinstance(current, list):
        return [
            _restore_secret_value(
                value,
                current[index] if index < len(current) else None,
                preserve_empty_mask=preserve_empty_mask,
            )
            for index, value in enumerate(proposed)
        ]
    return proposed


class CatalogCredentialOriginError(AccessError, ValueError):
    """A masked credential was requested for another provider origin."""

    def __init__(self, message: str):
        super().__init__(400, message)


def require_credential_origin(proposed: str, saved: str) -> None:
    from deeptutor.utils.pinned_http import origin

    try:
        if origin(proposed) == origin(saved):
            return
    except (ValueError, TypeError):
        pass
    raise CatalogCredentialOriginError("Enter credentials for the new provider origin.")


def _provider_binding(record: dict[str, Any] | None) -> str:
    if not isinstance(record, dict):
        return ""
    return str(record.get("binding") or record.get("provider") or "").strip().lower()


def effective_provider_origin_url(
    record: dict[str, Any] | None, service_name: str | None = None
) -> str:
    """Resolve explicit base_url or the server-side vendor default URL for a known provider."""
    if not isinstance(record, dict):
        return ""
    raw = str(record.get("base_url") or "").strip()
    if raw:
        return raw
    from .provider_links import _source_default_url

    service = service_name or str(record.get("source_service") or "").strip() or "llm"
    url = _source_default_url(record, service)
    if not url and service not in {"llm", "task", "search"}:
        url = _source_default_url(record, "llm")
    return str(url or "").strip()


def _proposed_record_for_origin(
    proposed: dict[str, Any], current: dict[str, Any]
) -> dict[str, Any]:
    merged = dict(proposed)
    if not _provider_binding(merged):
        if current.get("binding"):
            merged["binding"] = current["binding"]
        if current.get("provider"):
            merged["provider"] = current["provider"]
    if "source_service" not in merged and current.get("source_service"):
        merged["source_service"] = current["source_service"]
    if "api_format" not in merged and current.get("api_format") is not None:
        merged["api_format"] = current["api_format"]
    if "wire_api" not in merged and current.get("wire_api") is not None:
        merged["wire_api"] = current["wire_api"]
    if "base_url" not in merged:
        merged["base_url"] = current.get("base_url", "")
    return merged


def _contains_mask(value: Any) -> bool:
    if isinstance(value, dict):
        return any(_contains_mask(item) for item in value.values())
    if isinstance(value, list):
        return any(_contains_mask(item) for item in value)
    return value == CATALOG_SECRET_MASK


def _restore_profile_secrets(
    proposed: dict[str, Any],
    current: dict[str, Any],
    *,
    service_name: str | None = None,
    preserve_empty_mask: bool = False,
) -> None:
    for key, value in list(proposed.items()):
        if value == CATALOG_SECRET_MASK and private_catalog_field((), current.get(key)):
            proposed[key] = deepcopy(current[key])
    if any(
        _contains_mask(value) and _has_secret_value(current.get(key))
        for key, value in proposed.items()
        if key == "extra_headers" or _is_secret_field(key)
    ):
        proposed_for_origin = _proposed_record_for_origin(proposed, current)
        previous_url = effective_provider_origin_url(current, service_name)
        proposed_url = effective_provider_origin_url(proposed_for_origin, service_name)
        if proposed_url or previous_url:
            if proposed_url != previous_url:
                require_credential_origin(proposed_url, previous_url)
        elif _provider_binding(proposed_for_origin) != _provider_binding(current):
            raise CatalogCredentialOriginError("Enter credentials for the new provider binding.")
    for key, value in list(proposed.items()):
        if key == "extra_headers" or _is_secret_field(key):
            proposed[key] = _restore_secret_value(
                value, current.get(key), preserve_empty_mask=preserve_empty_mask
            )


def merge_provider_record(
    patch: dict[str, Any],
    current: dict[str, Any] | None,
    draft: dict[str, Any] | None,
    *,
    service_name: str,
) -> dict[str, Any]:
    """Overlay explicit fields, resolving masks only within the same credential owner."""
    merged = {**(current or {}), **deepcopy(patch)}

    def same_owner(source: dict[str, Any]) -> bool:
        return (
            source.get("id") == merged["id"]
            and (source.get("connection_id") or "") == (merged.get("connection_id") or "")
            and _provider_binding(source) == _provider_binding(merged)
            and (source.get("source_service") or "") == (merged.get("source_service") or "")
        )

    if current and not same_owner(current):
        # The new connection supplies its own credentials during normalization.
        # Never carry the previous connection's mirrored copy across a relink.
        for key in ("base_url", "api_version", "app_id", "llm_network"):
            if key not in patch:
                merged.pop(key, None)
        for key, value in current.items():
            if private_catalog_field((key,), value) and (
                key not in patch or (merged.get("connection_id") and _contains_mask(patch[key]))
            ):
                merged.pop(key, None)

    # Only explicit masks can promote a draft credential. Omitted fields keep
    # their live values, subject to the same origin check as an explicit mask.
    if draft and same_owner(draft):
        _restore_profile_secrets(
            merged, draft, service_name=service_name, preserve_empty_mask=True
        )
    if current and same_owner(current):
        for key, value in current.items():
            if key not in patch and (key == "extra_headers" or _is_secret_field(key)):
                merged[key] = redact_catalog_secrets({key: value})[key]
        _restore_profile_secrets(merged, current, service_name=service_name)
    if any(
        _contains_mask(value)
        for key, value in merged.items()
        if key == "extra_headers" or _is_secret_field(key)
    ):
        raise CatalogCredentialOriginError("Enter credentials for the new provider or connection.")
    return merged


def restore_catalog_secrets(
    proposed_catalog: dict[str, Any],
    current_catalog: dict[str, Any],
    *,
    preserve_empty_mask: bool = False,
) -> dict[str, Any]:
    """Replace secret placeholders with stored values from the same profile."""

    restored = deepcopy(proposed_catalog)
    current_connections = {
        connection.get("id"): connection
        for connection in current_catalog.get("connections", []) or []
        if isinstance(connection, dict) and connection.get("id")
    }
    for connection in restored.get("connections", []) or []:
        if not isinstance(connection, dict):
            continue
        current_connection = current_connections.get(connection.get("id"))
        if current_connection is not None:
            conn_service = (
                str(
                    current_connection.get("source_service")
                    or connection.get("source_service")
                    or connection.get("service")
                    or ""
                ).strip()
                or None
            )
            _restore_profile_secrets(
                connection,
                current_connection,
                service_name=conn_service,
                preserve_empty_mask=preserve_empty_mask,
            )
    current_services = current_catalog.get("services", {})
    for service_name, proposed_service in restored.get("services", {}).items():
        if not isinstance(proposed_service, dict):
            continue
        current_service = current_services.get(service_name, {})
        current_profiles = {
            profile.get("id"): profile
            for profile in current_service.get("profiles", [])
            if isinstance(profile, dict) and profile.get("id")
        }
        for profile in proposed_service.get("profiles", []):
            if not isinstance(profile, dict):
                continue
            current_profile = current_profiles.get(profile.get("id"))
            if current_profile is not None:
                _restore_profile_secrets(
                    profile,
                    current_profile,
                    service_name=service_name,
                    preserve_empty_mask=preserve_empty_mask,
                )
    return restored


def guard_stored_origins(proposed, previous, scope):
    """Keep unavailable credentials bound to their stored provider while editing public fields."""
    from deeptutor.utils.secrets_vault import get_vault

    def retaining(new, old):
        if isinstance(old, dict):
            values = new if isinstance(new, dict) else {}
            return any(retaining(values.get(k), v) for k, v in old.items())
        if isinstance(old, list):
            values = new if isinstance(new, list) else []
            return any(
                retaining(values[i] if i < len(values) else None, v) for i, v in enumerate(old)
            )
        return bool(old and (new is None or new == "" or new == CATALOG_SECRET_MASK))

    def check(new_rows, old_rows, service_name: str | None = None):
        by_id = {p.get("id"): p for p in old_rows if isinstance(p, dict) and p.get("id")}
        for item in new_rows:
            if not isinstance(item, dict):
                continue
            old = by_id.get(item.get("id"))
            if not old or not any(
                retaining(item.get(k), v)
                for k, v in old.items()
                if k == "extra_headers" or _is_secret_field(k)
            ):
                continue
            old_url = old.get("base_url", "")
            new_url = item.get("base_url", old_url)
            row_service = (
                service_name
                or str(old.get("source_service") or item.get("source_service") or "").strip()
                or None
            )
            proposed_for_origin = _proposed_record_for_origin(item, old)
            if new_url == CATALOG_SECRET_MASK:
                continue
            if opaque(old_url):
                if not new_url:
                    continue  # A locked URL projects to empty and is preserved by the writer.
                from deeptutor.utils.secrets_vault import SecretUnavailable

                try:
                    old_url = get_vault().unseal(old_url, aad_scope=scope)
                except SecretUnavailable:
                    raise CatalogCredentialOriginError(
                        "Unlock the vault before changing provider origins."
                    ) from None
                old_effective = str(old_url or "").strip()
                new_effective = effective_provider_origin_url(proposed_for_origin, row_service)
                if new_effective != old_effective:
                    require_credential_origin(new_effective, old_effective)
                continue
            old_effective = effective_provider_origin_url(old, row_service)
            new_effective = effective_provider_origin_url(proposed_for_origin, row_service)
            if old_effective or new_effective:
                if new_effective != old_effective:
                    require_credential_origin(new_effective, old_effective)
            elif _provider_binding(proposed_for_origin) != _provider_binding(old):
                raise CatalogCredentialOriginError(
                    "Enter credentials for the new provider binding."
                )

    if not isinstance(proposed, dict) or not isinstance(previous, dict):
        return
    check(proposed.get("connections", []) or [], previous.get("connections", []) or [])
    old_services = previous.get("services", {})
    for name, service in proposed.get("services", {}).items():
        old = old_services.get(name, {})
        if isinstance(service, dict) and isinstance(old, dict):
            check(service.get("profiles", []) or [], old.get("profiles", []) or [], name)


def _service_shell() -> dict[str, Any]:
    return {
        "active_profile_id": None,
        "active_model_id": None,
        "profiles": [],
    }


def _search_shell() -> dict[str, Any]:
    return {
        "active_profile_id": None,
        "profiles": [],
    }


# Every service the catalog holds, in the order the settings UI lists them.
SERVICE_NAMES: tuple[str, ...] = (
    "llm",
    "task",
    "embedding",
    "search",
    "tts",
    "stt",
    "imagegen",
    "videogen",
)

# Services whose profiles a connection can supply credentials to. ``search``
# is excluded: its providers are a different namespace (Brave, Tavily, ...)
# that happens to overlap by name with a handful of model vendors only.
CONNECTABLE_SERVICES: tuple[str, ...] = (
    "llm",
    "task",
    "embedding",
    "tts",
    "stt",
    "imagegen",
    "videogen",
)

# Where a connection's API base has to grow a path before a service's adapter
# can post to it. Voice/generation adapters append their own path to an API
# base; embedding adapters use the configured URL verbatim.
_CONNECTION_BASE_SUFFIX: dict[str, str] = {"embedding": "/embeddings"}

# Credential fields a linked profile inherits from its connection. base_url is
# handled separately because it is per-service (see _CONNECTION_BASE_SUFFIX).
_CONNECTION_CREDENTIAL_FIELDS: tuple[str, ...] = (
    "api_key",
    "api_version",
    "extra_headers",
    "app_id",
)

# Services whose profiles are LLM-shaped and therefore carry an API format.
LLM_SHAPED_SERVICES: tuple[str, ...] = ("llm", "task")

# Per-model capability overrides a user may set. Absent means "let the
# built-in tables decide"; only explicit booleans are kept.
MODEL_CAPABILITY_KEYS: tuple[str, ...] = ("tools", "vision", "json_output", "reasoning")

_DASHSCOPE_VOICE_BINDINGS = {"dashscope", "aliyun", "bailian"}


def _normalize_model_capabilities(model: dict[str, Any]) -> bool:
    raw = model.get("capabilities")
    cleaned = {
        key: bool(raw[key])
        for key in MODEL_CAPABILITY_KEYS
        if isinstance(raw, dict) and isinstance(raw.get(key), bool)
    }
    if cleaned:
        if model.get("capabilities") != cleaned:
            model["capabilities"] = cleaned
            return True
        return False
    if "capabilities" in model:
        model.pop("capabilities")
        return True
    return False


def _normalize_fallback_ref_list(raw: Any) -> list[dict[str, str]]:
    """Normalize an ordered list of ``{"profile_id", "model_id"}`` fallback refs."""
    if not isinstance(raw, list):
        return []
    cleaned: list[dict[str, str]] = []
    seen: set[tuple[str, str]] = set()
    for item in raw:
        if not isinstance(item, dict):
            continue
        profile_id = str(item.get("profile_id") or "").strip()
        model_id = str(item.get("model_id") or "").strip()
        if not profile_id or not model_id:
            continue
        key = (profile_id, model_id)
        if key in seen:
            continue
        seen.add(key)
        cleaned.append({"profile_id": profile_id, "model_id": model_id})
    return cleaned


def _normalize_fallback_field(container: dict[str, Any], field_name: str) -> bool:
    """Normalize an optional fallback list in-place without adding empty noise."""
    if field_name not in container:
        return False
    raw = container.get(field_name)
    cleaned = _normalize_fallback_ref_list(raw)
    if cleaned:
        if raw != cleaned:
            container[field_name] = cleaned
            return True
        return False
    if raw == []:
        return False
    container.pop(field_name, None)
    return True


def _normalize_profile_api_format(profile: dict[str, Any]) -> bool:
    """Settle ``api_format`` and keep ``wire_api`` in step with it.

    Files written before ``api_format`` existed carry only ``wire_api`` (and,
    for Anthropic endpoints, one of the legacy ``*_anthropic`` bindings); the
    format is derived from those so behaviour is unchanged. ``wire_api`` is
    still written because a downgraded DeepTutor reads only that field, and
    ``binding`` is deliberately left alone for the same reason.
    """
    spec = find_by_name(profile.get("binding"))
    before_format = profile.get("api_format")
    before_wire = profile.get("wire_api")
    if before_format is None:
        api_format = api_format_from_legacy(spec, before_wire)
    else:
        api_format = api_format_for_provider(before_format, spec)
    wire_api = wire_api_for_provider(wire_api_from_api_format(api_format), spec)
    profile["api_format"] = api_format
    profile["wire_api"] = wire_api
    return before_format != api_format or before_wire != wire_api


def _connection_base_url_for(service_name: str, connection_base: str) -> str:
    return connection_base.rstrip("/") + _CONNECTION_BASE_SUFFIX.get(service_name, "")


def _default_catalog() -> dict[str, Any]:
    return {
        "version": 1,
        "connections": [],
        "services": {
            name: _search_shell() if name == "search" else _service_shell()
            for name in SERVICE_NAMES
        },
    }


class CatalogEdit(dict[str, Any]):
    """A backwards-compatible preview carrying a scoped operation for live saves.

    Only the original edit may be committed. Drafts, API responses and other
    copies are plain data and must never carry the operation or its inputs.
    """

    def __init__(self, preview: dict[str, Any], mutate: Callable[[dict[str, Any]], None]):
        super().__init__(preview)
        self.mutate = mutate

    def __deepcopy__(self, memo: dict[int, Any]) -> dict[str, Any]:
        return deepcopy(dict(self), memo)


class ModelCatalogService:
    _instances: dict[str, "ModelCatalogService"] = {}

    def __init__(self, path: Path | None = None):
        self.path = path or CATALOG_PATH
        self._lock = threading.RLock()
        self._cache_key: tuple[int, int, int, int] | None = None
        self._cached_catalog: dict[str, Any] | None = None

    def _invalidate_cache(self) -> None:
        self._cache_key = None
        self._cached_catalog = None

    def _current_cache_key(self) -> tuple[int, int, int, int] | None:
        from deeptutor.utils.secrets_vault import vault_revision

        try:
            info = self.path.lstat()
        except OSError:
            return None
        if (
            not stat.S_ISREG(info.st_mode)
            or getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
        ):
            return None
        return (info.st_ino, info.st_mtime_ns, info.st_size, vault_revision())

    @classmethod
    def get_instance(cls, path: Path | None = None) -> "ModelCatalogService":
        raw_path = Path(path) if path is not None else get_path_service().get_settings_file("model_catalog")
        abs_key = str(raw_path.absolute())
        inst = cls._instances.get(abs_key)
        if inst is not None:
            return inst
        resolved = checked_private_path(raw_path)
        key = str(resolved)
        if key not in cls._instances:
            cls._instances[key] = cls(resolved)
        if abs_key != key:
            cls._instances.setdefault(abs_key, cls._instances[key])
        return cls._instances[key]

    def load(self) -> dict[str, Any]:
        # Reads may migrate defaults. Serialize the complete read/migrate/write
        # with settings updates so an older snapshot cannot overwrite a save
        # or hold the destination open during this instance's replace (#1984).
        with self._lock:
            cache_key = self._current_cache_key()
            if (
                cache_key is not None
                and self._cache_key == cache_key
                and self._cached_catalog is not None
            ):
                return deepcopy(self._cached_catalog)

        with self._lock, credential_file_lock(self.path):
            cache_key = self._current_cache_key()
            if (
                cache_key is not None
                and self._cache_key == cache_key
                and self._cached_catalog is not None
            ):
                return deepcopy(self._cached_catalog)

            loaded = self._read_existing_catalog()
            if loaded:
                catalog = _default_catalog()
                catalog.update({k: v for k, v in loaded.items() if k != "services"})
                catalog["services"].update(loaded.get("services", {}))
                merged_defaults = catalog != loaded
                before = deepcopy(catalog)
                self._normalize(catalog)
                if merged_defaults or catalog != before:
                    self._write_catalog(catalog)
                new_key = self._current_cache_key()
                if new_key is not None:
                    self._cache_key = new_key
                    self._cached_catalog = deepcopy(catalog)
                else:
                    self._invalidate_cache()
                return deepcopy(catalog)

            catalog = _default_catalog()
            self._normalize(catalog)
            if self._read_raw_catalog() is not None:
                self._write_catalog(catalog)
                new_key = self._current_cache_key()
                if new_key is not None:
                    self._cache_key = new_key
                    self._cached_catalog = deepcopy(catalog)
                else:
                    self._invalidate_cache()
            else:
                self._invalidate_cache()
            return deepcopy(catalog)

    def _read_raw_catalog(self) -> dict[str, Any] | None:
        if not self.path.exists() or self.path.stat().st_size == 0:
            return {}
        try:
            source = self.path.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            return None
        try:
            loaded = json.loads(source)
        except json.JSONDecodeError:
            # Preserve damaged field values, including any wrapped keys. A
            # malformed empty shell contains no JSON member or value to salvage.
            if source.lstrip().startswith("{") and not any(
                c in source for c in ('"', ":", "@", "'")
            ):
                return {}
            return None
        return loaded if isinstance(loaded, dict) else None

    def _read_existing_catalog(self) -> dict[str, Any]:
        raw = self._read_raw_catalog()
        if not raw:
            return {}
        tree = CredentialTree("model_catalog", self.path, private_field=private_catalog_field)
        opened = tree.decode(raw)
        if tree.needs_migration:
            self._write_catalog(opened, previous=raw)
        return opened

    def _write_catalog(self, catalog: dict[str, Any], *, previous=None) -> None:
        self._invalidate_cache()
        try:
            previous = self._read_raw_catalog() if previous is None else previous
            if previous is None:
                raise VaultIntegrityError("The stored model catalog is unreadable")
            tree = CredentialTree("model_catalog", self.path, private_field=private_catalog_field)
            tx = CredentialWrite()
            conn_ids = {
                c.get("id")
                for c in (catalog.get("connections") or [])
                if isinstance(c, dict) and c.get("id")
            }
            effective_previous = previous
            if conn_ids and isinstance(previous, dict):
                prev_services = previous.get("services")
                new_services = catalog.get("services")
                if isinstance(prev_services, dict) and isinstance(new_services, dict):
                    copied_prev = None
                    for svc_name, svc in new_services.items():
                        old_svc = prev_services.get(svc_name)
                        if not isinstance(svc, dict) or not isinstance(old_svc, dict):
                            continue
                        old_by_id = {
                            p.get("id"): p
                            for p in (old_svc.get("profiles") or [])
                            if isinstance(p, dict) and p.get("id")
                        }
                        for item in svc.get("profiles") or []:
                            if not isinstance(item, dict):
                                continue
                            cid = item.get("connection_id")
                            old_item = old_by_id.get(item.get("id"))
                            if (
                                cid
                                and cid in conn_ids
                                and old_item is not None
                                and isinstance(old_item.get("extra_headers"), dict)
                                and isinstance(item.get("extra_headers"), dict)
                                and set(old_item["extra_headers"]) - set(item["extra_headers"])
                            ):
                                if tree.has_credentials(old_item["extra_headers"], ("services", svc_name, "profiles", "extra_headers")):
                                    tx.require_unlocked()
                                if copied_prev is None:
                                    copied_prev = deepcopy(previous)
                                for p in copied_prev["services"][svc_name].get("profiles") or []:
                                    if isinstance(p, dict) and p.get("id") == item.get("id"):
                                        p["extra_headers"] = deepcopy(item["extra_headers"])
                    if copied_prev is not None:
                        effective_previous = copied_prev
            guard_stored_origins(catalog, effective_previous, "model_catalog")
            stored = tree.encode(catalog, effective_previous, write=tx)
            with tx.publish_guard():
                write_private_text(self.path, json.dumps(stored, indent=2, ensure_ascii=False) + "\n")
        finally:
            self._invalidate_cache()

    def save(self, catalog: dict[str, Any]) -> dict[str, Any]:
        from deeptutor.services.model_network import validate_catalog_model_network

        if isinstance(catalog, CatalogEdit):
            return self.update(catalog.mutate)
        validate_catalog_model_network(catalog)
        with self._lock, credential_file_lock(self.path):
            self._invalidate_cache()
            try:
                normalized = deepcopy(catalog)
                self._normalize(normalized)
                self._write_catalog(normalized)
                return normalized
            finally:
                self._invalidate_cache()

    def update(self, mutator: Callable[[dict[str, Any]], None]) -> dict[str, Any]:
        with self._lock, credential_file_lock(self.path):
            catalog = self.load()
            mutator(catalog)
            return self.save(catalog)

    def apply(self, catalog: dict[str, Any] | None = None) -> dict[str, Any]:
        current = self.save(catalog or self.load())
        return {"catalog_path": str(self.path), "services": list(current.get("services", {}))}

    def resolve_connections(self, catalog: dict[str, Any]) -> dict[str, Any]:
        """Mirror linked connections' credentials into profiles, without saving.

        ``save`` mirrors connections as a side effect of persisting, so a
        connection-linked profile only becomes self-contained once applied.
        A test run against an unapplied draft needs the same mirroring
        in-memory — a profile created by copying another and pointing it at
        the same ``connection_id`` (e.g. bringing a provider over from the
        LLM service) has no credentials of its own until this runs.
        """

        resolved = deepcopy(catalog)
        connections = self._normalize_connections(resolved)
        for service_name in SERVICE_NAMES:
            if service_name not in CONNECTABLE_SERVICES:
                continue
            service = resolved.get("services", {}).get(service_name)
            if not isinstance(service, dict):
                continue
            for profile in service.get("profiles", []):
                if isinstance(profile, dict):
                    self._apply_connection(profile, service_name, connections)
        return resolved

    def _drop_legacy_llm_tasks(self, catalog: dict[str, Any]) -> bool:
        """Remove the short-lived per-task pointers under ``services.llm``.

        Task models briefly lived there as two independent {profile, model}
        references. They are one service now — configured exactly like the LLM
        it stands in for — so the old key is dead weight.
        """
        service = catalog.get("services", {}).get("llm", {})
        if isinstance(service, dict) and "tasks" in service:
            service.pop("tasks")
            return True
        return False

    def _drop_retired_task_overrides(self, catalog: dict[str, Any]) -> bool:
        """Remove per-task pins whose task no longer exists.

        Nothing reads them, but the settings page counts every pin when deciding
        whether a model is still in use — and offers no row to clear one for a
        task it no longer lists — so a stale pin would lock its model forever.
        """
        from deeptutor.services.model_selection.tasks import TASK_KINDS, TASK_OVERRIDES_KEY

        service = catalog.get("services", {}).get("task", {})
        overrides = service.get(TASK_OVERRIDES_KEY) if isinstance(service, dict) else None
        if not isinstance(overrides, dict):
            return False
        known = {str(spec.kind) for spec in TASK_KINDS}
        retired = [key for key in overrides if key not in known]
        for key in retired:
            overrides.pop(key)
        if retired and not overrides:
            service.pop(TASK_OVERRIDES_KEY)
        return bool(retired)

    def _normalize_connections(self, catalog: dict[str, Any]) -> dict[str, dict[str, Any]]:
        """Fill in connection defaults and return them keyed by id."""
        raw = catalog.get("connections")
        if not isinstance(raw, list):
            raw = []
            catalog["connections"] = raw
        connections: dict[str, dict[str, Any]] = {}
        for connection in raw:
            if not isinstance(connection, dict):
                continue
            connection.setdefault("id", f"conn-{uuid4().hex[:8]}")
            connection.setdefault("provider", "")
            connection.setdefault("name", connection.get("provider") or "Untitled Connection")
            connection.setdefault("api_key", "")
            connection.setdefault("base_url", "")
            connection.setdefault("api_version", "")
            connection.setdefault("extra_headers", {})
            connections[str(connection["id"])] = connection
        return connections

    def _apply_connection(
        self,
        profile: dict[str, Any],
        service_name: str,
        connections: dict[str, dict[str, Any]],
    ) -> bool:
        """Push a linked connection's credentials down into *profile*.

        Mirroring on write rather than resolving on read is deliberate: every
        consumer of the catalog (runtime resolvers, the test runner, personal
        model merging) keeps reading self-contained profiles exactly as it did
        before connections existed, so linking cannot change how a profile
        resolves — only where its credentials were typed.
        """
        connection_id = str(profile.get("connection_id") or "")
        if not connection_id:
            return False
        connection = connections.get(connection_id)
        if connection is None:
            # The connection was deleted: unlink rather than wipe, so the
            # profile keeps working with the credentials it already holds.
            profile.pop("connection_id", None)
            return True
        changed = False
        if service_name in LLM_SHAPED_SERVICES:
            network = deepcopy(connection.get("llm_network") or {})
            if (profile.get("llm_network") or {}) != network:
                profile["llm_network"] = network
                changed = True
        for field in _CONNECTION_CREDENTIAL_FIELDS:
            value = deepcopy(connection.get(field))
            if profile.get(field) != value:
                profile[field] = value
                changed = True
        for field in ("api_format", "wire_api", "proxy"):
            if field in connection and profile.get(field) != connection[field]:
                profile[field] = deepcopy(connection[field])
                changed = True
        overrides = connection.get("service_overrides")
        override = (
            overrides.get("llm" if service_name == "task" else service_name)
            if isinstance(overrides, dict)
            else None
        )
        if not isinstance(override, dict) or not override.get("enabled"):
            override = {}
        if override.get("binding"):
            field = "provider" if service_name == "search" else "binding"
            if profile.get(field) != override["binding"]:
                profile[field] = override["binding"]
                changed = True
        base_url = str(override.get("base_url") or connection.get("base_url") or "").strip()
        if base_url:
            # Gemini's native embedding endpoint carries the model in its path,
            # so it is not derivable from an API base — leave those alone.
            if (
                not override.get("base_url")
                and service_name == "embedding"
                and is_gemini_native_embedding_endpoint(profile.get("base_url"))
            ):
                return changed
            resolved = _connection_base_url_for(service_name, base_url)
            if profile.get("base_url") != resolved:
                profile["base_url"] = resolved
                changed = True
        return changed

    def _normalize(self, catalog: dict[str, Any]) -> bool:
        services = catalog.setdefault("services", {})
        changed = False
        connections = self._normalize_connections(catalog)
        for name in SERVICE_NAMES:
            services.setdefault(name, _search_shell() if name == "search" else _service_shell())
        for service_name in SERVICE_NAMES:
            service = services[service_name]
            profiles = service.setdefault("profiles", [])
            for profile in profiles:
                profile.setdefault("id", f"{service_name}-profile-{uuid4().hex[:8]}")
                if service_name in CONNECTABLE_SERVICES and self._apply_connection(
                    profile, service_name, connections
                ):
                    changed = True
                profile.setdefault("name", "Untitled Profile")
                profile.setdefault("api_version", "")
                profile.setdefault("base_url", "")
                profile.setdefault("api_key", "")
                if service_name == "search":
                    profile.setdefault("provider", "brave")
                    profile.setdefault("proxy", "")
                    profile["models"] = []
                else:
                    profile.setdefault("binding", "openai")
                    profile.setdefault("extra_headers", {})
                    if service_name in LLM_SHAPED_SERVICES and _normalize_profile_api_format(
                        profile
                    ):
                        changed = True
                    if service_name == "embedding":
                        models = profile.setdefault("models", [])
                        active_model_id = service.get("active_model_id")
                        active_model = next(
                            (item for item in models if item.get("id") == active_model_id),
                            models[0] if models else {},
                        )
                        before = str(profile.get("base_url") or "")
                        after = normalize_embedding_endpoint_for_display(
                            profile.get("binding"),
                            before,
                            model=active_model.get("model"),
                        )
                        if after != before:
                            profile["base_url"] = after
                            changed = True
                    else:
                        models = profile.setdefault("models", [])
                    for model in models:
                        model.setdefault("id", f"{service_name}-model-{uuid4().hex[:8]}")
                        model.setdefault("name", model.get("model") or "Untitled Model")
                        model.setdefault("model", "")
                        if service_name == "stt" and model["model"] == "paraformer-v2":
                            from .provider_links import resolve_profile_provider

                            # The provider can be overridden on either the profile
                            # or the model. Use the binding the runtime will use.
                            try:
                                effective = resolve_profile_provider(
                                    catalog, service_name, profile, model
                                )
                            except ValueError:
                                effective = {}  # Leave a broken reference for readiness to report.
                            if (
                                str(effective.get("binding") or "").strip().lower()
                                in _DASHSCOPE_VOICE_BINDINGS
                            ):
                                # The old default was a batch API model, but this
                                # adapter always uses the real-time WebSocket.
                                model["model"] = "paraformer-realtime-v2"
                                if model["name"] == "paraformer-v2":
                                    model["name"] = "paraformer-realtime-v2"
                                changed = True
                        if service_name in LLM_SHAPED_SERVICES and _normalize_model_capabilities(
                            model
                        ):
                            changed = True
                        if service_name in LLM_SHAPED_SERVICES and _normalize_fallback_field(
                            model, "fallback_models"
                        ):
                            changed = True
                        if service_name == "embedding":
                            # Empty default → test_runner auto-fills from the
                            # actual API response on first connection test.
                            model.setdefault("dimension", "")
                            # CSV of supported dims discovered during the last
                            # successful "Test connection" — drives the UI
                            # dropdown. Empty when the model is not in any
                            # adapter's MODELS_INFO map.
                            model.setdefault("supported_dimensions", "")
                        elif service_name == "tts":
                            # Provider/model-specific free-form voice string
                            # (e.g. "alloy", "autumn", "model:voice").
                            model.setdefault("voice", "")
                            model.setdefault("response_format", "")  # Resolve per provider/model.
                        elif service_name == "imagegen":
                            # Generation knobs; empty → provider default.
                            model.setdefault("size", "")
                            model.setdefault("quality", "")
                            model.setdefault("style", "")
                            model.setdefault("response_format", "")
                        elif service_name == "videogen":
                            model.setdefault("aspect_ratio", "")
                            model.setdefault("duration", "")
                            model.setdefault("resolution", "")
            if service_name in LLM_SHAPED_SERVICES and _normalize_fallback_field(
                service, "fallback_chain"
            ):
                changed = True
            selectable = [
                p
                for p in profiles
                if not p.get("provider_only") and (service_name == "search" or p.get("models"))
            ]
            profile_ids = {profile.get("id") for profile in selectable}
            if selectable and service.get("active_profile_id") not in profile_ids:
                service["active_profile_id"] = selectable[0]["id"]
                changed = True
            if service_name != "search":
                active_profile = next(
                    (
                        item
                        for item in profiles
                        if item.get("id") == service.get("active_profile_id")
                    ),
                    profiles[0] if profiles else None,
                )
                models = (active_profile or {}).get("models") or []
                model_ids = {model.get("id") for model in models}
                if models and service.get("active_model_id") not in model_ids:
                    service["active_model_id"] = models[0]["id"]
                    changed = True
        if self._drop_legacy_llm_tasks(catalog):
            changed = True
        if self._drop_retired_task_overrides(catalog):
            changed = True
        return changed

    def get_active_profile(
        self, catalog: dict[str, Any], service_name: str
    ) -> dict[str, Any] | None:
        service = catalog.get("services", {}).get(service_name, {})
        active_id = service.get("active_profile_id")
        for profile in service.get("profiles", []):
            if profile.get("id") == active_id and not profile.get("provider_only"):
                break
        else:
            profiles = [
                p
                for p in service.get("profiles", [])
                if not p.get("provider_only") and (service_name == "search" or p.get("models"))
            ]
            profile = profiles[0] if profiles else None
        if not profile:
            return None
        from .provider_links import resolve_profile_provider

        models = profile.get("models", [])
        model = next(
            (item for item in models if item.get("id") == service.get("active_model_id")),
            models[0] if models else None,
        )
        return resolve_profile_provider(catalog, service_name, profile, model)

    def get_active_model(self, catalog: dict[str, Any], service_name: str) -> dict[str, Any] | None:
        if service_name == "search":
            return None
        service = catalog.get("services", {}).get(service_name, {})
        active_model_id = service.get("active_model_id")
        profile = next(
            (
                p
                for p in service.get("profiles", [])
                if p.get("id") == service.get("active_profile_id")
            ),
            None,
        )
        if profile is None:
            profile = next((p for p in service.get("profiles", []) if p.get("models")), None)
        if not profile:
            return None
        for model in profile.get("models", []):
            if model.get("id") == active_model_id:
                return model
        models = profile.get("models", [])
        return models[0] if models else None


def get_model_catalog_service() -> ModelCatalogService:
    try:
        from deeptutor.multi_user.context import get_current_user
        from deeptutor.multi_user.paths import get_admin_path_service

        user = get_current_user()
        if not user.is_admin or getattr(user, "is_local_family_profile", False):
            return ModelCatalogService.get_instance(
                get_admin_path_service().get_settings_file("model_catalog")
            )
    except Exception:
        pass
    return ModelCatalogService.get_instance(get_path_service().get_settings_file("model_catalog"))


__all__ = [
    "CATALOG_PATH",
    "CATALOG_SECRET_MASK",
    "CONNECTABLE_SERVICES",
    "LLM_SHAPED_SERVICES",
    "MODEL_CAPABILITY_KEYS",
    "SERVICE_NAMES",
    "ModelCatalogService",
    "get_model_catalog_service",
    "redact_catalog_secrets",
    "restore_catalog_secrets",
]
