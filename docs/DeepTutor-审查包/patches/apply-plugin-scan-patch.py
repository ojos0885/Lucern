"""Speed up the plugin manifest scan on startup.

Problem
-------
``deeptutor/plugins/registry.py::_manifest_files`` calls ``Distribution.files``
for *every* installed distribution.  ``files`` is materialised through
``importlib.metadata``'s ``skip_missing_files`` filter, which ``stat``s every
entry of every ``RECORD`` — 56 k stats in this environment, i.e. 11-25 s of
pure startup latency before the API can answer its first request.

``validate_tool_consistency()`` runs that scan on every boot, so the whole app
waits for a directory walk that almost never finds anything: a distribution
only carries ``deeptutor_plugin.json`` when it is a plugin package.

Fix
---
Read the distribution's ``RECORD`` (one small text file) and only resolve the
paths that end with the manifest filename.  Distributions without a ``RECORD``
(editable installs, ``.egg``) fall back to the original behaviour so nothing is
silently skipped.

Usage
-----
    python apply-plugin-scan-patch.py [--home DIR] [--check|--revert]
"""

from __future__ import annotations

import argparse
import ast
import os
import sys
from pathlib import Path

REGISTRY_REL = Path(".venv/Lib/site-packages/deeptutor/plugins/registry.py")

OLD = '''def _manifest_files(dist: Distribution) -> list[tuple[Path, Any, str]]:
    files = dist.files or []
    results: list[tuple[Path, Any, str]] = []
    for item in files:
        if item.name.lower() != MANIFEST_FILENAME:
            continue
        path = Path(str(dist.locate_file(item)))
        try:
            results.append((Path(path), json.loads(Path(path).read_text(encoding="utf-8")), ""))
        except (OSError, json.JSONDecodeError, UnicodeDecodeError) as exc:
            results.append((Path(path), None, str(exc)))
    return results
'''

NEW = '''def _record_manifest_paths(dist: Distribution) -> list[Any] | None:
    """Manifest members from ``RECORD`` without stat-ing the whole wheel.

    ``Distribution.files`` is filtered through ``skip_missing_files`` which
    ``stat``s every entry of every RECORD; with a few hundred installed
    distributions that costs ~11 s per call on Windows.  RECORD itself already
    lists every installed member, so filter the names there instead.

    Returns ``None`` when no RECORD is available, so the caller can fall back
    to the authoritative (but slow) ``dist.files`` path.
    """
    try:
        record = dist.read_text("RECORD")
    except (OSError, UnicodeDecodeError):
        return None
    if record is None:
        return None

    wanted = MANIFEST_FILENAME.lower()
    members: list[Any] = []
    for line in record.splitlines():
        raw_name = line.split(",", 1)[0].strip()
        if not raw_name:
            continue
        if raw_name.startswith('"') and raw_name.endswith('"'):
            raw_name = raw_name[1:-1]
        if not raw_name.lower().endswith(wanted):
            continue
        members.append(raw_name)
    return members


def _manifest_files(dist: Distribution) -> list[tuple[Path, Any, str]]:
    members = _record_manifest_paths(dist)
    if members is None:
        files = dist.files or []
    else:
        files = members

    results: list[tuple[Path, Any, str]] = []
    for item in files:
        name = item if isinstance(item, str) else item.name
        if Path(name).name.lower() != MANIFEST_FILENAME.lower():
            continue
        path = Path(str(dist.locate_file(item)))
        try:
            results.append((Path(path), json.loads(Path(path).read_text(encoding="utf-8")), ""))
        except (OSError, json.JSONDecodeError, UnicodeDecodeError) as exc:
            results.append((Path(path), None, str(exc)))
    return results
'''


def _home_root() -> Path:
    override = os.environ.get("DEEPTUTOR_HOME")
    return Path(override).resolve() if override else Path(__file__).resolve().parents[1]


def _target(home: Path) -> Path:
    return home / REGISTRY_REL


def _check(text: str) -> str:
    if NEW in text:
        return "applied"
    if OLD in text:
        return "not applied"
    return "unrecognised"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--home", default=None, help="DeepTutor install root")
    parser.add_argument("--check", action="store_true")
    parser.add_argument("--revert", action="store_true")
    args = parser.parse_args(argv)

    home = Path(args.home).resolve() if args.home else _home_root()
    target = _target(home)
    if not target.is_file():
        print(f"error: {target} not found", file=sys.stderr)
        return 2

    text = target.read_text(encoding="utf-8")
    state = _check(text)

    if args.check:
        print(f"plugin-scan patch: {state}")
        return 0 if state == "applied" else 1

    if args.revert:
        if state != "applied":
            print("plugin-scan patch: nothing to revert")
            return 0
        target.write_text(text.replace(NEW, OLD), encoding="utf-8")
        print("plugin-scan patch: reverted")
        return 0

    if state == "applied":
        print("plugin-scan patch: already applied")
        return 0
    if state != "not applied":
        print("error: registry.py does not match the expected baseline", file=sys.stderr)
        return 2

    patched = text.replace(OLD, NEW)
    ast.parse(patched)
    backup = target.with_suffix(".py.orig-plugin_scan")
    backup.write_text(text, encoding="utf-8")
    target.write_text(patched, encoding="utf-8")
    print(f"plugin-scan patch: applied (backup {backup.name})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
