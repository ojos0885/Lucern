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


def _first_bank():
    path = ATLAS / "banks/u_calc/u01.json"
    entries = json.loads(path.read_text(encoding="utf8"))["specs"]
    return next(row for row in entries if row["sub_kc_id"] == FIRST_CALC)


def _legacy_bank():
    item = _first_bank()
    previous = Path(__file__).parents[1] / "fixtures/u_calc_legacy_first.json"
    item.update(json.loads(previous.read_text(encoding="utf8")))
    item["variant_pool"] = [
        {key: value for key, value in example.items() if not key.startswith("first_")}
        for example in item["variant_pool"]
    ]
    return item


def test_reverse_lookup_help_is_attached_to_the_inverse_question_only():
    data = _trees("u_calc")
    first, second = data[FIRST_CALC]["step_branches"]
    assert "具体例子" in first["why_this_step_zh"] and "反例" in second["why_this_step_zh"]
    for i in range(1, 5):
        branches = data[f"u_calc.u01.t01.s{i}"]["step_branches"]
        assert all("反查" not in str(branch) for branch in branches)
    inverse = data["u_calc.u02.t05.s2"]["step_branches"]
    assert "输出" in inverse[0]["why_this_step_zh"]
    assert "反查" in inverse[0]["everyday_analogy_zh"]
    assert "非零" in inverse[1]["why_this_step_zh"] and "倒数" in inverse[1]["why_this_step_zh"]
    assert "arcsin" not in str(inverse)


def test_calc_first_hints_and_subchecks_follow_each_instantiated_question():
    registry = get_atlas_registry()
    examples = _first_bank()["variant_pool"]
    seen = set()
    for seed in range(50):
        spec = registry.get_sub_kc_bank_spec(FIRST_CALC, seed=seed)
        assert spec is not None
        (example,) = [item for item in examples if item["sc"] in spec.stem_zh]
        first, last = spec.steps
        assert first.prompt_zh == example["first_question"]
        assert first.hints[0].prompt_zh == example["first_hint"]
        assert first.hints[1].prompt_zh == example["first_probe"]
        assert first.hints[1].sub_expected == example["first_yes"]
        assert first.hints[1].sub_options == [example["first_yes"], example["first_no"]]
        assert first.hints[2].prompt_zh == example["first_work"]
        assert last.hints[0].prompt_zh == example["nudge"]
        branch = last.hints[1]
        assert branch.prompt_zh == example["probe"]
        assert branch.sub_expected == example["probe_answer"] in branch.sub_options
        assert len(set(branch.sub_options)) == len(branch.sub_options) == 2
        assert spec.final_answer not in last.hints[0].prompt_zh
        assert "{probe" not in str(branch)
        seen.add(
            (spec.stem_zh, first.hints[0].prompt_zh, last.hints[0].prompt_zh, branch.prompt_zh)
        )
    assert len(seen) == 4
    for column in zip(*seen, strict=True):
        assert len(set(column)) == 4


def test_installed_function_lesson_matches_current_bank_without_rewriting_it(monkeypatch):
    from deeptutor.learning.atlas.calculus_guidance import match_first_question

    bank = _legacy_bank()
    assert match_first_question(bank) == _first_bank()
    registry = get_atlas_registry()
    expected = [registry.get_sub_kc_bank_spec(FIRST_CALC, seed=i) for i in range(50)]
    monkeypatch.setattr(registry, "load_unit_bank", lambda *_: {FIRST_CALC: bank})
    for seed, reference in enumerate(expected):
        current = registry.get_sub_kc_bank_spec(FIRST_CALC, seed=seed)
        assert current is not None and current == reference
    assert bank == _legacy_bank()
    bank["audit_status"] = "quarantined"
    assert registry.get_sub_kc_bank_spec(FIRST_CALC, seed=2) is None
    bank["steps"][0]["prompt_zh"] = "作者另行修订的题目"
    assert match_first_question(bank) is bank
    updated = _first_bank()
    assert match_first_question(updated) is updated


def test_desktop_step_help_matches_current_course_with_both_cache_formats(monkeypatch):
    from copy import deepcopy

    from deeptutor.learning.atlas import offline_tutor_store as store

    data = _trees("u_calc")
    patches = json.loads((ATLAS / "calculus_guidance.json").read_text(encoding="utf8"))["branches"]
    assert len(patches) == 6
    for key, edits in patches.items():
        expected = data[key]
        legacy = deepcopy(expected)
        for branch in legacy["step_branches"]:
            step_id = branch["step_id"]
            for field, (old, new) in edits.get(step_id, {}).items():
                assert branch[field] == new and old != new
                branch[field] = old
            legacy["step_branch_index"][step_id] = dict(branch)
        snapshot = deepcopy(legacy)
        for raw in (legacy, json.dumps(legacy).encode()):
            cache = {key: raw}
            monkeypatch.setattr(store, "_load_trees_subject", lambda _sid, index=cache: index)
            assert store.get_tutor_tree(key) == expected
            for branch in expected["step_branches"]:
                assert store.get_step_branch(key, branch["step_id"]) == branch
            assert legacy == snapshot
        override = "另行修订的本题提示"
        step = next(iter(edits))
        field = next(iter(edits[step]))
        legacy["step_branch_index"][step][field] = override
        for item in legacy["step_branches"]:
            if item["step_id"] == step:
                item[field] = override
        cache[key] = legacy
        assert store.get_step_branch(key, step)[field] == override
    method = data["u_calc.u03.t05.s2"]["step_branch_index"]["s2"]
    assert "未定式" in method["why_this_step_zh"] and "内层导数" in method["why_this_step_zh"]
    assert "1/2" not in str(method)


def test_published_step_repairs_preserve_newer_prompts_and_both_cache_formats(monkeypatch):
    from copy import deepcopy

    from deeptutor.learning.atlas import offline_tutor_store as store

    data = json.loads((ATLAS / "tutor_steps_1_2_13.json").read_text(encoding="utf8"))
    assert sum("append" in patch for patch in data.values()) == 6
    for key, patch in data.items():
        expected = _trees(key.split(".")[0])[key]
        released = deepcopy(expected)
        released["step_branches"] = deepcopy(patch["steps"])
        released["step_branch_index"] = {b["step_id"]: dict(b) for b in released["step_branches"]}
        for item in released["misconception_socratic_branches"]:
            code = item["code"]
            if code in patch.get("questions", {}):
                item["socratic_zh"] = patch["questions"][code][0]
                released["misconception_index"][code] = dict(item)
        snapshot = deepcopy(released)
        for raw in (released, json.dumps(released).encode()):
            cache = {key: raw}
            monkeypatch.setattr(store, "_load_trees_subject", lambda _sid, index=cache: index)
            assert store.get_tutor_tree(key) == expected, key
            for step in expected["step_branches"]:
                assert store.get_step_branch(key, step["step_id"]) == step
            assert released == snapshot
        revised = deepcopy(released)
        first = revised["step_branches"][0]
        first["why_this_step_zh"] = "新版课程已经修订的提示"
        cache[key] = revised
        assert store.get_tutor_tree(key) == revised
        revised["step_branch_index"][first["step_id"]] = dict(first)
        assert store.get_tutor_tree(key) == revised
        if "questions" in patch:
            assert "反解" not in str(expected["misconception_index"])
            edited = deepcopy(released)
            item = edited["misconception_socratic_branches"][0]
            item["socratic_zh"] = "能从例子中推出什么？"
            edited["misconception_index"][item["code"]] = dict(item)
            cache[key] = edited
            assert store.get_misconception_branch(key, item["code"]) == item
