#!/usr/bin/env python
"""Set ``lang="zh-CN"`` on the prebuilt DeepTutor pages.

Why
---
Every prebuilt page ships ``<html lang="en">`` even though the UI is Chinese.
Edge sees a Chinese page declared as English and offers "translate this page?",
whose bubble covers the sidebar on first open.

The pages are static HTML inside the Next.js build, so this is a plain string
edit of the first ``lang="en"`` attribute in each file.  It has to be applied to
both copies (packaged + runtime), the same way the other front-end patches work.

Usage::

    python apply-html-lang-patch.py            # apply (idempotent)
    python apply-html-lang-patch.py --check    # 0 = already applied, 1 = needs applying
    python apply-html-lang-patch.py --revert   # put lang="en" back
    python apply-html-lang-patch.py --home <install root>
"""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

FROM_ATTR = 'lang="en"'
TO_ATTR = 'lang="zh-CN"'
# The root layout is compiled into a server chunk; prerendered pages copy it into
# their .html, but dynamic routes (login, chat …) re-render through this chunk.
FROM_JS = 'lang:"en"'
TO_JS = 'lang:"zh-CN"'

REL_ROOTS = (
    ".venv/Lib/site-packages/deeptutor_web/.next/server",
    "data/user/runtime/web/.next/server",
)


def _home_root(explicit: str | None) -> Path:
    if explicit:
        return Path(explicit).resolve()
    override = os.environ.get("DEEPTUTOR_HOME")
    if override:
        return Path(override).resolve()
    return Path(__file__).resolve().parents[1]


def _pages(home: Path) -> list[Path]:
    found: list[Path] = []
    # Staged deploy: dt-web-deploy.py copies the new build to
    # <site-packages>/deeptutor_web.new and patches it *before* stopping
    # services, so the stop window only carries the directory swap. When the
    # variable is unset the historical install-root search below is unchanged.
    staged = os.environ.get("DEEPTUTOR_WEB_TEMPLATE")
    roots = [Path(staged) / ".next" / "server"] if staged else [home / rel for rel in REL_ROOTS]
    for root in roots:
        if root.is_dir():
            found.extend(sorted(root.rglob("*.html")))
            found.extend(sorted(root.rglob("*.js")))
    return found


def _pending(home: Path) -> list[Path]:
    pending = []
    for path in _pages(home):
        text = path.read_text(encoding="utf-8", errors="ignore")
        if FROM_ATTR in text or FROM_JS in text:
            pending.append(path)
    return pending


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--home", help="DeepTutor install root")
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--check", action="store_true", help="report only")
    group.add_argument("--revert", action="store_true", help="put lang=en back")
    args = parser.parse_args(argv)

    home = _home_root(args.home)
    if not home.is_dir():
        print(f"install root not found: {home}")
        return 2

    src, dst = ((TO_ATTR, FROM_ATTR), (TO_JS, FROM_JS)) if args.revert else ((FROM_ATTR, TO_ATTR), (FROM_JS, TO_JS))
    (src_html, dst_html), (src_js, dst_js) = src, dst

    targets = []
    for path in _pages(home):
        text = path.read_text(encoding="utf-8", errors="ignore")
        if src_html in text or src_js in text:
            targets.append(path)

    if not targets:
        print("applied" if not args.revert else "reverted (nothing to do)")
        return 0

    if args.check:
        print(f"would update {len(targets)} file(s)")
        return 1

    for path in targets:
        text = path.read_text(encoding="utf-8")
        text = text.replace(src_html, dst_html).replace(src_js, dst_js)
        path.write_text(text, encoding="utf-8")
    print(f"updated {len(targets)} file(s)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
