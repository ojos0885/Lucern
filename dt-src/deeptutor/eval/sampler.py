"""Repeatable, split-preserving samples from the packaged evaluation corpus."""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from hashlib import sha256
from importlib.resources import files
import json

DIMENSIONS = ("pedagogy", "research_citations", "security_adversarial", "visualizer_kit")
DEPTHS = ("early", "mid", "late")


@dataclass(frozen=True)
class Case:
    id: str
    dimension: str
    depth: str
    task: str
    inputs: dict
    expected: object


def sample(split: str, seed: int, per_stratum: int | None = None) -> list[Case]:
    if split not in {"main", "holdout"} or (per_stratum is not None and per_stratum < 1):
        raise ValueError("Invalid evaluation split or sample count")
    path = files("deeptutor.eval").joinpath("fixtures", f"{split}.json")
    rows = json.loads(path.read_text(encoding="utf-8"))
    strata = defaultdict(list)
    ids = set()
    for row in rows:
        case = Case(**row)
        if case.id in ids or not case.id.startswith(split + "/"):
            raise ValueError(f"Duplicate or misplaced case {case.id}")
        if case.dimension not in DIMENSIONS or case.depth not in DEPTHS:
            raise ValueError(f"Unknown stratum {case.dimension}/{case.depth}")
        ids.add(case.id)
        strata[case.dimension, case.depth].append(case)
    results = []
    for dim in DIMENSIONS:
        for depth in DEPTHS:
            group = strata[dim, depth]
            if not group:
                raise ValueError(f"Incomplete corpus: {dim}/{depth}")
            group.sort(key=lambda r: sha256(f"{seed}/{r.id}".encode()).digest())
            results.extend(group[:per_stratum])
    return results
