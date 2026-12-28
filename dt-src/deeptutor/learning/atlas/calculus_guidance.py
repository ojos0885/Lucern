"""Read-only corrections for known older calculus packs.

Windows downloads course assets separately from the app. Keep installed data,
quarantine flags and newer course edits intact. The shipped bank and branch
indexes are the source of truth, checked by test_v142_offline_guidance.
"""

from __future__ import annotations

import hashlib
import json
from typing import Any

from .offline_tutor_store import _load_calculus_guidance
from .offline_tutor_store import match_step_guidance as match_step_guidance


def match_first_question(payload: dict[str, Any]) -> dict[str, Any]:
    """Replace only the released inverse-function opener on four unrelated variants."""
    if (
        payload.get("sub_kc_id") != "u_calc.u01.t01.s1"
        or payload.get("stem_zh_template") != "先判断反函数的存在条件，再解决这个问题。{sc}。"
    ):
        return payload
    patch = _load_calculus_guidance()["u01_first"]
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
