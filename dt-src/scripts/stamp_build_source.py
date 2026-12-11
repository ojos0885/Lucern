"""Record the actual source revision in a staged private runtime; no credentials."""
import argparse
import json
import os
from pathlib import Path
import re
import subprocess


def stamp(source_root: Path, package: Path) -> dict:
    source_root, package = source_root.resolve(), package.resolve()
    if not (package / "__init__.py").is_file():
        raise ValueError("Target must be a staged deeptutor package")
    def git(*args):
        return subprocess.run(["git", "-C", str(source_root), *args], check=True,
            capture_output=True, text=True, timeout=5,
            creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0).stdout.strip()
    revision = git("rev-parse", "HEAD")
    if not re.fullmatch(r"[0-9a-f]{40}", revision):
        raise ValueError("Missing source revision")
    dirty = bool(git("status", "--porcelain", "--untracked-files=normal", "--", "dt-src/deeptutor", "dt-src/web", "dt-src/apps/desktop"))
    payload = dict(schema_version=1, repository="ojos0885/Lucern", revision=revision, dirty=dirty)
    target = package / "_build_source.json"
    target.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    return payload


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source-root", type=Path, default=Path(__file__).resolve().parents[2])
    parser.add_argument("--package", type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps(stamp(args.source_root, args.package)))
