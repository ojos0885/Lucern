"""The installed course stays immutable and a newer teacher edit wins."""

from copy import deepcopy
import json
from pathlib import Path

from deeptutor.learning.atlas import offline_tutor_store as store
from deeptutor.learning.atlas.loader import AtlasRegistry
from deeptutor.learning.atlas.published_bank_guidance import match_published_question

ATLAS = Path(__file__).resolve().parents[2] / "deeptutor/learning/atlas"


def test_every_replacement_matches_the_canonical_question():
    patches = json.loads((ATLAS / "published_bank_1_2_13.json").read_text(encoding="utf8"))
    covered = set()
    for unit in sorted((ATLAS / "banks").glob("*/u*.json")):
        for item in json.loads(unit.read_text(encoding="utf8"))["specs"]:
            kid = item["sub_kc_id"]
            if kid not in patches:
                continue
            covered.add(kid)
            assert match_published_question(kid, item) is item
            assert patches[kid]["replacements"]
            for path, replacement in patches[kid]["replacements"]:
                value = item
                for field in path:
                    value = value[field]
                assert value == replacement, (kid, path)
    assert covered and covered == set(patches)


def test_only_the_exact_legacy_bank_is_adjusted_on_mount(tmp_path):
    kid = "u_calc.u03.t04.s2"
    bank = tmp_path / "banks"
    target = bank / "u_calc" / "u03.json"
    target.parent.mkdir(parents=True)
    unit = json.loads((ATLAS / "banks/u_calc/u03.json").read_text(encoding="utf8"))
    current = next(item for item in unit["specs"] if item["sub_kc_id"] == kid)
    old = deepcopy(current)
    old["steps"][1]["prompt_zh"] = old["steps"][1]["prompt_zh"].replace(
        "，给定参数曲线", "取参数曲线"
    )
    target.write_text(json.dumps({"specs": [old]}), encoding="utf8")
    original = target.read_bytes()
    registry = AtlasRegistry(allow_default_cn_pack=False)
    registry._mounted_banks_roots.insert(0, bank)
    assert old != current
    assert registry.load_unit_bank("u_calc", "u03")[kid] == current
    assert target.read_bytes() == original
    teacher = {**old, "stem_zh_template": "修订后的题干"}
    assert match_published_question(kid, teacher) is teacher
    assert match_published_question(kid, [old, teacher]) == [old, teacher]


def test_only_the_released_mvt_chart_is_repaired(monkeypatch):
    charts = store._load_calculus_guidance()["mvt_chart"]
    row = {"topic_id": "u_calc.u03.t03", "declarative_micro_chart": deepcopy(charts["original"])}
    monkeypatch.setattr(store, "_read_subject_shards", lambda *_: [row])
    load = store._load_whiteboard_frames_subject.__wrapped__
    assert load("u_calc")[row["topic_id"]]["declarative_micro_chart"] == charts["corrected"]
    assert row["declarative_micro_chart"] == charts["original"]
    row["declarative_micro_chart"]["title_zh"] = "本地修订的中值定理"
    assert load("u_calc")[row["topic_id"]] == row
