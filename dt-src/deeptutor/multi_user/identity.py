"""Canonical identity store for the optional multi-user layer."""

from __future__ import annotations

from collections.abc import Callable
from copy import deepcopy
from datetime import datetime, timezone
import hashlib
import json
import logging
from pathlib import Path
import re
import secrets
import threading
from typing import Any
from uuid import uuid4

from deeptutor.services.file_io import atomic_write_text
from deeptutor.utils.secret_box import read_protected_text

from .learner_profile import normalize_profile
from .models import VALID_ROLES, AccountPreset, Role, normalize_role
from .paths import PROJECT_ROOT, SYSTEM_ROOT, migrate_legacy_multi_user_tree

logger = logging.getLogger(__name__)

# Serialises writes to USERS_FILE so a concurrent burst of /register requests
# cannot all see ``not users`` and each promote themselves to admin. Single-
# process FastAPI deployments (the ``deeptutor start`` launcher) are fully covered;
# multi-worker deployments still race and must rely on an external user store
# (e.g. PocketBase), which is documented in the multi-user README.
_USERS_WRITE_LOCK = threading.Lock()

AUTH_DIR = SYSTEM_ROOT / "auth"
USERS_FILE = AUTH_DIR / "users.json"
SECRET_FILE = AUTH_DIR / "auth_secret"
LEGACY_USERS_FILE = PROJECT_ROOT / "data" / "user" / "auth_users.json"
LEGACY_SECRET_FILE = PROJECT_ROOT / "data" / "user" / "auth_secret"


def new_user_id() -> str:
    return f"u_{uuid4().hex}"


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _canonical_record(
    username: str,
    value: Any,
    *,
    default_role: Role = "user",
) -> dict[str, Any] | None:
    if isinstance(value, str):
        return {
            "id": new_user_id(),
            "hash": value,
            "role": default_role,
            "created_at": utc_now(),
            "disabled": False,
            "avatar": "",
            "must_change_password": False,
            "token_version": 1,
        }
    if not isinstance(value, dict):
        return None
    hashed = str(value.get("hash") or value.get("password_hash") or "")
    oidc_sub = str(value.get("oidc_sub") or "").strip()
    if not hashed:
        if oidc_sub:
            hashed = "!oidc-only!"
        else:
            return None
    role = normalize_role(str(value.get("role") or default_role), default_role)
    preset = str(value.get("preset") or "standard")
    if preset not in {"standard", "learner", "custom"}:
        preset = "standard"
    raw_tv = value.get("token_version", 1)
    try:
        token_version = max(1, int(raw_tv))
    except (TypeError, ValueError):
        token_version = 1
    record = {
        "id": str(value.get("id") or new_user_id()),
        "hash": hashed,
        "role": role,
        "created_at": str(value.get("created_at") or utc_now()),
        "disabled": bool(value.get("disabled", False)),
        "avatar": str(value.get("avatar") or ""),
        "preset": preset,
        "must_change_password": bool(value.get("must_change_password", False)),
        "token_version": token_version,
    }
    if oidc_sub:
        record["oidc_sub"] = oidc_sub
    if "learner_profile" in value:
        record["learner_profile"] = normalize_profile(value.get("learner_profile"))
    return record


def _read_json(path: Path) -> dict[str, Any]:
    try:
        loaded = json.loads(path.read_text(encoding="utf-8"))
        return loaded if isinstance(loaded, dict) else {}
    except Exception as exc:
        logger.warning("Failed to read %s: %s", path, exc)
        return {}


def _write_users(users: dict[str, dict[str, Any]]) -> None:
    USERS_FILE.parent.mkdir(parents=True, exist_ok=True)
    atomic_write_text(USERS_FILE, json.dumps(users, indent=2, ensure_ascii=False))


def _migrate_legacy_users() -> dict[str, dict[str, Any]] | None:
    if USERS_FILE.exists() or not LEGACY_USERS_FILE.exists():
        return None
    legacy = _read_json(LEGACY_USERS_FILE)
    users: dict[str, dict[str, Any]] = {}
    for username, value in legacy.items():
        role: Role = "admin" if not users else "user"
        if isinstance(value, dict):
            role = normalize_role(str(value.get("role") or ""), role)  # type: ignore[assignment]
        record = _canonical_record(username, value, default_role=role)
        if record is not None:
            users[str(username)] = record
    if users:
        _write_users(users)
        logger.info("Migrated auth users from %s to %s", LEGACY_USERS_FILE, USERS_FILE)
        return users
    return None


def _env_bootstrap_admin() -> tuple[str, str]:
    """Return ``(username, password_hash)`` for the ``auth.json`` bootstrap admin.

    Both halves are required: the shipped default seeds a username with an
    empty hash, which cannot authenticate and therefore is not an admin. An
    empty tuple entry means "no bootstrap admin configured".

    :mod:`deeptutor.services.auth` is imported lazily because it imports this
    module. Its resolved globals — rather than a fresh settings read — are the
    source of truth on purpose: they are exactly the credentials
    ``authenticate()`` accepts, so the promotion gate in :func:`save_user` and
    the login path can never disagree about whether an admin already exists.
    """
    try:
        from deeptutor.services import auth as auth_service

        username = str(getattr(auth_service, "AUTH_USERNAME", "") or "")
        password_hash = str(getattr(auth_service, "AUTH_PASSWORD_HASH", "") or "")
    except Exception as exc:  # pragma: no cover - auth settings unavailable
        logger.warning("Could not resolve the bootstrap admin credentials: %s", exc)
        return "", ""
    if not username or not password_hash:
        return "", ""
    return username, password_hash


def _env_admin_record(password_hash: str) -> dict[str, Any]:
    """Build the in-memory record representing the bootstrap admin."""
    return {
        "id": "env-admin",
        "hash": password_hash,
        "role": "admin",
        "created_at": "",
        "disabled": False,
        "avatar": "",
        "preset": "standard",
        "token_version": 1,
    }


def load_users(  # nosec B107 - empty defaults mean "no env fallback supplied".
    env_username: str = "",
    env_password_hash: str = "",
) -> dict[str, dict[str, Any]]:
    """Load canonical users, migrating legacy records and env fallback in memory."""
    migrate_legacy_multi_user_tree()
    users: dict[str, dict[str, Any]] | None = None
    if USERS_FILE.exists():
        users = _read_json(USERS_FILE)
    else:
        users = _migrate_legacy_users()

    if users is None:
        users = {}

    canonical: dict[str, dict[str, Any]] = {}
    changed = False
    for index, (username, value) in enumerate(users.items()):
        role: Role = "admin" if index == 0 else "user"
        if isinstance(value, dict):
            role = normalize_role(str(value.get("role") or ""), role)  # type: ignore[assignment]
        record = _canonical_record(str(username), value, default_role=role)
        if record is None:
            changed = True
            continue
        canonical[str(username)] = record
        changed = changed or record != value

    if USERS_FILE.exists() and changed:
        _write_users(canonical)

    # The bootstrap admin is merged in whenever it is configured, not only when
    # the store is empty. Falling back to it only for an empty store locked the
    # operator who bootstrapped the deployment out of their own instance the
    # moment the first real account was written (#849). A stored record with the
    # same username wins, so the account can later be adopted into the store.
    # The merge is deliberately in-memory only; no write path passes the env
    # arguments, so the bootstrap hash is never persisted into ``users.json``
    # where a rotation of ``auth.json`` could no longer supersede it.
    if env_username and env_password_hash and env_username not in canonical:
        merged = {env_username: _env_admin_record(env_password_hash)}
        merged.update(canonical)
        return merged

    return canonical


def save_user(
    username: str,
    hashed_password: str,
    role: Role = "user",
    preset: AccountPreset = "standard",
) -> dict[str, Any]:
    USERS_FILE.parent.mkdir(parents=True, exist_ok=True)
    # Read-modify-write must be atomic so concurrent first-time registrations
    # cannot each see an empty store and each promote themselves to admin.
    with _USERS_WRITE_LOCK:
        # Called without the env arguments on purpose: ``users`` is written back
        # to disk below, and the bootstrap admin must stay an in-memory overlay.
        users = load_users()
        env_username, _ = _env_bootstrap_admin()
        # A configured bootstrap admin counts as an existing account, so the
        # first account an operator creates from /admin/users is not silently
        # promoted — that endpoint documents role="user" (#849). Re-saving the
        # bootstrap admin's own username adopts it into the store instead, and
        # must keep the admin role.
        account_exists = bool(users) or (bool(env_username) and env_username != username)
        effective_role: Role = role if account_exists else "admin"
        existing = users.get(username) or {}
        effective_preset = str(existing.get("preset") or preset or "standard")
        if effective_preset not in {"standard", "learner", "custom"}:
            effective_preset = preset
        record = {
            "id": str(existing.get("id") or new_user_id()),
            "hash": hashed_password,
            "role": effective_role,
            "created_at": str(existing.get("created_at") or utc_now()),
            "disabled": bool(existing.get("disabled", False)),
            "avatar": str(existing.get("avatar") or ""),
            "preset": effective_preset,
            "token_version": max(1, int(existing.get("token_version", 1))),
            "learner_profile": normalize_profile(existing.get("learner_profile")),
        }
        users[username] = record
        _write_users(users)
    return record


def list_user_info(  # nosec B107 - empty defaults mean "no env fallback supplied".
    env_username: str = "",
    env_password_hash: str = "",
) -> list[dict[str, Any]]:
    return [
        {
            "id": record.get("id", ""),
            "username": username,
            "role": record.get("role", "user"),
            "created_at": record.get("created_at", ""),
            "disabled": bool(record.get("disabled", False)),
            "avatar": str(record.get("avatar") or ""),
            "preset": str(record.get("preset") or "standard"),
            "must_change_password": bool(record.get("must_change_password", False)),
        }
        for username, record in load_users(env_username, env_password_hash).items()
    ]


def get_user(username: str) -> dict[str, Any] | None:
    return load_users().get(username)


def get_user_by_id(user_id: str) -> tuple[str, dict[str, Any]] | None:
    for username, record in load_users().items():
        if str(record.get("id") or "") == user_id:
            return username, record
    return None


def get_user_by_oidc_sub(oidc_sub: str) -> tuple[str, dict[str, Any]] | None:
    """Return ``(username, record)`` matching an exact ``oidc_sub`` (`f'{issuer}|{sub}'`)."""
    target = str(oidc_sub or "").strip()
    if not target:
        return None
    for username, record in load_users().items():
        if str(record.get("oidc_sub") or "").strip() == target:
            return username, record
    return None


def provision_oidc_user(
    oidc_sub: str,
    preferred_username: str,
    role: Role = "user",
) -> tuple[str, dict[str, Any]]:
    """Find or JIT-provision an OIDC user strictly keyed on ``oidc_sub``.

    Never merges onto an existing local account by email or username.
    Respects ``LUCERN_OIDC_JIT_PROVISION`` (defaults to enabled) and syncs
    ``role`` immediately when an existing OIDC user's mapped role changes.
    """
    import os

    clean_sub = str(oidc_sub or "").strip()
    if not clean_sub or "|" not in clean_sub:
        raise ValueError("Invalid OIDC subject identifier")
    effective_role: Role = normalize_role(str(role or "user"), "user")  # type: ignore[assignment]

    USERS_FILE.parent.mkdir(parents=True, exist_ok=True)
    with _USERS_WRITE_LOCK:
        users = load_users()
        for existing_username, existing_record in users.items():
            if str(existing_record.get("oidc_sub") or "").strip() == clean_sub:
                if existing_record.get("role") != effective_role:
                    existing_record["role"] = effective_role
                    existing_record["token_version"] = (
                        max(1, int(existing_record.get("token_version", 1))) + 1
                    )
                    _write_users(users)
                return existing_username, deepcopy(existing_record)

        jit_raw = os.environ.get("LUCERN_OIDC_JIT_PROVISION", "true").strip().lower()
        if jit_raw in {"0", "false", "no", "off"}:
            raise PermissionError("OIDC JIT provisioning disabled")

        env_username, _ = _env_bootstrap_admin()
        taken_casefold = {str(u).strip().casefold() for u in users} | {"local", "local-admin"}
        if env_username:
            taken_casefold.add(env_username.strip().casefold())

        raw_base = re.sub(r"[^A-Za-z0-9_.@-]", "_", str(preferred_username or "").strip())
        base = raw_base.strip("._-")[:48] or "oidc_user"
        if base.casefold() in taken_casefold:
            short_hash = hashlib.sha256(clean_sub.encode("utf-8")).hexdigest()[:8]
            candidate = f"{base[:39]}_{short_hash}"
        else:
            candidate = base
        suffix = 2
        while candidate.casefold() in taken_casefold:
            candidate = f"{base[:36]}_{hashlib.sha256(clean_sub.encode('utf-8')).hexdigest()[:6]}_{suffix}"
            suffix += 1

        record: dict[str, Any] = {
            "id": new_user_id(),
            "hash": "!oidc-only!",
            "oidc_sub": clean_sub,
            "role": effective_role,
            "created_at": utc_now(),
            "disabled": False,
            "avatar": "",
            "preset": "standard",
            "must_change_password": False,
            "token_version": 1,
        }
        users[candidate] = record
        _write_users(users)
        return candidate, deepcopy(record)


def get_learner_profile(username: str) -> dict[str, Any] | None:
    """Return a learner account's structured profile, if present."""
    record = get_user(username)
    if record is None or str(record.get("preset") or "standard") != "learner":
        return None
    return normalize_profile(record.get("learner_profile"))


def set_learner_profile(username: str, profile: dict[str, Any] | None) -> dict[str, Any] | None:
    """Atomically replace one ordinary user's structured learner profile."""
    with _USERS_WRITE_LOCK:
        users = load_users()
        record = users.get(username)
        if (
            record is None
            or str(record.get("role") or "user") == "admin"
            or str(record.get("preset") or "standard") != "learner"
        ):
            return None
        record["learner_profile"] = normalize_profile(profile)
        _write_users(users)
        return record["learner_profile"]


def _revoked_identities_file() -> Path:
    return USERS_FILE.parent / "revoked_identities.json"


def _record_revoked_identity(username: str, user_id: str) -> None:
    """Persist a deletion tombstone so pre-existing stateless JWTs fail immediately."""
    path = _revoked_identities_file()
    now_ts = int(datetime.now(timezone.utc).timestamp())
    try:
        loaded = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
        if not isinstance(loaded, dict):
            loaded = {}
    except Exception:
        loaded = {}
    by_uid = loaded.get("by_user_id")
    if not isinstance(by_uid, dict):
        by_uid = {}
    by_name = loaded.get("by_username")
    if not isinstance(by_name, dict):
        by_name = {}
    if user_id:
        by_uid[str(user_id)] = now_ts
    if username:
        by_name[str(username)] = now_ts
    loaded["by_user_id"] = by_uid
    loaded["by_username"] = by_name
    path.parent.mkdir(parents=True, exist_ok=True)
    atomic_write_text(path, json.dumps(loaded, indent=2, ensure_ascii=False))


def is_identity_revoked(username: str, user_id: str = "", issued_at: int | float | None = None) -> bool:
    """Return True when the user or user_id was deleted at or after ``issued_at``."""
    path = _revoked_identities_file()
    if not path.exists():
        return False
    try:
        loaded = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(loaded, dict):
            return False
    except Exception:
        return False
    by_uid = loaded.get("by_user_id") if isinstance(loaded.get("by_user_id"), dict) else {}
    by_name = loaded.get("by_username") if isinstance(loaded.get("by_username"), dict) else {}
    if user_id and str(user_id) in by_uid:
        return True
    revoked_ts = by_name.get(str(username))
    if revoked_ts is not None:
        if issued_at is None:
            return True
        try:
            return float(issued_at) <= float(revoked_ts)
        except (TypeError, ValueError):
            return True
    return False


def delete_user(username: str) -> bool:
    if not USERS_FILE.exists():
        return False
    with _USERS_WRITE_LOCK:
        users = load_users()
        record = users.get(username)
        if record is None:
            return False
        user_id = str(record.get("id") or "")
        users.pop(username, None)
        _write_users(users)
        _record_revoked_identity(username, user_id)
    try:
        from .device_credentials import revoke_device_credentials_for_user

        if user_id:
            revoke_device_credentials_for_user(user_id, revoked_by="user_deleted")
    except Exception:
        logger.exception("Could not revoke device credentials after user deletion")
    try:
        from .guardians import revoke_relationships_for_user

        # Route guards also revalidate both accounts, so a rare cleanup failure
        # can never make a deleted-user relationship usable.
        revoke_relationships_for_user(user_id, reason="user_deleted")
    except Exception:
        logger.exception("Could not revoke guardian relationships after user deletion")
    return True


def set_password(username: str, hashed_password: str) -> dict[str, Any] | None:
    """Replace one account's password hash and bump token_version to revoke prior sessions."""
    if not USERS_FILE.exists():
        return None
    with _USERS_WRITE_LOCK:
        users = load_users()
        record = users.get(username)
        if record is None:
            return None
        record["hash"] = hashed_password
        record["token_version"] = max(1, int(record.get("token_version", 1))) + 1
        _write_users(users)
        return deepcopy(record)


_on_disabled: Callable[[str], None] | None = None


def register_disabled_user_handler(handler: Callable[[str], None]) -> None:
    """The API owns live transports. Keep identity independent of its event loop."""
    global _on_disabled
    _on_disabled = handler


def set_disabled(username: str, disabled: bool) -> bool:
    """Disable or re-enable an account, bumping token_version and revoking device credentials."""
    if not USERS_FILE.exists():
        return False
    user_id = ""
    with _USERS_WRITE_LOCK:
        users = load_users()
        record = users.get(username)
        if record is None:
            return False
        record["disabled"] = bool(disabled)
        record["token_version"] = max(1, int(record.get("token_version", 1))) + 1
        user_id = str(record.get("id") or "")
        _write_users(users)
    if disabled and user_id:
        if _on_disabled is not None:
            _on_disabled(user_id)
        try:
            from .device_credentials import revoke_device_credentials_for_user

            revoke_device_credentials_for_user(user_id, revoked_by="user_disabled")
        except Exception:
            logger.exception("Could not revoke device credentials after disabling user")
    return True


def set_must_change_password(username: str, required: bool) -> bool:
    """Flag an account as still using an administrator-assigned password.

    Set when an admin provisions the account, cleared once the owner proves
    they know the password and picks a new one.
    """
    if not USERS_FILE.exists():
        return False
    with _USERS_WRITE_LOCK:
        users = load_users()
        record = users.get(username)
        if record is None:
            return False
        record["must_change_password"] = bool(required)
        _write_users(users)
        return True


def set_avatar(username: str, avatar: str) -> bool:
    """Update the avatar marker for an existing user. Returns True on success."""
    if not USERS_FILE.exists():
        return False
    with _USERS_WRITE_LOCK:
        users = load_users()
        if username not in users:
            return False
        users[username]["avatar"] = avatar
        _write_users(users)
    return True


# ---------------------------------------------------------------------------
# Avatar image files — stored next to the user store, keyed by user id
# ---------------------------------------------------------------------------

# Extensions are derived from server-side content sniffing, never from the
# uploaded filename, so this list is also the full set of files we may serve.
AVATAR_EXTENSIONS = ("png", "jpg", "webp")


def _avatar_dir() -> Path:
    # Resolved lazily so tests that monkeypatch AUTH_DIR keep avatars isolated.
    return AUTH_DIR / "avatars"


def get_avatar_file(user_id: str) -> Path | None:
    """Return the stored avatar image for ``user_id``, or None."""
    for ext in AVATAR_EXTENSIONS:
        candidate = _avatar_dir() / f"{user_id}.{ext}"
        if candidate.is_file():
            return candidate
    return None


def save_avatar_file(user_id: str, data: bytes, ext: str) -> Path:
    """Atomically persist an avatar image, replacing any previous one."""
    if ext not in AVATAR_EXTENSIONS:
        raise ValueError(f"Unsupported avatar extension: {ext!r}")
    directory = _avatar_dir()
    directory.mkdir(parents=True, exist_ok=True)
    target = directory / f"{user_id}.{ext}"
    tmp = directory / f"{user_id}.{ext}.tmp"
    tmp.write_bytes(data)
    tmp.replace(target)
    # A re-upload may change the extension; drop stale siblings.
    for other in AVATAR_EXTENSIONS:
        if other != ext:
            (directory / f"{user_id}.{other}").unlink(missing_ok=True)
    return target


def delete_avatar_file(user_id: str) -> None:
    for ext in AVATAR_EXTENSIONS:
        (_avatar_dir() / f"{user_id}.{ext}").unlink(missing_ok=True)


def set_role(username: str, role: Role) -> bool:
    if role not in VALID_ROLES:
        raise ValueError(f"role must be one of {sorted(VALID_ROLES)}")
    if not USERS_FILE.exists():
        return False
    with _USERS_WRITE_LOCK:
        users = load_users()
        if username not in users:
            return False
        users[username]["role"] = role
        users[username]["token_version"] = max(1, int(users[username].get("token_version", 1))) + 1
        _write_users(users)
    return True


def set_preset(
    username: str, preset: AccountPreset, *, expected_user_id: str | None = None
) -> bool:
    """Update an account's configuration preset without changing its role."""
    if preset not in {"standard", "learner", "custom"}:
        raise ValueError("preset must be 'standard', 'learner', or 'custom'")
    if not USERS_FILE.exists():
        return False
    with _USERS_WRITE_LOCK:
        users = load_users()
        if username not in users:
            return False
        if (
            expected_user_id is not None
            and str(users[username].get("id") or "") != expected_user_id
        ):
            return False
        users[username]["preset"] = preset
        _write_users(users)
    return True


def load_or_create_auth_secret() -> str:
    migrate_legacy_multi_user_tree()

    def initial_secret() -> str:
        if LEGACY_SECRET_FILE.is_file() and LEGACY_SECRET_FILE != SECRET_FILE:
            legacy = read_protected_text(LEGACY_SECRET_FILE).strip()
            if legacy:
                return legacy
        return secrets.token_hex(32)

    secret = read_protected_text(SECRET_FILE, create=initial_secret).strip()
    if not secret:
        raise ValueError("The local signing credential is empty")
    return secret
