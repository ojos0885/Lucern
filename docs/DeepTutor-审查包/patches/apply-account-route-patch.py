"""Expose the backend account page at the frontend origin.

Why
---
DeepTutor ships a prebuilt Next.js standalone app. Its `public/` folder is
served from a build-time file list, and any `.html` request is taken over by
the app shell, so dropping `account.html` into `public/` never reaches users.
The password page therefore lives on the FastAPI backend (`GET /account`,
added by `apply-account-page-patch.py`) on port 8001.

This patch adds an `afterFiles` rewrite `/account -> http://127.0.0.1:8001/account`
to the Next routes manifest, so a signed-in user can open
`http://127.0.0.1:3782/account` and stay inside the app origin.

The manifest exists twice:
  * packaged:  <site-packages>/deeptutor_web/.next/routes-manifest.json
  * runtime:   <home>/data/user/runtime/web/.next/routes-manifest.json
The runtime copy is regenerated from the packaged one whenever the packaged
`server.js` mtime changes (i.e. after an upgrade), so both must be patched.

Usage
-----
    python patches/apply-account-route-patch.py --check
    python patches/apply-account-route-patch.py
    python patches/apply-account-route-patch.py --revert

Idempotent: re-running is a no-op. Re-run after `pip install -U deeptutor`.
"""

from __future__ import annotations

import os
import argparse
import json
import shutil
import sys
from datetime import datetime
from pathlib import Path


def _home_root() -> Path:
    """Install root: DEEPTUTOR_HOME when set, else the directory above patches/."""
    override = os.environ.get("DEEPTUTOR_HOME")
    return Path(override).resolve() if override else Path(__file__).resolve().parents[1]


HOME = _home_root()
TARGET_PORT = "8001"
SOURCE = "/account"
DESTINATION = f"http://127.0.0.1:{TARGET_PORT}/account"
MARKER = "deeptutor-account-route"


def manifest_paths() -> list[Path]:
    paths: list[Path] = []
    staged = os.environ.get("DEEPTUTOR_WEB_TEMPLATE")
    if staged:
        target = Path(staged) / ".next" / "routes-manifest.json"
        return [target] if target.exists() else []
    packaged = HOME / ".venv" / "Lib" / "site-packages" / "deeptutor_web" / ".next" / "routes-manifest.json"
    if not packaged.exists():
        packaged = next(
            (p for p in (HOME / ".venv" / "lib").glob("python*/site-packages/deeptutor_web/.next/routes-manifest.json")),
            packaged,
        )
    runtime = HOME / "data" / "user" / "runtime" / "web" / ".next" / "routes-manifest.json"
    for p in (packaged, runtime):
        if p.exists():
            paths.append(p)
    return paths


def has_rewrite(manifest: dict) -> bool:
    """True only when /account points at *our* backend, not merely exists.

    A rewrite with the right source and a wrong destination (another port,
    another path) sends the browser to a dead page while every "applied" check
    still passes — that is exactly what a reviewer should not have to catch.
    """
    rewrites = manifest.get("rewrites") or {}
    for bucket in ("afterFiles", "beforeFiles", "fallback"):
        for entry in rewrites.get(bucket) or []:
            if entry.get("source") == SOURCE and entry.get("destination") == DESTINATION:
                return True
    return False


def add_rewrite(manifest: dict) -> None:
    rewrites = manifest.setdefault("rewrites", {})
    for bucket in ("beforeFiles", "afterFiles", "fallback"):
        rewrites.setdefault(bucket, [])

    def keep(entry: dict) -> bool:
        return entry.get("source") != SOURCE

    for bucket in ("beforeFiles", "afterFiles", "fallback"):
        rewrites[bucket] = [e for e in rewrites[bucket] if keep(e)]

    entry = {"source": SOURCE, "destination": DESTINATION}
    rewrites["afterFiles"].append(entry)


def remove_rewrite(manifest: dict) -> None:
    rewrites = manifest.get("rewrites") or {}
    for bucket in ("beforeFiles", "afterFiles", "fallback"):
        rewrites[bucket] = [e for e in rewrites.get(bucket) or [] if e.get("source") != SOURCE]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--revert", action="store_true")
    args = ap.parse_args()

    paths = manifest_paths()
    if not paths:
        print("ERROR: no routes-manifest.json found under .venv", file=sys.stderr)
        return 1

    pending = False
    for path in paths:
        manifest = json.loads(path.read_text(encoding="utf-8"))
        applied = has_rewrite(manifest)
        if args.check:
            print(f"{path}: {'applied' if applied else 'NOT applied'}")
            pending = pending or not applied == args.revert
            continue
        if args.revert:
            if not applied:
                print(f"{path}: nothing to revert")
                continue
            remove_rewrite(manifest)
        else:
            if applied:
                print(f"{path}: already applied")
                continue
            backup = path.with_name(
                path.name + ".bak-" + datetime.now().strftime("%Y%m%d%H%M%S")
            )
            shutil.copy2(path, backup)
            add_rewrite(manifest)
            print(f"{path}: {'reverted' if args.revert else 'applied'} (backup {backup.name})")
        path.write_text(json.dumps(manifest, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")

    if args.check:
        ok = all(
            has_rewrite(json.loads(p.read_text(encoding="utf-8"))) == (not args.revert)
            for p in paths
        )
        print("applied" if ok else "not applied")
        return 0 if ok else 1
    print("restart required: stop and start DeepTutor to reload the Next routes manifest")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())