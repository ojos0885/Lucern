"""Bust the browser cache for the patched profile-page chunk.

Next serves `/_next/static/**` with `Cache-Control: immutable`, and the profile
page chunk keeps its build-time hash after we inject the "修改密码" card.  Any
browser that already loaded the old chunk keeps the old bytes forever, so a
changed card never shows up even after a hard refresh of the HTML.

The chunk is therefore served under a versioned name (``<base>.vN.js``) and
every reference to it (prerendered HTML, RSC payloads, client-reference
manifest, page bundles) is rewritten to that name in both the packaged web
bundle and the runtime copy.

Whenever the chunk *contents* change, the version must change too — otherwise
browsers keep the cached bytes.  ``--bump`` does exactly that: it copies the
current newest chunk to the next version and repoints every reference.

Safety rules
------------
* ``--check`` never writes, copies, renames or deletes anything.  A check that
  mutates the install is a bug: it is routinely run by ``tests/verify_patches.py``.
* An existing ``<base>.vN.js`` is treated as authoritative.  We never overwrite
  it with older bytes (that would silently undo a previous, newer patch), except
  via an explicit ``--bump`` which writes a *new* version file.
* No install root found → exit 2, because "nothing to do" would be a lie.

Usage:
    python apply-profile-chunk-cachebust.py [--check]
    python apply-profile-chunk-cachebust.py --bump      # after editing the chunk
"""

from __future__ import annotations

import argparse
import os
import pathlib
import re
import shutil
import sys


def _home_root() -> pathlib.Path:
    """Install root: DEEPTUTOR_HOME when set, else the directory above patches/."""
    override = os.environ.get("DEEPTUTOR_HOME")
    return pathlib.Path(override).resolve() if override else pathlib.Path(__file__).resolve().parents[1]


BASE = "page-da01eaf347d7f0bf"          # pip-wheel build; source builds hash differently
BASE_PATTERN = re.compile(r"^(page-[0-9a-f]{6,})(\.v\d+)?\.js$")
REFERENCE_PATTERNS = ("**/*.html", "**/*.rsc", "**/*manifest*.js", "**/page-*.js")


def discover_base(directory: pathlib.Path) -> str | None:
    """Return the profile chunk stem actually present in ``directory``.

    ``npm run build`` produces a content-hashed name (``page-8a9603b0eb352f5e``)
    that differs from the wheel's ``page-da01eaf347d7f0bf``; discover instead of
    hardcoding so the cache-bust works for both.
    """
    for path in sorted(directory.glob("page-*.js")):
        m = BASE_PATTERN.match(path.name)
        if m:
            return m.group(1)
    return None


def _reference(base: str) -> re.Pattern[str]:
    return re.compile(rf"{re.escape(base)}(\.v\d+)?\.js")

HOME = _home_root()
# Staged deploy (see dt-web-deploy.py): only rewrite the staging template.
_STAGED_TEMPLATE = os.environ.get("DEEPTUTOR_WEB_TEMPLATE")
ROOTS = [pathlib.Path(_STAGED_TEMPLATE)] if _STAGED_TEMPLATE else [
    HOME / ".venv/Lib/site-packages/deeptutor_web",
    HOME / "data/user/runtime/web",
]


def profile_dirs(root: pathlib.Path) -> list[pathlib.Path]:
    return [p for p in root.glob("**/app/(utility)/profile") if p.is_dir()]


def _version(path: pathlib.Path) -> int:
    m = re.search(r"\.v(\d+)\.js$", path.name)
    return int(m.group(1)) if m else 0


def resolve_target(directory: pathlib.Path) -> pathlib.Path | None:
    """Pick the chunk filename to serve for *this* build.

    The base name is discovered per directory (wheel: ``page-da01eaf347d7f0bf``,
    local build: ``page-8a9603b0eb352f5e``).  Prefer the newest existing
    ``<base>.vN.js``; otherwise the plain ``<base>.js`` is what is being served,
    so there is nothing to *point* at yet and ``None`` means "already fine".
    """
    base = discover_base(directory)
    if base is None:
        return None
    existing = sorted(directory.glob(f"{base}.v*.js"), key=_version)
    if existing:
        return existing[-1]
    plain = directory / f"{base}.js"
    return plain if plain.exists() else None


def reference_files(root: pathlib.Path) -> list[pathlib.Path]:
    out: list[pathlib.Path] = []
    for pattern in REFERENCE_PATTERNS:
        out.extend(p for p in root.glob(pattern) if p.is_file())
    return out


def pending_references(root: pathlib.Path, target_name: str) -> int:
    """Count reference files that still point at a *different* chunk name."""
    pending = 0
    for path in reference_files(root):
        try:
            text = path.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        for m in BASE_PATTERN.finditer(text):
            if m.group(0) != target_name:
                pending += 1
                break
    return pending


def rewrite_references(root: pathlib.Path, source_name: str, target_name: str) -> int:
    """Point every ``source_name`` reference at ``target_name``."""
    if source_name == target_name:
        return 0
    pattern = re.compile(rf"{re.escape(source_name)}(?![\w.])")
    updated = 0
    for path in reference_files(root):
        try:
            text = path.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        if source_name not in text:
            continue
        new_text = pattern.sub(target_name, text)
        if new_text != text:
            path.write_text(new_text, encoding="utf-8")
            updated += 1
    return updated


def bump(root: pathlib.Path) -> list[tuple[pathlib.Path, str]]:
    """Copy each profile chunk to the next version; return (new_path, old_name)."""
    new_targets: list[tuple[pathlib.Path, str]] = []
    for directory in profile_dirs(root):
        base = discover_base(directory)
        if base is None:
            print(f"warning: no profile chunk in {directory}")
            continue
        current = resolve_target(directory)
        if current is None:
            continue
        next_path = directory / f"{base}.v{_version(current) + 1}.js"
        shutil.copy2(current, next_path)
        print(f"created {next_path.name} from {current.name}")
        new_targets.append((next_path, current.name))
    return new_targets


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="report status only (read-only)")
    parser.add_argument("--bump", action="store_true", help="create a new version and repoint references")
    args = parser.parse_args()

    roots = [root for root in ROOTS if root.exists()]
    if not roots:
        print("no DeepTutor web root found (expected .venv/.../deeptutor_web or data/user/runtime/web)")
        return 2

    if args.bump:
        for root in roots:
            for target, old_name in bump(root):
                updated = rewrite_references(root, old_name, target.name)
                print(f"{root}: references {old_name} -> {target.name} ({updated} file(s) updated)")
        print("bumped")
        return 0

    total_pending = 0
    for root in roots:
        for directory in profile_dirs(root):
            target = resolve_target(directory)
            if target is None:
                continue
            plain = directory / f"{discover_base(directory)}.js"
            total_pending += pending_references(root, target.name)
            if target != plain and plain.exists():
                total_pending += pending_references(root, plain.name)

    print(f"roots: {len(roots)}  references not pointing at newest chunk: {total_pending}")

    if args.check:
        print("status:", "applied" if total_pending == 0 else f"not applied (would update {total_pending} file(s))")
        return 0

    if total_pending == 0:
        print("already patched — nothing to do")
        return 0

    for root in roots:
        for directory in profile_dirs(root):
            target = resolve_target(directory)
            if target is None:
                continue
            plain = directory / f"{discover_base(directory)}.js"
            if target == plain:
                continue
            updated = rewrite_references(root, plain.name, target.name)
            print(f"{root}: references -> {target.name} ({updated} file(s) updated)")

    print("done")
    return 0


if __name__ == "__main__":
    sys.exit(main())
