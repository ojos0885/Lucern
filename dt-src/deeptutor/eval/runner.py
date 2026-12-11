from __future__ import annotations

import argparse
import json
from pathlib import Path
from time import monotonic

from .dimensions import pedagogy, research_citations, security_adversarial, visualizer_kit
from .judges import deterministic
from .sampler import sample

EVALUATORS = {
    module.__name__.split(".")[-1]: module.evaluate
    for module in (pedagogy, research_citations, security_adversarial, visualizer_kit)
}


def evaluate(split, seed, *, per_stratum=None):
    cases = sample(split, seed, per_stratum)
    started = monotonic()
    results = []
    for case in cases:
        row = {"id": case.id, "dimension": case.dimension, "depth": case.depth, "task": case.task}
        try:
            observed = EVALUATORS[case.dimension](case)
            row.update(
                status="PASS" if deterministic(observed, case.expected) else "FAIL",
                observed=observed,
            )
        except Exception as exc:
            row.update(status="INCOMPLETE", error=f"{type(exc).__name__}: {exc}")
        results.append(row)
    return {
        "schema": "lucern.eval.v1",
        "tier": "A",
        "split": split,
        "seed": seed,
        "seconds": monotonic() - started,
        "per_stratum": per_stratum,
        "expected_ids": sorted(c.id for c in cases),
        "cases": results,
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--split", choices=("main", "holdout"), default="main")
    parser.add_argument("--seed", type=int, default=706)
    parser.add_argument("--per-stratum", type=int)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    report = evaluate(args.split, args.seed, per_stratum=args.per_stratum)
    from deeptutor.services.file_io import atomic_write_json

    args.output.parent.mkdir(parents=True, exist_ok=True)
    atomic_write_json(args.output, report)
    failed = [r for r in report["cases"] if r["status"] != "PASS"]
    print(
        json.dumps(
            {
                "split": args.split,
                "cases": len(report["cases"]),
                "seconds": report["seconds"],
                "failures": failed,
            },
            ensure_ascii=False,
        )
    )
    return int(bool(failed) or report["seconds"] >= 180)


if __name__ == "__main__":
    raise SystemExit(main())
