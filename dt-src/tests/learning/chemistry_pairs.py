"""Independent answers for the paired prompts in junior chemistry banks."""

import re

_KEYS = {
    "j_chem.u01.t01.s2": {
        "蜡炬成灰": "石蜡燃烧属于化学变化",
        "谷物酿成酒": "酿酒时有新物质生成",
        "开凿石块": "形状大小",
        "水沸腾": "沸腾时冒泡不能证明生成新物质",
        "凝成水珠": "水蒸气凝结属于物理变化",
        "白炽灯": "灯丝发光属于物理变化",
        "铁钉表面": "铁锈是新物质",
        "铁丝被弯": "弯曲铁丝属于物理变化",
        "气球因": "气球破裂属于物理变化",
        "研成粉末": "颗粒大小",
        "两种有色液体": "只看混合后变色不能确认化学变化",
    },
    "j_chem.u01.t02.s1": {
        "正在燃烧": "变化",
        "酒精具有可燃性": "可燃性是化学性质",
        "常压下的沸点": "沸点是物理性质",
        "天然气作燃料": "可燃性",
        "用来吸附色素": "木炭脱色利用吸附性",
        "酒精作燃料": "作燃料主要利用化学性质",
        "溶解某些色素": "溶解色素主要利用物理性质",
        "金刚石划": "硬度大",
        "制作导线": "导电性",
        "取暖和用木炭": "取暖",
        "加工成铁丝": "延展性",
    },
    "j_chem.u06.t06.s2": {
        "含碳产物": "检验含碳产物用澄清石灰水",
        "热铜": "被氧化",
        "未反应的": "剩余一氧化碳需要专门处理",
        "谁使其变浑浊": "二氧化碳使石灰水浑浊",
        "哪种目标气体": "一氧化碳被转化成二氧化碳",
        "少量二氧化碳，可使用": "澄清石灰水",
        "哪种通常有可燃性": "一氧化碳通常有可燃性",
        "可否用点燃": "不可以靠直接点燃除杂",
        "微观原因": "分子构成不同",
        "明显气味": "一氧化碳没有明显气味",
        "充分燃烧": "二氧化碳",
    },
}


def check_pair(key, stem, answer, options, expected_letter):
    """Resolve each observation on its own, independently of option order."""
    parts = [part.strip() for part in re.split("[①②]", stem) if part.strip()]
    assert len(parts) == 2 and parts[0] != parts[1], stem
    solutions = []
    for part in parts:
        candidates = [v for clue, v in _KEYS[key].items() if clue in part]
        assert len(candidates) == 1, (part, candidates)
        solutions.append(candidates[0])
    correct = f"① {solutions[0]} ② {solutions[1]}"
    assert " ".join(answer.split()) == correct, (stem, answer)
    normalized = {k: " ".join(v.split()) for k, v in options.items()}
    assert len(set(normalized.values())) == 4
    assert normalized[expected_letter] == correct, (stem, normalized)
    return set(solutions)


def check_all_scenarios(key, raw):
    cases = raw["variant_pool"]["scenarios"]
    assert len({case["sc"] for case in cases}) == len(cases) == 25
    covered = set()
    for c in cases:
        options = {k: c["option_" + k.lower()] for k in "ABCD"}
        covered.update(check_pair(key, c["sc"], c["ok"], options, c["correct_key"]))
    assert covered == set(_KEYS[key].values())
