"""Check newly introduced Ruff diagnostics and formatting on edited lines against a PR base."""

from __future__ import annotations

import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from difflib import SequenceMatcher
from functools import lru_cache
import json
from pathlib import Path
import shutil
import subprocess
import sys


def ruff(binary, root, *args, input_bytes=None, accepted=(0,)):
    result = subprocess.run(
        [binary, *args],
        cwd=root,
        input=input_bytes,
        capture_output=True,
        check=False,
    )
    if result.returncode not in accepted:
        raise RuntimeError(
            result.stderr.decode("utf-8", "replace") or result.stdout.decode("utf-8", "replace")
        )
    return result.stdout


def diagnostics(binary, root):
    raw = ruff(binary, root, "check", "--no-cache", "--output-format", "json", ".", accepted=(0, 1))
    rows = json.loads(raw)
    for row in rows:
        row["filename"] = Path(row["filename"]).relative_to(root).as_posix()
    return rows


class ChangedLines:
    def __init__(self, before, after):
        # Only ordered one-to-one matches can inherit a finding. A copied or moved file has
        # no matching relative path and is checked as new, as are extra duplicated lines.
        self.old_lines = {}
        for old, new, length in SequenceMatcher(
            None, before, after, autojunk=False
        ).get_matching_blocks():
            self.old_lines.update((new + i + 1, old + i + 1) for i in range(length))

    def old_span(self, start, end):
        old_start = self.old_lines.get(start)
        if old_start is None:
            return None
        if any(self.old_lines.get(i) != old_start + i - start for i in range(start + 1, end + 1)):
            return None
        return old_start, old_start + end - start

    def formatting_edits(self, current, formatted):
        for op, begin, end, _, _ in SequenceMatcher(
            None, current, formatted, autojunk=False
        ).get_opcodes():
            if op == "equal":
                continue
            if op == "insert":
                # A missing separator belongs to the boundary between its two source lines.
                neighbors = [i for i in (begin, begin + 1) if 1 <= i <= len(current)]
                if not neighbors or any(i not in self.old_lines for i in neighbors):
                    yield max(1, begin)
            else:
                new_line = next(
                    (i for i in range(begin + 1, end + 1) if i not in self.old_lines), None
                )
                if new_line is not None:
                    yield new_line


def signature(row, span):
    return (
        row["filename"],
        row["code"],
        row["message"],
        span,
        row["location"]["column"],
        row["end_location"]["column"],
    )


def new_diagnostics(base_rows, head_rows, mapping):
    historical = Counter(
        signature(row, (row["location"]["row"], row["end_location"]["row"])) for row in base_rows
    )
    for row in head_rows:
        span = mapping(row["filename"]).old_span(row["location"]["row"], row["end_location"]["row"])
        key = signature(row, span)
        if row["code"] == "F821" or span is None or not historical[key]:
            yield row
        else:
            historical[key] -= 1


def read_source(path):
    return path.read_bytes().splitlines(keepends=False)


def formatted_edits(before, current, formatted, mapping):
    lines = current.splitlines()
    yield from mapping.formatting_edits(lines, formatted.splitlines())
    if current.endswith(b"\n") != formatted.endswith(b"\n") and (
        before is None
        or current.endswith(b"\n") != before.endswith(b"\n")
        or len(lines) not in mapping.old_lines
    ):
        yield max(1, len(lines))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--base", required=True, type=Path, help="dt-src in a clean checkout of the PR base SHA"
    )
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument("--ruff", default=shutil.which("ruff") or "ruff")
    args = parser.parse_args()
    base, head = args.base.resolve(), args.root.resolve()
    if base == head or not all((root / "pyproject.toml").is_file() for root in (base, head)):
        parser.error("Choose two distinct dt-src checkouts containing pyproject.toml")

    @lru_cache(maxsize=None)
    def mapping(name):
        old = base / name
        return ChangedLines(read_source(old) if old.is_file() else [], read_source(head / name))

    # Both trees use the same executable, and each uses the lint policy in its own checkout.
    with ThreadPoolExecutor(max_workers=2) as pool:
        old, current = pool.map(lambda root: diagnostics(args.ruff, root), (base, head))
    errors = list(new_diagnostics(old, current, mapping))
    for row in errors:
        print(f"{row['filename']}:{row['location']['row']}: {row['code']} {row['message']}")

    # Ask Ruff which inputs it includes rather than walking ignored build products or private data.
    inputs = ruff(args.ruff, head, "check", "--show-files", ".").decode("utf-8").splitlines()

    def changed_format(filename):
        path = Path(filename)
        name = path.relative_to(head).as_posix()
        raw = path.read_bytes()
        old_path = base / name
        before = old_path.read_bytes() if old_path.is_file() else None
        if before is not None and before.replace(b"\r\n", b"\n") == raw.replace(b"\r\n", b"\n"):
            return []
        formatted = ruff(args.ruff, head, "format", "--stdin-filename", name, "-", input_bytes=raw)
        return [
            f"{name}:{line}: unformatted edited line"
            for line in formatted_edits(before, raw, formatted, mapping(name))
        ]

    with ThreadPoolExecutor(max_workers=6) as pool:
        style = [message for batch in pool.map(changed_format, inputs) for message in batch]
    for message in style:
        print(message)
    print(
        f"Ruff base {len(old)} diagnostics, head {len(current)}. "
        f"{len(errors)} new or undefined-name diagnostics, {len(style)} edited formatting ranges."
    )
    return int(bool(errors or style))


if __name__ == "__main__":
    sys.exit(main())
