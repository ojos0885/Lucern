"""Check new Bandit findings and report changes in the outbound-call inventory."""

from __future__ import annotations

import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from functools import lru_cache
import json
from pathlib import Path
import subprocess
import sys

# The script is also imported as a module by the domain tests.
if __package__:
    from .check_ruff_delta import ChangedLines
else:
    from check_ruff_delta import ChangedLines


def scan(root):
    def report(command, expected):
        result = subprocess.run(command, cwd=root, capture_output=True, check=False)
        if result.returncode not in expected:
            raise RuntimeError(result.stderr.decode("utf-8", "replace"))
        data = json.loads(result.stdout)
        if data["errors"]:
            raise RuntimeError(f"Incomplete scan in {root}: {data['errors']}")
        return data

    bandit = report(
        [
            sys.executable,
            "-m",
            "bandit",
            "-q",
            "-c",
            "pyproject.toml",
            "-r",
            "deeptutor",
            "-ll",
            "-f",
            "json",
        ],
        (0, 1),
    )
    egress = report(
        [sys.executable, ".agents/skills/deeptutor-security/scripts/scan_egress.py", "--json"], (0,)
    )
    if not bandit["metrics"]["_totals"]["loc"] or egress["status"] != "INVENTORY":
        raise RuntimeError(f"Empty or incomplete static analysis in {root}")
    return bandit["results"], egress["findings"]


def bandit_span(row):
    lines = row["line_range"] or [row["line_number"]]
    return min(lines), max(lines)


def new_findings(before, after, mapping):
    def key(row, span):
        return (
            row["filename"],
            row["test_id"],
            row["issue_severity"],
            row["issue_confidence"],
            row["issue_text"],
            row["col_offset"],
            row["end_col_offset"],
            span,
        )

    historic = Counter(key(row, bandit_span(row)) for row in before)
    for row in after:
        footprint = key(row, mapping(row["filename"]).old_span(*bandit_span(row)))
        if row["issue_severity"] == "HIGH" or not historic[footprint]:
            yield row
        else:
            historic[footprint] -= 1


def egress_inventory(rows):
    return Counter(
        (
            row["file"],
            row["call"],
            row["destination"],
            tuple(row["fields"]),
            row["dynamic_fields"],
            row["confidence"],
        )
        for row in rows
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base", required=True, type=Path)
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[1])
    args = parser.parse_args()
    base, head = args.base.resolve(), args.root.resolve()
    if base == head or not all((root / "pyproject.toml").is_file() for root in (base, head)):
        parser.error("Choose distinct dt-src checkouts of the base and head")

    @lru_cache(maxsize=None)
    def mapping(name):
        old = base / name
        return ChangedLines(
            old.read_bytes().splitlines() if old.exists() else [],
            (head / name).read_bytes().splitlines(),
        )

    with ThreadPoolExecutor(max_workers=2) as pool:
        (old, old_egress), (current, current_egress) = pool.map(scan, (base, head))
    errors = list(new_findings(old, current, mapping))
    for row in errors:
        print(f"{row['filename']}:{row['line_number']}: {row['test_id']} {row['issue_text']}")
    print(f"Bandit base {len(old)}, head {len(current)}, new or high severity {len(errors)}.")

    prior, now = egress_inventory(old_egress), egress_inventory(current_egress)
    for label, delta in [("added", now - prior), ("removed", prior - now)]:
        for (name, call, destination, fields, dynamic, confidence), count in sorted(delta.items()):
            print(
                f"Egress {label} {count} {name}: {call} {destination}, fields={fields}, dynamic={dynamic}, {confidence}"
            )
    return int(bool(errors))


if __name__ == "__main__":
    sys.exit(main())
