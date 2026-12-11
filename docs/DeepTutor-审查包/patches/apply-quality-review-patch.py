#!/usr/bin/env python
"""Install the import-quality spot-check backend (task T10) into site-packages.

Why a patch: ``pip install -U deeptutor`` replaces site-packages and silently
drops anything that is not in the wheel. This feature is two new files plus one
router registration, so without this script a later upgrade would take the
``/api/quality-review`` routes away while the web build still shows the panel —
a panel that can only fail.

What it installs (sources come from the ``dt-src`` checkout this workspace
already builds from, so source and runtime cannot disagree):

* ``deeptutor/quality/`` — sampling, per-page rule candidates, the append-only
  JSONL verdict log and the summary math;
* ``deeptutor/api/routers/quality.py`` — the HTTP adapter;
* ``deeptutor/api/main.py`` — one import line plus ``include_router`` with the
  same auth dependency as ``knowledge.router`` (it reads the same ``raw/``).

The review log itself lives in runtime data (``data/quality-review/<kb>/``),
never in site-packages, so re-applying this patch never touches a verdict.

Usage (from the install root, or pass --home):
    python patches/apply-quality-review-patch.py            # apply if needed
    python patches/apply-quality-review-patch.py --check    # report only
    python patches/apply-quality-review-patch.py --revert   # remove the wiring

Exit codes: 0 = applied / already applied / reverted, 1 = could not patch.
"""

from __future__ import annotations

import argparse
import os
import shutil
from pathlib import Path

MARKER = "quality_review.router"
IMPORT_LINE = "    quality as quality_review,\n"
ROUTER_BLOCK = '''app.include_router(knowledge.router, prefix="/api", tags=["knowledge-bases"], dependencies=_auth)
# Import-quality spot checks (T10) read the same KB raw/ files as the
# knowledge-base routes, so they carry the same surface gate.
app.include_router(
    quality_review.router,
    prefix="/api/quality-review",
    tags=["quality-review"],
    dependencies=_auth,
)
'''

FILES = (
    ("deeptutor/quality/__init__.py", "deeptutor/quality/__init__.py"),
    ("deeptutor/quality/review.py", "deeptutor/quality/review.py"),
    ("deeptutor/api/routers/quality.py", "deeptutor/api/routers/quality.py"),
)


def _home_root(value: str | None) -> Path:
    if value:
        return Path(value).resolve()
    override = os.environ.get("DEEPTUTOR_HOME")
    if override:
        return Path(override).resolve()
    return Path(__file__).resolve().parents[1]


def _src_root(args: argparse.Namespace, home: Path) -> Path:
    if args.src:
        return Path(args.src).resolve()
    candidate = (home.parent / "dt-src").resolve()
    return candidate


def _installed_review(home: Path) -> Path:
    return home / ".venv" / "Lib" / "site-packages" / "deeptutor" / "quality" / "review.py"


def _main_py(home: Path) -> Path:
    return home / ".venv" / "Lib" / "site-packages" / "deeptutor" / "api" / "main.py"


def _wired(text: str) -> bool:
    return MARKER in text


def _check(home: Path, src: Path) -> int:
    missing = [rel for rel, _dest in FILES if not (src / rel).is_file()]
    if missing:
        print(f"source files missing under {src}: {', '.join(missing)}")
        return 1
    review = _installed_review(home)
    main = _main_py(home)
    if not main.is_file():
        print(f"site-packages main.py not found: {main}")
        return 1
    if not review.is_file():
        print("not applied: deeptutor/quality/review.py is absent from site-packages")
        return 0
    if not _wired(main.read_text(encoding="utf-8")):
        print("not applied: site-packages api/main.py has no quality_review.router")
        return 0
    # Copied files must match their source, or a fix in dt-src never reached
    # the running process.
    stale = [
        rel
        for rel, dest in FILES
        if (src / rel).read_bytes() != (home / ".venv" / "Lib" / "site-packages" / dest).read_bytes()
    ]
    if stale:
        print(f"applied but stale: {', '.join(stale)} (re-run to copy)")
        return 0
    print("already patched")
    return 0


def _apply(home: Path, src: Path) -> int:
    site = home / ".venv" / "Lib" / "site-packages"
    for rel, dest in FILES:
        source = src / rel
        if not source.is_file():
            print(f"source missing: {source}")
            return 1
        target = site / dest
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, target)
    main = _main_py(home)
    text = main.read_text(encoding="utf-8")
    if not _wired(text):
        anchor = 'from deeptutor.api.routers import (\n    tools as tools_router,\n)'
        import_anchor = "\n    reading,\n"
        if import_anchor not in text:
            print("could not find the router import block in api/main.py")
            return 1
        text = text.replace(import_anchor, f"\n{IMPORT_LINE}    reading,\n", 1)
        knowledge = 'app.include_router(knowledge.router, prefix="/api", tags=["knowledge-bases"], dependencies=_auth)\n'
        if knowledge not in text:
            print("could not find the knowledge.router registration in api/main.py")
            return 1
        text = text.replace(knowledge, ROUTER_BLOCK, 1)
        main.write_text(text, encoding="utf-8")
    print("applied")
    return 0


def _revert(home: Path) -> int:
    site = home / ".venv" / "Lib" / "site-packages"
    main = _main_py(home)
    text = main.read_text(encoding="utf-8")
    if _wired(text):
        text = text.replace(ROUTER_BLOCK, 'app.include_router(knowledge.router, prefix="/api", tags=["knowledge-bases"], dependencies=_auth)\n', 1)
        text = text.replace(f"\n{IMPORT_LINE}    reading,\n", "\n    reading,\n", 1)
        main.write_text(text, encoding="utf-8")
    for _rel, dest in FILES:
        target = site / dest
        if target.is_file():
            target.unlink()
    quality_dir = site / "deeptutor" / "quality"
    if quality_dir.is_dir() and not any(quality_dir.iterdir()):
        quality_dir.rmdir()
    # Verdicts are runtime data and stay untouched by design.
    print("reverted (review log kept under data/quality-review)")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    parser.add_argument("--revert", action="store_true")
    parser.add_argument("--home", default="")
    parser.add_argument("--src", default="")
    args = parser.parse_args()
    home = _home_root(args.home or None)
    src = _src_root(args, home)
    if args.check:
        return _check(home, src)
    if args.revert:
        return _revert(home)
    return _apply(home, src)


if __name__ == "__main__":
    raise SystemExit(main())
