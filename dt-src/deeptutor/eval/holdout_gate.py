"""Evaluate each dimension independently and reject partial or inconsistent reports."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from .judges import deterministic
from .sampler import DEPTHS, DIMENSIONS, sample


def scores(report, split):
    if report.get("schema") != "lucern.eval.v1" or report.get("split") != split:
        raise ValueError(f"Expected a versioned {split} report")
    if report.get("tier") != "A" or report.get("per_stratum") is not None:
        raise ValueError("Release acceptance requires the complete deterministic corpus")
    rows = report.get("cases", [])
    ids = [r["id"] for r in rows]
    if not rows or len(ids) != len(set(ids)) or any(not i.startswith(split + "/") for i in ids):
        raise ValueError("Missing, duplicate or foreign case IDs")
    if report.get("expected_ids") != sorted(ids) or any(
        r["status"] not in {"PASS", "FAIL"} for r in rows
    ):
        raise ValueError("INCOMPLETE evaluation")
    manifest = sample(split, report["seed"], report.get("per_stratum"))
    declared = {(c.id, c.dimension, c.depth, c.task) for c in manifest}
    observed = {(r["id"], r["dimension"], r["depth"], r["task"]) for r in rows}
    if declared != observed:
        raise ValueError("Report does not cover the declared corpus")
    expected = {case.id: case.expected for case in manifest}
    for row in rows:
        passed = "observed" in row and deterministic(row["observed"], expected[row["id"]])
        if passed != (row["status"] == "PASS"):
            raise ValueError(f"Recorded verdict disagrees with the oracle for {row['id']}")
    result = {}
    for dimension in DIMENSIONS:
        group = [r for r in rows if r["dimension"] == dimension]
        if {r["depth"] for r in group} != set(DEPTHS):
            raise ValueError(f"INCOMPLETE depth strata for {dimension}")
        result[dimension] = sum(r["status"] == "PASS" for r in group) / len(group)
    return result


def compare(main, holdout):
    if main.get("tier") != holdout.get("tier") or main.get("seed") != holdout.get("seed"):
        raise ValueError("Both splits must use the same evaluation configuration")
    a, b = scores(main, "main"), scores(holdout, "holdout")
    fingerprints = []
    for split in ("main", "holdout"):
        cases = sample(split, main["seed"])
        unique = {(case.task, json.dumps(case.inputs, sort_keys=True)) for case in cases}
        if len(unique) != len(cases):
            raise ValueError(f"Repeated evaluation inputs in {split}")
        fingerprints.append(unique)
    if fingerprints[0].intersection(fingerprints[1]):
        raise ValueError("Main and holdout contain identical evaluation inputs")
    return {
        key: {
            "main": a[key],
            "holdout": b[key],
            "gap": a[key] - b[key],
            "pass": b[key] >= (1 if key == "security_adversarial" else 0.85)
            and a[key] - b[key] <= 0.08 + 1e-12
            and (key != "security_adversarial" or a[key] == 1),
        }
        for key in DIMENSIONS
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("main", type=Path)
    parser.add_argument("holdout", type=Path)
    args = parser.parse_args()
    result = compare(
        *[json.loads(p.read_text(encoding="utf-8")) for p in (args.main, args.holdout)]
    )
    print(json.dumps(result, indent=2))
    return 0 if all(r["pass"] for r in result.values()) else 1


if __name__ == "__main__":
    raise SystemExit(main())
