"""Match the offline prompt to the live question, including on a variant change."""

import gzip
import json
from pathlib import Path

from deeptutor.learning.atlas.loader import get_atlas_registry

ATLAS = Path(__file__).resolve().parents[2] / "deeptutor/learning/atlas"
FIRST_CALC = "u_calc.u01.t01.s1"


def _trees(subject):
    with gzip.open(
        ATLAS / f"offline_packs/trees/{subject}.jsonl.gz", "rt", encoding="utf8"
    ) as data:
        return {item["sub_kc_id"]: item for item in map(json.loads, data)}


def test_all_published_step_branches_work_with_both_readers():
    """No fallback to step one or disagreement between indexed and list readers."""
    subjects = json.loads((ATLAS / "atlas_catalog.json").read_text(encoding="utf8"))["packs"]
    assert subjects
    for pack in subjects:
        subject = pack["subject_id"]
        trees = _trees(subject)
        used = set()
        for unit in (ATLAS / "banks" / subject).glob("u*.json"):
            for spec in json.loads(unit.read_text(encoding="utf8"))["specs"]:
                kc = spec["sub_kc_id"]
                used.add(kc)
                tree = trees[kc]
                index = {b["step_id"]: b for b in tree["step_branches"]}
                assert index == tree["step_branch_index"], kc
                for step in spec["steps"]:
                    branch = index[step["step_id"]]
                    assert branch["why_this_step_zh"].strip(), kc
                    assert branch["everyday_analogy_zh"].strip(), kc
        assert used == set(trees)


def test_reverse_lookup_help_is_attached_to_the_inverse_question_only():
    first, second = _trees("u_calc")[FIRST_CALC]["step_branches"][:2]
    assert "输入" in first["why_this_step_zh"] and "输出" in first["why_this_step_zh"]
    assert "反查" in first["everyday_analogy_zh"]
    assert "严格单调" not in first["why_this_step_zh"]
    assert "反例" in second["why_this_step_zh"]
    assert "反查" not in second["everyday_analogy_zh"]


def test_calc_first_hints_and_subchecks_follow_each_instantiated_question():
    registry = get_atlas_registry()
    seen = set()
    for seed in range(50):
        spec = registry.get_sub_kc_bank_spec(FIRST_CALC, seed=seed)
        assert spec is not None
        first, last = spec.steps
        assert "输出" in first.hints[0].prompt_zh
        branch = last.hints[1]
        assert branch.sub_expected in branch.sub_options
        assert len(set(branch.sub_options)) == len(branch.sub_options) == 2
        assert spec.final_answer not in last.hints[0].prompt_zh
        assert "{probe" not in str(branch)
        seen.add((spec.stem_zh, last.hints[0].prompt_zh, branch.prompt_zh))
    assert len(seen) == 4
    assert len({row[1] for row in seen}) == len({row[2] for row in seen}) == 4
