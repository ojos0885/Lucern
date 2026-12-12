"""Local passwordless family learner profiles and active UI pointer."""

from __future__ import annotations

from datetime import datetime, timezone
import ipaddress
import json
import logging
from pathlib import Path
import re
import secrets
import threading
from typing import Any

from deeptutor.runtime.network import extract_hostname, is_loopback_hostname
from deeptutor.services.file_io import atomic_write_text

from .models import LOCAL_ADMIN_ID, CurrentUser
from .paths import (
    ensure_user_workspace,
    get_admin_path_service,
    get_path_service_for_scope,
    local_admin_user,
    scope_for_user,
)

LOCAL_PROFILE_COOKIE = "dt_local_profile"
FAMILY_PROFILE_ID_RE = re.compile(r"^fp_[a-z0-9]{8,24}$")

_REGISTRY_LOCK = threading.Lock()
_DEFAULT_AVATAR_COLOR = "terracotta"


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _system_root() -> Path:
    from . import paths as mu_paths

    return mu_paths.SYSTEM_ROOT


def _registry_file() -> Path:
    return _system_root() / "family_profiles.json"


def _active_ui_pointer_file() -> Path:
    return _system_root() / "active_profile_ui.json"


def _default_primary_profile() -> dict[str, Any]:
    return {
        "id": LOCAL_ADMIN_ID,
        "name": "Default",
        "grade_band": "",
        "avatar_color": _DEFAULT_AVATAR_COLOR,
        "is_default": True,
        "created_at": "",
    }


def _normalize_profile_entry(raw: Any) -> dict[str, Any] | None:
    if not isinstance(raw, dict):
        return None
    pid = str(raw.get("id") or "").strip()
    if pid != LOCAL_ADMIN_ID and not FAMILY_PROFILE_ID_RE.fullmatch(pid):
        return None
    is_default = pid == LOCAL_ADMIN_ID
    name = str(raw.get("name") or ("Default" if is_default else pid)).strip()[:64]
    if not name:
        name = "Default" if is_default else pid
    grade_band = str(raw.get("grade_band") or "").strip()[:32]
    avatar_color = str(raw.get("avatar_color") or _DEFAULT_AVATAR_COLOR).strip()[:32] or _DEFAULT_AVATAR_COLOR
    created_at = str(raw.get("created_at") or "")
    return {
        "id": pid,
        "name": name,
        "grade_band": grade_band,
        "avatar_color": avatar_color,
        "is_default": is_default,
        "created_at": created_at,
    }


class FamilyRegistryError(RuntimeError):
    """Never overwrite or synthesize identities when the registry is uncertain."""


class FamilyProfileRevoked(LookupError):
    """A previously issued cookie must be replaced by an explicit selection."""


def _last_good_file() -> Path:
    return _system_root() / "family_profiles.last-good.json"


def _present(path: Path) -> bool:
    try:
        path.lstat()
    except FileNotFoundError:
        return False
    return True


def _has_profile_history() -> bool:
    from .paths import USERS_ROOT

    if _present(_last_good_file()):
        return True
    if _present(USERS_ROOT) and any(p.name.startswith("fp_") for p in USERS_ROOT.iterdir()):
        return True
    pointer = _active_ui_pointer_file()
    if not _present(pointer):
        return False
    data = json.loads(pointer.read_text(encoding="utf-8"))
    return not isinstance(data, dict) or data.get("profile_id") != LOCAL_ADMIN_ID


def _unique_fields(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result = dict(pairs)
    if len(result) != len(pairs):
        raise FamilyRegistryError("Duplicate family registry field")
    return result


def _validate_registry(raw: Any) -> dict[str, Any]:
    if (
        not isinstance(raw, dict) or type(raw.get("schema_version")) is not int
        or raw["schema_version"] != 1
        or not isinstance(raw.get("profiles"), list) or not raw["profiles"]
    ):
        raise FamilyRegistryError("Invalid family registry structure")
    profiles = []
    seen: set[str] = set()
    for item in raw["profiles"]:
        entry = _normalize_profile_entry(item)
        if (
            entry is None or entry["id"] != item["id"] or entry["id"] in seen
            or any(not isinstance(item.get(k, ""), str)
                   for k in ("name", "grade_band", "avatar_color", "created_at"))
            or item.get("is_default", entry["is_default"]) is not entry["is_default"]
        ):
            raise FamilyRegistryError("Invalid or duplicate family profile")
        profiles.append(entry)
        seen.add(entry["id"])
    # Older validated exports may contain only the children.
    if LOCAL_ADMIN_ID not in seen:
        if raw.get("active_profile_id") != LOCAL_ADMIN_ID or "revoked_profiles" in raw:
            raise FamilyRegistryError("Missing primary family profile")
        profiles.append(_default_primary_profile())
        seen.add(LOCAL_ADMIN_ID)
    profiles.sort(key=lambda item: item["id"] != LOCAL_ADMIN_ID)
    active = raw.get("active_profile_id")
    revoked = raw.get("revoked_profiles", {})
    if (
        not isinstance(active, str) or active not in seen or not isinstance(revoked, dict)
        or any(pid in seen or not FAMILY_PROFILE_ID_RE.fullmatch(pid)
               or type(generation) is not int or generation < 1
               for pid, generation in revoked.items())
    ):
        raise FamilyRegistryError("Invalid family profile selection or revocations")
    return {
        "schema_version": 1,
        "active_profile_id": active,
        "profiles": profiles,
        "revoked_profiles": revoked,
    }


def _read_registry_unlocked() -> dict[str, Any]:
    path = _registry_file()
    try:
        try:
            text = path.read_text(encoding="utf-8")
        except FileNotFoundError:
            if _present(path) or _has_profile_history():
                raise FamilyRegistryError("Missing family registry with prior profile data")
            return {
                "schema_version": 1,
                "active_profile_id": LOCAL_ADMIN_ID,
                "profiles": [_default_primary_profile()],
                "revoked_profiles": {},
            }
        return _validate_registry(json.loads(text, object_pairs_hook=_unique_fields))
    except (OSError, ValueError, RecursionError) as exc:
        raise FamilyRegistryError("Unable to read family registry") from exc


def _write_registry_unlocked(registry: dict[str, Any]) -> None:
    path = _registry_file()
    text = json.dumps(_validate_registry(registry), indent=2, ensure_ascii=False)
    path.parent.mkdir(parents=True, exist_ok=True)
    atomic_write_text(path, text)
    # Recovery aid only. Never automatically reinstate a deleted identity.
    try:
        atomic_write_text(_last_good_file(), text)
    except OSError:
        logging.getLogger(__name__).exception("Could not refresh verified family registry copy")


def list_family_profiles() -> dict[str, Any]:
    """Return normalized family profile registry (always includes ``local-admin``)."""
    with _REGISTRY_LOCK:
        return _read_registry_unlocked()


def get_family_profile(profile_id: str) -> dict[str, Any] | None:
    pid = str(profile_id or "").strip()
    if not pid:
        return None
    registry = list_family_profiles()
    for entry in registry["profiles"]:
        if entry["id"] == pid:
            return dict(entry)
    return None


def create_family_profile(
    name: str,
    grade_band: str = "",
    avatar_color: str = _DEFAULT_AVATAR_COLOR,
) -> dict[str, Any]:
    clean_name = str(name or "").strip()
    if not clean_name or len(clean_name) > 64:
        raise ValueError("Profile name must be 1 to 64 characters")
    clean_grade = str(grade_band or "").strip()[:32]
    clean_color = str(avatar_color or _DEFAULT_AVATAR_COLOR).strip()[:32] or _DEFAULT_AVATAR_COLOR

    with _REGISTRY_LOCK:
        registry = _read_registry_unlocked()
        from .paths import USERS_ROOT

        existing_ids = {item["id"] for item in registry["profiles"]}
        existing_ids.update(registry["revoked_profiles"])
        pid = f"fp_{secrets.token_hex(6)}"
        while pid in existing_ids or _present(USERS_ROOT / pid):
            pid = f"fp_{secrets.token_hex(6)}"
        entry = {
            "id": pid,
            "name": clean_name,
            "grade_band": clean_grade,
            "avatar_color": clean_color,
            "is_default": False,
            "created_at": _utc_now(),
        }
        registry["profiles"].append(entry)
        ensure_user_workspace(pid)
        _write_registry_unlocked(registry)
        return dict(entry)


def update_family_profile(
    profile_id: str,
    *,
    name: str | None = None,
    grade_band: str | None = None,
    avatar_color: str | None = None,
) -> dict[str, Any]:
    pid = str(profile_id or "").strip()
    if not pid:
        raise KeyError("Profile not found")

    with _REGISTRY_LOCK:
        registry = _read_registry_unlocked()
        target: dict[str, Any] | None = None
        for item in registry["profiles"]:
            if item["id"] == pid:
                target = item
                break
        if target is None:
            raise KeyError("Profile not found")

        if name is not None:
            clean_name = str(name).strip()
            if not clean_name or len(clean_name) > 64:
                raise ValueError("Profile name must be 1 to 64 characters")
            target["name"] = clean_name
        if grade_band is not None:
            target["grade_band"] = str(grade_band).strip()[:32]
        if avatar_color is not None:
            clean_color = str(avatar_color).strip()[:32]
            if clean_color:
                target["avatar_color"] = clean_color

        _write_registry_unlocked(registry)
        return dict(target)


def delete_family_profile(profile_id: str) -> bool:
    pid = str(profile_id or "").strip()
    if pid == LOCAL_ADMIN_ID:
        raise ValueError("Cannot delete default profile")
    if not FAMILY_PROFILE_ID_RE.fullmatch(pid):
        return False

    with _REGISTRY_LOCK:
        registry = _read_registry_unlocked()
        before = len(registry["profiles"])
        registry["profiles"] = [item for item in registry["profiles"] if item["id"] != pid]
        if len(registry["profiles"]) == before:
            return False
        revoked = registry["revoked_profiles"]
        revoked[pid] = max(revoked.values(), default=0) + 1
        if registry["active_profile_id"] == pid:
            registry["active_profile_id"] = LOCAL_ADMIN_ID
        # The deleting browser need not own the desktop pointer.
        _write_pointer_unlocked(profile_id=registry["active_profile_id"])
        _write_registry_unlocked(registry)
        return True


def set_active_family_profile_id(profile_id: str) -> dict[str, Any]:
    pid = str(profile_id or "").strip() or LOCAL_ADMIN_ID
    with _REGISTRY_LOCK:
        registry = _read_registry_unlocked()
        target = next((item for item in registry["profiles"] if item["id"] == pid), None)
        if target is None:
            raise KeyError("Profile not found")
        registry["active_profile_id"] = pid
        _write_registry_unlocked(registry)
        _write_pointer_unlocked(profile_id=pid)
        return dict(target)


def _is_loopback_host(host: str) -> bool:
    clean = str(host or "").strip().lower().rstrip(".")
    if not clean:
        return False
    if clean == "localhost":
        return True
    if is_loopback_hostname(clean):
        return True
    try:
        addr = ipaddress.ip_address(clean)
        mapped = getattr(addr, "ipv4_mapped", None)
        if mapped is not None:
            return bool(mapped.is_loopback)
        return bool(addr.is_loopback)
    except ValueError:
        return False


def is_effective_loopback_request(conn_or_req: Any) -> bool:
    """Return True only when both the direct peer and forwarded frontend host are loopback."""
    if conn_or_req is None:
        return False
    client = getattr(conn_or_req, "client", None)
    client_host = str(getattr(client, "host", "") or "").strip()
    if client_host != "testclient" and not _is_loopback_host(client_host):
        return False

    headers = getattr(conn_or_req, "headers", None)
    if headers is not None:
        raw_frontend_host = str(headers.get("x-deeptutor-frontend-host") or "").strip()
        if raw_frontend_host:
            frontend_hostname = extract_hostname(raw_frontend_host)
            if not frontend_hostname or not _is_loopback_host(frontend_hostname):
                return False
    return True


def _is_lan_companion_request(conn_or_req: Any) -> bool:
    try:
        from deeptutor.core.request_context import get_lan_companion_device

        if get_lan_companion_device() is not None:
            return True
    except Exception:
        pass
    scope = getattr(conn_or_req, "scope", None)
    if isinstance(scope, dict):
        state = scope.get("state")
        if isinstance(state, dict) and state.get("lan_companion_device") is not None:
            return True
    return False


def resolve_local_family_user(conn_or_req: Any, *, registry: dict[str, Any] | None = None) -> CurrentUser:
    """Resolve the active local family profile from cookie on loopback desktop requests.

    Hard security lock: active ONLY when ``not AUTH_ENABLED``, peer & forwarded
    frontend host are loopback, no LAN companion is active, and the ``dt_local_profile``
    cookie matches ``^fp_[a-z0-9]{8,24}$`` in ``family_profiles.json``.
    Known retired IDs require reselection. Unissued cookies retain legacy handling.
    """
    from deeptutor.services import auth as auth_service

    if auth_service.AUTH_ENABLED:
        return local_admin_user()

    if conn_or_req is None:
        return local_admin_user()

    if _is_lan_companion_request(conn_or_req):
        return local_admin_user()

    if not is_effective_loopback_request(conn_or_req):
        return local_admin_user()

    if registry is None:
        registry = list_family_profiles()
    cookies = getattr(conn_or_req, "cookies", None)
    if not isinstance(cookies, dict) and not hasattr(cookies, "get"):
        return local_admin_user()

    pid = str(cookies.get(LOCAL_PROFILE_COOKIE) or "").strip()
    if not pid or pid == LOCAL_ADMIN_ID or not FAMILY_PROFILE_ID_RE.fullmatch(pid):
        return local_admin_user()

    entry = next((item for item in registry["profiles"] if item["id"] == pid), None)
    if entry is None:
        from .paths import USERS_ROOT

        try:
            if pid in registry["revoked_profiles"] or _present(USERS_ROOT / pid):
                raise FamilyProfileRevoked("Profile removed. Select a family profile again.")
        except OSError as exc:
            raise FamilyRegistryError("Unable to verify family membership") from exc
        return local_admin_user()

    return CurrentUser(
        id=pid,
        username=str(entry.get("name") or pid),
        role="admin",
        scope=scope_for_user(pid, is_admin=False),
        is_local_family_profile=True,
    )


def _normalize_pointer_theme(raw_theme: Any) -> str:
    val = str(raw_theme or "system").strip().lower()
    if val in ("glass", "glacier", "snow", "study", "gemini", "paper", "light"):
        return "light"
    if val in ("dark", "obsidian"):
        return "dark"
    if val == "system":
        return "system"
    return "system"


def _normalize_pointer_language(raw_lang: Any) -> str:
    val = str(raw_lang or "en").strip().lower().replace("_", "-")
    base = val.split("-", 1)[0]
    if val in ("chinese", "simplified chinese", "traditional chinese") or base in ("zh", "cn"):
        return "zh"
    return "en"


def write_active_profile_ui_pointer(
    theme: str | None = None,
    language: str | None = None,
    profile_id: str | None = None,
) -> dict[str, Any]:
    """Atomically write ``data/system/active_profile_ui.json`` for the desktop shell."""
    with _REGISTRY_LOCK:
        registry = _read_registry_unlocked()
        pid = str(profile_id or "").strip() or registry["active_profile_id"]
        if not any(item["id"] == pid for item in registry["profiles"]):
            raise FamilyProfileRevoked("Cannot publish UI state for a removed profile")
        return _write_pointer_unlocked(profile_id=pid, theme=theme, language=language)


def _write_pointer_unlocked(
    *, profile_id: str, theme: str | None = None, language: str | None = None
) -> dict[str, Any]:
    pid = profile_id

    if theme is None or language is None:
        if pid == LOCAL_ADMIN_ID:
            settings_file = get_admin_path_service().get_settings_file("interface")
        else:
            settings_file = get_path_service_for_scope(
                scope_for_user(pid, is_admin=False)
            ).get_settings_file("interface")
        saved: dict[str, Any] = {}
        if settings_file.is_file():
            try:
                loaded = json.loads(settings_file.read_text(encoding="utf-8"))
                if isinstance(loaded, dict):
                    saved = loaded
            except Exception:
                saved = {}
        if theme is None:
            theme = saved.get("theme", "system")
        if language is None:
            language = saved.get("language", "en")

    pointer = {
        "profile_id": pid,
        "theme": _normalize_pointer_theme(theme),
        "language": _normalize_pointer_language(language),
        "updated_at": _utc_now(),
    }
    pointer_file = _active_ui_pointer_file()
    pointer_file.parent.mkdir(parents=True, exist_ok=True)
    atomic_write_text(pointer_file, json.dumps(pointer, indent=2, ensure_ascii=False))
    return pointer
