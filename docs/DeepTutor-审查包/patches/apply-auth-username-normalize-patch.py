"""Make DeepTutor's built-in login tolerant of how people actually type emails.

Symptoms
--------
Registration accepts an email (validator strips surrounding whitespace), but the
login endpoint does neither trimming nor case folding:

    record = users.get(username)          # exact string match

So a leading/trailing space (password manager paste, touch keyboard) or a
different capitalisation of the same address produces a plain 401 while the
account obviously exists — the classic "I registered but cannot log in" trap.

Fix
---
1. `LoginRequest.username` validator: strip() like RegisterRequest does.
2. `authenticate()`: resolve the record by exact match first, then by a
   stripped + casefolded key, before falling back to password validation.

Patch hygiene
-------------
* ``--check`` is strictly read-only: it never writes and never creates backups.
* ``--revert`` applies the *inverse* edit (patched text → original text) instead
  of restoring a whole-file ``.orig`` snapshot.  Several patches touch the same
  files (auth.py is shared with the self-service patch), so restoring a shared
  snapshot would silently roll back somebody else's feature.
* No backup files are created, so two patches can never collide on ``.orig``.

Usage
-----
    python apply-auth-username-normalize-patch.py [--home PATH] [--check] [--revert]
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

ORIGINAL_LOGIN_MODEL = '''class LoginRequest(BaseModel):
    """Payload for the POST /login endpoint."""

    username: str
    password: str
'''

PATCHED_LOGIN_MODEL = '''class LoginRequest(BaseModel):
    """Payload for the POST /login endpoint."""

    username: str
    password: str

    # DEEPTUTOR_PATCH: auth_username_normalize
    @field_validator("username")
    @classmethod
    def username_valid(cls, v: str) -> str:
        return v.strip()
'''

ORIGINAL_LOOKUP = '''    record = users.get(username)
    if not record:
        return None
'''

PATCHED_LOOKUP = '''    record = users.get(username)
    if not record:
        # DEEPTUTOR_PATCH: auth_username_normalize
        # Emails are case-insensitive in practice; accept the variants a
        # keyboard, autofill or password manager produces.
        wanted = username.strip().casefold()
        for stored_name, stored_record in users.items():
            if str(stored_name).strip().casefold() == wanted:
                record = stored_record
                username = stored_name
                break
    if not record:
        return None
'''

MARKER = "DEEPTUTOR_PATCH: auth_username_normalize"

# (file, original, patched)
EDITS = (
    ("deeptutor/api/routers/auth.py", ORIGINAL_LOGIN_MODEL, PATCHED_LOGIN_MODEL),
    ("deeptutor/services/auth.py", ORIGINAL_LOOKUP, PATCHED_LOOKUP),
)


def find(home: Path, rel: str) -> Path:
    for pattern in (f".venv/Lib/site-packages/{rel}", f".venv/lib/*/site-packages/{rel}"):
        hits = sorted(home.glob(pattern))
        if hits:
            return hits[0]
    raise SystemExit(f"{rel} not found under {home}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--home", type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument("--check", action="store_true", help="report status only (read-only)")
    parser.add_argument("--revert", action="store_true", help="undo only this patch's edits")
    args = parser.parse_args(argv)

    targets = [(find(args.home, rel), original, patched) for rel, original, patched in EDITS]
    router_text = targets[0][0].read_text(encoding="utf-8")
    applied = MARKER in router_text

    if args.check:
        print(f"apply-auth-username-normalize: {'applied' if applied else 'not applied'}")
        return 0 if applied else 1

    if args.revert:
        if not applied:
            print("not applied — nothing to revert")
            return 0
        for path, original, patched in targets:
            text = path.read_text(encoding="utf-8")
            if patched not in text:
                continue
            path.write_text(text.replace(patched, original, 1), encoding="utf-8")
            print(f"reverted {path}")
        return 0

    if applied:
        print("already patched — nothing to do")
        return 0

    for path, original, patched in targets:
        text = path.read_text(encoding="utf-8")
        if original not in text:
            print(f"unexpected auth layout in {path} (upstream changed); aborting")
            return 1
        path.write_text(text.replace(original, patched, 1), encoding="utf-8")
        print(f"patched -> {path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
