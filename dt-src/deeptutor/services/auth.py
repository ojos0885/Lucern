"""
Authentication service for DeepTutor.

Disabled by default (auth.enabled=false) so localhost users are unaffected.
When enabled, guards all API routes with JWT bearer tokens.

Quick setup (single user via data/user/settings/auth.json):
    1. Set enabled=true
    2. Set username=<your username>
    3. Generate a password hash:
           python -c "from deeptutor.services.auth import hash_password; print(hash_password('yourpassword'))"
       Paste the output into password_hash=<hash>

Multi-user setup (recommended):
    Enable auth and leave username/password_hash empty.
    Navigate to /register in the browser. The first user to register is granted
    admin privileges and can manage other users from /admin/users.

    Users are stored in data/user/auth_users.json:
        {
            "alice": {"hash": "$2b$12$...", "role": "admin", "created_at": "2026-..."},
            "bob":   {"hash": "$2b$12$...", "role": "user",  "created_at": "2026-..."}
        }
"""

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
import logging
from typing import Any

from deeptutor.multi_user.models import AccountPreset, Role
from deeptutor.services.config import load_auth_settings, load_integrations_settings

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Configuration — read once at import time from runtime JSON settings
# ---------------------------------------------------------------------------

_AUTH_SETTINGS = load_auth_settings()
_INTEGRATIONS_SETTINGS = load_integrations_settings()

AUTH_ENABLED: bool = bool(_AUTH_SETTINGS["enabled"])
# DEEPTUTOR_PATCH: auth_self_service — open sign-up even after the first admin.
ALLOW_REGISTRATION: bool = bool(_AUTH_SETTINGS.get("allow_registration", False))
AUTH_USERNAME: str = str(_AUTH_SETTINGS["username"])
AUTH_PASSWORD_HASH: str = str(_AUTH_SETTINGS["password_hash"])
AUTH_SECRET: str = ""
TOKEN_EXPIRE_HOURS: int = int(_AUTH_SETTINGS["token_expire_hours"])

# Historical remote accounts and conversation IDs cannot be adopted as local users.
if str(_INTEGRATIONS_SETTINGS.get("pocketbase_url") or "").strip():
    raise RuntimeError(
        "This installation uses retired PocketBase storage. Export the accounts and "
        "workspaces with the previous version and migrate them before clearing pocketbase_url."
    )

_ALGORITHM = "HS256"


if AUTH_ENABLED and not AUTH_SECRET:
    from deeptutor.multi_user.identity import load_or_create_auth_secret

    AUTH_SECRET = load_or_create_auth_secret()


# ---------------------------------------------------------------------------
# Token payload
# ---------------------------------------------------------------------------


@dataclass
class TokenPayload:
    """Decoded JWT payload."""

    username: str
    role: str
    user_id: str = ""
    device_credential_id: str = ""
    device_session_nonce: str = ""


# ---------------------------------------------------------------------------
# Password hashing — uses bcrypt directly (passlib is unmaintained for bcrypt 4+)
# ---------------------------------------------------------------------------


def hash_password(plain: str) -> str:
    """Hash a plaintext password. Use this to generate password hashes."""
    import bcrypt

    return bcrypt.hashpw(plain.encode(), bcrypt.gensalt()).decode()


def verify_password(plain: str, hashed: str) -> bool:
    """Verify a plaintext password against a stored bcrypt hash."""
    import bcrypt

    try:
        return bcrypt.checkpw(plain.encode(), hashed.encode())
    except Exception:
        return False


# ---------------------------------------------------------------------------
# User store — multi-user JSON store plus optional auth.json bootstrap user
# ---------------------------------------------------------------------------


def _make_user_record(
    hashed: str,
    role: str = "user",
    created_at: str = "",
    preset: str = "standard",
) -> dict[str, Any]:
    """Build a canonical user record dict for legacy callers/tests."""
    from deeptutor.multi_user.identity import new_user_id

    return {
        "id": new_user_id(),
        "hash": hashed,
        "role": role,
        "created_at": created_at or datetime.now(timezone.utc).isoformat(),
        "disabled": False,
        "avatar": "",
        "preset": preset,
    }


def _load_users() -> dict[str, dict]:
    """
    Load the user store, migrating old flat format if needed.

    Priority:
      1. multi-user identity store
      2. auth.json username + password_hash — single-user bootstrap user

    Old format: {"alice": "$2b$12$..."}
    New format: {"alice": {"hash": "...", "role": "admin", "created_at": "..."}}
    """
    from deeptutor.multi_user.identity import load_users

    return load_users(AUTH_USERNAME, AUTH_PASSWORD_HASH)


def is_first_user() -> bool:
    """Return True when no users exist yet (first registration will become admin)."""
    return len(_load_users()) == 0


def add_user(
    username: str,
    plain_password: str,
    role: Role = "user",
    preset: AccountPreset = "standard",
) -> None:
    """
    Add or update a user in data/user/auth_users.json.

    The role defaults to 'user'. Pass role='admin' to elevate. When the store
    is empty the first user is automatically promoted to 'admin' regardless of
    the role argument.

    Creates the file (and parent directories) if they don't exist.
    """
    from deeptutor.multi_user.identity import save_user

    record = save_user(
        username,
        hash_password(plain_password),
        role=role,
        preset=preset,
    )
    logger.info(
        "User '%s' saved with role=%r preset=%r",
        username,
        record.get("role", "user"),
        record.get("preset", "standard"),
    )


def list_users() -> list[dict]:
    """Return a list of user info dicts (username, role, created_at) — no hashes."""
    from deeptutor.multi_user.identity import list_user_info

    return list_user_info(AUTH_USERNAME, AUTH_PASSWORD_HASH)


def delete_user(username: str) -> bool:
    """
    Remove a user from the store. Returns True if the user existed.

    """
    from deeptutor.multi_user.identity import delete_user as _delete_user

    if not _delete_user(username):
        return False
    logger.info("User '%s' deleted", username)
    return True


def set_role(username: str, role: str) -> bool:
    """
    Change the role for an existing user. Returns True on success.

    Valid roles are the entries of ``VALID_ROLES``.
    """
    from deeptutor.multi_user.models import VALID_ROLES

    if role not in VALID_ROLES:
        raise ValueError(f"Invalid role: {role!r}. Must be one of {sorted(VALID_ROLES)}.")

    from deeptutor.multi_user.identity import set_role as _set_role

    if not _set_role(username, role):  # type: ignore[arg-type]
        return False
    logger.info(f"User '{username}' role updated to {role!r}")
    return True


def set_password(username: str, plain_password: str) -> bool:
    """Replace a user's password hash in place. Returns True on success.

    DEEPTUTOR_PATCH: auth_self_service
    """
    from deeptutor.multi_user.identity import load_users
    from deeptutor.multi_user.identity import set_password as update_hash

    users = load_users(AUTH_USERNAME, AUTH_PASSWORD_HASH)
    record = users.get(username)
    if record is None:
        return False
    if record.get("id") == "env-admin":
        # Converting the bootstrap overlay with save_user creates a new user ID
        # and can detach its workspace ownership. Keep the identity stable.
        raise ValueError("Bootstrap administrator password must be changed in auth settings")
    if update_hash(username, hash_password(plain_password)) is None:
        return False
    logger.info("Password updated for user '%s'", username)
    return True


def set_avatar(username: str, avatar: str) -> bool:
    """
    Update the avatar marker for an existing user. Returns True on success.

    The marker is either '' (deterministic fallback), 'icon:<name>:<color>',
    or 'img:<version>' (managed by the avatar upload endpoint).
    """
    from deeptutor.multi_user.identity import set_avatar as _set_avatar

    if not _set_avatar(username, avatar):
        return False
    logger.info("User '%s' avatar updated", username)
    return True


def get_user_info(username: str) -> dict | None:
    """Return the public info dict for a single user, or None if unknown."""
    for item in list_users():
        if item.get("username") == username:
            return item
    return None


def get_learner_profile(username: str) -> dict[str, Any] | None:
    """Return the structured learner profile for an existing account."""
    from deeptutor.multi_user.identity import get_learner_profile as _get_profile

    return _get_profile(username)


def set_learner_profile(username: str, profile: dict[str, Any] | None) -> dict[str, Any] | None:
    """Replace the structured learner profile for an existing account."""
    from deeptutor.multi_user.identity import set_learner_profile as _set_profile

    return _set_profile(username, profile)


# ---------------------------------------------------------------------------
# JWT
# ---------------------------------------------------------------------------


def create_token(
    username: str,
    role: str = "user",
    user_id: str | None = None,
    device_credential_id: str = "",
    device_session_nonce: str = "",
) -> str:
    """Create a signed JWT for the given username and role."""
    import jwt

    record = _load_users().get(username)
    if not user_id and isinstance(record, dict):
        user_id = str(record.get("id") or "")

    now = datetime.now(timezone.utc)
    payload: dict[str, Any] = {
        "sub": username,
        "role": role,
        "uid": user_id or "",
        "dcid": device_credential_id,
        "dcs": device_session_nonce,
        "exp": now + timedelta(hours=TOKEN_EXPIRE_HOURS),
        "iat": int(now.timestamp()),
    }
    if isinstance(record, dict):
        payload["tv"] = max(1, int(record.get("token_version", 1)))
    token = jwt.encode(payload, AUTH_SECRET, algorithm=_ALGORITHM)
    return token.decode("utf-8") if isinstance(token, bytes) else str(token)


def decode_token(token: str) -> TokenPayload | None:
    """Verify the JWT and check current account status and token-version revocation."""
    if not token:
        return None

    import jwt

    if not AUTH_SECRET:
        return None

    try:
        payload = jwt.decode(token, AUTH_SECRET, algorithms=[_ALGORITHM])
        username = payload.get("sub")
        if not username:
            return None
        username = str(username)
        users = _load_users()
        record = users.get(username)
        token_uid = str(payload.get("uid") or "")
        user_id = token_uid or (str(record.get("id") or "") if isinstance(record, dict) else "")

        from deeptutor.multi_user.identity import USERS_FILE, is_identity_revoked

        if is_identity_revoked(username, user_id, payload.get("iat")):
            return None

        if isinstance(record, dict):
            if bool(record.get("disabled", False)):
                return None
            record_uid = str(record.get("id") or "")
            if token_uid and record_uid and token_uid != record_uid:
                return None
            record_role = str(record.get("role") or "user")
            token_role = str(payload.get("role") or "user")
            if token_role != record_role:
                return None
            record_tv = max(1, int(record.get("token_version", 1)))
            raw_tv = payload.get("tv")
            if raw_tv is not None:
                try:
                    if int(raw_tv) != record_tv:
                        return None
                except (TypeError, ValueError):
                    return None
            elif record_tv > 1:
                return None
        elif USERS_FILE.exists() and payload.get("tv") is not None:
            # Account existed in the user store when token was minted and has since disappeared.
            return None

        device_credential_id = str(payload.get("dcid") or "")
        device_session_nonce = str(payload.get("dcs") or "")
        if device_credential_id:
            from deeptutor.multi_user.device_credentials import validate_device_token

            if not validate_device_token(
                user_id,
                device_credential_id,
                device_session_nonce,
            ):
                return None
        return TokenPayload(
            username=username,
            role=str(payload.get("role") or "user"),
            user_id=user_id,
            device_credential_id=device_credential_id,
            device_session_nonce=device_session_nonce,
        )
    except jwt.PyJWTError:
        return None


# ---------------------------------------------------------------------------
# Main auth entry point
# ---------------------------------------------------------------------------


def authenticate(username: str, password: str) -> TokenPayload | None:
    """
    Validate credentials. Returns a TokenPayload on success, None on failure.

    When auth is disabled, always returns a dummy admin payload so that
    callers don't need to special-case the disabled state.
    """
    if not AUTH_ENABLED:
        return TokenPayload(username=username or "local", role="admin", user_id="local-admin")

    users = _load_users()
    if not users:
        logger.warning(
            "No users configured — login will always fail. "
            "Navigate to /register to create your first account."
        )
        return None

    record = users.get(username)
    if not record:
        # DEEPTUTOR_PATCH: auth_username_normalize
        # Emails are case-insensitive in practice; accept the variants a
        # keyboard, autofill or password manager produces.
        wanted = username.strip().casefold()
        matches = [
            (name, value) for name, value in users.items() if str(name).strip().casefold() == wanted
        ]
        if len(matches) == 1:
            username, record = matches[0]
    if not record:
        return None

    if isinstance(record, dict) and bool(record.get("disabled", False)):
        logger.warning("Blocked login attempt for disabled user '%s'", username)
        return None

    hashed = record.get("hash", "") if isinstance(record, dict) else record
    if not verify_password(password, hashed):
        return None

    role = record.get("role", "user") if isinstance(record, dict) else "user"
    user_id = str(record.get("id") or "") if isinstance(record, dict) else ""
    return TokenPayload(username=username, role=role, user_id=user_id)


def authenticate_device(pairing_code: str, pin: str) -> TokenPayload | None:
    """Exchange a learner device credential for the account's normal JWT identity."""

    if not AUTH_ENABLED:
        return None
    from deeptutor.multi_user.device_credentials import begin_device_session

    session = begin_device_session(pairing_code, pin)
    if session is None:
        return None
    _view, username, role, user_id, session_nonce = session
    return TokenPayload(
        username=username,
        role=role,
        user_id=user_id,
        device_credential_id=str(_view["id"]),
        device_session_nonce=session_nonce,
    )
