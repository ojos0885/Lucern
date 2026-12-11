"""Regenerate 01-MANIFEST.md (file list + SHA-256) for the review package.

Run after touching any packaged file:

    python scripts/update-manifest.py [--package PATH]

The manifest is excluded from its own hash list (a file cannot contain its own
digest), which is why every other file must appear in it — `tests/verify_patches.py`
consumes the same list, and Codex's `review_tests.py` re-hashes every entry.
"""

from __future__ import annotations

import argparse
import hashlib
import time
from pathlib import Path

SKIP_NAMES = {"01-MANIFEST.md"}
SKIP_DIRS = {"__pycache__", ".git"}


def collect(root: Path) -> list[Path]:
    files: list[Path] = []
    for path in sorted(root.rglob("*")):
        if not path.is_file():
            continue
        rel = path.relative_to(root)
        if rel.as_posix() in SKIP_NAMES:
            continue
        if any(part in SKIP_DIRS for part in rel.parts):
            continue
        files.append(rel)
    return files


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--package", type=Path, default=Path(__file__).resolve().parents[1])
    args = parser.parse_args(argv)

    root = args.package
    manifest = root / "01-MANIFEST.md"
    files = collect(root)

    listing = "\n".join(f"{str(rel):<60}{((root / rel).stat().st_size):>10} bytes" for rel in files)
    hashes = "\n".join(
        f"{hashlib.sha256((root / rel).read_bytes()).hexdigest()}  {rel}" for rel in files
    )

    original = manifest.read_text(encoding="utf-8")
    tail_marker = "\n---\n\n## 版本清单"
    tail = original[original.index(tail_marker):] if tail_marker in original else "\n---\n"

    head = (
        "# 包内容清单与哈希\n\n"
        f"生成时间：{time.strftime('%Y-%m-%d %H:%M:%S %z')}\n\n"
        "## 文件\n\n```\n" + listing + "\n```\n\n"
        "## SHA-256\n\n```\n" + hashes + "\n```\n"
    )
    manifest.write_text(head + tail, encoding="utf-8")
    print(f"{len(files)} files hashed -> {manifest}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
