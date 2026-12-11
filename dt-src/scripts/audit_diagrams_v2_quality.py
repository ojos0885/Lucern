#!/usr/bin/env python3
"""Audit all 1,007 diagrams_v2 SVGs against the deterministic visual quality gate.

Scans every record in ``dt-src/deeptutor/learning/atlas/offline_packs/diagrams_v2/*.jsonl.gz``,
instantiates each SVG with ``sample_params_0`` (default parameters), validates it via
``deeptutor.learning.atlas.offline_tutor_store.validate_diagram_v2_visual_quality``,
and writes an actionable quarantine report to
``docs/audits/2026-12-06-diagrams-v2-quality-report.json`` for targeted cloud redraw.
"""

from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from datetime import datetime, timezone
import gzip
import json
from pathlib import Path
import sys
from typing import Any

DT_SRC = Path(__file__).resolve().parents[1]
REPO_ROOT = DT_SRC.parent
DEFAULT_PACKS_DIR = DT_SRC / "deeptutor" / "learning" / "atlas" / "offline_packs" / "diagrams_v2"
DEFAULT_OUTPUT_PATH = REPO_ROOT / "docs" / "audits" / "2026-12-06-diagrams-v2-quality-report.json"

if str(DT_SRC) not in sys.path:
    sys.path.insert(0, str(DT_SRC))


def _load_raw_diagrams(packs_dir: Path) -> list[tuple[str, dict[str, Any]]]:
    records: list[tuple[str, dict[str, Any]]] = []
    for shard_path in sorted(packs_dir.glob("*.jsonl.gz")):
        subject_from_file = shard_path.name.removesuffix(".jsonl.gz")
        with gzip.open(shard_path, "rt", encoding="utf-8") as fh:
            for line in fh:
                stripped = line.strip()
                if not stripped:
                    continue
                obj = json.loads(stripped)
                if isinstance(obj, dict):
                    records.append((subject_from_file, obj))
    return records


def run_audit(packs_dir: Path = DEFAULT_PACKS_DIR) -> dict[str, Any]:
    from deeptutor.learning.atlas.offline_tutor_store import (
        instantiate_diagram_v2_svg,
        validate_diagram_v2_visual_quality,
    )

    if not packs_dir.is_dir():
        raise FileNotFoundError(f"diagrams_v2 directory not found: {packs_dir}")

    raw_rows = _load_raw_diagrams(packs_dir)
    reason_counts: Counter[str] = Counter()
    subject_totals: Counter[str] = Counter()
    subject_passed: Counter[str] = Counter()
    subject_quarantined: Counter[str] = Counter()
    subject_reasons: dict[str, Counter[str]] = defaultdict(Counter)
    quarantined_entries: list[dict[str, Any]] = []

    passed_count = 0
    quarantined_count = 0

    for subject_from_file, row in raw_rows:
        subject_id = str(row.get("subject_id") or subject_from_file).strip()
        target_id = str(row.get("target_id") or "").strip()
        sub_kc_id = str(row.get("sub_kc_id") or "").strip()
        atlas_kc_id = str(row.get("atlas_kc_id") or "").strip()
        kc_id = sub_kc_id or atlas_kc_id or str(row.get("kc_id") or "").strip()
        sample_params = row.get("sample_params_0")
        if not isinstance(sample_params, dict):
            sample_params = None

        subject_totals[subject_id] += 1

        try:
            rendered_svg = instantiate_diagram_v2_svg(row, params=sample_params)
        except ValueError:
            ok = False
            reasons = ["uninterpolated_placeholder"]
        else:
            ok, reasons = validate_diagram_v2_visual_quality(
                rendered_svg,
                sample_params=sample_params,
            )

        if ok:
            passed_count += 1
            subject_passed[subject_id] += 1
            continue

        quarantined_count += 1
        subject_quarantined[subject_id] += 1
        normalized_reasons = sorted({str(r).strip() for r in reasons if str(r).strip()})
        if not normalized_reasons:
            normalized_reasons = ["unknown_quality_failure"]
        for reason in normalized_reasons:
            reason_counts[reason] += 1
            subject_reasons[subject_id][reason] += 1

        quarantined_entries.append(
            {
                "target_id": target_id,
                "kc_id": kc_id,
                "sub_kc_id": sub_kc_id,
                "atlas_kc_id": atlas_kc_id,
                "subject_id": subject_id,
                "unit_id": str(row.get("unit_id") or "").strip(),
                "problem_id": str(row.get("problem_id") or "").strip(),
                "source": str(row.get("source") or "").strip(),
                "name_zh": str(row.get("name_zh") or "").strip(),
                "reasons": normalized_reasons,
            }
        )

    quarantined_entries.sort(key=lambda item: (item["subject_id"], item["target_id"], item["kc_id"]))
    total_count = len(raw_rows)
    pass_rate = round((passed_count / total_count), 4) if total_count else 0.0

    subject_summary = {
        sid: {
            "total_count": subject_totals[sid],
            "passed_count": subject_passed[sid],
            "quarantined_count": subject_quarantined[sid],
            "reason_counts": dict(sorted(subject_reasons[sid].items())),
        }
        for sid in sorted(subject_totals)
    }

    return {
        "schema_version": "lucern.diagrams_v2_quality_audit.v1",
        "generated_at_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "packs_dir": str(packs_dir.relative_to(REPO_ROOT)).replace("\\", "/"),
        "total_count": total_count,
        "passed_count": passed_count,
        "quarantined_count": quarantined_count,
        "pass_rate": pass_rate,
        "reason_counts": dict(sorted(reason_counts.items(), key=lambda kv: (-kv[1], kv[0]))),
        "subject_summary": subject_summary,
        "quarantined_target_ids": [entry["target_id"] for entry in quarantined_entries if entry["target_id"]],
        "quarantined_kc_ids": sorted({entry["kc_id"] for entry in quarantined_entries if entry["kc_id"]}),
        "quarantined_ids": quarantined_entries,
    }


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Audit all diagrams_v2 SVGs with validate_diagram_v2_visual_quality."
    )
    parser.add_argument(
        "--packs-dir",
        type=Path,
        default=DEFAULT_PACKS_DIR,
        help="Path to offline_packs/diagrams_v2 directory.",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=DEFAULT_OUTPUT_PATH,
        help="Output JSON report path.",
    )
    parser.add_argument(
        "--quiet",
        action="store_true",
        help="Suppress summary stdout output.",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    report = run_audit(packs_dir=args.packs_dir)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    if not args.quiet:
        print(
            f"diagrams_v2 audit complete: total={report['total_count']}, "
            f"passed={report['passed_count']}, "
            f"quarantined={report['quarantined_count']} "
            f"(pass_rate={report['pass_rate']:.2%})"
        )
        print(f"Reason counts: {json.dumps(report['reason_counts'], ensure_ascii=False)}")
        print(f"Report written to: {args.output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
