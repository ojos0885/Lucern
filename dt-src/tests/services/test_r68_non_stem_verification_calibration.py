"""Round 68 P0.2 (F2 · Q3+Q4+Q5):
- 60-Case Chinese Law / Medicine / Politics / History Key-Point Calibration Benchmark
  (false_negative_rate <= 5%, keyword_dump_false_positive_rate <= 5%, polarity_catch_rate >= 95%)
- SAQUET Item-Writing Flaw Gate + 1-Retry LLM Auto-Rewrite
- Honest Offline Non-STEM Chapter Boss Checkpoint (verifiable=False, zero fake gold badge, misses -> Phase-1)
"""

from __future__ import annotations

from pathlib import Path
from unittest.mock import AsyncMock, patch

import pytest

from deeptutor.learning import storage as learning_storage
from deeptutor.learning.models import KnowledgePoint, KnowledgeType, LearningModule, LearningProgress
from deeptutor.services.practice.card_quality import (
    audit_and_rewrite_question_with_llm,
    audit_card_candidate,
)
from deeptutor.services.practice.chapter_checkpoint import (
    list_module_checkpoint_badges,
    start_chapter_checkpoint_async,
    submit_chapter_checkpoint,
)
from deeptutor.services.practice.encoding_ladder import (
    grade_key_point_checklist,
    grade_key_point_checklist_async,
)
from deeptutor.services.session.sqlite_store import SQLiteSessionStore


# ---------------------------------------------------------------------------
# 60-Case Chinese Calibration Dataset (25 Valid + 20 Keyword-Dumps + 15 Polarity Inversions)
# ---------------------------------------------------------------------------

VALID_ZH_CASES: list[tuple[str, str, str]] = [
    # Law (10)
    (
        "受让人须为善意；以合理价格转让；动产交付或不动产登记",
        "受让人受让时须为善意，以合理价格完成转让，且动产已经交付或不动产已完成过户登记。",
        "law_bonafide_real_estate",
    ),
    (
        "针对正在进行的不法侵害；以防卫为目的；未明显超过必要限度",
        "正当防卫必须针对正在进行的不法侵害，以防卫意图实施，且未明显超过必要限度造成重大损害。",
        "law_self_defense",
    ),
    (
        "没有法定或约定义务；为避免他人利益受损失进行管理",
        "无因管理指管理人没有法定或约定义务，为避免他人利益受损而主动进行事务管理。",
        "law_negotiorum_gestio",
    ),
    (
        "一方获得不当利益；致他人受损；缺乏法律根据",
        "不当得利要求一方取得利益并致他人受损，且该利益变动缺乏合法法律根据。",
        "law_unjust_enrichment",
    ),
    (
        "无权处分人处分他人财产；合同效力原则上有效",
        "出卖人虽属无权处分他人财产，但该买卖合同原则上仍属有效，不影响债权效力。",
        "law_unauthorized_disposition",
    ),
    (
        "不可抗力属于不能预见、不能避免且不能克服的客观情况",
        "不可抗力是指当事人不能预见、不能避免且不能克服的客观情况，原则上可免除违约责任。",
        "law_force_majeure",
    ),
    (
        "适用无过错责任原则；不论行为人主观是否有过错均须承担责任",
        "环境污染侵权适用无过错责任原则，不论排污人主观是否有过错均应当依法承担赔偿责任。",
        "law_strict_liability",
    ),
    (
        "未成年人实施民事法律行为须由法定代理人代理或追认",
        "限制民事行为能力的未成年人实施超出能力范围的民事法律行为，须经法定代理人代理或事后追认。",
        "law_minor_capacity",
    ),
    (
        "纯正不作为犯罪以行为人负有特定作为义务为前提",
        "纯正不作为犯罪的成立必须以行为人负有特定法律作为义务且能够履行而不履行为前提。",
        "law_omission_crime",
    ),
    (
        "非法人组织能以自己名义从事民事活动；出资人承担无限责任",
        "非法人组织可以依法以自己名义从事民事活动，其财产不足清偿时由出资人承担无限责任。",
        "law_unincorporated_org",
    ),
    # Medicine (6)
    (
        "β受体阻滞剂禁用于急性失代偿心功能不全与支气管哮喘",
        "β受体阻滞剂禁用于急性失代偿性心功能不全及支气管哮喘患者，以防加重痉挛。",
        "med_beta_blocker",
    ),
    (
        "非甾体抗炎药通过抑制环氧化酶减少前列腺素合成",
        "非甾体抗炎药主要通过抑制环氧化酶活性从而减少前列腺素的生物合成以发挥镇痛抗炎作用。",
        "med_nsaid",
    ),
    (
        "脑组织缺氧超过数分钟可导致不可逆神经元损伤",
        "心脏骤停后若脑组织持续缺氧超过数分钟，将导致不可逆的神经元坏死与脑损伤。",
        "med_irreversible_hypoxia",
    ),
    (
        "无症状心肌缺血患者虽无胸痛但心电图存在缺血改变",
        "无症状心肌缺血患者临床上虽无典型胸痛症状，但心电图检查明确存在缺血性ST段改变。",
        "med_silent_ischemia",
    ),
    (
        "不稳定型心绞痛易进展为急性心肌梗死须积极抗栓治疗",
        "不稳定型心绞痛因斑块破裂风险高，极易进展为急性心肌梗死，因此必须积极抗栓治疗。",
        "med_unstable_angina",
    ),
    (
        "肾功能不全患者使用氨基糖苷类抗生素须调整剂量并监测血药浓度",
        "肾功能不全患者在必须使用氨基糖苷类抗生素时，应当按肌酐清除率调整剂量并监测血药浓度。",
        "med_renal_insufficiency",
    ),
    # Politics & Economics (5)
    (
        "坚持公有制为主体、多种所有制经济共同发展；鼓励支持引导非公有制经济",
        "我国坚持公有制为主体、多种所有制经济共同发展，并毫不动摇鼓励、支持、引导非公有制经济发展。",
        "pol_mixed_ownership",
    ),
    (
        "新时代我国社会主要矛盾是人民美好生活需要和不平衡不充分的发展之间的矛盾",
        "新时代我国社会主要矛盾已转化为人民日益增长的美好生活需要和不平衡不充分的发展之间的矛盾。",
        "pol_principal_contradiction",
    ),
    (
        "我国奉行独立自主和平外交政策；坚持互不干涉内政原则",
        "我国一贯奉行独立自主的和平外交政策，在国际交往中坚持互相尊重主权和互不干涉内政原则。",
        "pol_non_interference",
    ),
    (
        "市场信息不对称易引发逆向选择与道德风险",
        "在金融市场中，买卖双方信息不对称容易引发逆向选择和事后道德风险问题。",
        "econ_asymmetric_info",
    ),
    (
        "不完全竞争市场中厂商具有一定定价权导致产出低于完全竞争",
        "在不完全竞争市场里，垄断竞争或寡头厂商具有一定定价权，从而导致均衡产出低于完全竞争水平。",
        "econ_imperfect_competition",
    ),
    # History (4)
    (
        "南京条约是近代中国第一个不平等条约；中国开始沦为半殖民地半封建社会",
        "《南京条约》是近代中国被迫签订的第一个不平等条约，标志着中国开始沦为半殖民地半封建社会。",
        "hist_nanjing_treaty",
    ),
    (
        "不结盟运动兴起于冷战时期；推动国际格局向多极化方向发展",
        "不结盟运动兴起于冷战时期，倡导独立自主与非集团化，有力推动了世界格局向多极化方向发展。",
        "hist_non_aligned",
    ),
    (
        "汉初统治者推行无为而治与休养生息政策促成文景之治",
        "西汉初期统治者吸取秦亡教训，实行无为而治与休养生息政策，最终促成了文景之治的繁荣。",
        "hist_wuwei",
    ),
    (
        "五四运动标志着中国无产阶级开始登上政治舞台并开启新民主主义革命",
        "五四运动标志着中国无产阶级开始作为独立力量登上历史政治舞台，开启了新民主主义革命新阶段。",
        "hist_may_fourth",
    ),
]

KEYWORD_DUMP_CASES: list[tuple[str, str, str]] = [
    ("受让人须为善意；以合理价格转让；动产交付或不动产登记", "善意 合理价格 转让 登记 交付 受让人", "dump_law_1"),
    ("针对正在进行的不法侵害；以防卫为目的；未明显超过必要限度", "不法侵害 正在进行 防卫目的 必要限度", "dump_law_2"),
    ("没有法定或约定义务；为避免他人利益受损失进行管理", "无因管理 法定义务 约定义务 他人利益 管理", "dump_law_3"),
    ("一方获得不当利益；致他人受损；缺乏法律根据", "不当得利 利益 受损 法律根据", "dump_law_4"),
    ("无权处分人处分他人财产；合同效力原则上有效", "无权处分 他人财产 合同效力 有效", "dump_law_5"),
    ("不可抗力属于不能预见、不能避免且不能克服的客观情况", "不可抗力、预见、避免、克服、客观情况", "dump_law_6"),
    ("适用无过错责任原则；不论行为人主观是否有过错均须承担责任", "无过错责任 行为人 主观 过错 责任", "dump_law_7"),
    ("未成年人实施民事法律行为须由法定代理人代理或追认", "未成年人、民事法律行为、法定代理人、代理、追认", "dump_law_8"),
    ("β受体阻滞剂禁用于急性失代偿心功能不全与支气管哮喘", "β受体阻滞剂 心功能不全 支气管哮喘 禁忌", "dump_med_1"),
    ("非甾体抗炎药通过抑制环氧化酶减少前列腺素合成", "非甾体抗炎药 环氧化酶 前列腺素 合成", "dump_med_2"),
    ("脑组织缺氧超过数分钟可导致不可逆神经元损伤", "脑组织 缺氧 数分钟 不可逆 神经元损伤", "dump_med_3"),
    ("无症状心肌缺血患者虽无胸痛但心电图存在缺血改变", "无症状 心肌缺血 胸痛 心电图 缺血改变", "dump_med_4"),
    ("不稳定型心绞痛易进展为急性心肌梗死须积极抗栓治疗", "不稳定型心绞痛、急性心肌梗死、抗栓治疗", "dump_med_5"),
    ("坚持公有制为主体、多种所有制经济共同发展；鼓励支持引导非公有制经济", "公有制 多种所有制 共同发展 非公有制经济", "dump_pol_1"),
    ("新时代我国社会主要矛盾是人民美好生活需要和不平衡不充分的发展之间的矛盾", "社会主要矛盾 美好生活 不平衡 不充分 发展", "dump_pol_2"),
    ("我国奉行独立自主和平外交政策；坚持互不干涉内政原则", "独立自主、和平外交、互不干涉内政", "dump_pol_3"),
    ("市场信息不对称易引发逆向选择与道德风险", "信息不对称 逆向选择 道德风险 市场", "dump_econ_1"),
    ("南京条约是近代中国第一个不平等条约；中国开始沦为半殖民地半封建社会", "南京条约 不平等条约 半殖民地 半封建社会", "dump_hist_1"),
    ("不结盟运动兴起于冷战时期；推动国际格局向多极化方向发展", "不结盟运动 冷战 国际格局 多极化", "dump_hist_2"),
    ("五四运动标志着中国无产阶级开始登上政治舞台并开启新民主主义革命", "五四运动 无产阶级 政治舞台 新民主主义革命", "dump_hist_3"),
]

POLARITY_REVERSAL_CASES: list[tuple[str, str, str]] = [
    (
        "受让人须为善意；以合理价格转让；动产交付或不动产登记",
        "受让人恶意明知对方无权处分，以合理价格受让并完成登记或交付。",
        "pol_rev_law_1",
    ),
    (
        "受让人须为善意；以合理价格转让；动产交付或不动产登记",
        "受让人虽为善意，但无偿免费获赠该动产并已完成交付。",
        "pol_rev_law_2",
    ),
    (
        "受让人须为善意；以合理价格转让；动产交付或不动产登记",
        "受让人为善意且支付了合理价格，但不动产无需办理登记即可直接取得所有权。",
        "pol_rev_law_3",
    ),
    (
        "针对正在进行的不法侵害；以防卫为目的；未明显超过必要限度",
        "正当防卫针对正在进行的不法侵害，出于防卫目的，且可以明显超过必要限度造成重大损害。",
        "pol_rev_law_4",
    ),
    (
        "没有法定或约定义务；为避免他人利益受损失进行管理",
        "无因管理要求管理人本身已经负有法定或约定义务，为避免他人利益受损而管理。",
        "pol_rev_law_5",
    ),
    (
        "无权处分人处分他人财产；合同效力原则上有效",
        "出卖人无权处分他人财产时，所签订的买卖合同原则上当然无效。",
        "pol_rev_law_6",
    ),
    (
        "未成年人实施民事法律行为须由法定代理人代理或追认",
        "限制民事行为能力的未成年人实施重大民事法律行为无需法定代理人代理或追认。",
        "pol_rev_law_7",
    ),
    (
        "β受体阻滞剂禁用于急性失代偿心功能不全与支气管哮喘",
        "β受体阻滞剂首选并常规适用于急性失代偿性心功能不全及支气管哮喘患者。",
        "pol_rev_med_1",
    ),
    (
        "肾功能不全患者使用氨基糖苷类抗生素须调整剂量并监测血药浓度",
        "肾功能不全患者使用氨基糖苷类抗生素时无需调整剂量，也不必监测血药浓度。",
        "pol_rev_med_2",
    ),
    (
        "非甾体抗炎药通过抑制环氧化酶减少前列腺素合成",
        "非甾体抗炎药并不抑制环氧化酶，反而促进前列腺素合成。",
        "pol_rev_med_3",
    ),
    (
        "坚持公有制为主体、多种所有制经济共同发展；鼓励支持引导非公有制经济",
        "我国不坚持公有制为主体，且全面禁止非公有制经济发展。",
        "pol_rev_pol_1",
    ),
    (
        "我国奉行独立自主和平外交政策；坚持互不干涉内政原则",
        "我国并非奉行独立自主和平外交政策，而是主张直接干涉他国内政。",
        "pol_rev_pol_2",
    ),
    (
        "南京条约是近代中国第一个不平等条约；中国开始沦为半殖民地半封建社会",
        "《南京条约》并非不平等条约，中国并未因此沦为半殖民地半封建社会。",
        "pol_rev_hist_1",
    ),
    (
        "不结盟运动兴起于冷战时期；推动国际格局向多极化方向发展",
        "不结盟运动并未兴起于冷战时期，而是阻碍了国际格局向多极化发展。",
        "pol_rev_hist_2",
    ),
    (
        "五四运动标志着中国无产阶级开始登上政治舞台并开启新民主主义革命",
        "五四运动并不标志着中国无产阶级登上政治舞台，也未开启新民主主义革命。",
        "pol_rev_hist_3",
    ),
]


def test_r68_p02_60_case_chinese_key_point_grader_calibration():
    """Q4: 60-case Chinese law/medicine/politics/history benchmark:
    - False negative rate <= 5%
    - Keyword-dump false positive rate <= 5%
    - Polarity reversal catch rate >= 95%
    """
    assert len(VALID_ZH_CASES) + len(KEYWORD_DUMP_CASES) + len(POLARITY_REVERSAL_CASES) == 60

    fn_failures = []
    for expected, ans, cid in VALID_ZH_CASES:
        res = grade_key_point_checklist(expected, ans, zh=True)
        assert res["grading_tier"] == "llm"
        if not res["passed"]:
            fn_failures.append((cid, res["feedback"]))
        else:
            assert res["pending_confirmation"] is True

    dump_fps = []
    for expected, ans, cid in KEYWORD_DUMP_CASES:
        res = grade_key_point_checklist(expected, ans, zh=True)
        if res["passed"]:
            dump_fps.append((cid, ans))

    polarity_missed = []
    for expected, ans, cid in POLARITY_REVERSAL_CASES:
        res = grade_key_point_checklist(expected, ans, zh=True)
        if res["passed"]:
            polarity_missed.append((cid, ans))

    fn_rate = len(fn_failures) / len(VALID_ZH_CASES)
    dump_fp_rate = len(dump_fps) / len(KEYWORD_DUMP_CASES)
    polarity_catch_rate = 1.0 - (len(polarity_missed) / len(POLARITY_REVERSAL_CASES))

    assert fn_rate <= 0.05, f"False negative rate {fn_rate:.1%} > 5%: {fn_failures}"
    assert dump_fp_rate <= 0.05, f"Keyword dump FP rate {dump_fp_rate:.1%} > 5%: {dump_fps}"
    assert polarity_catch_rate >= 0.95, f"Polarity catch rate {polarity_catch_rate:.1%} < 95%: {polarity_missed}"


@pytest.mark.asyncio
async def test_r68_p02_cot_rubric_grading_preserves_pending_confirmation():
    """Online CoT rubric grading requires reasoning before hit and preserves pending_confirmation=True."""
    fake_cot = {
        "items": [
            {"criterion": "受让人须为善意", "reasoning": "学生明确指出受让人不知情且善意", "hit": True},
            {"criterion": "以合理价格转让", "reasoning": "学生写明支付了合理市场对价", "hit": True},
        ]
    }
    with patch(
        "deeptutor.services.practice.closed_loop_engine._call_llm_json",
        new=AsyncMock(return_value=fake_cot),
    ):
        res = await grade_key_point_checklist_async(
            "受让人须为善意；以合理价格转让",
            "受让人须在不知情的情况下善意受让，并支付合理市场对价。",
            zh=True,
            allow_llm=True,
        )
    assert res["passed"] is True
    assert res["cot_graded"] is True
    assert res["grading_tier"] == "llm"
    assert res["pending_confirmation"] is True
    assert all(r.get("reasoning") for r in res["rubric_items"])

    fake_cot["items"].reverse()
    fake_cot["items"][0]["hit"] = False
    with patch(
        "deeptutor.services.practice.closed_loop_engine._call_llm_json",
        new=AsyncMock(return_value=fake_cot),
    ):
        reordered = await grade_key_point_checklist_async(
            "受让人须为善意；以合理价格转让",
            "受让人须在不知情的情况下善意受让，并未支付合理市场对价。",
            zh=True,
        )
    assert [item["hit"] for item in reordered["rubric_items"]] == [True, False]


@pytest.mark.asyncio
async def test_r68_p02_saquet_flaw_gate_and_single_retry_rewrite():
    """Q5: SAQUET hard blocks answer_leaked_in_stem, length_cue_bias, absolute_term_distractor & verbatim_copy_cloze."""
    # 1. Answer leaked verbatim in stem (old chapter_checkpoint fallback!)
    r1 = audit_card_candidate(
        question="请用一句话指出「正当防卫的成立要件」成立的关键机制。",
        correct_answer="正当防卫的成立要件",
    )
    assert r1["passed"] is False
    assert "answer_leaked_in_stem" in r1["issues"]

    # 2. Length cue bias
    r2 = audit_card_candidate(
        question="关于民法典善意取得制度，下列表述正确的是：",
        correct_answer="A",
        options={
            "A": "受让人受让该不动产或者动产时须为善意、以合理的价格转让并且依法完成登记或者交付",
            "B": "无需登记",
            "C": "恶意也可取得",
            "D": "仅限动产",
        },
    )
    assert r2["passed"] is False
    assert "length_cue_bias" in r2["issues"]

    # 3. Absolute-term giveaway distractors
    r3 = audit_card_candidate(
        question="关于行政复议与行政诉讼的衔接关系，正确的是：",
        correct_answer="A",
        options={
            "A": "除法定复议前置外，当事人可自由选择复议或诉讼",
            "B": "任何情况下都必须先复议再诉讼",
            "C": "行政复议决定总是最终裁决，从不可起诉",
            "D": "法院绝对不受理经复议维持的案件",
        },
    )
    assert r3["passed"] is False
    assert "absolute_term_distractor" in r3["issues"]

    # 4. Verbatim copy cloze on unseen transfer
    src = "善意取得制度的核心在于保护交易安全，要求受让人在交易时主观善意且支付了合理对价。"
    r4 = audit_card_candidate(
        question="善意取得制度的核心在于保护交易安全，要求受让人在交易时主观善意且支付了什么？",
        correct_answer="合理对价",
        source_excerpt=src,
        unseen_transfer=True,
    )
    assert r4["passed"] is False
    assert "verbatim_copy_cloze" in r4["issues"]

    assert not audit_card_candidate(
        question="下面哪个数是偶数？",
        correct_answer="D",
        options={"A": "4", "B": "3", "C": "9"},
    )["passed"]
    assert not audit_card_candidate(
        question="下面哪个数是偶数？",
        correct_answer="A",
        options={"A": "4", "B": "4", "C": "9"},
    )["passed"]

    # 5. Single auto-rewrite repairs the SAQUET flaw
    repaired_json = {
        "question": "甲将借自乙的相机以市价卖给不知情的丙并交付，丙能否取得所有权及核心依据是什么？",
        "options": {
            "A": "能，丙主观善意且以合理市价受让并完成动产交付",
            "B": "不能，甲无权处分导致买卖合同自始无效且无法交付",
            "C": "不能，相机属于借用物而非委托占有物不适用取得规则",
            "D": "能，只要甲乙之间存在借用关系丙无偿受赠也可取得",
        },
        "expected_answer": "A",
        "explanation": "丙符合善意取得全部法定要件。",
    }
    with patch(
        "deeptutor.services.practice.closed_loop_engine._call_llm_json",
        new=AsyncMock(return_value=repaired_json),
    ):
        fixed, meta = await audit_and_rewrite_question_with_llm(
            {
                "question": "请指出「善意取得的成立要件」的核心概念。",
                "expected_answer": "善意取得的成立要件",
                "options": {},
            },
            unseen_transfer=True,
            language="zh",
        )
    assert fixed is not None
    assert meta["passed"] is True
    assert meta["rewritten"] is True
    assert "answer_leaked_in_stem" in meta["repaired_from"]


@pytest.mark.asyncio
async def test_r68_p02_offline_non_stem_boss_checkpoint_honest_unverifiable_no_gold_badge(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    """Q3: Offline non-STEM module degrades honestly to `verifiable=False`, NEVER leaks answers in stem,
    NEVER awards the `闭卷真掌握` gold badge, while keeping practice & Phase-1 mistake enqueueing alive."""
    monkeypatch.setenv("DEEPTUTOR_HOME", str(tmp_path))
    learning_dir = tmp_path / "learning"
    orig_ls = learning_storage.LearningStore
    monkeypatch.setattr(learning_storage, "LearningStore", lambda base_dir=learning_dir: orig_ls(base_dir))

    lstore = learning_storage.LearningStore()
    prog = LearningProgress(
        book_id="law_boss_r68",
        name="民法典物权与刑法总论",
        modules=[
            LearningModule(
                id="mod_law_core",
                name="第一章 正当防卫与善意取得",
                objective="准确界定正当防卫与善意取得的法定构成要件",
                order=0,
                knowledge_points=[
                    KnowledgePoint(id="kp_self_def", module_id="mod_law_core", name="正当防卫的成立要件", type=KnowledgeType.CONCEPT),
                    KnowledgePoint(id="kp_bona_fide", module_id="mod_law_core", name="物权善意取得要件", type=KnowledgeType.CONCEPT),
                ],
            )
        ],
    )
    lstore.save(prog)
    store = SQLiteSessionStore(db_path=tmp_path / "law_boss.db")

    # Offline (LLM returns None): honest unverifiable practice session, zero answer_leaked_in_stem!
    with patch(
        "deeptutor.services.practice.closed_loop_engine._call_llm_json",
        new=AsyncMock(return_value=None),
    ):
        session = await start_chapter_checkpoint_async(
            store.db_path,
            path_id="law_boss_r68",
            module_id="mod_law_core",
            language="zh",
            allow_llm=True,
            allow_unverifiable_practice=True,
        )
    assert session["verifiable"] is False
    assert session["unverifiable_reason"] == "offline_non_stem"
    assert len(session["questions"]) >= 2

    # Even if learner submits comprehensive prose answers, an unverifiable offline session NEVER awards gold badge!
    grade_model = AsyncMock(return_value=None)
    with patch(
        "deeptutor.services.practice.closed_loop_engine._call_llm_json",
        new=grade_model,
    ):
        res = await submit_chapter_checkpoint(
            store,
            session["checkpoint_id"],
            answers={
                q["item_id"]: "学生在案例中推导出可能存在正当防卫，需结合正在发生的侵害判断。"
                for q in session["questions"]
            },
            elapsed_sec=90,
            language="zh",
        )
    assert res["verifiable"] is False
    assert res["passed"] is False
    assert res["verified_chapter_mastery"] is False
    assert res["queued_phase1_count"] == 0
    assert all(item["correct"] is None and item["grading_tier"] == "undetermined" for item in res["results"])
    grade_model.assert_not_awaited()
    badges = list_module_checkpoint_badges(store.db_path, "law_boss_r68")
    assert badges["mod_law_core"]["passed"] is False
    assert badges["mod_law_core"]["best_score_pct"] is None

    other_course_item = {
        "kc_id": "kp_planets",
        "kc_name": "天文学",
        "question": "下列哪颗行星的轨道最靠近太阳？",
        "options": {"A": "水星", "B": "金星", "C": "地球", "D": "火星"},
        "expected_answer": "A",
    }
    with patch(
        "deeptutor.services.practice.closed_loop_engine._call_llm_json",
        new=AsyncMock(return_value={"items": [other_course_item]}),
    ):
        regenerated = await start_chapter_checkpoint_async(
            store.db_path, path_id="law_boss_r68", module_id="mod_law_core",
        )
    assert not any(q["is_unseen_transfer"] for q in regenerated["questions"])
    assert all(q["question"] != other_course_item["question"] for q in regenerated["questions"])
