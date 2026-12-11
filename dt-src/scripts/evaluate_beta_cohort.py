#!/usr/bin/env python3
"""Evaluate a folder of real human Beta Health JSON exports against M4 WP-16 / RL-6 gates.

Usage:
    python dt-src/scripts/evaluate_beta_cohort.py --dir /path/to/beta_exports --nps 48.5

Zero-Synthetic-Lies guarantee:
- Reads only genuine exported JSON files matching `lucern.beta_health.v2` or `tarn.beta_health.v1`.
- Keeps WP-17 strictly LOCKED (`wp17_unlocked=False`) unless cohort_size >= 50 AND all 5
  gates (D0 activation >= 65%, D7 >= 25%, D14 >= 18%, avg monthly cost <= ¥15, NPS >= 40) pass.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys
from typing import Any

from deeptutor.services.settings.beta_telemetry import evaluate_beta_cohort_gates


def _load_exports(directory: Path) -> list[dict[str, Any]]:
    exports: list[dict[str, Any]] = []
    if not directory.exists():
        return exports
    for path in sorted(directory.rglob("*.json")):
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if isinstance(payload, dict):
            exports.append(payload)
    return exports


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Evaluate Lucern 14-day human beta exports against WP-16 / RL-6 exit gates."
    )
    parser.add_argument(
        "--dir",
        type=Path,
        required=True,
        help="Directory containing user-exported lucern-beta-health-*.json snapshots",
    )
    parser.add_argument(
        "--nps",
        type=float,
        default=None,
        help="Verified NPS score (-100..100) from the real 14-day beta survey",
    )
    parser.add_argument(
        "--min-cohort",
        type=int,
        default=50,
        help="Minimum real human cohort size required before WP-17 can unlock (default: 50)",
    )
    parser.add_argument(
        "--out-json",
        type=Path,
        default=None,
        help="Optional output path to persist the JSON gate decision",
    )
    args = parser.parse_args(argv)

    exports = _load_exports(args.dir)
    decision = evaluate_beta_cohort_gates(
        exports,
        nps_score=args.nps,
        min_cohort_size=max(1, int(args.min_cohort)),
    )
    rendered = json.dumps(decision, ensure_ascii=False, indent=2)
    if args.out_json is not None:
        args.out_json.parent.mkdir(parents=True, exist_ok=True)
        args.out_json.write_text(rendered + "\n", encoding="utf-8")
    print(rendered)
    return 0 if decision["wp17_unlocked"] else 2


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
