"""Read-only corrections for known older calculus packs.

Windows downloads course assets separately from the app. Keep installed data,
quarantine flags and newer course edits intact. The shipped bank and branch
indexes are the source of truth, checked by test_v142_offline_guidance.
"""

from __future__ import annotations

from functools import lru_cache
import hashlib
import json
from pathlib import Path
from typing import Any


@lru_cache(maxsize=1)
def _corrections() -> dict[str, Any]:
    return json.loads(Path(__file__).with_suffix(".json").read_text(encoding="utf-8"))


def match_first_question(payload: dict[str, Any]) -> dict[str, Any]:
    """Replace only the released inverse-function opener on four unrelated variants."""
    if (
        payload.get("sub_kc_id") != "u_calc.u01.t01.s1"
        or payload.get("stem_zh_template") != "先判断反函数的存在条件，再解决这个问题。{sc}。"
    ):
        return payload
    patch = _corrections()["u01_first"]
    # Pin just the fields being read or replaced, independent of metadata and JSON ordering.
    keys = ("stem_zh_template", "steps", "concept_rubric", "variant_pool")
    source = json.dumps(
        {key: payload.get(key) for key in keys},
        sort_keys=True,
        ensure_ascii=False,
        separators=(",", ":"),
    )
    if hashlib.sha256(source.encode()).hexdigest() != patch["source_sha256"]:
        return payload
    pool = [{**row, **patch["examples"][row["sc"]]} for row in payload["variant_pool"]]
    return {**payload, **patch["template"], "variant_pool": pool}


def match_step_guidance(row: dict[str, Any]) -> dict[str, Any]:
    """Keep the step list and its lookup index consistent without editing the cache."""
    changes = _corrections()["branches"].get(row.get("sub_kc_id"))
    if not changes:
        return row
    branches = row.get("step_branches")
    index = row.get("step_branch_index")
    if not isinstance(branches, list) or not isinstance(index, dict):
        return row
    updates = {}
    for branch in branches:
        if not isinstance(branch, dict):
            continue
        key = branch.get("step_id")
        if key not in changes or branch != index.get(key):
            continue
        corrections = {
            field: new for field, (old, new) in changes[key].items() if branch.get(field) == old
        }
        if corrections:
            updates[key] = {**branch, **corrections}
    if not updates:
        return row
    return {
        **row,
        "step_branches": [
            updates.get(branch.get("step_id"), branch) if isinstance(branch, dict) else branch
            for branch in branches
        ],
        "step_branch_index": {**index, **updates},
    }
