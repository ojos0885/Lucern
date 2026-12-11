"""Add a "修改密码" entry to the profile page.

Why
---
DeepTutor 1.6.15 has no password-change UI anywhere in the shipped Next build
(`grep` over every chunk finds no such page, and the settings sections contain
no `account`/`password` route). The backend page patched in by
`apply-account-page-patch.py` (served at `/account`, reachable from the app
origin via `apply-account-route-patch.py`) needs a discoverable entry point.

This patch appends one anchor card to the profile page bundle, right above the
"Sign out" card:

    修改密码 / 设置一个新的登录密码  ->  /account

Scope
-----
Only `app/(utility)/profile/page-*.js` is touched. The bundle exists twice:
  * packaged:  <site-packages>/deeptutor_web
  * runtime:   <home>/data/user/runtime/web
The runtime copy is regenerated from the packaged one after an upgrade, so both
are patched.

Idempotency
-----------
Detection is based on the *link* (`href:"/account"`), never on the card's
wording. An earlier revision of this patch keyed on the English subtitle and
therefore injected a second card once the subtitle was translated to Chinese;
`--check` silently reported "applied" while the page showed two entries.
`apply()` now also refuses to add a card when one already exists, and
`--revert` removes every injected card (not just the first).

Usage
-----
    python patches/apply-profile-password-link-patch.py --check
    python patches/apply-profile-password-link-patch.py
    python patches/apply-profile-password-link-patch.py --revert

Re-run after `pip install -U deeptutor` (a new build ships a new page chunk
hash, so the old patch simply no longer applies and this script prints a
warning instead of corrupting anything).
"""

from __future__ import annotations

import argparse
import os
import shutil
import sys
from datetime import datetime
from pathlib import Path

ANCHOR = (
    '(0,a.jsxs)("div",{className:"mt-4 flex items-center justify-between '
    'rounded-2xl border border-[var(--border)] bg-[var(--card)] p-6 shadow-sm",children:['
)

INJECT_START = '(0,a.jsxs)("a",{href:"/account"'

INJECT = (
    INJECT_START
    + ',className:"mt-4 flex items-center justify-between '
    'rounded-2xl border border-[var(--border)] bg-[var(--card)] p-6 shadow-sm '
    'transition-colors hover:bg-[var(--muted)]",children:[(0,a.jsxs)("div",{children:['
    '(0,a.jsx)("h2",{className:"text-sm font-semibold text-[var(--foreground)]",'
    'children:r("修改密码")}),(0,a.jsx)("p",{className:"mt-0.5 text-sm text-[var(--muted-foreground)]",'
    'children:"设置一个新的登录密码"})]}),(0,a.jsx)("span",{className:'
    '"text-sm text-[var(--muted-foreground)]",children:"→"})]}),'
)

# Anything that links to /account inside the profile bundle is "our" card,
# regardless of the wording used by the revision that injected it.
CARD_MARK = 'href:"/account"'


def _home_root() -> Path:
    """Install root: DEEPTUTOR_HOME when set, else the directory above patches/."""
    override = os.environ.get("DEEPTUTOR_HOME")
    return Path(override).resolve() if override else Path(__file__).resolve().parents[1]


HOME = _home_root()


def profile_chunks() -> list[Path]:
    staged = os.environ.get("DEEPTUTOR_WEB_TEMPLATE")
    roots = [Path(staged)] if staged else [
        HOME / ".venv" / "Lib" / "site-packages" / "deeptutor_web",
        HOME / "data" / "user" / "runtime" / "web",
    ]
    hits: list[Path] = []
    for root in roots:
        if not root.exists():
            continue
        hits.extend(sorted(root.glob(".next/static/chunks/app/(utility)/profile/page-*.js")))
    return hits


def strip_cards(text: str) -> tuple[str, int]:
    """Remove every injected /account card. Returns (text, removed_count)."""
    removed = 0
    while True:
        i = text.find(INJECT_START)
        if i < 0:
            return text, removed
        j = text.find(ANCHOR, i)
        if j < 0:
            # No anchor after it: the card is the last thing in the chunk.
            return text[:i], removed + 1
        text = text[:i] + text[j:]
        removed += 1


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--revert", action="store_true")
    args = ap.parse_args()

    chunks = profile_chunks()
    if not chunks:
        print("ERROR: profile page chunk not found", file=sys.stderr)
        return 1

    ok = True
    for path in chunks:
        text = path.read_text(encoding="utf-8")
        cards = text.count(CARD_MARK)
        duplicate = cards > 1

        if args.check:
            state = "NOT applied" if cards == 0 else ("applied" if cards == 1 else f"applied {cards}x (DUPLICATE)")
            print(f"{path}: {state}")
            ok = ok and cards == 1
            continue

        if args.revert:
            if cards == 0:
                print(f"{path}: nothing to revert")
                continue
            cleaned, removed = strip_cards(text)
            path.write_text(cleaned, encoding="utf-8")
            print(f"{path}: reverted ({removed} card(s) removed)")
            continue

        if duplicate:
            cleaned, removed = strip_cards(text)
            text = cleaned
            print(f"{path}: removed {removed} duplicate card(s)")
        if text.count(CARD_MARK) == 1:
            if duplicate:
                path.write_text(text, encoding="utf-8")
                print(f"{path}: kept exactly one card")
            else:
                print(f"{path}: already applied")
            continue
        if ANCHOR not in text:
            print(f"{path}: anchor not found (page bundle changed?) — not patched", file=sys.stderr)
            ok = False
            continue
        backup = path.with_name(path.name + ".bak-" + datetime.now().strftime("%Y%m%d%H%M%S"))
        shutil.copy2(path, backup)
        path.write_text(text.replace(ANCHOR, INJECT + ANCHOR, 1), encoding="utf-8")
        print(f"{path}: applied (backup {backup.name})")

    if args.check:
        print("applied" if ok else "not applied")
        return 0 if ok else 1
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
