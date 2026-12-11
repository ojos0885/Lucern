"""Enable self-service registration + password change endpoints.

Idempotent; re-apply after a deeptutor upgrade (pip/uv install).

* ``auth.json`` gains an ``allow_registration`` switch (default false) so the
  first-admin bootstrap can be relaxed into open sign-up;
* ``PUT /api/auth/password`` — signed-in user changes their own password;
* ``PUT /api/auth/users/{username}/password`` — admin resets a user's password.

Patch hygiene
-------------
* ``--check`` is strictly read-only. It never writes files and never creates
  backups (the previous version created ``.orig`` files before checking, which
  made a "check" mutate the install).
* ``--revert`` applies the *inverse* edit list (new text → original text). The
  three patched files are shared with other patches (``auth.py`` also carries
  the username-normalisation fix), so restoring a whole-file snapshot would
  silently roll back unrelated features.
* Backups, when created, are per-patch (``*.orig-auth_self_service``) so two
  patches can never overwrite each other's recovery copy.

Usage:  python apply-auth-self-service-patch.py [--check|--revert]
"""

from __future__ import annotations

import os
import argparse
import shutil
import sys
from pathlib import Path


def _home_root() -> Path:
    """Install root: DEEPTUTOR_HOME when set, else the directory above patches/."""
    override = os.environ.get("DEEPTUTOR_HOME")
    return Path(override).resolve() if override else Path(__file__).resolve().parents[1]


SITE = _home_root() / ".venv" / "Lib" / "site-packages"
RUNTIME = SITE / "deeptutor" / "services" / "config" / "runtime_settings.py"
AUTH_SERVICE = SITE / "deeptutor" / "services" / "auth.py"
AUTH_ROUTER = SITE / "deeptutor" / "api" / "routers" / "auth.py"

BACKUP_SUFFIX = ".orig-auth_self_service"
MARKER = "DEEPTUTOR_PATCH: auth_self_service"

DEFAULT_OLD = '''    "cookie_secure": False,
    "private_login_hosts": [],
}'''
DEFAULT_NEW = '''    "cookie_secure": False,
    "private_login_hosts": [],
    "allow_registration": False,
}'''

NORMALIZE_OLD = '''            "private_login_hosts": _host_list(settings.get("private_login_hosts")),
        }'''
NORMALIZE_NEW = '''            "private_login_hosts": _host_list(settings.get("private_login_hosts")),
            # DEEPTUTOR_PATCH: auth_self_service
            "allow_registration": _coerce_bool(settings.get("allow_registration"), False),
        }'''

FLAG_OLD = 'AUTH_ENABLED: bool = bool(_AUTH_SETTINGS["enabled"])'
FLAG_NEW = '''AUTH_ENABLED: bool = bool(_AUTH_SETTINGS["enabled"])
# DEEPTUTOR_PATCH: auth_self_service — open sign-up even after the first admin.
ALLOW_REGISTRATION: bool = bool(_AUTH_SETTINGS.get("allow_registration", False))'''

SET_PW_ANCHOR = "def set_avatar(username: str, avatar: str) -> bool:"
SET_PW_BLOCK = '''def set_password(username: str, plain_password: str) -> bool:
    """Replace a user's password hash in place. Returns True on success.

    DEEPTUTOR_PATCH: auth_self_service
    """
    from deeptutor.multi_user.identity import load_users, save_user

    users = load_users(AUTH_USERNAME, AUTH_PASSWORD_HASH)
    record = users.get(username)
    if record is None:
        return False
    save_user(
        username,
        hash_password(plain_password),
        role=str(record.get("role") or "user"),
        preset=str(record.get("preset") or "standard"),
    )
    logger.info("Password updated for user '%s'", username)
    return True


'''

IMPORT_OLD = """from deeptutor.services.auth import (
    AUTH_ENABLED,
    POCKETBASE_ENABLED,"""
IMPORT_NEW = """from deeptutor.services.auth import (
    AUTH_ENABLED,
    ALLOW_REGISTRATION,
    POCKETBASE_ENABLED,"""

IMPORT2_OLD = """    set_learner_profile,
    set_role,
)"""
IMPORT2_NEW = """    set_learner_profile,
    set_password,
    set_role,
)"""

PB_GUARD_OLD = """        if not is_first_user():
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Self-registration is closed. Ask an administrator to create your account.",
            )"""
PB_GUARD_NEW = """        if not is_first_user() and not ALLOW_REGISTRATION:  # DEEPTUTOR_PATCH: auth_self_service
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Self-registration is closed. Ask an administrator to create your account.",
            )"""

STD_GUARD_OLD = """    # Standard mode — only allowed before the first admin exists.
    if not is_first_user():"""
STD_GUARD_NEW = """    # Standard mode — allowed before the first admin exists, or when the
    # operator turned on open sign-up (auth.json: allow_registration=true).
    if not is_first_user() and not ALLOW_REGISTRATION:  # DEEPTUTOR_PATCH: auth_self_service"""

ENDPOINTS_ANCHOR = """# ---------------------------------------------------------------------------
# Profile endpoints (any authenticated user, self-service)
# ---------------------------------------------------------------------------"""

ENDPOINTS_NEW = '''# ---------------------------------------------------------------------------
# Password management (DEEPTUTOR_PATCH: auth_self_service)
# ---------------------------------------------------------------------------


BCRYPT_MAX_BYTES = 72  # bcrypt truncates/rejects above this; reject instead


def _check_password_bytes(value: str) -> str:
    """Reject passwords bcrypt cannot hash, with a clear 422 instead of a 500."""
    if len(value.encode("utf-8")) > BCRYPT_MAX_BYTES:
        raise ValueError(f"Password must be at most {BCRYPT_MAX_BYTES} bytes in UTF-8")
    return value


class ChangePasswordRequest(BaseModel):
    """Payload for the self-service password change."""

    current_password: str = Field(min_length=1)
    new_password: str = Field(min_length=8, max_length=256)

    @field_validator("new_password")
    @classmethod
    def new_password_valid(cls, v: str) -> str:
        if len(v) < 8:
            raise ValueError("Password must be at least 8 characters")
        return _check_password_bytes(v)


class AdminResetPasswordRequest(BaseModel):
    """Payload for an administrator resetting another user's password."""

    new_password: str = Field(min_length=8, max_length=256)

    @field_validator("new_password")
    @classmethod
    def new_password_valid(cls, v: str) -> str:
        if len(v) < 8:
            raise ValueError("Password must be at least 8 characters")
        return _check_password_bytes(v)


@router.put("/password")
async def change_password(
    body: ChangePasswordRequest,
    payload: TokenPayload | None = Depends(require_auth),
) -> dict:
    """Change the signed-in user's own password."""
    current = _require_profile_identity(payload)
    if authenticate(current.username, body.current_password) is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Current password is incorrect",
        )
    if not set_password(current.username, body.new_password):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found")
    return {"ok": True}


@router.put("/users/{username}/password")
async def admin_reset_password(
    username: str,
    body: AdminResetPasswordRequest,
    _current: TokenPayload = Depends(require_admin),
) -> dict:
    """Admin-only: reset another account's password."""
    if not AUTH_ENABLED:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Auth is disabled — password management is not available.",
        )
    if not set_password(username, body.new_password):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found")
    return {"ok": True}


'''

PROFILE_ANCHOR = """# ---------------------------------------------------------------------------
# Profile endpoints (any authenticated user, self-service)
# ---------------------------------------------------------------------------"""

# (label, path, original, patched)
STEPS = (
    ("runtime_settings: default allow_registration", RUNTIME, DEFAULT_OLD, DEFAULT_NEW),
    ("runtime_settings: normalize allow_registration", RUNTIME, NORMALIZE_OLD, NORMALIZE_NEW),
    ("auth service: ALLOW_REGISTRATION flag", AUTH_SERVICE, FLAG_OLD, FLAG_NEW),
    ("auth service: set_password()", AUTH_SERVICE, SET_PW_ANCHOR, SET_PW_BLOCK + SET_PW_ANCHOR),
    ("router: import ALLOW_REGISTRATION", AUTH_ROUTER, IMPORT_OLD, IMPORT_NEW),
    ("router: import set_password", AUTH_ROUTER, IMPORT2_OLD, IMPORT2_NEW),
    ("router: PocketBase register guard", AUTH_ROUTER, PB_GUARD_OLD, PB_GUARD_NEW),
    ("router: standard register guard", AUTH_ROUTER, STD_GUARD_OLD, STD_GUARD_NEW),
    ("router: password endpoints", AUTH_ROUTER, ENDPOINTS_ANCHOR, ENDPOINTS_NEW + ENDPOINTS_ANCHOR),
)


def _write(path: Path, text: str) -> None:
    path.write_text(text, encoding="utf-8")


def _backup_once(path: Path) -> None:
    backup = Path(str(path) + BACKUP_SUFFIX)
    if not backup.exists():
        shutil.copyfile(path, backup)


def apply() -> int:
    backups: dict[Path, str] = {}
    for _, path, _, _ in STEPS:
        backups.setdefault(path, path.read_text(encoding="utf-8"))

    changed: list[str] = []
    for label, path, old, new in STEPS:
        text = path.read_text(encoding="utf-8")
        if new in text:
            continue
        if old not in text:
            print(f"anchor not found in {path}: {old[:60]!r}")
            return 1
        _write(path, text.replace(old, new, 1))
        changed.append(label)

    if changed:
        for path in backups:
            _backup_once(path)
        print("applied:")
        for item in changed:
            print("  " + item)
    else:
        print("already applied")
    return 0


def revert() -> int:
    changed: list[str] = []
    for label, path, old, new in reversed(STEPS):
        text = path.read_text(encoding="utf-8")
        if new not in text:
            continue
        _write(path, text.replace(new, old, 1))
        changed.append(label)

    if changed:
        print("reverted:")
        for item in changed:
            print("  " + item)
    else:
        print("not applied — nothing to revert")
    return 0


def check() -> int:
    runtime_text = RUNTIME.read_text(encoding="utf-8")
    service_text = AUTH_SERVICE.read_text(encoding="utf-8")
    router_text = AUTH_ROUTER.read_text(encoding="utf-8")
    ok = (
        "allow_registration" in runtime_text
        and "ALLOW_REGISTRATION" in service_text
        and "change_password" in router_text
    )
    print("apply-auth-self-service: " + ("applied" if ok else "not applied"))
    return 0 if ok else 1


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="report status only (read-only)")
    parser.add_argument("--revert", action="store_true", help="undo only this patch's edits")
    args = parser.parse_args(argv)

    if args.check:
        return check()
    if args.revert:
        return revert()
    return apply()


if __name__ == "__main__":
    raise SystemExit(main())