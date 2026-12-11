"""Junior-high Chemistry (`j_chem`) KC templates covering all 42 anchor & flagship Sub-KCs.

Strictly junior curriculum scope (0 high-school leaks: no mol, 22.4 L, K_a, K_sp, or hc_* codes).
"""

from __future__ import annotations

from fractions import Fraction
import random

from . import KcSpecFn, KcTemplateSpec, kc_spec


def _jc_u01_t01_s1(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        pair = rng.choice([
            ("冰雪融化与酒精挥发", "只是物质状态改变，没有生成新物质，属于物理变化"),
            ("食物腐烂与铜器生锈", "变化后生成了性质不同的新物质，属于化学变化"),
        ])
        return kc_spec(
            stem_zh=f"下列关于“{pair[0]}”这一日常变化过程的本质归类与判据，最严谨的是：",
            stem_en=f"Classify '{pair[0]}' and identify the scientific criterion:",
            correct_zh=f"{pair[1]}",
            correct_en=f"Judged by new-substance formation: {pair[1]}",
            distractors_zh=[
                "主要看过程是否伴随吸热或放热现象",
                "只要变化后不易恢复原状就属于化学变化",
                "只要发生状态改变就必然伴随着新物质生成",
            ],
            distractors_en=[
                "Judged mainly by heat absorption or release",
                "Irreversible processes are chemical changes",
                "Any phase change forms new substances",
            ],
            misc_codes=("jc_phys_vs_chem_change", "jc_change_phenom_as_proof", "jc_reversible_means_phys"),
            explanation_zh="判断物理变化与化学变化的唯一标准是有无新物质生成，与是否放热、吸热或是否可逆无关。",
            explanation_en="Only new-substance formation distinguishes chemical from physical change.",
            steps_zh=("聚焦变化前后分子或物质种类是否改变", "排除以热效应或可逆性为判据的误区", f"得出结论：{pair[1]}"),
        )
    pair = rng.choice([
        ("钢铁生锈与蜡烛燃烧", "生成了铁锈或二氧化碳等新物质，属于化学变化"),
        ("干冰升华与浓盐酸挥发", "只是状态或聚集形态改变，没有生成新物质，属于物理变化"),
    ])
    return kc_spec(
        stem_zh=f"判断“{pair[0]}”属于物理变化还是化学变化时，最本质的科学判据及结论是：",
        stem_en=f"What is the fundamental criterion for classifying '{pair[0]}' as physical or chemical change?",
        correct_zh=f"是否有新物质生成；{pair[1]}",
        correct_en="Whether new substances are formed",
        distractors_zh=[
            "是否伴随发光、放热或产生气泡等现象",
            "变化后能否轻易恢复原状",
            "分子之间的间隔是否发生了变化",
        ],
        distractors_en=[
            "Whether light, heat, or bubbles appear",
            "Whether the change is reversible",
            "Whether intermolecular spacing changes",
        ],
        misc_codes=("jc_phys_vs_chem_change", "jc_change_phenom_as_proof", "jc_reversible_means_phys"),
        explanation_zh="物理变化与化学变化的唯一本质区别是“有没有新物质生成”。灯泡发光发热、水沸腾冒泡等有明显现象但无新物质，仍为物理变化。",
        explanation_en="The sole essential criterion is whether new substances form; visible phenomena like boiling bubbles do not prove chemical change.",
        steps_zh=("追问变化前后是否生成了化学组成不同的新物质", "排除“发光放热冒泡必为化学变化”的误区", f"确认结论：{pair[1]}"),
    )


def _jc_u01_t05_s3(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    v_target = rng.choice([18, 36, 42])
    if unseen:
        v_obs = rng.choice([15, 25, 35])
        return kc_spec(
            stem_zh=f"某同学用 50 mL 量筒分别盛装甲、乙两份液体，甲液采用仰视读数恰好为 ${v_obs}\\text{{ mL}}$，乙液采用俯视读数也恰好为 ${v_obs}\\text{{ mL}}$，则甲、乙的实际液体体积：",
            stem_en=f"Using a 50 mL cylinder, liquid A reads {v_obs} mL looking up and liquid B reads {v_obs} mL looking down. Compare actual volumes:",
            correct_zh=f"甲的实际体积大于 ${v_obs}\\text{{ mL}}$，乙的实际体积小于 ${v_obs}\\text{{ mL}}$",
            correct_en=f"Actual A > {v_obs} mL, actual B < {v_obs} mL",
            distractors_zh=[
                f"甲的实际体积小于 ${v_obs}\\text{{ mL}}$，乙的实际体积大于 ${v_obs}\\text{{ mL}}$",
                f"甲和乙的实际体积都恰好等于 ${v_obs}\\text{{ mL}}$",
                f"甲和乙的实际体积都大于 ${v_obs}\\text{{ mL}}$，只是乙偏大更多",
            ],
            distractors_en=[
                f"Actual A < {v_obs} mL, actual B > {v_obs} mL",
                f"Both equal {v_obs} mL",
                f"Both exceed {v_obs} mL",
            ],
            misc_codes=("jc_cylinder_read_inverted", "jc_quant_ratio_unit_err", "jc_lab_apparatus_safety_err"),
            explanation_zh=f"“仰小俯大”指读数偏小/偏大：仰视读出 ${v_obs}\\text{{ mL}}$ 说明真实体积高于 ${v_obs}\\text{{ mL}}$；俯视读出 ${v_obs}\\text{{ mL}}$ 说明真实体积低于 ${v_obs}\\text{{ mL}}$。",
            explanation_en="Looking up under-reads (actual > reading); looking down over-reads (actual < reading).",
            steps_zh=("画视线—凹液面—刻度线连线判断读数与真实值关系", f"仰视读出 {v_obs} mL 即真实大于 {v_obs} mL", f"俯视读出 {v_obs} mL 即真实小于 {v_obs} mL"),
        )
    mode = rng.choice(["仰视读数（视线从下往上看凹液面最低处）", "俯视读数（视线从上往下看凹液面最低处）"])
    is_up = "仰视" in mode
    ans = (
        f"读数比真实体积偏小；若用该错误姿势去量取目标 {v_target} mL 液体，实际倒出体积会偏大"
        if is_up
        else f"读数比真实体积偏大；若用该错误姿势去量取目标 {v_target} mL 液体，实际倒出体积会偏小"
    )
    wrong = (
        f"读数比真实体积偏大；量取 {v_target} mL 时实际体积偏大"
        if is_up
        else f"读数比真实体积偏小；量取 {v_target} mL 时实际体积偏小"
    )
    return kc_spec(
        stem_zh=f"用量筒量取液体体积时，某同学采用了“{mode}”读数方式（目标刻度 {v_target} mL，应选 50 mL 量筒）。关于“直接读已知液体”与“按目标量取液体”的偏差判定正确的是：",
        stem_en=f"When using a graduated cylinder at {v_target} mL with '{mode}', how do read-off and dispensed-volume errors behave?",
        correct_zh=ans,
        correct_en="Up under-reads; down over-reads",
        distractors_zh=[
            wrong,
            "仰视与俯视都不会影响量取体积，只是视线习惯问题",
            "应选用 100 mL 大量筒来一次性量取 18 mL 液体误差更小",
        ],
        distractors_en=[
            "Both read and dispense skew in the exact same direction",
            "Viewing angle has no effect on graduated cylinder volume",
            "Use a 100 mL cylinder when measuring 18 mL liquid",
        ],
        misc_codes=("jc_cylinder_read_inverted", "jc_quant_ratio_unit_err", "jc_lab_apparatus_safety_err"),
        explanation_zh="口诀“羊小虎大（仰小俯大）”仅针对读数本身：仰视时视线连线交量筒壁更低导致读数偏小，因此倒液达到目标读数时实际体积已超过刻度（偏大）；俯视反之。",
        explanation_en="Reading error and dispensing error are opposite: looking down over-reads so stopping at the target mark under-dispenses.",
        steps_zh=("画三点连线（眼—凹液面最低处—量筒前刻度）判读数偏差", "区分“读现有液体”和“量指定体积”的反向关系", "选最接近且略大于目标体积的量筒规格"),
    )


def _jc_u02_t01_s1(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        v_air = rng.choice([200, 300, 500])
        v_o2 = int(round(v_air * 0.21))
        v_n2 = int(round(v_air * 0.78))
        return kc_spec(
            stem_zh=f"实验室用红磷燃烧测定空气中氧气含量后，测得被消耗掉的氧气体积约为 ${v_o2}\\text{{ mL}}$（按氧气占空气体积分数 $21\\%$、氮气占 $78\\%$ 计），则原密闭容器内空气总体积与剩余氮气体积分别约为：",
            stem_en=f"If ${v_o2}\\text{{ mL}}$ of O2 (21% by volume) is consumed from dry air, find the original air volume and N2 (78%) volume:",
            correct_zh=f"空气总体积约 ${v_air}\\text{{ mL}}$，氮气约 ${v_n2}\\text{{ mL}}$",
            correct_en=f"Air approx ${v_air}\\text{{ mL}}$, N2 approx ${v_n2}\\text{{ mL}}$",
            distractors_zh=[
                f"空气总体积约 ${v_air}\\text{{ g}}$，氮气约 ${v_n2}\\text{{ g}}$",
                f"空气总体积约 ${v_o2 * 2}\\text{{ mL}}$，氮气约 ${v_o2}\\text{{ mL}}$",
                f"空气总体积约 ${int(round(v_o2 / 0.78))}\\text{{ mL}}$，氮气约 ${v_o2}\\text{{ mL}}$",
            ],
            distractors_en=[
                f"Air {v_air} g, N2 {v_n2} g",
                f"Air {v_o2 * 2} mL, N2 {v_o2} mL",
                "Inverted 21% and 78%",
            ],
            misc_codes=("jc_air_o2_mass_vs_vol", "jc_quant_ratio_unit_err", "jc_formula_mass_frac_100"),
            explanation_zh=f"由氧气体积分数 $21\\%$ 反推原空气总体积 $V = {v_o2} \\div 21\\% = {v_air}\\text{{ mL}}$，再求氮气体积 ${v_air}\\times 78\\% = {v_n2}\\text{{ mL}}$（均用体积单位）。",
            explanation_en=f"Air volume $= {v_o2} / 0.21 = {v_air}$ mL; N2 $= {v_air} \\times 0.78 = {v_n2}$ mL.",
            steps_zh=(f"由 $V(\\text{{O}}_2) = {v_o2}\\text{{ mL}}$ 除以 $21\\%$ 反推空气总体积", "乘 $78\\%$ 计算氮气体积", "确认空气成分百分比是体积分数"),
        )
    v_air = rng.choice([100, 200, 500])
    v_n2 = int(round(v_air * 0.78))
    v_o2 = int(round(v_air * 0.21))
    return kc_spec(
        stem_zh=f"空气中各成分的含量通常以**体积分数**表示（$\\text{{N}}_2$ 占 $78\\%$、$\\text{{O}}_2$ 占 $21\\%$）。则 ${v_air}\\text{{ L}}$ 干燥空气中约含氧气与氮气的体积分别为：",
        stem_en=f"Air is 78% N2 and 21% O2 by volume. Find the volumes of O2 and N2 in ${v_air}\\text{{ L}}$ of dry air:",
        correct_zh=f"氧气约 ${v_o2}\\text{{ L}}$，氮气约 ${v_n2}\\text{{ L}}$",
        correct_en=f"O2 ${v_o2}\\text{{ L}}$, N2 ${v_n2}\\text{{ L}}$",
        distractors_zh=[
            f"氧气约 ${v_o2}\\text{{ g}}$，氮气约 ${v_n2}\\text{{ g}}$",
            f"氧气约 ${v_n2}\\text{{ L}}$，氮气约 ${v_o2}\\text{{ L}}$",
            "氧气占空气质量的 $21\\%$，氮气与氧气质量比为 $78:21$",
        ],
        distractors_en=[
            f"O2 ${v_o2}\\text{{ g}}$, N2 ${v_n2}\\text{{ g}}$",
            f"O2 ${v_n2}\\text{{ L}}$, N2 ${v_o2}\\text{{ L}}$ (swapped)",
            "Mass ratio N2:O2 is 78:21",
        ],
        misc_codes=("jc_air_o2_mass_vs_vol", "jc_quant_ratio_unit_err", "jc_formula_mass_frac_100"),
        explanation_zh=f"空气中 $78\\%$（氮气）、$21\\%$（氧气）指体积分数，不是质量分数；${v_air}\\text{{ L}}$ 空气中 $\\text{{O}}_2$ 约为 ${v_air}\\times 21\\%={v_o2}\\text{{ L}}$，$\\text{{N}}_2$ 约为 ${v_n2}\\text{{ L}}$。",
        explanation_en=f"78% and 21% are volume fractions, giving ${v_o2}$ L O2 and ${v_n2}$ L N2.",
        steps_zh=("锁定“体积分数”关键词，排除质量分数错误选项", f"计算 ${v_air}\\times 21\\%={v_o2}\\text{{ L}}$", f"计算 ${v_air}\\times 78\\%={v_n2}\\text{{ L}}$"),
    )


def _jc_u02_t04_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        sub = rng.choice([
            ("木炭在纯氧中燃烧", "剧烈燃烧，发出白光，放出热量，生成能使澄清石灰水变浑浊的气体", "发出白光并直接生成二氧化碳气体", "产生大量白色烟雾并生成黑色固体"),
            ("硫粉在纯氧中燃烧", "发出明亮的蓝紫色火焰，放出热量，生成有刺激性气味的气体", "产生淡蓝色火焰并直接生成二氧化硫气体", "发出耀眼白光并产生大量白色固体颗粒"),
        ])
        return kc_spec(
            stem_zh=f"在“{sub[0]}”实验中，下列关于现象描述完全符合实验观察规范（无生成物名称夹带）的是：",
            stem_en=f"Select the valid experimental observation (without naming products) for '{sub[0]}':",
            correct_zh=sub[1],
            correct_en=sub[1],
            distractors_zh=[
                sub[2],
                sub[3],
                "物质在氧气中燃烧剧烈程度与在空气中完全相同",
            ],
            distractors_en=[
                "Names the chemical product",
                "Wrong flame/smoke description",
                "Same intensity in air and pure O2",
            ],
            misc_codes=("jc_o2_burn_smoke_vs_fog", "jc_obs_conclusion_as_phenom", "jc_o2_combust_vs_support"),
            explanation_zh="描述燃烧现象只可写光/火焰颜色、热量变化与气体气味或石灰水变浑浊等可见特征，不能出现“生成二氧化碳/二氧化硫”等产物名称。",
            explanation_en="State visible light/flame, heat, and odor/limewater effects without naming chemical formulas.",
            steps_zh=("对比空气与纯氧中燃烧剧烈程度差异", "剔除夹带生成物名称的选项", f"确认规范现象：{sub[1]}"),
        )
    sub = rng.choice([
        ("红磷在空气中燃烧", "产生大量白烟，放出热量", "产生大量白雾"),
        ("细铁丝在纯氧中燃烧", "剧烈燃烧，火星四射，放出热量，生成黑色固体", "生成黑色四氧化三铁气体"),
    ])
    return kc_spec(
        stem_zh=f"在规范描述“{sub[0]}”的实验现象时（严分烟/雾、光/火焰，且现象中禁止直接说出生成物化学名称），下列叙述完全规范的是：",
        stem_en=f"Which experimental observation for '{sub[0]}' obeys standard terminology (smoke vs fog, no product name)?",
        correct_zh=sub[1],
        correct_en="Visible light/sparks and solid/gas state without naming product",
        distractors_zh=[
            sub[2],
            "产生大量白烟并直接生成白色的五氧化二磷物质",
            "发出耀眼白光，生成蓝色火焰与刺激性烟雾",
        ],
        distractors_en=[
            "Confuses solid smoke particles with liquid fog droplets",
            "Names the specific chemical product inside the observation",
            "Wrong flame color or spark description during combustion",
        ],
        misc_codes=("jc_o2_burn_smoke_vs_fog", "jc_obs_conclusion_as_phenom", "jc_o2_combust_vs_support"),
        explanation_zh="烟是固体小颗粒分散，雾是液滴悬浮（如磷燃烧生成固体颗粒叫白烟非白雾）；描述实验现象只能写颜色/状态变化，不能出现具体产物名如“生成五氧化二磷/四氧化三铁”。",
        explanation_en="Smoke is solid particles (P2O5), fog is liquid droplets; observations must describe visible properties, not product names.",
        steps_zh=("严分烟（固粒）与雾（液滴）", "剔除直接说出产物化学名称的“结论充当现象”选项", f"确认：{sub[1]}"),
    )


def _jc_u02_t06_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        m_sol = rng.choice([34, 68, 102])
        return kc_spec(
            stem_zh=f"取两份完全相同、各含 ${m_sol}\\text{{ g}}$ 过氧化氢溶液的试样甲和乙：向甲中加入 $1\\text{{ g}}$ 二氧化锰粉末，乙中不加任何催化剂。待两份溶液完全分解后，关于生成氧气的速率与总质量关系正确的是：",
            stem_en=f"Two identical ${m_sol}\\text{{ g}}$ H2O2 samples A (with 1 g MnO2) and B (no catalyst) decompose completely. Compare O2 rate and total mass:",
            correct_zh="甲产生氧气的速率明显快于乙，但甲、乙最终生成氧气的总质量相等",
            correct_en="A decomposes faster than B, while total O2 mass is equal",
            distractors_zh=[
                "甲不仅速率更快，而且最终生成氧气的总质量也比乙多",
                "甲中加入了二氧化锰，反应结束后过滤回收的二氧化锰质量小于 $1\\text{ g}$",
                "没有催化剂的乙溶液在常温下绝对不会放出任何氧气，总产量为零",
            ],
            distractors_en=[
                "A yields more total O2",
                "Recovered MnO2 is less than 1 g",
                "B produces zero O2",
            ],
            misc_codes=("jc_o2_catalyst_mass_change", "jc_decomp_vs_comb_type", "jc_exp_control_var_missing"),
            explanation_zh="催化剂只改变反应速率（加快分解），不能改变反应物的量，因此甲、乙最终生成的氧气总质量完全相等；二氧化锰反应前后质量仍为 $1\\text{ g}$。",
            explanation_en="Catalyst speeds up decomposition without altering reactant quantity, so final O2 yield is identical.",
            steps_zh=("比较速率：有催化剂的甲更快", "比较总产量：两份等量 H2O2 完全分解产氧相等", "核对催化剂质量反应前后仍为 1 g"),
        )
    cat = rng.choice(["二氧化锰催化过氧化氢分解", "二氧化锰催化氯酸钾受热分解"])
    return kc_spec(
        stem_zh=f"以“{cat}”为例理解催化剂的“一变两不变”核心特征，下列说法中完全正确的是：",
        stem_en=f"Regarding catalysts in '{cat}' ('one changes, two stay unchanged'), which statement is accurate?",
        correct_zh="只能改变化学反应速率，不能增加最终生成氧气的总质量；反应前后催化剂自身质量与化学性质不变",
        correct_en="Alters rate only; catalyst mass and chemical properties stay unchanged",
        distractors_zh=[
            "加入催化剂越多，最终制得的氧气总质量也越多",
            "催化剂在反应前后质量和所有物理性质、化学性质都绝对不变",
            "催化剂只能加快反应速率，而二氧化锰在所有反应中都是催化剂",
        ],
        distractors_en=[
            "Adding more catalyst increases the final O2 product yield",
            "Catalyst physical and chemical properties both stay unchanged",
            "MnO2 acts as a catalyst in every chemical reaction",
        ],
        misc_codes=("jc_o2_catalyst_mass_change", "jc_decomp_vs_comb_type", "jc_exp_control_var_missing"),
        explanation_zh="催化剂“一变”指改变化学反应速率（可加快也可减慢）；“两不变”指自身质量与化学性质不变（物理性质如颗粒大小可能变），且绝不改变产物总产量。",
        explanation_en="A catalyst alters rate without changing total yield; its own mass and chemical identity are conserved.",
        steps_zh=("确认催化剂不增加氧气总产量", "限定“两不变”为质量与化学性质（非物理性质）", "排除“只能加快”等绝对化错误"),
    )


def _jc_u03_t01_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        case = rng.choice([
            ("$100\\text{ mL}$ 水与 $100\\text{ mL}$ 酒精充分混合后，总体积小于 $200\\text{ mL}$", "分子之间存在间隔，水分子与酒精分子相互进入彼此空隙"),
            ("一滴红墨水滴入整杯清水中，静置一段时间后整杯水都变红", "分子在不断做无规则运动，使红墨水微粒扩散至整杯水"),
        ])
        return kc_spec(
            stem_zh=f"从微观粒子视角分析日常现象“{case[0]}”，最合理解释其成因的是：",
            stem_en=f"From a microscopic view, explain '{case[0]}':",
            correct_zh=case[1],
            correct_en="Molecular spacing / constant random motion",
            distractors_zh=[
                "混合或扩散过程中，分子的体积自身缩小并发生了破裂",
                "液体分子间紧密挨着没有空隙，是因为部分液体蒸发了",
                "该过程生成了新的分子，因此总体积减小且颜色改变",
            ],
            distractors_en=[
                "Molecules shrink or split",
                "No spaces exist between liquid molecules",
                "New molecules formed",
            ],
            misc_codes=("jc_molecule_expand_heat", "jc_phys_vs_chem_change", "jc_atom_vs_molecule_div"),
            explanation_zh="水与酒精混合总体积变小证明分子间有间隔；红墨水扩散证明分子在不断运动。物理混合过程中分子自身大小与种类均不变。",
            explanation_en="Volume contraction shows intermolecular spacing; dye diffusion shows constant molecular motion.",
            steps_zh=("判断属于分子间隔还是分子运动现象", "排除分子破裂或体积自身变化错项", f"确认：{case[1]}"),
        )
    case = rng.choice([
        ("湿衣服晾干、花香四溢与品红在热水中扩散更快", "分子在不断运动，且温度越高分子运动速率越快"),
        ("6000 L 氧气压缩装入 40 L 钢瓶、物质热胀冷缩", "分子之间存在间隔，受压或降温时分子间间隔变小"),
    ])
    return kc_spec(
        stem_zh=f"用微观粒子的基本性质解释常见宏观现象：“{case[0]}”，其最核心的微观解释是：",
        stem_en=f"Explain '{case[0]}' using basic molecular properties:",
        correct_zh=case[1],
        correct_en="Molecules move constantly / have spaces between them",
        distractors_zh=[
            "热胀冷缩是因为分子本身的体积受热变大、遇冷变小",
            "压缩气体是因为气体分子自身被压扁变小了",
            "固态和液态物质里的分子静止不动，只有气体分子在运动",
        ],
        distractors_en=[
            "Molecule size expands when heated",
            "Gas molecules shrink under pressure",
            "Solid/liquid molecules do not move",
        ],
        misc_codes=("jc_molecule_expand_heat", "jc_phys_vs_chem_change", "jc_atom_vs_molecule_div"),
        explanation_zh="在物理变化如压气、热胀冷缩、挥发扩散中，分子本身的大小和质量都不会改变，改变的只是分子之间的间隔或位置（不断运动且升温加快）。",
        explanation_en="Molecular volume does not expand with heat or shrink under pressure; only intermolecular spacing or motion rate changes.",
        steps_zh=("排查“分子本身变大变小”经典错项", "匹配扩散→运动、压缩/热胀冷缩→间隔", f"确认：{case[1]}"),
    )


def _jc_u03_t04_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        ion = rng.choice([
            ("11 号钠元素微粒", "2, 8", 11, 10, "阳离子（$\\text{Na}^+$），因质子数 $11$ 大于核外电子数 $10$"),
            ("16 号硫元素微粒", "2, 8, 8", 16, 18, "阴离子（$\\text{S}^{2-}$），因核外电子数 $18$ 大于质子数 $16$"),
            ("8 号氧元素微粒", "2, 8", 8, 10, "阴离子（$\\text{O}^{2-}$），因核外电子数 $10$ 大于质子数 $8$"),
        ])
        return kc_spec(
            stem_zh=f"已知某微粒结构示意图显示：核内质子数为 ${ion[2]}$，核外各层电子排布为 ${ion[1]}$（对应 {ion[0]}）。该微粒的类别及电性判断正确的是：",
            stem_en=f"A particle ({ion[0]}) has {ion[2]} protons and electron shells {ion[1]}. Identify its type and charge:",
            correct_zh=ion[4],
            correct_en=f"Ion with {ion[2]} protons and {ion[3]} electrons",
            distractors_zh=[
                "属于中性原子，因为最外层已经达到 $8$ 电子稳定结构",
                "核内质子数等于核外电子数，属于稀有气体原子",
                "化学变化中该微粒的原子核内质子数发生改变才带电",
            ],
            distractors_en=[
                "Neutral atom because outer shell has 8 electrons",
                "Noble gas atom",
                "Proton count changed to form charge",
            ],
            misc_codes=("jc_ion_diagram_neutral_mix", "jc_electron_shell_rule_err", "jc_atom_struct_proton_id"),
            explanation_zh=f"原子得失电子形成离子后质子数不变：质子数 ${ion[2]}$ 与电子总数 ${ion[3]}$ 不相等，故属于{ion[4]}。",
            explanation_en=f"Protons ({ion[2]}) != electrons ({ion[3]}), forming an ion while proton count remains constant.",
            steps_zh=(f"计算核外电子总数 $= {ion[3]}$", f"比较质子数 {ion[2]} 与电子数 {ion[3]} 确定阴/阳离子", "记住离子带电由得失电子引起，质子数不变"),
        )
    elem = rng.choice([
        ("12 号镁元素（Mg）的原子", "2, 8, 2", "金属元素，在反应中易失去 2 个电子", 12, 10),
        ("17 号氯元素（Cl）的原子", "2, 8, 7", "非金属元素，在反应中易得到 1 个电子", 17, 18),
        ("10 号氖元素（Ne）的原子", "2, 8", "稀有气体元素，化学性质稳定", 10, 10),
    ])
    return kc_spec(
        stem_zh=f"某微观粒子核内质子数为 ${elem[3]}$，核外各电子层由内到外排布依次为 ${elem[1]}$。该微粒所属类别与特征分别是（针对 {elem[0]}）：",
        stem_en=f"A particle has {elem[3]} protons and electron shells {elem[1]} ({elem[0]}). Identify its category and behavior:",
        correct_zh=f"属于中性原子；{elem[2]}",
        correct_en=f"Neutral atom; {elem[2]}",
        distractors_zh=[
            "属于阳离子，因为最外层电子未达到 8 个",
            "核电荷数等于核外电子数，但在化学变化中原子核也经常破裂",
            "所有最外层为 2 个电子的原子化学性质都完全一样易失电子",
        ],
        distractors_en=[
            "Cation",
            "Nucleus splits in ordinary chemical reactions",
            "All 2-valence atoms lose electrons easily",
        ],
        misc_codes=("jc_electron_shell_rule_err", "jc_ion_diagram_neutral_mix", "jc_atom_struct_proton_id"),
        explanation_zh=f"质子数 ${elem[3]}$ 等于核外电子总数，故为中性原子（若不等才为阴/阳离子）；{elem[2]}（仅第 1 层为 2 电子的 He 已稳定）。",
        explanation_en=f"Protons ({elem[3]}) equal total electrons, so it is a neutral atom; {elem[2]}.",
        steps_zh=("比较核内质子数与核外电子总数定原子还是离子", "观察最外层电子数判定元素类别与得失电子倾向", "注意氦 He 仅一层 2 电子已达稳定结构"),
    )


def _jc_u03_t07_s1(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        subs = rng.choice(["过氧化氢（$\\text{H}_2\\text{O}_2$）", "甲烷（$\\text{CH}_4$）"])
        is_h2o2 = "过氧化氢" in subs
        ans = (
            "过氧化氢由氢元素和氧元素组成；1 个过氧化氢分子由 2 个氢原子和 2 个氧原子构成"
            if is_h2o2
            else "甲烷由碳元素和氢元素组成；1 个甲烷分子由 1 个碳原子和 4 个氢原子构成"
        )
        wrong = (
            "过氧化氢由 1 个水分子和 1 个氧原子构成"
            if is_h2o2
            else "甲烷由 1 个碳元素和 4 个氢元素组成"
        )
        return kc_spec(
            stem_zh=f"严格区分宏观“元素—组成”与微观“分子—原子—构成”两套表述体系，描述物质“{subs}”时唯一正确的是：",
            stem_en=f"Apply strict macro/micro naming rules to describe '{subs}':",
            correct_zh=ans,
            correct_en=ans,
            distractors_zh=[
                wrong,
                f"{subs} 中直接含有自由移动的氢气分子（$\\text{{H}}_2$）",
                "元素的种类由原子的相对原子质量决定，与质子数无关",
            ],
            distractors_en=[
                "Mixes macro elements with counts or molecules inside molecules",
                "Contains free H2 molecules",
                "Atomic mass determines element identity",
            ],
            misc_codes=("jc_element_vs_atom_macro_micro", "jc_atom_struct_proton_id", "jc_atom_vs_molecule_div"),
            explanation_zh="元素只讲种类不讲个数（用于宏观“组成”）；分子由原子“构成”（必写清原子个数，且一种分子里绝不含另一种分子）。",
            explanation_en="Elements describe macro composition without counts; molecules consist of counted atoms.",
            steps_zh=("宏观只配元素种类，不加个数", "微观分子配具体原子个数", "排除分子内含其他分子及质子数误区"),
        )
    subs = rng.choice(["水（$\\text{H}_2\\text{O}$）", "二氧化碳（$\\text{CO}_2$）"])
    is_h2o = "水" in subs
    ans = "水由氢元素和氧元素组成；1 个水分子由 2 个氢原子和 1 个氧原子构成" if is_h2o else "二氧化碳由碳元素和氧元素组成；1 个二氧化碳分子由 1 个碳原子和 2 个氧原子构成"
    wrong = "水由氢原子和氧原子组成" if is_h2o else "二氧化碳由 1 个碳元素和 2 个氧元素构成"
    return kc_spec(
        stem_zh=f"元素是质子数相同的一类原子的总称（宏观概念，只讲种类不讲个数）。下列关于“{subs}”组成的宏—微严格规范表述是：",
        stem_en=f"Follow strict macro/micro naming rules (elements vs atoms/molecules) to describe '{subs}':",
        correct_zh=ans,
        correct_en="Correct macro element composition and micro atomic constitution",
        distractors_zh=[
            wrong,
            f"{subs} 中含有一个氧气分子（$\\text{{O}}_2$）",
            "决定元素种类的是原子最外层电子数，而非质子数",
        ],
        distractors_en=[
            "Mixes macro elements with micro counts",
            "Contains O2 molecules",
            "Valence electrons determine element identity",
        ],
        misc_codes=("jc_element_vs_atom_macro_micro", "jc_atom_struct_proton_id", "jc_atom_vs_molecule_div"),
        explanation_zh="铁律：宏观物质配“由……元素组成”（不能配个数、不能说由原子直接组成分子物质）；微观分子配“由……原子构成”（必配个数且不含其他物质的分子）。质子数决定元素种类。",
        explanation_en="Macroscopic substances are composed of elements (no counts); molecules are made of specific numbers of atoms.",
        steps_zh=("宏观“物质—元素—组成”不加数字", "微观“分子—原子—构成”对应个数", "排查水中含氧分子、质子数错误项"),
    )


def _jc_u04_t03_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        v_neg = rng.choice([12, 20, 28])
        v_pos = v_neg // 2
        return kc_spec(
            stem_zh=f"直流电电解水实验中，若与电源负极相连的玻璃管收集到 ${v_neg}\\text{{ mL}}$ 气体，忽略气体溶解差异，则正极收集到的气体体积以及正、负极生成气体的**质量比**分别为：",
            stem_en=f"In water electrolysis, the negative electrode collects ${v_neg}\\text{{ mL}}$ gas. Find the positive gas volume and the positive-to-negative mass ratio:",
            correct_zh=f"正极收集到 ${v_pos}\\text{{ mL}}$ 氧气，正负极气体质量比 $m(\\text{{O}}_2):m(\\text{{H}}_2) = 8:1$",
            correct_en=f"Positive: ${v_pos}\\text{{ mL}}$ O2; mass ratio O2:H2 = 8:1",
            distractors_zh=[
                f"正极收集到 ${v_neg * 2}\\text{{ mL}}$ 氧气，质量比为 $2:1$",
                f"正极收集到 ${v_pos}\\text{{ mL}}$ 氢气，质量比为 $1:8$",
                f"正极收集到 ${v_pos}\\text{{ mL}}$ 氧气，质量比也等于体积比 $1:2$",
            ],
            distractors_en=[
                f"${v_neg * 2}\\text{{ mL}}$ O2, mass ratio 2:1",
                f"${v_pos}\\text{{ mL}}$ H2, mass ratio 1:8",
                f"${v_pos}\\text{{ mL}}$ O2, mass ratio 1:2",
            ],
            misc_codes=("jc_electrolysis_h2_o2_pole", "jc_eq_stoich_ratio_coef_miss", "jc_element_vs_atom_macro_micro"),
            explanation_zh=f"正氧负氢体积比 $1:2$，故负极 ${v_neg}\\text{{ mL}}$ 氢气对应正极 ${v_pos}\\text{{ mL}}$ 氧气；由 $2\\text{{H}}_2\\text{{O}} \\xrightarrow{{\\text{{通电}}}} 2\\text{{H}}_2\\uparrow + \\text{{O}}_2\\uparrow$ 得质量比 $m(\\text{{O}}_2):m(\\text{{H}}_2) = 32:4 = 8:1$。",
            explanation_en=f"Volume O2:H2 = 1:2 gives ${v_pos}$ mL O2; mass ratio O2:H2 = 32:4 = 8:1.",
            steps_zh=(f"正氧负氢，体积比 $1:2$ 得正极 ${v_pos}\\text{{ mL}}$", "区分体积比（1:2）与质量比（8:1）", "核对 $m(\\text{O}_2):m(\\text{H}_2) = 32:4 = 8:1$"),
        )
    pole = rng.choice(["正极（与电源正极相连）", "负极（与电源负极相连）"])
    is_pos = "正极" in pole
    ans = "产生氧气（$\\text{O}_2$），体积较少，能使带火星的木条复燃" if is_pos else "产生氢气（$\\text{H}_2$），体积是另一极的 2 倍，点燃有淡蓝色火焰"
    return kc_spec(
        stem_zh=f"在直流电源电解水实验中，关于“{pole}”产生的气体、体积关系及检验方法，以及由此推得水的组成，说法完全正确的是：",
        stem_en=f"In water electrolysis, identify the gas at the '{pole}', its volume ratio, test, and composition conclusion:",
        correct_zh=f"{ans}；实验证明水由氢元素和氧元素组成",
        correct_en="Positive: O2; Negative: H2; volume O2:H2 = 1:2; water contains H and O",
        distractors_zh=[
            "正极产生氢气、负极产生氧气，正负极气体体积比为 2:1",
            "正极气体体积约为负极的 2 倍，说明水中含氢气和氧气",
            "水是由氢分子和氧原子直接构成，电解水过程中元素种类发生了改变",
        ],
        distractors_en=[
            "Positive H2, negative O2",
            "Water contains H2 and O2",
            "Element types change during electrolysis",
        ],
        misc_codes=("jc_electrolysis_h2_o2_pole", "jc_element_vs_atom_macro_micro", "jc_atom_vs_molecule_div"),
        explanation_zh="口诀“正氧负氢，氢二氧一（体积比 2:1）”。用带火星木条检验正极氧气；由化学变化前后元素种类不变，推知水由氢元素与氧元素组成（水中不含氢气和氧气）。",
        explanation_en="Anode (+) gives O2 (volume 1), cathode (-) gives H2 (volume 2); conservation of elements proves water is H and O.",
        steps_zh=("记牢“正氧负氢、体比一比二”", "区分质量比（1:8）与体积比（1:2）", "由元素守恒推知水含氢氧两元素"),
    )


def _jc_u04_t06_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        comp = rng.choice([
            ("$\\text{K}_2\\text{MnO}_4$（锰酸钾）中 $\\text{Mn}$", "$+6$ 价", "$+7$ 价", "$+4$ 价", "$6+$ 价", "$\\text{K}$ 为 $+1$、$\\text{O}$ 为 $-2$，由 $2(+1)+x+4(-2)=0$ 得 $x=+6$。"),
            ("$\\text{NaClO}$（次氯酸钠）中 $\\text{Cl}$", "$+1$ 价", "$-1$ 价", "$+5$ 价", "$1+$ 价", "$\\text{Na}$ 为 $+1$、$\\text{O}$ 为 $-2$，由 $(+1)+x+(-2)=0$ 得 $x=+1$。"),
        ])
        return kc_spec(
            stem_zh=f"某消毒或氧化剂化合物 {comp[0]} 元素的化合价为（遵循正负号在数字前的标法）：",
            stem_en=f"Determine the valence (sign before digit) in {comp[0]}:",
            correct_zh=comp[1],
            correct_en=comp[1],
            distractors_zh=[comp[2], comp[3], comp[4]],
            distractors_en=[comp[2], comp[3], comp[4]],
            misc_codes=("jc_valence_sum_nonzero", "jc_valence_vs_ion_notation", "jc_formula_subscript_mix"),
            explanation_zh=comp[5],
            explanation_en="Sum of valences in a neutral compound equals zero, with sign placed before the number.",
            steps_zh=("代入已知 K/Na(+1) 与 O(-2) 化合价", "列代数和为零方程求解", "检查正负号在数字前"),
        )
    comp = rng.choice([
        ("$\\text{KMnO}_4$（高锰酸钾）中 $\\text{Mn}$", 7, 6, 5),
        ("$\\text{NH}_4\\text{NO}_3$ 中前面氮（$\\text{NH}_4^+$）和后面氮（$\\text{NO}_3^-$）", -3, 5, 3),
    ])
    if "高锰酸钾" in comp[0]:
        ans = "$+7$ 价"
        d1, d2, d3 = "$+6$ 价", "$+5$ 价", "$7+$ 价"
        exp = "在 $\\text{KMnO}_4$ 中 $\\text{K}$ 为 $+1$、$\\text{O}$ 为 $-2$，由正负化合价代数和为零：$(+1) + x + 4\\times(-2) = 0 \\Rightarrow x = +7$。化合价正负号在数字前。"
    else:
        ans = "前 $-3$ 价，后 $+5$ 价"
        d1, d2, d3 = "均为 $+1$ 价", "前 $+5$ 价，后 $-3$ 价", "前 $3-$ 价，后 $5+$ 价"
        exp = "拆分两个原子团：$\\text{NH}_4^+$ 整体显 $+1$ 价，$x + 4(+1) = +1 \\Rightarrow -3$；$\\text{NO}_3^-$ 整体显 $-1$ 价，$y + 3(-2) = -1 \\Rightarrow +5$。"
    return kc_spec(
        stem_zh=f"根据化合物中正负化合价代数和为零原则，计算{comp[0]}元素的化合价为：",
        stem_en=f"Using zero sum of oxidation numbers, find the valence of the specified element in {comp[0]}:",
        correct_zh=ans,
        correct_en=ans,
        distractors_zh=[d1, d2, d3],
        distractors_en=[d1, d2, d3],
        misc_codes=("jc_valence_sum_nonzero", "jc_valence_vs_ion_notation", "jc_formula_subscript_mix"),
        explanation_zh=exp,
        explanation_en="Apply zero algebraic sum of valences and place sign before the number.",
        steps_zh=("列出已知元素或原子团标准价态（K:+1, O:-2, H:+1）", "列代数和为零（或等于离子电荷数）方程求解", "确保标为“符号在前数字在后”的正规化合价"),
    )


def _jc_u04_t07_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        salt = rng.choice([
            ("硝酸铜", "$\\text{Cu(NO}_3)_2$", "$\\text{CuNO}_3$", "$\\text{CuNO}_{32}$", "$\\text{Cu}_2\\text{NO}_3$", "铜显 $+2$ 价、硝酸根 $\\text{NO}_3^-$ 显 $-1$ 价，需 2 个硝酸根并加括号写作 $\\text{Cu(NO}_3)_2$。"),
            ("硫酸铝", "$\\text{Al}_2(\\text{SO}_4)_3$", "$\\text{AlSO}_4$", "$\\text{Al}_2\\text{SO}_{43}$", "$\\text{Al}_3(\\text{SO}_4)_2$", "铝显 $+3$ 价、硫酸根 $\\text{SO}_4^{2-}$ 显 $-2$ 价，最小公倍数 6，写为 $\\text{Al}_2(\\text{SO}_4)_3$。"),
            ("氢氧化镁", "$\\text{Mg(OH)}_2$", "$\\text{MgOH}_2$", "$\\text{Mg}_2\\text{OH}$", "$\\text{MgOH}$", "镁显 $+2$ 价、氢氧根 $\\text{OH}^-$ 显 $-1$ 价，需 2 个氢氧根加括号写 $\\text{Mg(OH)}_2$。"),
        ])
        return kc_spec(
            stem_zh=f"已知原子团在化学式中个数大于 1 时须加括号再标脚标，据此写出“{salt[0]}”的正确化学式：",
            stem_en=f"Write the chemical formula of '{salt[0]}' with proper polyatomic parentheses:",
            correct_zh=salt[1],
            correct_en=salt[1],
            distractors_zh=[salt[2], salt[3], salt[4]],
            distractors_en=[salt[2], salt[3], salt[4]],
            misc_codes=("jc_formula_subscript_mix", "jc_valence_sum_nonzero", "jc_valence_vs_ion_notation"),
            explanation_zh=salt[5],
            explanation_en=f"Balance valences and parenthesize polyatomic groups: {salt[1]}.",
            steps_zh=("标注金属离子与原子团的化合价", "求代数和为零的最简整数比", "原子团个数 $>1$ 时加括号标脚标"),
        )
    salt = rng.choice([
        ("硫酸铁", "$\\text{Fe}_2(\\text{SO}_4)_3$", "$\\text{FeSO}_4$", "$\\text{Fe}_2\\text{SO}_{43}$", "$\\text{Fe}_3(\\text{SO}_4)_2$", "铁为 $+3$ 价（“铁”指 $+3$，“亚铁”指 $+2$），硫酸根 $\\text{SO}_4^{2-}$ 为 $-2$ 价，最小公倍数 6，原子团个数为 3 必须加括号写作 $\\text{Fe}_2(\\text{SO}_4)_3$。"),
        ("氢氧化钙", "$\\text{Ca(OH)}_2$", "$\\text{CaOH}_2$", "$\\text{Ca}_2\\text{OH}$", "$\\text{Ca(OH)}$", "钙为 $+2$ 价、氢氧根 $\\text{OH}^-$ 为 $-1$ 价，需要 2 个氢氧根离子，整体加括号写脚标 $2$ 即 $\\text{Ca(OH)}_2$。"),
        ("碳酸铵", "$\\text{(NH}_4)_2\\text{CO}_3$", "$\\text{NH}_4\\text{CO}_3$", "$\\text{NH}_{42}\\text{CO}_3$", "$\\text{NH}_4(\\text{CO}_3)_2$", "铵根 $\\text{NH}_4^+$ 为 $+1$ 价，碳酸根 $\\text{CO}_3^{2-}$ 为 $-2$ 价，需 2 个铵根故加括号写 $\\text{(NH}_4)_2\\text{CO}_3$。"),
    ])
    return kc_spec(
        stem_zh=f"遵循正负化合价规则及含原子团（个数大于 1 必须加括号）的规范化学式书写规则，“{salt[0]}”的正确化学式是：",
        stem_en=f"Write the correct chemical formula for '{salt[0]}' (using parentheses when polyatomic count > 1):",
        correct_zh=salt[1],
        correct_en=salt[1],
        distractors_zh=[salt[2], salt[3], salt[4]],
        distractors_en=[salt[2], salt[3], salt[4]],
        misc_codes=("jc_formula_subscript_mix", "jc_valence_sum_nonzero", "jc_valence_vs_ion_notation"),
        explanation_zh=salt[5],
        explanation_en=f"Balance ion charges and parenthesize repeated polyatomic groups: {salt[1]}.",
        steps_zh=("写出正价和负价组分及所带化合价", "求正负价绝对值最小公倍数定各组分数", "原子团个数 $\\ge 2$ 时整体加括号"),
    )


def _jc_u05_t01_s1(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        m_mg, m_o2 = rng.choice([(4, 2), (6, 3)])
        # 2Mg + O2 -> 2MgO: mass ratio 48 : 32 : 80 = 3 : 2 : 5
        m_used_mg = m_o2 * 3 // 2
        m_mgo = m_used_mg + m_o2
        return kc_spec(
            stem_zh=f"将 ${m_mg}\\text{{ g}}$ 镁粉与 ${m_o2}\\text{{ g}}$ 氧气置于密闭容器中充分点燃反应（$2\\text{{Mg}} + \\text{{O}}_2 \\xrightarrow{{\\text{{点燃}}}} 2\\text{{MgO}}$，镁与氧气质量比为 $3:2$），则反应后生成氧化镁的质量及依据是：",
            stem_en=f"${m_mg}\\text{{ g}}$ Mg reacts with ${m_o2}\\text{{ g}}$ O2 in a closed vessel (Mg:O2 mass ratio 3:2). Find MgO mass and reason:",
            correct_zh=f"${m_mgo}\\text{{ g}}$",
            correct_en=f"${m_mgo}\\text{{ g}}$",
            distractors_zh=[
                f"${m_mg + m_o2}\\text{{ g}}$",
                f"${m_mg * 2}\\text{{ g}}$",
                f"${m_o2 * 2}\\text{{ g}}$",
            ],
            distractors_en=[
                f"${m_mg + m_o2}\\text{{ g}}$",
                "Assumed all Mg reacted without enough O2",
                f"${m_o2 * 2}\\text{{ g}}$",
            ],
            misc_codes=("jc_eq_table_mass_excess", "jc_mass_conserv_phys_apply", "jc_eq_stoich_ratio_coef_miss"),
            explanation_zh=f"质量守恒定律只加“参加化学反应的”物质质量！${m_o2}\\text{{ g}}$ 氧气最多消耗 ${m_used_mg}\\text{{ g}}$ 镁（剩余 ${m_mg - m_used_mg}\\text{{ g}}$ 镁未反应），故生成 $\\text{{MgO}}$ 为 ${m_used_mg} + {m_o2} = {m_mgo}\\text{{ g}}$。",
            explanation_en=f"Only reacted masses sum up: {m_o2} g O2 consumes {m_used_mg} g Mg, yielding {m_mgo} g MgO.",
            steps_zh=(f"按质量比 $3:2$ 判断谁过量（${m_o2}\\text{{ g}}$ 氧气仅耗 ${m_used_mg}\\text{{ g}}$ 镁）", "剔除未参加反应的剩余镁质量", f"相加得氧化镁 ${m_mgo}\\text{{ g}}$"),
        )
    ex = rng.choice(["$10\\text{ g}$ 水结成 $10\\text{ g}$ 冰", "$2\\text{ L}$ 氢气和 $1\\text{ L}$ 氧气充分燃烧生成 $3\\text{ L}$ 水蒸气（或液态水）"])
    return kc_spec(
        stem_zh=f"关于质量守恒定律的适用范围与精准表述（排查常见错例：{ex}），下列判断完全正确的是：",
        stem_en=f"Which statement accurately defines the scope of mass conservation (evaluating '{ex}')?",
        correct_zh="质量守恒定律只适用于化学变化，守恒的是“参加化学反应的各物质质量总和”，而非体积守恒或物理变化",
        correct_en="Applies only to chemical changes and masses actually reacted, never volumes or physical changes",
        distractors_zh=[
            "水结冰前后质量都是 $10\\text{ g}$，这就是质量守恒定律的典型体现",
            "化学反应前后，各反应物与生成物的总体积保持不变",
            "把未参加反应的剩余固体质量也计入“反应物质量总和”才等于生成物质量",
        ],
        distractors_en=[
            "Ice freezing obeys mass conservation law",
            "Total volume is conserved",
            "Include unreacted excess mass in reacted total",
        ],
        misc_codes=("jc_mass_conserv_phys_apply", "jc_mass_conserv_open_gas", "jc_phys_vs_chem_change"),
        explanation_zh="三大关键字：①只管“化学变化”（排除水结冰、盐溶解）；②只管“质量”不管体积（体积不守恒）；③只计入真正“参加反应”的物质质量。",
        explanation_en="Mass conservation applies strictly to chemical changes, total mass (not volume), and only reacted substances.",
        steps_zh=("排除物理变化实例", "排除“体积守恒”错误说法", "强调“参加化学反应的”限定词"),
    )


def _jc_u05_t01_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        metal = rng.choice(["铜粉在空气中充分灼烧生成黑色氧化铜", "细铁丝在纯氧中燃烧生成黑色四氧化三铁"])
        return kc_spec(
            stem_zh=f"将反应前称量好质量的“{metal}”后冷却再称，发现固体总质量比反应前明显增加了。这一现象是否遵守质量守恒定律及原因解释是：",
            stem_en=f"Solid mass increases after '{metal}'. Does it obey mass conservation, and why?",
            correct_zh="遵守质量守恒定律；固体增重等于参加反应的空气/氧气质量",
            correct_en="Yes, mass increase equals the mass of reacted O2",
            distractors_zh=[
                "不遵守质量守恒定律，因为反应后固体质量莫名增加了",
                "遵守质量守恒定律，是加热时热能直接转化为了氧化物的质量",
                "只有反应前后固体质量保持相等才算是遵守质量守恒定律",
            ],
            distractors_en=[
                "Violates mass conservation",
                "Heat energy converted into mass",
                "Conservation requires solid mass alone to stay constant",
            ],
            misc_codes=("jc_mass_conserv_open_gas", "jc_mass_conserv_phys_apply", "jc_phys_vs_chem_change"),
            explanation_zh="空气中的氧气作为反应物参加了化合反应并进入了生成物固体中，固体增重恰好等于参与反应的氧气质量，完全符合质量守恒定律。",
            explanation_en="Gaseous O2 entered the solid oxide product; total reactant mass (metal + O2) equals product mass.",
            steps_zh=("确认所有化学反应均遵守质量守恒", "找出未称量的气体反应物 $\\text{O}_2$", "理解增重来自参与反应的氧气"),
        )
    exp_case = rng.choice([
        ("在敞口烧杯中进行“碳酸钠粉末与稀盐酸反应”", "天平指针向右偏转，因为生成的 $\\text{CO}_2$ 气体逸散到空气中，但依然遵循质量守恒定律"),
        ("在敞口空气中灼烧镁条并称量剩余固体", "称量结果可能变重或因白烟逸散变轻，但依然遵循质量守恒定律"),
    ])
    return kc_spec(
        stem_zh=f"将反应容器放在托盘天平上验证质量守恒：“{exp_case[0]}”，观察到的天平现象与定律成立与否判定正确的是：",
        stem_en=f"When performing '{exp_case[0]}' in an open beaker on a balance, what is observed and concluded?",
        correct_zh=exp_case[1],
        correct_en="Apparent mass shifts due to gas escape/intake, yet mass conservation strictly holds",
        distractors_zh=[
            "天平不平衡，说明这个化学反应在敞口条件下不遵守质量守恒定律",
            "只要反应容器敞口，有气体参与或生成的反应都不遵守质量守恒",
            "反应后天平指针仍指向正中央，因为任何化学反应称量质量都不变",
        ],
        distractors_en=[
            "Unbalanced scale proves mass conservation fails",
            "Open reactions violate mass conservation",
            "Scale remains balanced even when gas escapes",
        ],
        misc_codes=("jc_mass_conserv_open_gas", "jc_mass_conserv_phys_apply", "jc_phys_vs_chem_change"),
        explanation_zh="所有化学反应无一例外都遵守质量守恒定律！敞口容器之所以天平不平衡，是因为未把参与反应或生成的气体（如 $\\text{CO}_2$ 或 $\\text{O}_2$）称入系统中。",
        explanation_en="Every chemical reaction obeys mass conservation; an open balance misses escaping or absorbed gases.",
        steps_zh=("先确认一切化学反应均守恒", "追踪反应物/生成物是否有气体进入或逸出敞口容器", "判断天平偏转方向与合理解释"),
    )


def _jc_u05_t01_s3(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        return kc_spec(
            stem_zh="某学生用系有小气球的密闭锥形瓶做红磷燃烧验证质量守恒实验，燃烧刚结束（瓶内仍炽热、气球依然明显鼓胀）就立即放到精密托盘天平上称量，最可能观察到天平示数：",
            stem_en="Weighing a sealed flask with a still-inflated hot balloon right after red phosphorus combustion gives a reading that is:",
            correct_zh="略微偏小，因为鼓胀的气球排开更多空气，受到更大的向上空气浮力",
            correct_en="Slightly lower, due to larger upward air buoyancy on the inflated balloon",
            distractors_zh=[
                "略微偏大，因为气球鼓起来说明内部气体总质量增大了",
                "完全精准不变，因为密闭容器不受外界空气任何力的作用",
                "大幅偏小，因为燃烧消耗掉了瓶内全部氧气使总质量下降",
            ],
            distractors_en=[
                "Slightly higher because gas mass increased",
                "Exact because air exerts no force on a sealed flask",
                "Much lower because consumed O2 disappeared",
            ],
            misc_codes=("jc_mass_conserv_open_gas", "jc_airtight_check_no_seal", "jc_exp_control_var_missing"),
            explanation_zh="密闭体系总质量不变，但未冷却时气体受热膨胀使气球体积变大，排开更多空气产生更大向上的浮力，托盘天平受力略减小，必须冷却至室温再称量。",
            explanation_en="Total mass is conserved, but the expanded hot balloon displaces more air, increasing upward buoyancy.",
            steps_zh=("确认密闭装置内总质量未变", "分析未冷却时气球膨胀体积增大", "应用阿基米德空气浮力判断示数略偏小"),
        )
    part = rng.choice(["用锥形瓶+橡胶塞+小气球验证“盐酸+碳酸钠”或“红磷燃烧”", "气球膨胀体积过大对天平称量的干扰"])
    return kc_spec(
        stem_zh=f"为改进有气体参加或生成的质量守恒验证实验（情境：{part}），下列装置设计要点与误差分析最严谨的是：",
        stem_en=f"For improving a gas-involving mass conservation setup ({part}), which design analysis is most rigorous?",
        correct_zh="必须在密闭容器内进行并用气球缓冲压强，同时注意气球胀大受到空气向上的浮力会使天平读数略偏小",
        correct_en="Use a sealed vessel with a pressure-buffer balloon, noting upward air buoyancy on an inflated balloon reduces scale reading slightly",
        distractors_zh=[
            "加装气球纯粹是为了让实验更好看，气球浮力对精密天平示数没有任何影响",
            "可以直接在敞口锥形瓶口盖一张硬纸片即可防止气体逸出",
            "红磷燃烧时气球会先变瘪后胀大",
        ],
        distractors_en=[
            "Buoyancy never affects scale readings",
            "A paper cover suffices to seal gases",
            "Balloon shrinks then inflates during red phosphorus burning",
        ],
        misc_codes=("jc_mass_conserv_open_gas", "jc_airtight_check_no_seal", "jc_exp_control_var_missing"),
        explanation_zh="有气体参与或生成的实验必须密闭称量；套气球可防热胀冷缩或产气导致瓶塞冲出，但气球体积膨大排开更多空气受更大向上浮力会使称量结果略微偏小。",
        explanation_en="A sealed vessel with a balloon prevents stopper blow-out, though larger balloon volume increases upward air buoyancy.",
        steps_zh=("验证气体反应必须严格密闭", "气球功能为调节压强平衡防爆塞", "分析阿基米德空气浮力导致的称量微小偏差"),
    )


def _jc_u05_t02_s1(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        rxn = rng.choice([
            ("$\\text{C} + \\text{O}_2 \\xrightarrow{\\text{点燃}} \\text{CO}_2$", "原子种类、原子总数、元素种类与物质总质量都保持不变"),
            ("$2\\text{H}_2 + \\text{O}_2 \\xrightarrow{\\text{点燃}} 2\\text{H}_2\\text{O}$", "物质种类和分子种类改变了，同时反应前后分子总数目也由 3 变为 2"),
        ])
        return kc_spec(
            stem_zh=f"从微观粒子重组视角剖析具体反应 {rxn[0]}，下列关于反应前后各物理量变化判断完全正确的是：",
            stem_en=f"Analyze invariant and changing quantities during {rxn[0]}:",
            correct_zh=rxn[1],
            correct_en=rxn[1],
            distractors_zh=[
                "化学反应前后分子的种类与原子的种类均未改变",
                "反应前后所有元素的化合价都保持 $0$ 价不变",
                "反应前后碳原子或氢原子的总数目随着分子数目一起减少",
            ],
            distractors_en=[
                "Both molecule and atom types remain unchanged",
                "All valences remain zero",
                "Atom counts decrease along with molecule count",
            ],
            misc_codes=("jc_mass_conserv_phys_apply", "jc_atom_vs_molecule_div", "jc_element_vs_atom_macro_micro"),
            explanation_zh="化学反应只是原子重新组合：原子种类、数目、质量与元素种类、总质量不变；分子种类必变；分子总数目与元素化合价视具体方程式可能变化。",
            explanation_en="Atoms only rearrange (atom types/counts and total mass invariant); molecule types always change.",
            steps_zh=("原子三不变（种类、数目、质量）", "分子种类必然改变", "逐一数具体方程式中分子总数与价态变化"),
        )
    cat = rng.choice(["一定不变的量", "一定改变的量", "可能改变的量"])
    if cat == "一定不变的量":
        ans = "反应物和生成物总质量、元素种类、原子种类、原子数目、原子质量"
    elif cat == "一定改变的量":
        ans = "物质的种类和分子的种类"
    else:
        ans = "分子的总数目与元素的化合价"
    return kc_spec(
        stem_zh=f"在化学反应前后的宏观与微观“六不变、两必变、两可能变”规律中，全部属于“{cat}”的一组是：",
        stem_en=f"In chemical reactions ('six invariant, two must change, two may change'), which group is '{cat}'?",
        correct_zh=ans,
        correct_en="Matches the standard six-invariant / two-must-change / two-may-change classification",
        distractors_zh=[
            "分子的种类和分子的总数目都保持不变",
            "原子的种类和元素的化合价均发生改变",
            "物质的种类保持不变，而元素的种类可能改变",
        ],
        distractors_en=[
            "Molecule types and count never change",
            "Atom types always change",
            "Element types may change",
        ],
        misc_codes=("jc_mass_conserv_phys_apply", "jc_atom_vs_molecule_div", "jc_element_vs_atom_macro_micro"),
        explanation_zh="质量守恒微观本质是原子的重新组合：原子三不变（种类、数目、质量）$\\Rightarrow$ 宏观元素种类、质量、总质量不变；分子种类必变；分子总数和化合价可能变。",
        explanation_en="Atoms only rearrange (count/type/mass invariant); molecules change identity; total molecule count and valence may change.",
        steps_zh=("从“化学变化中原子不可再分仅重组”推演", "确认六不变、两必变（物质/分子种类）", "锁定两可能变：分子总数与元素化合价"),
    )


def _jc_u05_t02_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        rxn = rng.choice([
            ("$4\\text{FeS}_2 + 11\\text{O}_2 \\xrightarrow{\\text{高温}} 2\\text{Fe}_2\\text{O}_3 + 8\\text{X}$", "$\\text{SO}_2$", "$\\text{SO}_3$", "$\\text{S}$", "$\\text{FeS}$", "左边含 $4\\text{Fe}, 8\\text{S}, 22\\text{O}$；右边 $2\\text{Fe}_2\\text{O}_3$ 含 $4\\text{Fe}, 6\\text{O}$，故 $8\\text{X}$ 含 $8\\text{S}, 16\\text{O}$，即 $\\text{X}$ 为 $\\text{SO}_2$。"),
            ("$2\\text{Na}_2\\text{O}_2 + 2\\text{CO}_2 = 2\\text{Na}_2\\text{CO}_3 + \\text{X}$", "$\\text{O}_2$", "$\\text{CO}$", "$\\text{O}_3$", "$\\text{H}_2\\text{O}$", "左边含 $4\\text{Na}, 2\\text{C}, 8\\text{O}$；右边 $2\\text{Na}_2\\text{CO}_3$ 含 $4\\text{Na}, 2\\text{C}, 6\\text{O}$，差 $2\\text{O}$，故 $\\text{X}$ 为 $\\text{O}_2$。"),
        ])
        return kc_spec(
            stem_zh=f"在工业或航天供氧反应 {rxn[0]} 中，依据化学反应前后原子种类和数目不变，推断未知物 $\\text{{X}}$ 的化学式：",
            stem_en=f"By atom conservation, deduce $\\text{{X}}$ in {rxn[0]}:",
            correct_zh=rxn[1],
            correct_en=rxn[1],
            distractors_zh=[rxn[2], rxn[3], rxn[4]],
            distractors_en=[rxn[2], rxn[3], rxn[4]],
            misc_codes=("jc_eq_atom_unbalanced", "jc_formula_subscript_mix", "jc_eq_elem_infer_oxygen_miss"),
            explanation_zh=rxn[5],
            explanation_en=f"Balance each element across the equation and divide by X's coefficient to obtain {rxn[1]}.",
            steps_zh=("逐元素清点方程式左右原子总数", "求差得系数与 $\\text{X}$ 的原子总和", f"除以计量数得 {rxn[1]}"),
        )
    rxn = rng.choice([
        ("$2\\text{X} + 3\\text{O}_2 \\xrightarrow{\\text{点燃}} 2\\text{CO}_2 + 4\\text{H}_2\\text{O}$", "$\\text{CH}_4\\text{O}$", "$\\text{CH}_4$", "$\\text{C}_2\\text{H}_6\\text{O}$", "$\\text{CO}$", "右边含 $2\\text{C}, 8\\text{H}, 8\\text{O}$；左边已有 $6\\text{O}$，故 $2\\text{X}$ 含 $2\\text{C}, 8\\text{H}, 2\\text{O}$，即 $\\text{X}$ 为 $\\text{CH}_4\\text{O}$（甲醇）。"),
        ("$\\text{X} + 5\\text{O}_2 \\xrightarrow{\\text{点燃}} 3\\text{CO}_2 + 4\\text{H}_2\\text{O}$", "$\\text{C}_3\\text{H}_8$", "$\\text{CH}_4$", "$\\text{C}_3\\text{H}_8\\text{O}$", "$\\text{C}_2\\text{H}_6$", "右边含 $3\\text{C}, 8\\text{H}, 10\\text{O}$；左边 $5\\text{O}_2$ 刚好提供 $10\\text{O}$，故 $\\text{X}$ 为 $\\text{C}_3\\text{H}_8$。"),
    ])
    return kc_spec(
        stem_zh=f"已知某反应化学方程式为 {rxn[0]}，依据化学反应前后各元素原子个数守恒，推断未知物 $\\text{{X}}$ 的化学式是：",
        stem_en=f"By atom conservation, deduce the formula of $\\text{{X}}$ in {rxn[0]}:",
        correct_zh=rxn[1],
        correct_en=rxn[1],
        distractors_zh=[rxn[2], rxn[3], rxn[4]],
        distractors_en=[rxn[2], rxn[3], rxn[4]],
        misc_codes=("jc_eq_atom_unbalanced", "jc_formula_subscript_mix", "jc_eq_elem_infer_oxygen_miss"),
        explanation_zh=rxn[5],
        explanation_en=f"Count C, H, O atoms on both sides and divide by X's coefficient to obtain {rxn[1]}.",
        steps_zh=("逐一统计反应前后已知物种中各元素原子总数", "作差求出 $\\text{X}$ 及其计量数合计所缺原子", "除以 $\\text{X}$ 前计量数得出单个 $\\text{X}$ 化学式"),
    )


def _jc_u05_t02_s3(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        # 4.4 g -> 13.2 g CO2 (3.6 g C) + 7.2 g H2O (0.8 g H) => C+H = 4.4 g -> no O! C:H = 3:8
        # or 3.0 g -> 8.8 g CO2 (2.4 g C) + 5.4 g H2O (0.6 g H) => C+H = 3.0 g -> no O! C:H = 2:6 = 1:3
        case = rng.choice([
            (4.4, 13.2, 7.2, 3.6, 0.8, "只含有碳、氢两种元素，原子个数比 $\\text{C}:\\text{H} = 3:8$"),
            (3.0, 8.8, 5.4, 2.4, 0.6, "只含有碳、氢两种元素，原子个数比 $\\text{C}:\\text{H} = 1:3$"),
        ])
        m_samp, m_co2, m_h2o, m_c, m_h, ans = case
        return kc_spec(
            stem_zh=f"将 ${m_samp}\\text{{ g}}$ 某燃料在足量氧气中完全燃烧，生成 ${m_co2}\\text{{ g}}$ $\\text{{CO}}_2$ 和 ${m_h2o}\\text{{ g}}$ $\\text{{H}}_2\\text{{O}}$（$A_r$: $\\text{{C}}-12, \\text{{H}}-1, \\text{{O}}-16$）。试通过元素质量守恒判断该燃料的元素组成及原子最简比：",
            stem_en=f"${m_samp}\\text{{ g}}$ fuel burns completely to ${m_co2}\\text{{ g}}$ CO2 and ${m_h2o}\\text{{ g}}$ H2O. Determine elements and simplest atom ratio:",
            correct_zh=ans,
            correct_en=ans,
            distractors_zh=[
                "含有碳、氢、氧三种元素",
                "无法判断是否含有氧元素",
                f"只含有碳、氢元素，且原子个数比等于质量比 ${m_c}:{m_h}$",
            ],
            distractors_en=[
                "Contains C, H, and O",
                "Cannot determine oxygen presence",
                f"Atom ratio equals mass ratio {m_c}:{m_h}",
            ],
            misc_codes=("jc_eq_elem_infer_oxygen_miss", "jc_formula_elem_mass_vs_count", "jc_mass_conserv_open_gas"),
            explanation_zh=f"碳质量 $= {m_co2}\\times\\frac{{12}}{{44}} = {m_c}\\text{{ g}}$，氢质量 $= {m_h2o}\\times\\frac{{2}}{{18}} = {m_h}\\text{{ g}}$；两者之和 ${m_c}+{m_h}={m_samp}\\text{{ g}}$ 恰好等于原燃料质量，故**不含氧元素**！再分别除以 $12, 1$ 得原子比。",
            explanation_en=f"C mass = {m_c} g, H mass = {m_h} g; their sum equals {m_samp} g, proving zero oxygen in the fuel.",
            steps_zh=(f"算出碳质量 {m_c} g 与氢质量 {m_h} g", f"对比 $m_\\text{{C}}+m_\\text{{H}} = {m_samp}\\text{{ g}}$，判定不含氧", "质量分别除以相对原子质量求原子个数比"),
        )
    # sample m_samp = 4.6 g burns to 8.8 g CO2 (C = 2.4 g) and 5.4 g H2O (H = 0.6 g) -> C+H = 3.0 g < 4.6 g -> O = 1.6 g -> C:H:O = 2:6:1
    # or m_samp = 3.2 g -> 4.4 g CO2 (C=1.2 g) + 3.6 g H2O (H=0.4 g) -> C+H=1.6 -> O=1.6 -> C:H:O = 1:4:1
    case = rng.choice([
        (4.6, 8.8, 5.4, 2.4, 0.6, 1.6, "一定含有碳、氢、氧三种元素，原子个数比 $\\text{C}:\\text{H}:\\text{O} = 2:6:1$"),
        (3.2, 4.4, 3.6, 1.2, 0.4, 1.6, "一定含有碳、氢、氧三种元素，原子个数比 $\\text{C}:\\text{H}:\\text{O} = 1:4:1$"),
    ])
    m_samp, m_co2, m_h2o, m_c, m_h, m_o, ans = case
    return kc_spec(
        stem_zh=f"某有机物 ${m_samp}\\text{{ g}}$ 在足量氧气中完全燃烧，生成 ${m_co2}\\text{{ g}}$ $\\text{{CO}}_2$ 和 ${m_h2o}\\text{{ g}}$ $\\text{{H}}_2\\text{{O}}$（已知相对原子质量 $\\text{{C}}-12, \\text{{H}}-1, \\text{{O}}-16$）。关于该有机物元素组成与原子最简比判定正确的是：",
        stem_en=f"${m_samp}\\text{{ g}}$ of a compound burns completely to ${m_co2}\\text{{ g}}$ CO2 and ${m_h2o}\\text{{ g}}$ H2O. Determine elements and atom ratio:",
        correct_zh=ans,
        correct_en=ans,
        distractors_zh=[
            "只含有碳、氢两种元素，不含氧元素",
            "无法确定是否含有氧元素",
            f"含有氧元素，碳、氢质量分别为 ${m_co2 * 3 // 11:.1f}\\text{{ g}}$、${m_h}$ g 但原子个数比等于质量比 ${m_c}:{m_h}:{m_o}$",
        ],
        distractors_en=[
            "Contains only C and H",
            "Cannot determine O",
            "Atom ratio equals mass ratio",
        ],
        misc_codes=("jc_eq_elem_infer_oxygen_miss", "jc_formula_elem_mass_vs_count", "jc_mass_conserv_open_gas"),
        explanation_zh=f"由 $\\text{{CO}}_2$ 中碳质量 $= {m_co2}\\times\\frac{{12}}{{44}} = {m_c}\\text{{ g}}$，$\\text{{H}}_2\\text{{O}}$ 中氢质量 $= {m_h2o}\\times\\frac{{2}}{{18}} = {m_h}\\text{{ g}}$；碳氢质量和 ${m_c+m_h:.1f}\\text{{ g}} < {m_samp}\\text{{ g}}$，差值 ${m_o:.1f}\\text{{ g}}$ 必为氧元素！再分别除以相对原子质量 $12, 1, 16$ 得原子个数比。",
        explanation_en=f"Mass of C = {m_c} g, H = {m_h} g; since {m_c+m_h:.1f} < {m_samp}, O = {m_o} g; divide each mass by Ar (12, 1, 16) for atom ratio.",
        steps_zh=(f"算出 $\\text{{C}}$ 质量 ${m_c}\\text{{ g}}$ 与 $\\text{{H}}$ 质量 ${m_h}\\text{{ g}}$", f"比较 $m_\\text{{C}}+m_\\text{{H}} = {m_c+m_h:.1f} < {m_samp}$，确定含 $\\text{{O}}$ 质量 ${m_o}\\text{{ g}}$", "各元素质量分别除以相对原子质量求最简整数原子比"),
    )


def _jc_u05_t03_s1(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        eq = rng.choice([
            ("$4\\text{P} + 5\\text{O}_2 \\xrightarrow{\\text{点燃}} 2\\text{P}_2\\text{O}_5$（$A_r: \\text{P}-31, \\text{O}-16$）", "$31:40:71$，微粒个数比 $4:5:2$", "$31:32:142$，微粒个数比 $4:5:2$", "$4:5:2$，质量比与微粒比完全相同"),
            ("$2\\text{Mg} + \\text{O}_2 \\xrightarrow{\\text{点燃}} 2\\text{MgO}$（$A_r: \\text{Mg}-24, \\text{O}-16$）", "$3:2:5$，微粒个数比 $2:1:2$", "$24:32:40$，微粒个数比 $2:1:2$", "$2:1:2$，质量比不需要乘化学计量数"),
        ])
        return kc_spec(
            stem_zh=f"写出并解读反应 {eq[0]}，其各物质最简质量比与反应微粒个数比依次为：",
            stem_en=f"Find the simplest mass ratio and particle ratio in {eq[0]}:",
            correct_zh=eq[1],
            correct_en=eq[1],
            distractors_zh=[
                eq[2],
                eq[3],
                "若 $10\\text{ g}$ 反应物与 $10\\text{ g}$ 氧气反应，生成物总质量必为 $20\\text{ g}$",
            ],
            distractors_en=[
                "Forgot stoichiometric coefficients in mass ratio",
                "Mass ratio equals particle ratio",
                "10 g + 10 g always produces 20 g",
            ],
            misc_codes=("jc_eq_stoich_ratio_coef_miss", "jc_formula_elem_mass_vs_count", "jc_eq_atom_unbalanced"),
            explanation_zh="化学方程式中各物质质量比等于（计量数 $\\times$ 相对分子质量）之比再化简；微粒个数比直接看计量数之比。",
            explanation_en="Mass ratio equals coefficient * Mr (simplified); particle ratio equals coefficient ratio.",
            steps_zh=("分别计算各物质的（系数 × 相对分子质量）", "约简为最简整数质量比", "读取化学计量数之比作为微粒个数比"),
        )
    # 2H2 + O2 = 2H2O mass ratio: 4 : 32 : 36 = 1 : 8 : 9
    # or C + O2 = CO2 mass ratio: 12 : 32 : 44 = 3 : 8 : 11
    eq = rng.choice([
        ("$2\\text{H}_2 + \\text{O}_2 \\xrightarrow{\\text{点燃}} 2\\text{H}_2\\text{O}$", "$4:32:36$", "$2:32:18$", "把“$+$”读作“和”、“$=$”读作“生成”"),
        ("$\\text{C} + \\text{O}_2 \\xrightarrow{\\text{点燃}} \\text{CO}_2$", "$12:32:44$", "$1:1:1$", "把“$+$”读作“和”、“$=$”读作“生成”"),
    ])
    return kc_spec(
        stem_zh=f"关于化学方程式 {eq[0]} 的三重正确读法（质的含义、各物质质量比、微粒个数比），下列表述完全规范的是：",
        stem_en=f"Identify the standard qualitative, mass-ratio, and particle-ratio reading of {eq[0]}:",
        correct_zh=f"质量比 {eq[1]}；{eq[3]}",
        correct_en=f"Mass ratio {eq[1]}; read '+' as 'and', '=' as 'produces'",
        distractors_zh=[
            f"质量比就是化学计量数之比",
            "可以把方程式中的“$+$”直接读作“加”、“$=$”读作“等于”",
            "若取 $10\\text{ g}$ 反应物与 $10\\text{ g}$ 氧气反应，生成产物总质量恰为 $20\\text{ g}$",
        ],
        distractors_en=[
            f"Mass ratio equals stoichiometric ratio / {eq[2]}",
            "Read '+' as arithmetic plus",
            "10 g + 10 g always produces 20 g",
        ],
        misc_codes=("jc_eq_stoich_ratio_coef_miss", "jc_formula_elem_mass_vs_count", "jc_eq_atom_unbalanced"),
        explanation_zh=f"化学方程式读法严格禁止把“$+$”读作“加”、“$=$”读作“等于”。各物质质量比必须用“化学计量数 $\\times$ 相对分子质量”连续对比：{eq[1]}。",
        explanation_en="Read '+' as 'and', '=' as 'yields'; multiply each relative formula mass by its stoichiometric coefficient.",
        steps_zh=("禁用数学口语“加”和“等于”", "用“系数 $\\times$ 相对分子质量”计算质量比", f"约简核对 {eq[1]}"),
    )


def _jc_u05_t03_s3(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        rxn = rng.choice([
            ("$2\\text{KMnO}_4 \\xrightarrow{\\triangle} \\text{K}_2\\text{MnO}_4 + \\text{MnO}_2 + \\text{O}_2\\uparrow$", "$\\text{O}_2$ 后必须标 $\\uparrow$，因为反应物全是固体没有气体"),
            ("$\\text{C} + 2\\text{CuO} \\xrightarrow{\\text{高温}} 2\\text{Cu} + \\text{CO}_2\\uparrow$", "$\\text{CO}_2$ 标 $\\uparrow$，固体 $\\text{Cu}$ 不标 $\\downarrow$"),
            ("$\\text{CuSO}_4 + 2\\text{NaOH} = \\text{Cu(OH)}_2\\downarrow + \\text{Na}_2\\text{SO}_4$", "$\\text{Cu(OH)}_2$ 后必须标 $\\downarrow$，因为反应在溶液中进行且反应物中无固体"),
        ])
        return kc_spec(
            stem_zh=f"判断化学方程式 {rxn[0]} 中气体符号 $\\uparrow$ 与沉淀符号 $\\downarrow$ 的标注理由，正确的是：",
            stem_en=f"Explain why arrows are or are not marked in {rxn[0]}:",
            correct_zh=rxn[1],
            correct_en=rxn[1],
            distractors_zh=[
                "只要生成物是难溶固体或气体，不论反应物状态如何都必须标箭头",
                "热分解或高温固体反应中生成的所有固体都需要标 $\\downarrow$",
                "反应物是溶液时不需要写任何沉淀符号 $\\downarrow$",
            ],
            distractors_en=[
                "Always mark arrows regardless of reactants",
                "Solid products in heating reactions need down-arrow",
                "Solution reactions never use down-arrow",
            ],
            misc_codes=("jc_eq_missing_cond_arrow", "jc_formula_subscript_mix", "jc_eq_atom_unbalanced"),
            explanation_zh="无中生有才标箭头：反应物无气体而生成物有气体标 $\\uparrow$；溶液中反应物无固体而生成物有沉淀标 $\\downarrow$（固固反应不标 $\\downarrow$）。",
            explanation_en="Mark `↑` only when gaseous product arises from non-gas reactants; mark `↓` only for precipitates from solutions.",
            steps_zh=("查反应物中是否已有同相（气/固）物质", "非溶液反应生成的固体不标 $\\downarrow$", f"确认：{rxn[1]}"),
        )
    rxn = rng.choice([
        ("$\\text{S} + \\text{O}_2 \\xrightarrow{\\text{点燃}} \\text{SO}_2$", "不标 $\\uparrow$，因为反应物中已有气体 $\\text{O}_2$"),
        ("$\\text{Fe} + \\text{CuSO}_4 = \\text{FeSO}_4 + \\text{Cu}$", "不标 $\\downarrow$，因为反应物中已有固体 $\\text{Fe}$"),
        ("$\\text{Ca(OH)}_2 + \\text{CO}_2 = \\text{CaCO}_3\\downarrow + \\text{H}_2\\text{O}$", "$\\text{CaCO}_3$ 后必须标 $\\downarrow$，因为反应物中无固体且生成碳酸钙沉淀"),
    ])
    return kc_spec(
        stem_zh=f"依照化学方程式中气体符号 `↑` 与沉淀符号 `↓` 的标注铁律，判断方程式 {rxn[0]} 的标注规范为：",
        stem_en=f"Apply the arrow rules (`↑` and `↓`) to {rxn[0]}:",
        correct_zh=rxn[1],
        correct_en="Follows strict reactant-phase arrow rule",
        distractors_zh=[
            "只要生成物中有气体都必须标 $\\uparrow$",
            "只要生成物中有不溶于水的固体都必须标 $\\downarrow$",
            "气态反应物自身后面也需要标注 $\\uparrow$",
        ],
        distractors_en=[
            "Always add up-arrow for any gaseous product",
            "Always add down-arrow for any solid product",
            "Add up-arrow on reactants",
        ],
        misc_codes=("jc_eq_missing_cond_arrow", "jc_formula_subscript_mix", "jc_eq_atom_unbalanced"),
        explanation_zh="铁律口诀：左有气右不标 $\\uparrow$，左无气右气标 $\\uparrow$；溶液中反应左有固右不标 $\\downarrow$，左无固右沉淀标 $\\downarrow$（反应物端绝不标箭头）。",
        explanation_en="Only mark `↑` when no reactant is gas; only mark `↓` in solution when no reactant is solid.",
        steps_zh=("先检查反应物中是否已经存在气体或固体", "左有气则右气不标 $\\uparrow$；溶液中左无固则右沉淀标 $\\downarrow$", f"确认：{rxn[1]}"),
    )


def _jc_u05_t04_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        eq = rng.choice([
            ("$a\\text{Al} + b\\text{O}_2 \\xrightarrow{\\text{点燃}} c\\text{Al}_2\\text{O}_3$", "$a=4,\\ b=3,\\ c=2$", "$a=2,\\ b=3,\\ c=1$", "$a=2,\\ b=1,\\ c=1$", "$a=4,\\ b=6,\\ c=2$", "最小公倍数法配平氧原子：$2$ 与 $3$ 的最小公倍数为 $6$，故 $b=3, c=2$，进而 $a=4$。"),
            ("$a\\text{CH}_4 + b\\text{O}_2 \\xrightarrow{\\text{点燃}} c\\text{CO}_2 + d\\text{H}_2\\text{O}$", "$a=1,\\ b=2,\\ c=1,\\ d=2$", "$a=1,\\ b=1,\\ c=1,\\ d=2$", "$a=2,\\ b=3,\\ c=2,\\ d=4$", "$a=1,\\ b=2,\\ c=1,\\ d=1$", "设 $a=1$：碳 $c=1$、氢 $d=2$，右侧氧总数 $2+2=4$，故 $b=2$。"),
        ])
        return kc_spec(
            stem_zh=f"利用最小公倍数法或设“1”法配平化学方程式 {eq[0]}，各化学计量数最简整数解为：",
            stem_en=f"Balance {eq[0]} with smallest whole-number coefficients:",
            correct_zh=eq[1],
            correct_en=eq[1],
            distractors_zh=[eq[2], eq[3], eq[4]],
            distractors_en=[eq[2], eq[3], eq[4]],
            misc_codes=("jc_eq_atom_unbalanced", "jc_eq_missing_cond_arrow", "jc_formula_subscript_mix"),
            explanation_zh=eq[5],
            explanation_en="Ensure every element has equal atom counts on both sides with coprime integer coefficients.",
            steps_zh=("先配平氧或碳氢元素原子个数", "反推其余物质化学计量数", f"核对最简互质整数解：{eq[1]}"),
        )
    eq = rng.choice([
        ("$a\\text{C}_2\\text{H}_5\\text{OH} + b\\text{O}_2 \\xrightarrow{\\text{点燃}} c\\text{CO}_2 + d\\text{H}_2\\text{O}$", "$a=1,\\ b=3,\\ c=2,\\ d=3$", "$a=1,\\ b=2,\\ c=2,\\ d=3$", "$a=2,\\ b=5,\\ c=4,\\ d=6$", "$a=1,\\ b=3,\\ c=2,\\ d=6$", "设 $\\text{C}_2\\text{H}_5\\text{OH}$ 为 $1$：碳 $c=2$，氢 $d=3$，右侧氧总数 $2\\times 2 + 3 = 7$，乙醇自带 $1$ 个氧，故 $\\text{O}_2$ 需 $(7-1)/2 = 3$。"),
        ("$a\\text{Fe}_2\\text{O}_3 + b\\text{CO} \\xrightarrow{\\text{高温}} c\\text{Fe} + d\\text{CO}_2$", "$a=1,\\ b=3,\\ c=2,\\ d=3$", "$a=1,\\ b=2,\\ c=2,\\ d=2$", "$a=1,\\ b=1,\\ c=2,\\ d=1$", "$a=2,\\ b=3,\\ c=4,\\ d=3$", "1 个 $\\text{CO}$ 结合 1 个氧原子变成 $\\text{CO}_2$，而 $\\text{Fe}_2\\text{O}_3$ 含 $3$ 个氧，故需 $3\\text{ CO}$ 生成 $3\\text{ CO}_2$ 和 $2\\text{ Fe}$。"),
    ])
    return kc_spec(
        stem_zh=f"运用设“1”法或氧化还原氧转移法配平下列化学方程式，{eq[0]} 中各化学计量数正确的一组是：",
        stem_en=f"Balance {eq[0]}. Which coefficients are correct?",
        correct_zh=eq[1],
        correct_en=eq[1],
        distractors_zh=[eq[2], eq[3], eq[4]],
        distractors_en=[eq[2], eq[3], eq[4]],
        misc_codes=("jc_eq_atom_unbalanced", "jc_eq_missing_cond_arrow", "jc_formula_subscript_mix"),
        explanation_zh=eq[5],
        explanation_en="Set main reactant coefficient to 1, balance C/H or metal/O step by step, and verify all atom counts.",
        steps_zh=("对组成最复杂反应物设计量数 $1$", "先配 C、H 或 Fe，最后由氧守恒倒推 $\\text{O}_2$ 或 $\\text{CO}$", f"核对两侧每一种原子个数相等：{eq[1]}"),
    )


def _jc_u05_t05_s1(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        extra_h2 = rng.choice([1, 2])
        tot_h2 = 4 + extra_h2
        return kc_spec(
            stem_zh=f"某微观反应示意图记录：反应前容器内有 ${tot_h2}$ 个 $\\text{{H}}_2$ 分子和 $2$ 个 $\\text{{O}}_2$ 分子；反应后容器内有 $4$ 个 $\\text{{H}}_2\\text{{O}}$ 分子和剩余 ${extra_h2}$ 个 $\\text{{H}}_2$ 分子。据此写出参加反应的分子个数比 $\\text{{H}}_2:\\text{{O}}_2:\\text{{H}}_2\\text{{O}}$ 及配平原则：",
            stem_en=f"Before reaction: {tot_h2} H2 and 2 O2; after: 4 H2O and {extra_h2} H2 left. Find reacting ratio H2:O2:H2O:",
            correct_zh="先抵消未反应的剩余分子，实际反应比 $2:1:2$",
            correct_en="Cancel unreacted molecules first; reacting ratio H2:O2:H2O = 2:1:2",
            distractors_zh=[
                f"直接把图上反应前全部微粒计数写入，得 ${tot_h2}:2:4$",
                "反应后多余的 $\\text{H}_2$ 说明氢原子在反应中没有守恒",
                "化学计量数比就是反应前分子总数与反应后分子总数之比",
            ],
            distractors_en=[
                f"Use raw initial counts {tot_h2}:2:4",
                "Leftover H2 means atoms were not conserved",
                "Stoichiometric ratio equals total before/after molecule counts",
            ],
            misc_codes=("jc_eq_micro_unused_particle", "jc_eq_atom_unbalanced", "jc_formula_subscript_mix"),
            explanation_zh=f"删去前后共有的 ${extra_h2}$ 个未反应 $\\text{{H}}_2$ 分子，实际消耗 $4$ 个 $\\text{{H}}_2$、$2$ 个 $\\text{{O}}_2$，生成 $4$ 个 $\\text{{H}}_2\\text{{O}}$，约简最简整数比 $2:1:2$。",
            explanation_en="Cancel the unconsumed H2 molecules first: 4 H2 + 2 O2 -> 4 H2O simplifies to 2:1:2.",
            steps_zh=(f"划去反应前后多余的 ${extra_h2}$ 个 $\\text{{H}}_2$ 分子", "统计真正反应的 $4\\text{ H}_2, 2\\text{ O}_2, 4\\text{ H}_2\\text{O}$", "约简为最简比 $2:1:2$"),
        )
    before_extra = rng.choice([2, 3])
    return kc_spec(
        stem_zh=f"某密闭容器内反应的微观粒子示意图显示：反应前共有 $4$ 个 $\\text{{CO}}$ 分子和 ${before_extra}$ 个 $\\text{{O}}_2$ 分子；反应后容器内有 $2$ 个 $\\text{{CO}}_2$ 分子、剩余 $2$ 个 $\\text{{CO}}$ 分子和 ${before_extra - 1}$ 个 $\\text{{O}}_2$ 分子。正确写出反应方程式前必须执行的核心步骤及实际消耗微粒数比是：",
        stem_en=f"A particle diagram shows 4 CO and {before_extra} O2 initially, yielding 2 CO2, 2 CO left, and {before_extra - 1} O2 left. Find the key first step and reacting ratio:",
        correct_zh="先删去前后未变的微粒，实际反应比 $2:1:2$",
        correct_en="Cancel unchanged spectator particles first; reacting ratio CO : O2 : CO2 = 2 : 1 : 2",
        distractors_zh=[
            f"直接把图上全部粒子数照搬入方程式，得出 $4\\text{{CO}} + {before_extra}\\text{{O}}_2$",
            "反应后剩余的 $\\text{CO}$ 说明存在没有变成产物的错误分子",
            "该反应的粒子个数比等于反应前后分子总个数比",
        ],
        distractors_en=[
            "Include all unconsumed particles directly",
            "Remaining molecules mean the diagram is unbalanced",
            "Ratio uses total initial vs final counts",
        ],
        misc_codes=("jc_eq_micro_unused_particle", "jc_eq_atom_unbalanced", "jc_formula_subscript_mix"),
        explanation_zh=f"读微观反应图铁律：先把反应前后的相同且多余分子一删去！$\\text{{CO}}$ 消耗 $4-2=2$ 个，$\\text{{O}}_2$ 消耗 ${before_extra}-{before_extra-1}=1$ 个，生成 $\\text{{CO}}_2$ 为 $2$ 个，故最简整数比 $2:1:2$。",
        explanation_en="Always cancel identical unconsumed molecules before writing the balanced equation: 2 CO + O2 -> 2 CO2.",
        steps_zh=("将反应前后重复出现、未参与反应的多余分子成对划掉", "只数真正发生重组消耗和生成的分子数", "化简最简整数比得 $2:1:2$"),
    )


def _jc_u05_t06_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        # Decomposition: A(36 -> 2: -34), B(2 -> 18: +16), C(1 -> x: +18 => x=19), D(3 -> 3: 0)
        # Or A(38 -> 4: -34), B(0 -> 16: +16), C(0 -> x: +18 => x=18), D(2 -> 2: 0)
        shift = rng.choice([0, 2])
        a0, a1 = 36 + shift, 2 + shift
        b0, b1 = 2, 18
        c0 = 1
        x_val = c0 + 18
        return kc_spec(
            stem_zh=f"密闭容器中有甲、乙、丙、丁四种物质，反应前质量依次为 ${a0}\\text{{ g}}$、${b0}\\text{{ g}}$、${c0}\\text{{ g}}$、$3\\text{{ g}}$，反应后变为 ${a1}\\text{{ g}}$、${b1}\\text{{ g}}$、$x\\text{{ g}}$、$3\\text{{ g}}$。则待测值 $x$、反应类型及生成乙与丙的质量比是：",
            stem_en=f"Initial masses {a0}, {b0}, {c0}, 3 g become {a1}, {b1}, x, 3 g in a closed vessel. Find x, reaction type, and B:C ratio:",
            correct_zh=f"$x = {x_val}$，分解反应，生成乙与丙的质量比为 $8:9$",
            correct_en=f"$x={x_val}$, decomposition, mass ratio B:C = 8:9",
            distractors_zh=[
                f"$x = {x_val}$，化合反应，质量比为 ${b1}:{x_val}$",
                f"$x = {x_val - 3}$，分解反应，丁一定是该反应的催化剂",
                f"$x = {x_val}$，复分解反应，质量比为 $9:8$",
            ],
            distractors_en=[
                "Combination reaction using final masses",
                "Wrong x and catalyst claim",
                "Double displacement with inverted ratio",
            ],
            misc_codes=("jc_eq_table_mass_excess", "jc_o2_catalyst_mass_change", "jc_decomp_vs_comb_type"),
            explanation_zh=f"总质量守恒求得 $x = {x_val}$；甲减少 $34\\text{{ g}}$（反应物），乙增加 $16\\text{{ g}}$、丙增加 $18\\text{{ g}}$（生成物），“一变多”为分解反应，生成乙丙质量比 $16:18 = 8:9$。",
            explanation_en=f"Mass conservation gives $x={x_val}$; A decreases 34 g while B (+16) and C (+18) increase -> decomposition, B:C = 8:9.",
            steps_zh=(f"利用反应前后总质量相等算出 $x = {x_val}$", "计算质量变化量 $\\Delta m$ 区分反应物与生成物", "一变多判为分解反应，求 $16:18 = 8:9$"),
        )
    # A(20->8: -12), B(5->5: 0, catalyst or unreacted), C(2->20: +18), D(10->x) -> conservation: 20+5+2+10 = 37 -> x = 37 - 8 - 5 - 20 = 4 (-6)
    # Reactants A(-12) + D(-6) -> Product C(+18) => Combination reaction, mass ratio A:D:C = 12:6:18 = 2:1:3
    x_val = rng.choice([4, 2])
    if x_val == 4:
        a0, a1 = 20, 8   # -12
        d0, d1 = 10, 4   # -6
        c0, c1 = 2, 20   # +18
    else:
        a0, a1 = 16, 4   # -12
        d0, d1 = 8, 2    # -6
        c0, c1 = 1, 19   # +18
    return kc_spec(
        stem_zh=f"密闭容器内有甲、乙、丙、丁四种物质，反应前质量分别为 ${a0}\\text{{ g}}$、$5\\text{{ g}}$、${c0}\\text{{ g}}$、${d0}\\text{{ g}}$，充分反应后质量变为 ${a1}\\text{{ g}}$、$5\\text{{ g}}$、${c1}\\text{{ g}}$、$x\\text{{ g}}$。则待测值 $x$、反应类型以及参加反应的甲与丁质量比分别为：",
        stem_en=f"In a closed vessel, initial masses A={a0}, B=5, C={c0}, D={d0} g change to {a1}, 5, {c1}, x g. Find x, reaction type, and mass ratio A:D:",
        correct_zh=f"$x = {x_val}$，化合反应，参加反应的甲与丁质量比为 $2:1$",
        correct_en=f"$x={x_val}$, combination reaction, mass ratio A:D = 2:1",
        distractors_zh=[
            f"$x = {x_val}$，分解反应，质量比为 ${a0}:{d0}$",
            f"$x = {x_val + 5}$，化合反应，乙一定是该反应的催化剂",
            f"$x = {x_val}$，置换反应，质量比为 ${a1}:{x_val}$",
        ],
        distractors_en=[
            "Decomposition reaction; uses initial mass ratio",
            "B must be a catalyst",
            "Displacement reaction",
        ],
        misc_codes=("jc_eq_table_mass_excess", "jc_o2_catalyst_mass_change", "jc_decomp_vs_comb_type"),
        explanation_zh=f"由反应前后总质量相等求得 $x = {x_val}$；质量减少的是反应物（甲减 ${a0-a1}\\text{{ g}}$、丁减 ${d0-d1}\\text{{ g}}$），质量增加的是生成物（丙增 ${c1-c0}\\text{{ g}}$），故“多变一”为化合反应；质量比看变化量 $\\Delta m$ 即 $12:6 = 2:1$；乙质量不变可能是催化剂也可能是未参加反应的杂质。",
        explanation_en=f"Total mass invariant gives $x={x_val}$; A and D decrease (reactants) while C increases (product) -> combination, mass ratio uses $\\Delta m$.",
        steps_zh=(f"先利用总质量守恒求出待测值 $x = {x_val}$", "按质量增减定反应物（减）和生成物（增），看 $\\Delta m$ 算比例", "两变一为化合反应，未变物质“可能”是催化剂"),
    )


def _jc_u05_t07_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        m_co2 = rng.choice([11, 22, 44])
        m_caco3 = m_co2 * 100 // 44
        m_cao = m_co2 * 56 // 44
        return kc_spec(
            stem_zh=f"工业上通过高温煅烧纯净碳酸钙制备二氧化碳，若某批次反应恰好收集到 ${m_co2}\\text{{ g}}$ $\\text{{CO}}_2$（反应 $\\text{{CaCO}}_3 \\xrightarrow{{\\text{{高温}}}} \\text{{CaO}} + \\text{{CO}}_2\\uparrow$，$M_r$: $\\text{{CaCO}}_3-100,\\ \\text{{CaO}}-56,\\ \\text{{CO}}_2-44$），则至少消耗碳酸钙质量与同时生成的氧化钙质量分别是：",
            stem_en=f"Roasting pure CaCO3 yields ${m_co2}\\text{{ g}}$ CO2. Find the CaCO3 consumed and CaO produced:",
            correct_zh=f"消耗碳酸钙 ${m_caco3}\\text{{ g}}$，生成氧化钙 ${m_cao}\\text{{ g}}$",
            correct_en=f"CaCO3 ${m_caco3}\\text{{ g}}$, CaO ${m_cao}\\text{{ g}}$",
            distractors_zh=[
                f"消耗碳酸钙 ${m_cao}\\text{{ g}}$，生成氧化钙 ${m_caco3}\\text{{ g}}$",
                f"消耗碳酸钙 ${m_co2 * 2}\\text{{ g}}$，生成氧化钙 ${m_co2}\\text{{ g}}$",
                f"消耗碳酸钙 ${m_caco3}\\text{{ g}}$，生成氧化钙 ${m_co2}\\text{{ g}}$",
            ],
            distractors_en=[
                f"CaCO3 ${m_cao}\\text{{ g}}$, CaO ${m_caco3}\\text{{ g}}$",
                f"CaCO3 ${m_co2 * 2}\\text{{ g}}$, CaO ${m_co2}\\text{{ g}}$",
                f"CaCO3 ${m_caco3}\\text{{ g}}$, CaO ${m_co2}\\text{{ g}}$",
            ],
            misc_codes=("jc_eq_stoich_ratio_coef_miss", "jc_eq_atom_unbalanced", "jc_formula_mr_add_mul_err"),
            explanation_zh=f"由比例 $100:56:44 = x:y:{m_co2}$ 得消耗 $\\text{{CaCO}}_3$ 为 ${m_caco3}\\text{{ g}}$，生成 $\\text{{CaO}}$ 为 ${m_cao}\\text{{ g}}$（$x = y + {m_co2}$ 守恒）。",
            explanation_en=f"Ratio 100:56:44 = x:y:{m_co2} gives {m_caco3} g CaCO3 and {m_cao} g CaO.",
            steps_zh=(f"以已知 ${m_co2}\\text{{ g}}$ $\\text{{CO}}_2$ 为基准列式", "分别对齐 100 与 56 求解 $\\text{CaCO}_3$ 与 $\\text{CaO}$", f"用质量守恒验算 ${m_cao} + {m_co2} = {m_caco3}$"),
        )
    m_caco3 = rng.choice([25, 50, 100])
    m_co2 = m_caco3 * 44 // 100
    return kc_spec(
        stem_zh=f"高温煅烧 ${m_caco3}\\text{{ g}}$ 纯净碳酸钙（$\\text{{CaCO}}_3 \\xrightarrow{{\\text{{高温}}}} \\text{{CaO}} + \\text{{CO}}_2\\uparrow$，相对分子质量：$\\text{{CaCO}}_3-100,\\ \\text{{CO}}_2-44$），理论上最多能生成二氧化碳的质量为：",
        stem_en=f"Roasting ${m_caco3}\\text{{ g}}$ pure CaCO3 ($M_r=100$) yields how many grams of CO2 ($M_r=44$)?",
        correct_zh=f"${m_co2}\\text{{ g}}$",
        correct_en=f"${m_co2}\\text{{ g}}$",
        distractors_zh=[
            f"${m_caco3 * 56 // 100}\\text{{ g}}$",
            f"${m_co2 * 2}\\text{{ g}}$",
            f"${m_caco3}\\text{{ g}}$",
        ],
        distractors_en=[
            f"${m_caco3 * 56 // 100}\\text{{ g}}$",
            f"${m_co2 * 2}\\text{{ g}}$",
            f"${m_caco3}\\text{{ g}}$",
        ],
        misc_codes=("jc_eq_stoich_ratio_coef_miss", "jc_eq_atom_unbalanced", "jc_formula_mr_add_mul_err"),
        explanation_zh=f"列比例式 $\\frac{{100}}{{44}} = \\frac{{{m_caco3}\\text{{ g}}}}{{x}}$，解得生成 $\\text{{CO}}_2$ 质量 $x = {m_co2}\\text{{ g}}$（$56/100$ 对应氧化钙 $\\text{{CaO}}$）。",
        explanation_en=f"Proportion $100:44 = {m_caco3}:x \\implies x = {m_co2}$ g CO2.",
        steps_zh=("写对配平后的化学方程式", "对齐相对分子质量与实际纯净物质量", f"列比例解得 $x = {m_co2}\\text{{ g}}$"),
    )


def _jc_u05_t08_s1(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        m_co2, purity = rng.choice([(22, 80), (11, 80), (44, 80)])
        pure_caco3 = m_co2 * 100 // 44
        m_ore = pure_caco3 / (purity / 100)
        m_ore_str = f"{m_ore:g}"
        return kc_spec(
            stem_zh=f"某化工车间需用纯度为 ${purity}\\%$ 的石灰石（杂质不与酸反应）与足量稀盐酸反应制取 ${m_co2}\\text{{ kg}}$ $\\text{{CO}}_2$（$M_r(\\text{{CaCO}}_3)=100, M_r(\\text{{CO}}_2)=44$）。至少需要投入该石灰石样品的质量为：",
            stem_en=f"To produce ${m_co2}\\text{{ kg}}$ CO2 from {purity}% pure limestone with excess HCl, how much limestone sample is needed?",
            correct_zh=f"${m_ore_str}\\text{{ kg}}$",
            correct_en=f"${m_ore_str}\\text{{ kg}}$",
            distractors_zh=[
                f"${pure_caco3}\\text{{ kg}}$",
                f"${pure_caco3 * purity / 100:g}\\text{{ kg}}$",
                f"${m_co2 / (purity / 100):g}\\text{{ kg}}$",
            ],
            distractors_en=[
                f"${pure_caco3}\\text{{ kg}}$",
                f"${pure_caco3 * purity / 100:g}\\text{{ kg}}$",
                f"${m_co2 / (purity / 100):g}\\text{{ kg}}$",
            ],
            misc_codes=("jc_eq_stoich_impurity_raw", "jc_eq_stoich_ratio_coef_miss", "jc_formula_mass_frac_100"),
            explanation_zh=f"先由 $\\text{{CO}}_2$ 质量 ${m_co2}\\text{{ kg}}$ 算出所需纯净 $\\text{{CaCO}}_3$ 为 ${pure_caco3}\\text{{ kg}}$，再除以纯度 ${purity}\\%$ 得石灰石样品质量 $= {pure_caco3} \\div {purity}\\% = {m_ore_str}\\text{{ kg}}$。",
            explanation_en=f"Pure CaCO3 needed = {pure_caco3} kg; divide by {purity}% purity to get {m_ore_str} kg limestone.",
            steps_zh=(f"由 ${m_co2}\\text{{ kg}}$ $\\text{{CO}}_2$ 反推纯 $\\text{{CaCO}}_3 = {pure_caco3}\\text{{ kg}}$", f"用纯物质质量除以纯度 ${purity}\\%$ 求粗样品", f"解得 ${m_ore_str}\\text{{ kg}}$"),
        )
    # 125 g limestone with 80% CaCO3 -> pure CaCO3 = 100 g -> CO2 = 44 g
    # or 50 g limestone with 80% -> pure = 40 g -> CO2 = 17.6 g
    m_sample, purity, pure, m_co2 = rng.choice([(125, 80, 100, "44"), (50, 80, 40, "17.6")])
    return kc_spec(
        stem_zh=f"某石灰石样品 ${m_sample}\\text{{ g}}$ 中含碳酸钙的质量分数（纯度）为 ${purity}\\%$（杂质不反应）。若与足量稀盐酸完全反应（$\\text{{CaCO}}_3 + 2\\text{{HCl}} = \\text{{CaCl}}_2 + \\text{{H}}_2\\text{{O}} + \\text{{CO}}_2\\uparrow$），制得二氧化碳的质量为：",
        stem_en=f"A ${m_sample}\\text{{ g}}$ limestone sample is {purity}% pure CaCO3. Reacted with excess HCl, how many grams of CO2 form?",
        correct_zh=f"${m_co2}\\text{{ g}}$",
        correct_en=f"${m_co2}\\text{{ g}}$",
        distractors_zh=[
            f"${round(m_sample * 44 / 100, 1):g}\\text{{ g}}$",
            f"${round(m_sample * (100 - purity) / 100 * 44 / 100, 2):g}\\text{{ g}}$",
            f"${pure}\\text{{ g}}$",
        ],
        distractors_en=[
            f"${round(m_sample * 44 / 100, 1):g}\\text{{ g}}$",
            f"${round(m_sample * (100 - purity) / 100 * 44 / 100, 2):g}\\text{{ g}}$",
            f"${pure}\\text{{ g}}$",
        ],
        misc_codes=("jc_eq_stoich_impurity_raw", "jc_eq_stoich_ratio_coef_miss", "jc_formula_mass_frac_100"),
        explanation_zh=f"化学方程式只能代入纯净物质量！先换算 $m_\\text{{纯}} = {m_sample}\\times {purity}\\% = {pure}\\text{{ g}}$，再由 $100:44 = {pure}:x$ 得 $x = {m_co2}\\text{{ g}}$。",
        explanation_en=f"Convert sample mass to pure mass first: $m_\\text{{pure}} = {m_sample} \\times {purity}\\% = {pure}$ g, giving {m_co2} g CO2.",
        steps_zh=(f"先乘纯度算纯净 $\\text{{CaCO}}_3$ 质量 $= {pure}\\text{{ g}}$", "禁止直接代粗矿石/石灰石样品质量进方程式", f"列比例解得 ${m_co2}\\text{{ g}}$"),
    )


def _jc_u06_t03_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        return kc_spec(
            stem_zh="将四朵石蕊纸花实验中“喷水后放入二氧化碳集气瓶并已变为红色”的第④朵纸花取出，放在酒精灯火焰上方小心烘烤片刻，观察到的现象及原因解释是：",
            stem_en="When the reddened 4th litmus flower (wet + CO2) is gently heated over a flame, what happens and why?",
            correct_zh="纸花由红色变回紫色，因为生成的碳酸不稳定，受热分解为二氧化碳和水",
            correct_en="Turns back to purple because H2CO3 is unstable and decomposes into CO2 and H2O",
            distractors_zh=[
                "纸花红色继续加深，因为二氧化碳受热后酸性进一步增强",
                "纸花颜色保持红色不变，因为二氧化碳本身就是稳定强酸",
                "纸花立刻变为蓝色，因为加热使碳酸转化为碱性物质",
            ],
            distractors_en=[
                "Red deepens as CO2 becomes stronger acid",
                "Stays red permanently",
                "Turns blue upon heating",
            ],
            misc_codes=("jc_co2_water_acid_direct", "jc_exp_control_var_missing", "jc_obs_conclusion_as_phenom"),
            explanation_zh="碳酸（$\\text{H}_2\\text{CO}_3$）很稳定吗？不！碳酸受热分解为 $\\text{H}_2\\text{O}$ 和 $\\text{CO}_2\\uparrow$ 逸出，酸性消失，石蕊恢复紫色。",
            explanation_en="H2CO3 decomposes easily on heating into H2O and CO2, restoring purple litmus color.",
            steps_zh=("明确使第④朵变红的是碳酸而非 $\\text{CO}_2$", "写出 $\\text{H}_2\\text{CO}_3 \\xrightarrow{\\triangle} \\text{H}_2\\text{O} + \\text{CO}_2\\uparrow$", "推知红色褪去恢复紫色"),
        )
    flower = rng.choice(["仅喷水后放入干燥 $\\text{CO}_2$ 集气瓶中的纸花（第④朵）", "喷了稀醋酸的纸花（第①朵）和直接放入干燥 $\\text{CO}_2$ 中的干纸花（第③朵）"])
    return kc_spec(
        stem_zh=f"探究二氧化碳与水反应时用紫色石蕊溶液染成紫色的四朵干燥纸花做对照实验（第①朵喷稀醋酸、第②朵只喷水、第③朵直接放干燥 $\\text{{CO}}_2$ 中、第④朵喷水后放入 $\\text{{CO}}_2$ 中）。关于“{flower}”的现象与对照组目的，说法正确的是：",
        stem_en=f"In the 4-litmus-flower CO2 + H2O control experiment ('{flower}'), which observation and experimental logic holds?",
        correct_zh="②③不变色排除纯水和干 $\\text{CO}_2$ 单独变红，④变红证明二者生成了碳酸",
        correct_en="Flowers 2 and 3 stay purple; flower 4 turns red proving carbonic acid formed",
        distractors_zh=[
            "第③朵干燥纸花放入 $\\text{CO}_2$ 后会直接变红，证明 $\\text{CO}_2$ 本身具有酸性",
            "只用第④朵纸花一个实验就能独立证明，不需要第②③朵做对照",
            "将变红后的第④朵纸花小心加热烘干，红色永远不会褪去",
        ],
        distractors_en=[
            "Dry flower 3 turns red in CO2",
            "Controls 2 and 3 are unnecessary",
            "Heating flower 4 leaves it permanently red",
        ],
        misc_codes=("jc_co2_water_acid_direct", "jc_exp_control_var_missing", "jc_obs_conclusion_as_phenom"),
        explanation_zh="$\\text{CO}_2$ 本身不是酸不能使石蕊变色！第①朵证明酸能使石蕊变红；第②朵排除水单独变色；第③朵排除干燥 $\\text{CO}_2$ 变色；第④朵变红且加热恢复紫色才严密证实生成了不稳定的碳酸。",
        explanation_en="Dry CO2 and water individually do not turn litmus red (controls 2 & 3); together (flower 4) they form H2CO3.",
        steps_zh=("理解四朵纸花各自的变量控制功能", "排除“CO2直接使石蕊变红”错觉", "确认碳酸不稳定受热易分解变回紫色"),
    )


def _jc_u06_t04_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        return kc_spec(
            stem_zh="在实验室同时制取 $\\text{O}_2$ 与 $\\text{CO}_2$ 并进行对比实验时，关于两种气体的“收集方法、检验方式与验满操作”对比，完全正确的是：",
            stem_en="Compare lab collection, identity testing, and fullness checks between O2 and CO2:",
            correct_zh="两者都可用向上排空气法收集；检验氧气用带火星木条伸入瓶内，验满二氧化碳用燃着木条放瓶口",
            correct_en="Both use upward air displacement; O2 tested with glowing splint inside, CO2 fullness checked with burning splint at mouth",
            distractors_zh=[
                "氧气和二氧化碳都可以直接用排水法收集以得到最纯气体",
                "检验二氧化碳时只需把燃着木条伸入瓶内看是否熄灭即可",
                "验满氧气时要把带火星木条直接伸到集气瓶底部观察是否复燃",
            ],
            distractors_en=[
                "Both O2 and CO2 are best collected over water",
                "Identify CO2 by inserting a burning splint inside",
                "Check O2 fullness at the bottom of the bottle",
            ],
            misc_codes=("jc_co2_collect_water_err", "jc_eq_missing_cond_arrow", "jc_co2_reagent_h2so4_trap"),
            explanation_zh="$\\text{O}_2$ 与 $\\text{CO}_2$ 密度均大于空气，故都可用向上排空气法；$\\text{CO}_2$ 能溶于水一般不排水；检验伸入瓶内（$\\text{O}_2$ 用带火星木条，$\\text{CO}_2$ 用澄清石灰水），验满均放在集气瓶口。",
            explanation_en="Both are denser than air (upward displacement); identity tests go inside (limewater for CO2), fullness checks stay at the bottle mouth.",
            steps_zh=("对比密度确定均可向上排空气", "区分伸入瓶内的检验法与放在瓶口的验满法", "排除用燃着木条鉴别 $\\text{CO}_2$ 与 $\\text{N}_2$ 误区"),
        )
    task = rng.choice(["实验室制取 $\\text{CO}_2$ 的药品选择与方程式", "收集、检验与验满 $\\text{CO}_2$ 的规范操作"])
    return kc_spec(
        stem_zh=f"围绕实验室制取二氧化碳的“{task}”，下列操作与原理**完全正确**的是：",
        stem_en=f"Regarding lab CO2 preparation ('{task}'), which reagent/collection/test procedure is completely valid?",
        correct_zh="用大理石（或石灰石）与稀盐酸反应，向上排空气法收集；检验用澄清石灰水，验满用燃着木条放瓶口",
        correct_en="Marble + dilute HCl; upward air displacement; confirm with limewater, check fullness with burning splint at bottle mouth",
        distractors_zh=[
            "用稀硫酸代替稀盐酸与块状大理石持续制取大量 $\\text{CO}_2$",
            "用排水法收集 $\\text{CO}_2$，或把燃着的木条伸入集气瓶内部验满",
            "检验二氧化碳时用燃着的木条看是否熄灭即可",
        ],
        distractors_en=[
            "Use dilute H2SO4 with marble lumps",
            "Collect over water or put splint deep inside to check fullness",
            "Test CO2 identity using a burning splint",
        ],
        misc_codes=("jc_co2_collect_water_err", "jc_eq_missing_cond_arrow", "jc_co2_reagent_h2so4_trap"),
        explanation_zh="不可用稀硫酸（生成微溶硫酸钙覆盖阻止反应）；不可用排水法（二氧化碳能溶于水且与水反应）；严分“检验（通澄清石灰水看变浑浊）”与“验满（燃着木条放集气瓶口）”。",
        explanation_en="Avoid H2SO4 (insoluble CaSO4 coat); avoid water collection; distinguish limewater identity test from mouth-splint fullness check.",
        steps_zh=("排除稀硫酸（微溶包裹）与浓盐酸（挥发 HCl）", "选用向上排空气法（密度比空气大且能溶于水）", "严格区分检验（石灰水）与验满（瓶口燃木条）"),
    )


def _jc_u06_t05_s4(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        gas = rng.choice([
            ("氢气（$\\text{H}_2$，难溶于水，密度比空气小，常温下用锌粒与稀硫酸反应制取）", "固液不加热型发生装置；可用排水法或向下排空气法收集", "固固加热型；向上排空气法收集"),
            ("一氧化氮（$\\text{NO}$，难溶于水，密度接近空气，极易与空气中氧气反应生成二氧化氮）", "固液不加热型发生装置；只能用排水法收集", "固固加热型；向上排空气法收集"),
        ])
        return kc_spec(
            stem_zh=f"根据反应物状态、反应条件及气体性质，实验室制备{gas[0]}时，发生与收集装置应选择：",
            stem_en=f"Select generator and collection apparatus for {gas[0]}:",
            correct_zh=gas[1],
            correct_en=gas[1],
            distractors_zh=[
                gas[2],
                "若使用长颈漏斗添加稀酸，管口不必液封也可防漏气",
                "使用排水法收集气体时，刚冒出第一串气泡就要立刻收集",
            ],
            distractors_en=[
                gas[2],
                "Long-stem funnel needs no liquid seal",
                "Collect the very first bubbles in water displacement",
            ],
            misc_codes=("jc_gas_apparatus_funnel_seal", "jc_co2_collect_water_err", "jc_airtight_check_no_seal"),
            explanation_zh="常温固液反应选固液不加热型（注意长颈漏斗下端须液封）；易与氧气反应的气体（如 $\\text{NO}$）只能排水法收集；排水法需待气泡连续均匀冒出再收。",
            explanation_en="Room-temp solid+liquid uses unheated generator with liquid-sealed funnel; gases reacting with O2 use water displacement.",
            steps_zh=("由固液常温选固液不加热装置", "结合溶解性、密度及是否与空气反应定收集法", "核对长颈漏斗液封及气泡连续均匀收集"),
        )
    gas = rng.choice([
        ("氨气（$\\text{NH}_3$，极易溶于水，密度比空气小，用加热氯化铵与熟石灰固体混合物制取）", "固固加热型发生装置；只能用向下排空气法收集", "固液常温型；排水法收集"),
        ("甲烷（$\\text{CH}_4$，难溶于水，密度比空气小，用加热无水醋酸钠与碱石灰固体混合物制取）", "固固加热型发生装置；可用排水法或向下排空气法收集", "固液常温型；向上排空气法收集"),
    ])
    return kc_spec(
        stem_zh=f"迁移气体的制取思路选择装置：实验室制取{gas[0]}，最合理的发生装置与收集装置组合是：",
        stem_en=f"Choose generator and collection setups for {gas[0]}:",
        correct_zh=gas[1],
        correct_en="Solid-heating generator + appropriate density/solubility collection",
        distractors_zh=[
            gas[2],
            "用长颈漏斗做固液发生装置时，漏斗下端管口只需留在瓶口上方无需液封",
            "排水法收集时导管刚一冒气泡就立刻开始收集以防浪费",
        ],
        distractors_en=[
            "Wrong generator or density method",
            "Long-stem funnel need not dip under liquid",
            "Collect immediately from first bubbles",
        ],
        misc_codes=("jc_gas_apparatus_funnel_seal", "jc_co2_collect_water_err", "jc_airtight_check_no_seal"),
        explanation_zh="发生装置只看“反应物状态与反应条件”（固体+加热选 A 类试管倾斜向上/略向下倾斜）；收集装置看“溶解性（能否排水）与相对空气密度大小（上下排空气）”。",
        explanation_en="Generator depends on reactant states & heating; collection depends on water solubility and density vs air.",
        steps_zh=("定发生装置：看反应物状态（固固/固液）及是否加热", "定收集装置：看水溶性及相对空气分子量 29 比较密度", "排查长颈漏斗未液封漏气与刚冒泡就收集混空气错误"),
    )


def _jc_u06_t07_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        return kc_spec(
            stem_zh="灭火与破坏燃烧条件一一对应。下列三种情境：①油锅起火立即盖上锅盖；②森林火灾时砍出隔离带；③高压水枪喷水扑灭木材大火。三者利用的主要灭火原理依次是：",
            stem_en="Match fire-extinguishing actions (1 lid on oil pan, 2 forest firebreak, 3 water spray on wood) to principles:",
            correct_zh="①隔绝氧气、②清除可燃物、③降低温度至可燃物着火点以下",
            correct_en="1 isolate O2, 2 remove fuel, 3 cool below ignition point",
            distractors_zh=[
                "①降低着火点、②隔绝氧气、③降低可燃物自身着火点",
                "①清除可燃物、②隔绝氧气、③升高水蒸气浓度降温",
                "①降低温度至着火点以下、②隔绝空气、③水分解出不可燃气体",
            ],
            distractors_en=[
                "Lowers ignition point of oil and wood",
                "Removes fuel first, isolates O2 second",
                "Cools first, isolates O2 second",
            ],
            misc_codes=("jc_combustion_lower_ignition", "jc_exp_control_var_missing", "jc_obs_conclusion_as_phenom"),
            explanation_zh="灭火三法只需破坏燃烧三条件之一：盖锅盖隔绝空气，砍隔离带清除可燃物，浇水降温到可燃物固有着火点以下（绝不能说“降低可燃物的着火点”）。",
            explanation_en="Extinguish by breaking one of the three fire conditions; water cools temperature below the fixed ignition point.",
            steps_zh=("对应盖锅盖→隔绝氧气", "对应隔离带→清除可燃物", "对应喷水→降温至着火点以下（非降低着火点）"),
        )
    ctrl = rng.choice(["铜片上的白磷燃烧，而水下的白磷不燃烧（温度相同均达着火点）", "铜片上的白磷燃烧，而铜片上的红磷不燃烧（均接触氧气）"])
    is_o2 = "水下" in ctrl
    ans = "控制温度相同，证明燃烧需要与氧气接触" if is_o2 else "控制都接触氧气，证明燃烧需要温度达到可燃物的着火点"
    wrong = "证明可燃物着火点本身可以随意降低" if is_o2 else "证明燃烧只需要氧气"
    return kc_spec(
        stem_zh=f"燃烧条件探究（着火点：白磷 $40^\\circ\\text{{C}}$、红磷 $240^\\circ\\text{{C}}$；烧杯热水 $80^\\circ\\text{{C}}$）：比较“{ctrl}”，该对照组合直接得出的结论是：",
        stem_en=f"In the combustion control setup (80°C hot water), what does comparing '{ctrl}' directly prove?",
        correct_zh=ans,
        correct_en="Proves O2 contact is required" if is_o2 else "Proves temperature must reach ignition point",
        distractors_zh=[
            wrong,
            "铜片上白磷能烧而水下不能，说明水会降低白磷的着火点",
            "在探究燃烧现象时，即使没有氧气只要加热到 100°C 白磷也能在水中自燃",
        ],
        distractors_en=[
            "Ignition point can be lowered",
            "Water lowers ignition point",
            "Burns underwater at 100°C without O2",
        ],
        misc_codes=("jc_exp_control_var_missing", "jc_obs_conclusion_as_phenom", "jc_combustion_lower_ignition"),
        explanation_zh="对照实验一次只改变一个条件：铜片白磷 vs 水下白磷（均有 80°C，唯独是否接触氧气不同）；铜片白磷 vs 红磷（均触氧，唯独是否达到各自着火点不同）。注意着火点是物质固有属性，不能说“降低着火点”。",
        explanation_en="Control-variable pairs isolate either O2 availability (copper vs underwater white P) or ignition temperature (white vs red P).",
        steps_zh=("找对照双方的相同条件与唯一不同条件", "得出“可燃物、与氧气接触、温度达到着火点”对应要素", "避开“降低着火点”经典错句"),
    )


def _jc_u07_t03_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        return kc_spec(
            stem_zh="取等质量的镁、锌、铁三种金属粉末，分别投入三份足量且溶质质量分数相同的稀硫酸中充分反应，关于反应速率快慢与最终产生氢气总质量大小的排序，完全正确的是：",
            stem_en="Equal masses of Mg, Zn, and Fe react completely with excess dilute H2SO4. Compare reaction rate and total H2 mass:",
            correct_zh="反应速率 $\\text{Mg} > \\text{Zn} > \\text{Fe}$；最终生成氢气质量 $\\text{Mg} > \\text{Fe} > \\text{Zn}$",
            correct_en="Rate Mg > Zn > Fe; H2 yield Mg > Fe > Zn",
            distractors_zh=[
                "反应速率 $\\text{Mg} > \\text{Zn} > \\text{Fe}$；最终生成氢气质量也满足 $\\text{Mg} > \\text{Zn} > \\text{Fe}$",
                "反应速率 $\\text{Fe} > \\text{Zn} > \\text{Mg}$；铁生成 $+3$ 价铁盐所以产氢最多",
                "因为金属质量相等，所以三种金属最终产生的氢气总质量完全相等",
            ],
            distractors_en=[
                "Both rate and H2 yield Mg > Zn > Fe",
                "Fe fastest and forms Fe(III)",
                "Equal metal mass gives equal H2 mass",
            ],
            misc_codes=("jc_metal_fe_fe3_in_acid", "jc_metal_activity_cu_acid", "jc_eq_missing_cond_arrow"),
            explanation_zh="速率看金属活动性顺序（$\\text{Mg} > \\text{Zn} > \\text{Fe}$）；等质量金属完全反应产氢量看“金属化合价/相对原子质量”：$\\frac{2}{24} > \\frac{2}{56} > \\frac{2}{65}$（铁为 $+2$ 价），故 $\\text{Mg} > \\text{Fe} > \\text{Zn}$。",
            explanation_en="Rate follows activity (Mg > Zn > Fe); equal-mass H2 yield follows valence/Ar (2/24 > 2/56 > 2/65): Mg > Fe > Zn.",
            steps_zh=("用活动性顺序排反应速率", "计算各金属 $+2$ 价时的 $2/A_r$ 比较产氢量", "确定 $\\text{Mg} > \\text{Fe} > \\text{Zn}$"),
        )
    metal = rng.choice(["铁丝与稀盐酸", "铝/锌/铁/铜四种金属与等质量分数足量稀硫酸"])
    if "铁丝" in metal:
        ans = "铁表面产生气泡，溶液由无色变浅绿色"
        wrong1 = "铁表面产生气泡，溶液由无色变棕黄色"
        wrong2 = "铁不产生气泡，直接生成红棕色氧化铁并置换出少量氢氧气体"
        wrong3 = "所有金属与稀酸反应后均保持无色透明且只生成 $+3$ 价金属盐"
    else:
        ans = "铜不与稀硫酸反应；产气速率 $\\text{Mg} > \\text{Zn} > \\text{Fe}$；铁生成浅绿色 $\\text{FeSO}_4$"
        wrong1 = "铜表面持续冒出大量气泡，铁与稀硫酸反应后溶液变为棕黄色 $\\text{Fe}_2(\\text{SO}_4)_3$"
        wrong2 = "三种活泼金属产气速率相同，且反应后都生成对应的 $+3$ 价硫酸盐溶液"
        wrong3 = "反应速率 $\\text{Fe} > \\text{Zn} > \\text{Mg}$，且所有金属盐溶液均呈无色透明状"
    return kc_spec(
        stem_zh=f"关于“{metal}”反应的现象、速率与化学方程式规范书写，下列完全正确的是：",
        stem_en=f"Identify the correct observation and chemical equation for '{metal}':",
        correct_zh=ans,
        correct_en="Fe gives pale-green Fe(II) + H2; Cu unreactive; rate Mg > Zn > Fe",
        distractors_zh=[
            wrong1,
            wrong2,
            wrong3,
        ],
        distractors_en=[
            "Fe gives yellow Fe(III) salt and Cu reacts rapidly with acid",
            "Active metals react with dilute acid to give oxide and H2",
            "Metal salt solutions stay colorless with Mg, Zn, and Fe",
        ],
        misc_codes=("jc_metal_fe_fe3_in_acid", "jc_metal_activity_cu_acid", "jc_eq_missing_cond_arrow"),
        explanation_zh="铁与稀盐酸、稀硫酸发生置换反应时永远只生成 $+2$ 价亚铁盐（$\\text{Fe}^{2+}$ 溶液呈浅绿色），绝不生成 $+3$ 价铁盐！铜（氢后）不与稀盐酸/稀硫酸反应。",
        explanation_en="Iron + dilute acid always forms pale-green Fe(II) salts, never Fe(III); Cu (after H) shows no reaction.",
        steps_zh=("记牢“铁置换出 $+2$ 价亚铁（浅绿色）”", "检查金属活动性顺序表中是否在 H 前", "核对方程式配平与 $\\uparrow$"),
    )


def _jc_u07_t04_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        case = rng.choice([
            ("洁净的铁钉浸入硫酸铜溶液中", "铁钉表面析出紫红色固体，铁钉质量增大，溶液质量减小", "铁钉质量减小，溶液质量增大", "$56$ 份质量 $\\text{Fe}$ 置换出 $64$ 份质量 $\\text{Cu}$，固体增重故溶液减重。"),
            ("洁净的铜丝浸入硝酸银溶液中", "铜丝表面析出银白色固体，铜丝质量增大，溶液质量减小", "铜丝质量减小，溶液质量增大", "$64$ 份质量 $\\text{Cu}$ 置换出 $216$ 份质量 $2\\text{Ag}$，固体增重故溶液减重。"),
        ])
        return kc_spec(
            stem_zh=f"将称量好质量的{case[0]}充分反应一段时间后取出洗净干燥再称量，金属固体与溶液质量的变化分别是：",
            stem_en=f"When {case[0]} react, how do metal solid mass and solution mass change?",
            correct_zh=case[1],
            correct_en=case[1],
            distractors_zh=[
                case[2],
                "金属固体与溶液的质量在置换反应前后都保持不变",
                "金属钠投入硫酸铜溶液中也能发生同样的固体置换增重",
            ],
            distractors_en=[
                case[2],
                "Both metal and solution masses remain unchanged",
                "Metallic Na gives the same solid displacement",
            ],
            misc_codes=("jc_metal_k_ca_na_salt_trap", "jc_metal_fe_fe3_in_acid", "jc_eq_stoich_ratio_coef_miss"),
            explanation_zh=f"由质量守恒比较反应前后金属相对质量：{case[3]}",
            explanation_en="Compare relative atomic masses of entering vs leaving metal in the balanced displacement equation.",
            steps_zh=("写出配平后的金属—盐置换方程式", "比较进入溶液的金属质量与析出金属质量", "金属增重则溶液必等量减重"),
        )
    pair = rng.choice([
        ("铁丝插入硫酸铜溶液中", "$\\text{Fe} + \\text{CuSO}_4 = \\text{FeSO}_4 + \\text{Cu}$；铁表面析出红色固体，溶液变浅绿色"),
        ("铜丝插入硝酸银溶液中", "$\\text{Cu} + 2\\text{AgNO}_3 = \\text{Cu(NO}_3)_2 + 2\\text{Ag}$；铜表面析银白固体，溶液变蓝色"),
    ])
    return kc_spec(
        stem_zh=f"金属与盐溶液置换需满足“前换后、盐可溶、除 $\\text{{K/Ca/Na}}$”。据此分析“{pair[0]}”的现象与方程式，完全正确的是：",
        stem_en=f"Predict the reaction and observation for '{pair[0]}' using metal-salt displacement rules:",
        correct_zh=pair[1],
        correct_en="Balanced metal-salt displacement (Fe to Fe2+) with color shift",
        distractors_zh=[
            "$2\\text{Na} + \\text{CuSO}_4 = \\text{Na}_2\\text{SO}_4 + \\text{Cu}$；金属钠投入硫酸铜溶液可直接析出紫红色铜",
            "$\\text{Cu} + \\text{FeCl}_2 = \\text{CuCl}_2 + \\text{Fe}$；铜丝插入氯化亚铁溶液中能迅速置换出金属铁",
            "$2\\text{Fe} + 3\\text{CuSO}_4 = \\text{Fe}_2(\\text{SO}_4)_3 + 3\\text{Cu}$；铁置换铜盐生成 $+3$ 价黄色铁盐溶液",
        ],
        distractors_en=[
            "Metallic Na displaces copper directly from aqueous CuSO4",
            "Metallic Cu displaces iron directly from aqueous FeCl2",
            "Iron forms yellow Fe2(SO4)3 instead of pale-green FeSO4",
        ],
        misc_codes=("jc_metal_k_ca_na_salt_trap", "jc_metal_fe_fe3_in_acid", "jc_metal_activity_cu_acid"),
        explanation_zh="K、Ca、Na 先与水剧烈反应生成碱和氢气，不置换盐中的金属；只有氢前或活动性更强的常见金属（前换后）能从可溶盐溶液置换出后面的金属，且铁仍是 $+2$ 价。",
        explanation_en="K/Ca/Na react with water first; common active metals displace less active ones from soluble salts (Fe -> Fe2+).",
        steps_zh=("验证三前提：活动性前换后、盐须可溶、除外 K/Ca/Na", "确认铁置换只生成 $+2$ 价浅绿色溶液", "核对固体析出颜色与溶液变色"),
    )


def _jc_u07_t07_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        clue = rng.choice(["滤液呈浅绿色（不含蓝色）", "向滤渣中滴加稀硫酸，有气泡产生"])
        if "浅绿色" in clue:
            ans = "滤渣中含 $\\text{Cu}$，滤液含 $\\text{ZnSO}_4$ 和 $\\text{FeSO}_4$"
            d1 = "滤渣中同时有 $\\text{Zn}、\\text{Fe}、\\text{Cu}$，滤液中含 $\\text{CuSO}_4$"
            d2 = "滤液中只含 $\\text{ZnSO}_4$，溶液中残留部分蓝色 $\\text{Cu}^{2+}$"
            d3 = "滤渣中只含 $\\text{Fe}$ 而不含 $\\text{Cu}$，因为铁更先被置换"
        else:
            ans = "滤渣中含 $\\text{Cu}、\\text{Fe}$ 且可能有剩余 $\\text{Zn}$，滤液只含 $\\text{ZnSO}_4$"
            d1 = "滤液中依然含有未反应完的 $\\text{CuSO}_4$，溶液显明显蓝色"
            d2 = "滤渣中只含未反应的 $\\text{Zn}$ 而无 $\\text{Cu}$，溶液含 $\\text{FeSO}_4$"
            d3 = "滤渣中只有铜单质，铜与稀硫酸反应冒出了大量气泡"
        return kc_spec(
            stem_zh=f"向含有 $\\text{{FeSO}}_4$ 和 $\\text{{CuSO}}_4$ 的混合溶液中加入一定量锌粉，充分反应后过滤。若“{clue}”，则滤渣与滤液的溶质成分最合理的是：",
            stem_en=f"Zn is added to mixed FeSO4 + CuSO4 solution. Given '{clue}', identify residue and filtrate:",
            correct_zh=ans,
            correct_en=ans,
            distractors_zh=[d1, d2, d3],
            distractors_en=[d1, d2, d3],
            misc_codes=("jc_metal_filtrate_order_err", "jc_metal_fe_fe3_in_acid", "jc_metal_activity_cu_acid"),
            explanation_zh="活动性 $\\text{Zn} > \\text{Fe} > \\text{Cu}$：$\\text{Zn}$ 先置换 $\\text{Cu}^{2+}$，再置换 $\\text{Fe}^{2+}$。滤液浅绿色说明 $\\text{Cu}^{2+}$ 已耗尽而 $\\text{Fe}^{2+}$ 仍有剩余；滤渣加酸冒泡说明含 $\\text{Fe}$（甚至过量 $\\text{Zn}$），$\\text{Cu}^{2+}$ 已被完全置换。",
            explanation_en="Zn reduces Cu2+ before Fe2+; pale-green filtrate means Cu2+ is gone while Fe2+ remains; bubbling residue means Fe (or excess Zn) is present.",
            steps_zh=("确定优先置换顺序：先 $\\text{Cu}^{2+}$ 后 $\\text{Fe}^{2+}$", "根据滤液颜色或滤渣加酸现象锁定反应阶段", "验证滤渣中较活泼金属不与滤液中较不活泼离子共存"),
        )
    clue = rng.choice([
        "向滤渣中滴加稀盐酸，有气泡产生",
        "滤液呈蓝色",
    ])
    if "气泡" in clue:
        ans = "滤渣中一定有 $\\text{Ag}、\\text{Cu}、\\text{Zn}$，滤液溶质只有 $\\text{Zn(NO}_3)_2$"
        d1 = "滤渣中只有剩余的 $\\text{Zn}$ 而无 $\\text{Ag}$ 和 $\\text{Cu}$，滤液中仍大量含有 $\\text{Cu(NO}_3)_2$"
        d2 = "滤渣中一定有 $\\text{Ag}$ 和 $\\text{Cu}$ 但不可能含 $\\text{Zn}$，滤液显明显蓝色"
        d3 = "滤液仍呈浅蓝色且含 $\\text{AgNO}_3$ 与 $\\text{Cu(NO}_3)_2$，固体全部转化为单质银"
    else:
        ans = "滤渣中必有 $\\text{Ag}$、可能含 $\\text{Cu}$，滤液含 $\\text{Zn(NO}_3)_2$ 和 $\\text{Cu(NO}_3)_2$"
        d1 = "滤渣中同时含有剩余单质 $\\text{Zn}$、$\\text{Cu}$ 与 $\\text{Ag}$，且向滤渣加酸立刻大量冒泡"
        d2 = "滤液中不含 $\\text{AgNO}_3$，且加入的锌粉已全部反应并产生无色硝酸锌溶液"
        d3 = "滤渣中只有红色固体 $\\text{Cu}$ 而不含银单质，说明锌优先置换了溶液中的铜离子"
    return kc_spec(
        stem_zh=f"将一定量锌粉（$\\text{{Zn}}$）加入到 $\\text{{Cu(NO}}_3)_2$ 和 $\\text{{AgNO}}_3$ 的混合溶液中，充分反应后过滤。若观察到“{clue}”，按五区间规律推断滤渣与滤液成分正确的是：",
        stem_en=f"Zn powder is added to mixed $\\text{{Cu(NO}}_3)_2 + \\text{{AgNO}}_3$ solution. Given '{clue}', deduce residue and filtrate:",
        correct_zh=ans,
        correct_en="Follows 5-zone sequential rule",
        distractors_zh=[d1, d2, d3],
        distractors_en=[
            "Residue has only Zn while Ag+ and Cu2+ remain in solution",
            "Residue has Ag and Cu without Zn in a blue filtrate",
            "Pale-blue filtrate retains AgNO3 alongside excess Zn residue",
        ],
        misc_codes=("jc_metal_filtrate_order_err", "jc_metal_fe_fe3_in_acid", "jc_metal_activity_cu_acid"),
        explanation_zh="最远先反应：$\\text{Zn}$ 先置换活动性最弱的 $\\text{Ag}^+$，再置换 $\\text{Cu}^{2+}$。滤渣加盐酸有气泡说明 $\\text{Zn}$ 有剩余（$\\text{Ag}, \\text{Cu}$ 已被全部置换）；滤液蓝色说明 $\\text{Cu}^{2+}$ 未耗尽故 $\\text{Zn}$ 已全反应。",
        explanation_en="Farthest pair reacts first (Zn + Ag+ before Zn + Cu2+); bubbling residue proves excess Zn (Ag+ and Cu2+ depleted); blue filtrate means Cu2+ remains (zero Zn in residue).",
        steps_zh=("排活动性顺序确定优先置换 $\\text{Ag}^+$ 再置换 $\\text{Cu}^{2+}$", "根据附加实验现象锁定五区间位置", "核对滤渣绝不与未反应完的更弱金属离子共存"),
    )


def _jc_u07_t08_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        scale = rng.choice([1, 2])
        m_pig = 175 * scale
        m_fe = 168 * scale
        m_ore = 300 * scale
        return kc_spec(
            stem_zh=f"某炼铁厂要冶炼出 ${m_pig}\\text{{ t}}$ 含铁 $96\\%$ 的生铁，若使用含 $\\text{{Fe}}_2\\text{{O}}_3$ 质量分数为 $80\\%$ 的赤铁矿石（$M_r(\\text{{Fe}}_2\\text{{O}}_3)=160,\\ M_r(\\text{{Fe}})=56$），理论上至少需要该赤铁矿石的质量为：",
            stem_en=f"To produce ${m_pig}\\text{{ t}}$ pig iron (96% Fe) from 80% Fe2O3 hematite ore, how many tons of ore are required?",
            correct_zh=f"${m_ore}\\text{{ t}}$",
            correct_en=f"${m_ore}\\text{{ t}}$",
            distractors_zh=[
                f"${int(round(m_fe * 160 / 112))}\\text{{ t}}$",
                f"${int(round(m_ore * 0.64))}\\text{{ t}}$",
                f"${int(round(m_pig * 160 / 112))}\\text{{ t}}$",
            ],
            distractors_en=[
                f"${int(round(m_fe * 160 / 112))}\\text{{ t}}$",
                f"${int(round(m_ore * 0.64))}\\text{{ t}}$",
                f"${int(round(m_pig * 160 / 112))}\\text{{ t}}$",
            ],
            misc_codes=("jc_eq_stoich_impurity_raw", "jc_eq_stoich_ratio_coef_miss", "jc_alloy_pure_metal_prop"),
            explanation_zh=f"先算生铁中纯铁质量 $= {m_pig}\\times 96\\% = {m_fe}\\text{{ t}}$；由 $160:112 = m(\\text{{Fe}}_2\\text{{O}}_3):{m_fe}$ 得纯 $\\text{{Fe}}_2\\text{{O}}_3 = {int(m_ore*0.8)}\\text{{ t}}$；最后除以矿石纯度 $80\\%$ 得 ${m_ore}\\text{{ t}}$。",
            explanation_en=f"Pure Fe = {m_pig}*0.96 = {m_fe} t -> pure Fe2O3 = {int(m_ore*0.8)} t -> ore = {int(m_ore*0.8)}/0.8 = {m_ore} t.",
            steps_zh=(f"生铁质量 $\\times 96\\%$ 得纯铁 {m_fe} t", "由 $160:112$ 求纯净 $\\text{Fe}_2\\text{O}_3$ 质量", f"除以矿石纯度 $80\\%$ 得 {m_ore} t"),
        )
    scale = rng.choice([1, 2])
    m_ore = 300 * scale
    m_fe = 168 * scale
    m_pig = 175 * scale
    return kc_spec(
        stem_zh=f"工业高炉炼铁原料含赤铁矿、焦炭与石灰石（主反应 $\\text{{Fe}}_2\\text{{O}}_3 + 3\\text{{CO}} \\xrightarrow{{\\text{{高温}}}} 2\\text{{Fe}} + 3\\text{{CO}}_2$，$M_r(\\text{{Fe}}_2\\text{{O}}_3)=160, M_r(\\text{{Fe}})=56$）。现有 ${m_ore}\\text{{ t}}$ 含 $\\text{{Fe}}_2\\text{{O}}_3$ 质量分数为 $80\\%$ 的赤铁矿石，理论上可炼出含铁 $96\\%$ 的生铁质量为：",
        stem_en=f"Smelting ${m_ore}\\text{{ t}}$ hematite ore (80% Fe2O3) yields how many tons of pig iron containing 96% Fe?",
        correct_zh=f"${m_pig}\\text{{ t}}$",
        correct_en=f"${m_pig}\\text{{ t}}$",
        distractors_zh=[
            f"${m_fe}\\text{{ t}}$",
            f"${int(round(m_fe * 0.96))}\\text{{ t}}$",
            f"${int(round(m_ore * 112 / 160 / 0.96))}\\text{{ t}}$",
        ],
        distractors_en=[
            f"${m_fe}\\text{{ t}}$",
            f"${int(round(m_fe * 0.96))}\\text{{ t}}$",
            "Forgot ore purity 80%",
        ],
        misc_codes=("jc_eq_stoich_impurity_raw", "jc_eq_stoich_ratio_coef_miss", "jc_alloy_pure_metal_prop"),
        explanation_zh=f"双向纯度换算：原料先乘纯度得纯净 $\\text{{Fe}}_2\\text{{O}}_3 = {m_ore}\\times 80\\% = {int(m_ore*0.8)}\\text{{ t}}$，由 $160:112$ 得纯铁 ${m_fe}\\text{{ t}}$；再由生铁含铁 $96\\%$ 反推含杂生铁 $= {m_fe}\\div 96\\% = {m_pig}\\text{{ t}}$。",
        explanation_en=f"Multiply ore by 80% for pure Fe2O3 ({int(m_ore*0.8)} t -> {m_fe} t Fe), then divide by 96% for pig iron ({m_pig} t).",
        steps_zh=("矿石质量 $\\times 80\\%$ 得纯净 $\\text{Fe}_2\\text{O}_3$", f"比例 $160:112$ 求得纯铁 ${m_fe}\\text{{ t}}$", f"纯铁质量 $\\div 96\\%$ 得生铁 ${m_pig}\\text{{ t}}$"),
    )


def _jc_u08_t04_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        target = rng.choice(["从混有少量 $\\text{NaCl}$ 的 $\\text{KNO}_3$ 溶液中提纯 $\\text{KNO}_3$", "从混有少量 $\\text{KNO}_3$ 的 $\\text{NaCl}$ 溶液中提纯 $\\text{NaCl}$"])
        is_kno3 = "提纯 $\\text{KNO}_3$" in target
        ans = (
            "降温结晶，因为 $\\text{KNO}_3$ 溶解度受温度变化影响很大"
            if is_kno3
            else "蒸发结晶，因为 $\\text{NaCl}$ 的溶解度受温度变化影响很小"
        )
        wrong = (
            "蒸发结晶，因为 $\\text{KNO}_3$ 溶解度随温度变化很小"
            if is_kno3
            else "降温结晶，因为 $\\text{NaCl}$ 溶解度随温度升高急剧增大"
        )
        return kc_spec(
            stem_zh=f"已知 $\\text{{KNO}}_3$ 的溶解度随温度升高急剧增大，而 $\\text{{NaCl}}$ 溶解度随温度变化很小。若实验目标为“{target}”，最适宜的结晶方法是：",
            stem_en=f"KNO3 solubility rises steeply with temperature while NaCl stays flat. Which crystallization method fits '{target}'?",
            correct_zh=ans,
            correct_en=ans,
            distractors_zh=[
                wrong,
                "两种物质混合后只能通过直接过滤分离溶液中的溶质",
                "加入大量蒸馏水稀释后立即析出目标纯净晶体",
            ],
            distractors_en=[
                wrong,
                "Direct filtration separates dissolved salts",
                "Diluting with water precipitates pure crystals",
            ],
            misc_codes=("jc_sol_curve_no_mass_compare", "jc_solubility_per_100g_solution", "jc_caoh2_cooling_precipitate"),
            explanation_zh="陡升型曲线（如 $\\text{KNO}_3$）降温时大量析出，用降温结晶；平缓型曲线（如 $\\text{NaCl}$）用蒸发结晶。",
            explanation_en="Steep curve (KNO3) uses cooling crystallization; flat curve (NaCl) uses evaporative crystallization.",
            steps_zh=("观察目标物质溶解度曲线随温度变化斜率", "陡升选降温结晶，平缓选蒸发结晶", f"确认：{ans}"),
        )
    # Comparing mass fraction at t1 when S_A(t1) = S_B(t1) vs cooling unsaturated vs Ca(OH)2
    mode = rng.choice(["溶解度随温度升高而增大（$S_\\text{甲} > S_\\text{乙}$）", "熟石灰 $\\text{Ca(OH)}_2$ 饱和溶液"])
    if "甲" in mode:
        ans = "同一温度交点处，甲、乙两物质饱和溶液的溶质质量分数相等；降温时需已知原饱和溶液质量才能比析出晶体多少"
        d1 = "不用说明是否饱和，只要在同一温度交点，甲乙溶液的质量分数就相等"
        d2 = "升高温度，所有常见固体与气体物质在水中的溶解度都会增大"
        d3 = "降温析出晶体质量只看溶解度差值，与原本是否饱和及溶液质量无关"
    else:
        ans = "熟石灰（氢氧化钙）的溶解度随温度升高而减小，因此降温时其饱和溶液会变成不饱和溶液且无晶体析出"
        d1 = "熟石灰饱和溶液降温后溶解度减小，会大量析出白色晶体"
        d2 = "升温时熟石灰饱和溶液的溶质质量分数会增大"
        d3 = "同一温度下，饱和溶液的质量分数与不饱和溶液质量分数无法区分"
    return kc_spec(
        stem_zh=f"在溶液溶解度曲线读图分析中，针对“{mode}”的饱和状态与质量分数判断完全正确的是：",
        stem_en=f"In reading solubility curves for '{mode}', which statement about saturation and mass fraction holds?",
        correct_zh=ans,
        correct_en="Accurate solubility curve interpretation",
        distractors_zh=[d1, d2, d3],
        distractors_en=[
            "Equal mass fraction without specifying saturation",
            "Ca(OH)2 precipitates on cooling",
            "Temperature has no opposite-trend exceptions",
        ],
        misc_codes=("jc_sol_curve_no_mass_compare", "jc_solubility_per_100g_solution", "jc_caoh2_cooling_precipitate"),
        explanation_zh="三大考点：①交点处只保证饱和溶液的 $w\\%$ 相等；②比较析出晶体多少必须知道原饱和溶液质量；③$\\text{Ca(OH)}_2$（及气体）溶解度随温度升高而减小，故熟石灰降温不析出、升温才变浑浊。",
        explanation_en="Intersection equality holds only for saturated solutions; crystal mass needs solution mass; Ca(OH)2 is more soluble when cold.",
        steps_zh=("查“是否限定饱和状态与等质量溶液”", "牢记熟石灰 $\\text{Ca(OH)}_2$ 升温变浑浊、降温不析出", "由曲线斜率判升降温后状态迁移"),
    )


def _jc_u08_t05_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        w_pct, s_ans = rng.choice([(20, 25), (37.5, 60), (50, 100)])
        return kc_spec(
            stem_zh=f"某温度 $t^\\circ\\text{{C}}$ 时，固体物质 $\\text{{N}}$ 的饱和溶液溶质质量分数测得为 ${w_pct}\\%$。由此反推该温度下物质 $\\text{{N}}$ 在水中的溶解度 $S$ 为：",
            stem_en=f"At $t^\\circ\\text{{C}}$, a saturated solution of N has mass fraction {w_pct}%. Find its solubility $S$ per 100 g water:",
            correct_zh=f"${s_ans}\\text{{ g}}$",
            correct_en=f"${s_ans}\\text{{ g}}$",
            distractors_zh=[
                f"${w_pct}\\text{{ g}}$",
                f"${w_pct / 2:g}\\text{{ g}}$",
                f"${round(w_pct * 100 / (100 + w_pct), 1):g}\\text{{ g}}$",
            ],
            distractors_en=[
                f"${w_pct}\\text{{ g}}$",
                f"${w_pct / 2:g}\\text{{ g}}$",
                f"${round(w_pct * 100 / (100 + w_pct), 1):g}\\text{{ g}}$",
            ],
            misc_codes=("jc_solubility_per_100g_solution", "jc_sat_vs_concentrated_mix", "jc_dilute_solvent_not_solution"),
            explanation_zh=f"由 $w_\\text{{饱}} = \\frac{{S}}{{100 + S}} = {w_pct}\\%$，在 $100\\text{{ g}}$ 饱和溶液中含溶质 ${w_pct}\\text{{ g}}$、水 ${100 - w_pct:g}\\text{{ g}}$，故 $100\\text{{ g}}$ 水中最多溶 $S = \\frac{{{w_pct}}}{{{100 - w_pct:g}}}\\times 100 = {s_ans}\\text{{ g}}$。",
            explanation_en=f"In 100 g saturated solution, solute = {w_pct} g and water = {100 - w_pct:g} g, so $S = 100 \\times {w_pct}/{100 - w_pct:g} = {s_ans}$ g.",
            steps_zh=(f"取 $100\\text{{ g}}$ 饱和溶液，算溶质 ${w_pct}\\text{{ g}}$、水 ${100 - w_pct:g}\\text{{ g}}$", "按比例换算为 $100\\text{ g}$ 溶剂（水）", f"解得 $S = {s_ans}\\text{{ g}}$"),
        )
    s = rng.choice([25, 60, 150])
    # w = S / (100 + S)
    frac = Fraction(s, 100 + s)
    pct_val = f"{float(frac) * 100:g}"
    pct = f"{pct_val}%"
    return kc_spec(
        stem_zh=f"在 $t^\\circ\\text{{C}}$ 时，某固体物质 $\\text{{M}}$ 在水中的溶解度为 $S = {s}\\text{{ g}}$（即 $100\\text{{ g}}$ 水中最多溶 ${s}\\text{{ g}}$）。该温度下 $\\text{{M}}$ 的饱和溶液最大溶质质量分数为：",
        stem_en=f"At $t^\\circ\\text{{C}}$, substance M has solubility $S={s}\\text{{ g}}$ per 100 g water. Find its saturated mass fraction:",
        correct_zh=f"${pct_val}\\%$",
        correct_en=f"${pct_val}\\%$",
        distractors_zh=[
            f"${s}\\%$",
            f"${s / 2:g}\\%$",
            f"${round(100 / (100 + s) * 100, 1):g}\\%$",
        ],
        distractors_en=[
            f"${s}\\%$",
            f"${s / 2:g}\\%$",
            f"${round(100 / (100 + s) * 100, 1):g}\\%$",
        ],
        misc_codes=("jc_solubility_per_100g_solution", "jc_sat_vs_concentrated_mix", "jc_dilute_solvent_not_solution"),
        explanation_zh=f"溶解度 $S={s}\\text{{ g}}$ 的基准是 $100\\text{{ g}}$ 溶剂（水），故饱和溶液总质量为 $100 + {s} = {100+s}\\text{{ g}}$，最大质量分数 $w = \\frac{{{s}}}{{100+{s}}}\\times 100\\% = {pct}$。",
        explanation_en=f"Solubility {s} g is per 100 g water, so solution mass is {100+s} g and $w = {s}/{100+s} = {pct}$.",
        steps_zh=("牢记溶解度分母是 $100\\text{ g}$ 水，质量分数分母是“溶液质量 $100+S$”", f"代入公式 $w_\\text{{饱}} = \\frac{{{s}}}{{100+{s}}}\\times 100\\%$", f"算出 ${pct}$"),
    )


def _jc_u08_t06_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        m_dil, w_dil = rng.choice([(100, 19.6), (200, 9.8)])
        m_conc = int(round(m_dil * w_dil / 98))
        return kc_spec(
            stem_zh=f"用质量分数为 $98\\%$ 的浓硫酸稀释配制 ${m_dil}\\text{{ g}}$ 质量分数为 ${w_dil}\\%$ 的稀硫酸时，正确所需浓硫酸质量、稀释操作顺序，以及若量取浓硫酸时**仰视读数**对最终浓度的影响依次是：",
            stem_en=f"Diluting 98% H2SO4 to {m_dil} g of {w_dil}% solution: find conc. H2SO4 mass, mixing order, and effect of looking up when measuring conc. H2SO4:",
            correct_zh=f"需浓硫酸 ${m_conc}\\text{{ g}}$；将浓硫酸沿杯壁缓慢倒入水中；仰视使实际浓硫酸偏多、浓度偏大",
            correct_en=f"{m_conc} g conc. H2SO4; pour acid into water; looking up yields excess acid",
            distractors_zh=[
                f"需浓硫酸 ${m_conc}\\text{{ g}}$；将水倒入浓硫酸中；仰视使浓度偏小",
                f"需浓硫酸 ${m_dil - m_conc}\\text{{ g}}$；将浓硫酸倒入水中；仰视使浓度偏小",
                f"需浓硫酸 ${m_conc}\\text{{ g}}$；将浓硫酸倒入水中；仰视使浓度偏小",
            ],
            distractors_en=[
                "Pour water into acid; looking up lowers concentration",
                "Wrong acid mass; looking up lowers concentration",
                "Looking up yields less acid",
            ],
            misc_codes=("jc_conc_h2so4_dilute_order", "jc_prep_solution_error_dir", "jc_cylinder_read_inverted"),
            explanation_zh=f"由稀释前后溶质质量守恒 $m_\\text{{浓}}\\times 98\\% = {m_dil}\\times {w_dil}\\%$ 得 $m_\\text{{浓}} = {m_conc}\\text{{ g}}$；稀释浓硫酸必须“酸入水、沿杯壁、不断搅”；量取浓硫酸时仰视读数导致实际倒出浓硫酸偏多，最终溶液浓度偏大。",
            explanation_en=f"Conservation gives {m_conc} g conc. H2SO4; always pour acid into water; looking up over-dispenses acid.",
            steps_zh=(f"溶质守恒求浓硫酸质量 $= {m_conc}\\text{{ g}}$", "记住“酸入水”防液滴飞溅", "仰视量取浓硫酸导致实际溶质偏多、浓度偏大"),
        )
    err = rng.choice([
        ("称量氯化钠固体时“左码右物”（且使用了游码）", "导致实际称取溶质质量偏小，配出溶液溶质质量分数偏小"),
        ("用量筒量取蒸馏水时“俯视读数”", "导致实际倒入水的体积偏小，配出溶液溶质质量分数偏大"),
        ("将配好的溶液装入试剂瓶时不慎洒出一半", "溶液具有均一稳定性，溶质质量分数不变"),
    ])
    return kc_spec(
        stem_zh=f"用氯化钠固体配制 $50\\text{{ g}}$ 质量分数为 $6\\%$ 的氯化钠溶液时，若出现操作失误“{err[0]}”（其余操作均规范），对所配溶液溶质质量分数 $w\\%$ 的影响是：",
        stem_en=f"When preparing 50 g of 6% NaCl solution, what happens to concentration if '{err[0]}' occurs?",
        correct_zh=err[1],
        correct_en="Bias determined by tracking m_solute and m_solvent changes",
        distractors_zh=[
            "使溶质质量分数向相反方向偏离" if "不变" not in err[1] else "洒出一半溶质损失故质量分数偏小",
            "称量游码时左码右物使溶质质量反而偏大" if "左码" in err[0] else "所有量筒俯视都会导致所配溶液变稀",
            "只要用干燥玻璃棒搅拌就能彻底消除该误差",
        ],
        distractors_en=[
            "Opposite concentration bias",
            "Inverted balance / cylinder rule",
            "Stirring fixes concentration error",
        ],
        misc_codes=("jc_prep_solution_error_dir", "jc_cylinder_read_inverted", "jc_balance_left_right_swap"),
        explanation_zh="分析配制误差通用法：$w = \\frac{m_\\text{质}}{m_\\text{质}+m_\\text{水}}$。左码右物（用游码）$m_\\text{实} = m_\\text{码} - m_\\text{游}$ 使溶质偏小；量水俯视使水偏小故 $w$ 偏大；装瓶洒液不改变均一溶液的浓度。",
        explanation_en="Track $w = m_\\text{solute}/(m_\\text{solute}+m_\\text{water})$: swapped pans reduce solute; downward cylinder read reduces water; spilling final solution leaves concentration unchanged.",
        steps_zh=("判断操作是改变了 $m_\\text{质}$ 还是 $m_\\text{水}$", "记住：左码右物读数变小；量水俯视实际倒水偏少；装瓶洒出浓度不变", f"判定：{err[1]}"),
    )


def _jc_u08_t08_s1(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        # 120 g of 10% (12 g solute, 108 g water), S = 25 g -> max solute = 108 * 0.25 = 27 g -> add 15 g
        # or 200 g of 10% (20 g solute, 180 g water), S = 25 g -> max solute = 180 * 0.25 = 45 g -> add 25 g
        m_sol, add_g = rng.choice([(120, 15), (200, 25)])
        return kc_spec(
            stem_zh=f"在某温度下，物质 $\\text{{Y}}$ 的溶解度为 $S = 25\\text{{ g}}$。现有 ${m_sol}\\text{{ g}}$ 质量分数为 $10\\%$ 的 $\\text{{Y}}$ 不饱和溶液，保持温度不变使其恰好达到饱和状态，至少需要再加入 $\\text{{Y}}$ 溶质的质量为：",
            stem_en=f"At solubility $S=25\\text{{ g}}$, how much solute Y must be added to ${m_sol}\\text{{ g}}$ of 10% solution to saturate it isothermally?",
            correct_zh=f"${add_g}\\text{{ g}}$",
            correct_en=f"${add_g}\\text{{ g}}$",
            distractors_zh=[
                f"${add_g + 10}\\text{{ g}}$",
                f"${add_g + 20}\\text{{ g}}$",
                f"${add_g - 5}\\text{{ g}}$",
            ],
            distractors_en=[
                f"${add_g + 10}\\text{{ g}}$",
                f"${add_g + 20}\\text{{ g}}$",
                f"${add_g - 5}\\text{{ g}}$",
            ],
            misc_codes=("jc_sol_curve_no_mass_compare", "jc_solubility_per_100g_solution", "jc_dilute_solvent_not_solution"),
            explanation_zh=f"原溶液中溶质 $= {m_sol}\\times 10\\% = {m_sol//10}\\text{{ g}}$，溶剂水 $= {m_sol*9//10}\\text{{ g}}$。在 $S=25\\text{{ g}}$ 时，${m_sol*9//10}\\text{{ g}}$ 水最多溶 ${m_sol*9//40}\\text{{ g}}$，故需再加溶质 ${m_sol*9//40} - {m_sol//10} = {add_g}\\text{{ g}}$。",
            explanation_en=f"Water mass is {m_sol*9//10} g, holding up to {m_sol*9//40} g solute at S=25 g; add {m_sol*9//40} - {m_sol//10} = {add_g} g.",
            steps_zh=(f"求出原溶液中溶剂水 ${m_sol*9//10}\\text{{ g}}$ 与原有溶质 ${m_sol//10}\\text{{ g}}$", "由溶解度 $25:100$ 算出该水量饱和总溶质", f"作差得需加溶质 ${add_g}\\text{{ g}}$"),
        )
    # S1 = 100 (t1), S2 = 40 (t2), m_sat_sol = 200 g -> m_crystal = 200 * (100 - 40)/(100 + 100) = 60 g
    # or S1 = 60, S2 = 20, m_sat_sol = 320 g -> m_crystal = 320 * 40 / 160 = 80 g
    s1, s2, m_sol, ans_g = rng.choice([(100, 40, 200, 60), (60, 20, 320, 80)])
    wrong_no_100 = int(round(m_sol * (s1 - s2) / 100))
    return kc_spec(
        stem_zh=f"已知某物质 $\\text{{X}}$ 在 $t_1^\\circ\\text{{C}}$ 时溶解度 $S_1 = {s1}\\text{{ g}}$，在 $t_2^\\circ\\text{{C}}$ 时溶解度 $S_2 = {s2}\\text{{ g}}$。将 ${m_sol}\\text{{ g}}$ $t_1^\\circ\\text{{C}}$ 时的 $\\text{{X}}$ **饱和溶液**降温至 $t_2^\\circ\\text{{C}}$，析出晶体的质量为（不含结晶水）：",
        stem_en=f"Solubility of X is $S_1={s1}\\text{{ g}}$ at $t_1$ and $S_2={s2}\\text{{ g}}$ at $t_2$. Cooling ${m_sol}\\text{{ g}}$ of saturated solution from $t_1$ to $t_2$ precipitates how many grams?",
        correct_zh=f"${ans_g}\\text{{ g}}$",
        correct_en=f"${ans_g}\\text{{ g}}$",
        distractors_zh=[
            f"${wrong_no_100}\\text{{ g}}$",
            f"${ans_g + 40}\\text{{ g}}$",
            f"${ans_g + 20}\\text{{ g}}$",
        ],
        distractors_en=[
            f"${wrong_no_100}\\text{{ g}}$",
            f"${ans_g + 40}\\text{{ g}}$",
            f"${ans_g + 20}\\text{{ g}}$",
        ],
        misc_codes=("jc_sol_curve_no_mass_compare", "jc_solubility_per_100g_solution", "jc_dilute_solvent_not_solution"),
        explanation_zh=f"每 $(100 + S_1)\\text{{ g}}$ 饱和溶液中含水 $100\\text{{ g}}$，降温析出 $(S_1 - S_2)\\text{{ g}}$。因此 $m_\\text{{析}} = m_\\text{{液}}\\cdot\\frac{{S_1-S_2}}{{100+S_1}} = {m_sol}\\times\\frac{{{s1}-{s2}}}{{100+{s1}}} = {ans_g}\\text{{ g}}$。",
        explanation_en=f"$m_\\text{{precip}} = m_\\text{{sol}} \\cdot \\frac{{S_1 - S_2}}{{100 + S_1}} = {m_sol} \\cdot \\frac{{{s1}-{s2}}}{{100+{s1}}} = {ans_g}$ g.",
        steps_zh=(f"分母是“饱和溶液总质量 $100 + S_1 = {100 + s1}\\text{{ g}}$”，非 $100\\text{{ g}}$", f"代入 $m_\\text{{析}} = {m_sol}\\times\\frac{{{s1-s2}}}{{{100+s1}}}$", f"解得 ${ans_g}\\text{{ g}}$"),
    )


def _jc_u09_t03_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        acid = rng.choice(["稀硫酸", "稀盐酸"])
        eq = "$\\text{CuO} + \\text{H}_2\\text{SO}_4 = \\text{CuSO}_4 + \\text{H}_2\\text{O}$" if acid == "稀硫酸" else "$\\text{CuO} + 2\\text{HCl} = \\text{CuCl}_2 + \\text{H}_2\\text{O}$"
        return kc_spec(
            stem_zh=f"将黑色氧化铜（$\\text{{CuO}}$）粉末加入足量{acid}中微热搅拌，观察到的实验现象及反应方程式分别是：",
            stem_en=f"Black CuO powder reacts with excess {acid}. Identify the observation and balanced equation:",
            correct_zh=f"{eq}；黑色固体逐渐溶解，溶液变为蓝色",
            correct_en=f"{eq}; black solid dissolves and solution turns blue",
            distractors_zh=[
                f"{eq}；黑色固体溶解并产生大量氢气气泡，溶液呈浅绿色",
                "$\\text{CuO} + \\text{H}_2\\text{SO}_4 = \\text{CuSO}_4 + \\text{H}_2\\uparrow$；有蓝色沉淀生成",
                "氧化铜不与任何稀酸发生反应，黑色粉末沉在管底不变",
            ],
            distractors_en=[
                "Generates H2 bubbles and pale-green solution",
                "Produces H2 gas and blue precipitate",
                "CuO does not react with dilute acid",
            ],
            misc_codes=("jc_sol_uniform_colorless_err", "jc_eq_atom_unbalanced", "jc_metal_activity_cu_acid"),
            explanation_zh="金属氧化物与酸发生复分解反应生成盐和水（不产氢气），$\\text{Cu}^{2+}$ 水溶液呈蓝色，故黑色粉末溶解、溶液变蓝。",
            explanation_en="Metal oxide + acid -> salt + water (no H2 gas); Cu2+ aqueous solution is blue.",
            steps_zh=("判断金属氧化物 + 酸生成盐和水（无气体）", "写出正确配平化学方程式", "记住 $\\text{Cu}^{2+}$ 溶液呈蓝色"),
        )
    rxn = rng.choice([
        ("用稀盐酸除铁锈（$\\text{Fe}_2\\text{O}_3$）", "$\\text{Fe}_2\\text{O}_3 + 6\\text{HCl} = 2\\text{FeCl}_3 + 3\\text{H}_2\\text{O}$，溶液变黄"),
        ("用稀硫酸除铁锈（$\\text{Fe}_2\\text{O}_3$）", "$\\text{Fe}_2\\text{O}_3 + 3\\text{H}_2\\text{SO}_4 = \\text{Fe}_2(\\text{SO}_4)_3 + 3\\text{H}_2\\text{O}$，溶液变黄"),
    ])
    return kc_spec(
        stem_zh=f"稀酸与金属氧化物反应时，金属元素化合价保持不变。据此判断“{rxn[0]}”的方程式及正确实验现象是：",
        stem_en=f"Metal oxides keep the metal's oxidation state when reacting with dilute acid. Choose the equation and observation for '{rxn[0]}':",
        correct_zh=rxn[1],
        correct_en="Forms yellow Fe(III) salt + water with Fe valence unchanged at +3",
        distractors_zh=[
            "$\\text{Fe}_2\\text{O}_3 + 6\\text{HCl} = 2\\text{FeCl}_2 + 3\\text{H}_2\\text{O}$，溶液变浅绿色",
            "$\\text{Fe}_2\\text{O}_3 + 3\\text{H}_2\\text{SO}_4 = \\text{Fe}_2(\\text{SO}_4)_3 + 3\\text{H}_2\\uparrow$，有大量气泡",
            "$\\text{Fe}_2\\text{O}_3 + 2\\text{HCl} = 2\\text{FeCl}_2 + \\text{H}_2\\text{O}$，溶液仍保持无色透明",
        ],
        distractors_en=[
            "Forms pale-green Fe(II) salt",
            "Produces H2 gas bubbles",
            "Solution remains colorless",
        ],
        misc_codes=("jc_metal_fe_fe3_in_acid", "jc_sol_uniform_colorless_err", "jc_eq_atom_unbalanced"),
        explanation_zh="铁锈主要成分是 $+3$ 价 $\\text{Fe}_2\\text{O}_3$，与酸发生复分解反应化合价不变，生成 $+3$ 价铁盐（$\\text{Fe}^{3+}$ 溶液呈黄色）和水；若除锈时间过长内部单质铁继续反应才冒泡。",
        explanation_en="Rust (Fe2O3, +3) forms yellow Fe(III) salt and water with no H2 gas.",
        steps_zh=("确定铁锈 $\\text{Fe}_2\\text{O}_3$ 中铁为 $+3$ 价", "金属氧化物 + 酸 → 盐 + 水（价态不变）", "记住 $\\text{Fe}^{3+}$ 水溶液为黄色、$\\text{Fe}^{2+}$ 为浅绿色"),
    )


def _jc_u09_t04_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        rxn = rng.choice([
            ("向澄清石灰水中通入少量二氧化碳", "$\\text{Ca(OH)}_2 + \\text{CO}_2 = \\text{CaCO}_3\\downarrow + \\text{H}_2\\text{O}$", "$\\text{Ca(OH)}_2 + \\text{CO}_2 = \\text{CaCO}_3\\downarrow + \\text{H}_2\\text{O}$"),
            ("向澄清石灰水中加入碳酸钠溶液", "$\\text{Ca(OH)}_2 + \\text{Na}_2\\text{CO}_3 = \\text{CaCO}_3\\downarrow + 2\\text{NaOH}$", "$\\text{Ca(OH)}_2 + \\text{Na}_2\\text{CO}_3 = \\text{CaCO}_3\\downarrow + 2\\text{NaOH}$"),
        ])
        return kc_spec(
            stem_zh=f"利用氢氧化钙溶液的碱通性完成实验“{rxn[0]}”，规范的化学方程式及对应现象是：",
            stem_en=f"Write the balanced equation and observation for '{rxn[0]}':",
            correct_zh=rxn[1],
            correct_en=rxn[2],
            distractors_zh=[
                "$\\text{CaOH}_2 + \\text{CO}_2 = \\text{CaCO}_3 + \\text{H}_2\\text{O}$",
                "$\\text{Ca(OH)}_2 + \\text{Na}_2\\text{CO}_3 = \\text{CaCO}_3\\downarrow + \\text{NaOH}$",
                "氧化钙与澄清石灰水中的水反应会放出大量冷气使烧杯结冰",
            ],
            distractors_en=[
                "Wrong formula CaOH2 and missing arrow",
                "Unbalanced NaOH coefficient",
                "CaO reaction is strongly endothermic",
            ],
            misc_codes=("jc_eq_missing_cond_arrow", "jc_eq_atom_unbalanced", "jc_formula_subscript_mix"),
            explanation_zh="书写 $\\text{Ca(OH)}_2$ 须注意氢氧根加括号；反应生成不溶 $\\text{CaCO}_3$ 需标 $\\downarrow$ 并检查各原子守恒。",
            explanation_en="Write Ca(OH)2 with parentheses, mark CaCO3↓, and balance NaOH coefficient as 2.",
            steps_zh=("核对 $\\text{Ca(OH)}_2$ 与 $\\text{Na}_2\\text{CO}_3$ 脚标", "配平所有原子个数", "补充沉淀符号 $\\downarrow$"),
        )
    rxn = rng.choice([
        ("氢氧化钠溶液吸收二氧化碳（或变质）", "$2\\text{NaOH} + \\text{CO}_2 = \\text{Na}_2\\text{CO}_3 + \\text{H}_2\\text{O}$"),
        ("氢氧化钠溶液与硫酸铜溶液混合", "$2\\text{NaOH} + \\text{CuSO}_4 = \\text{Cu(OH)}_2\\downarrow + \\text{Na}_2\\text{SO}_4$"),
    ])
    return kc_spec(
        stem_zh=f"可溶性碱具有相似化学性质是因为溶液中均含有 $\\text{{OH}}^-$。下列关于“{rxn[0]}”的方程式与特征描述完全正确的是：",
        stem_en=f"Soluble bases share reactions due to OH-. Choose the valid equation and feature for '{rxn[0]}':",
        correct_zh=rxn[1],
        correct_en="Correct balanced alkali reaction equation and feature",
        distractors_zh=[
            "$\\text{NaOH} + \\text{CO}_2 = \\text{NaCO}_3 + \\text{H}_2\\text{O}$",
            "氢氧化铜 $\\text{Cu(OH)}_2$ 不溶于水，同样能使无色酚酞溶液迅速变红",
            "所有碱类物质都能与所有不溶性碳酸盐如 $\\text{CaCO}_3$ 发生复分解反应",
        ],
        distractors_en=[
            "Wrong NaCO3 subscript",
            "Insoluble Cu(OH)2 turns phenolphthalein red",
            "Alkalis react with insoluble CaCO3",
        ],
        misc_codes=("jc_eq_missing_cond_arrow", "jc_eq_atom_unbalanced", "jc_formula_subscript_mix"),
        explanation_zh="可溶性碱通性依赖游离 $\\text{OH}^-$（不溶性碱如 $\\text{Cu(OH)}_2$ 不能使酚酞变红）；非金属氧化物与碱（如 $2\\text{NaOH}+\\text{CO}_2$）虽反应但无“双交换”不属于复分解。",
        explanation_en="Soluble bases dissociate OH- (insoluble bases cannot turn phenolphthalein red); check subscripts like Na2CO3 and Cu(OH)2.",
        steps_zh=("核对酸根与氢氧根化合价写对化学式", "检验配平及沉淀符号标注", "确认不溶性碱不使指示剂变色"),
    )


def _jc_u09_t07_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        env = rng.choice(["$\\text{pH} = 1$ 的强酸性无色溶液", "$\\text{pH} = 13$ 的强碱性无色溶液"])
        is_acid = "1" in env
        ans = (
            "$\\text{Na}^+、\\text{K}^+、\\text{SO}_4^{2-}、\\text{Cl}^-$"
            if is_acid
            else "$\\text{Na}^+、\\text{K}^+、\\text{CO}_3^{2-}、\\text{NO}_3^-$"
        )
        d1 = (
            "$\\text{Na}^+、\\text{Ba}^{2+}、\\text{CO}_3^{2-}、\\text{Cl}^-$"
            if is_acid
            else "$\\text{NH}_4^+、\\text{K}^+、\\text{SO}_4^{2-}、\\text{Cl}^-$（$\\text{NH}_4^+$ 与 $\\text{OH}^-$ 反应生成氨气）"
        )
        d2 = (
            "$\\text{Cu}^{2+}、\\text{K}^+、\\text{NO}_3^-、\\text{Cl}^-$"
            if is_acid
            else "$\\text{Fe}^{3+}、\\text{Na}^+、\\text{Cl}^-、\\text{NO}_3^-$（$\\text{Fe}^{3+}$ 呈黄色且生成红褐色沉淀）"
        )
        d3 = "$\\text{Ag}^+、\\text{K}^+、\\text{Cl}^-、\\text{NO}_3^-$"
        return kc_spec(
            stem_zh=f"应用复分解反应发生条件判断离子共存：下列各组离子在“{env}”中能够大量共存的是：",
            stem_en=f"Which group of ions can coexist in large amounts in a '{env}'?",
            correct_zh=ans,
            correct_en=ans,
            distractors_zh=[d1, d2, d3],
            distractors_en=[
                "Reacts with H+ or OH-",
                "Colored ion / forms hydroxide precipitate",
                "Forms AgCl precipitate",
            ],
            misc_codes=("jc_double_disp_no_driving", "jc_salt_precipitate_color_err", "jc_sol_uniform_colorless_err"),
            explanation_zh="离子共存即相互之间不能结合成沉淀、气体或水，还要同时满足题干隐含条件（强酸含 $\\text{H}^+$、强碱含 $\\text{OH}^-$，以及“无色”排除 $\\text{Cu}^{2+}$ 蓝、$\\text{Fe}^{2+}$ 浅绿、$\\text{Fe}^{3+}$ 黄）。",
            explanation_en="Coexisting ions must not form precipitates, gases, or water with each other or with H+/OH-, and must be colorless.",
            steps_zh=("补全隐含离子（$\\text{pH}=1$ 有 $\\text{H}^+$；$\\text{pH}=13$ 有 $\\text{OH}^-$）", "剔除有色离子（$\\text{Cu}^{2+}, \\text{Fe}^{2+}, \\text{Fe}^{3+}$）", "检查任意两两结合是否生成沉淀、气体或水"),
        )
    pair = rng.choice([
        ("$\\text{CaCO}_3$ 与 $\\text{NaOH}$ 溶液", "不能反应，因为反应物中 $\\text{CaCO}_3$ 不溶于水"),
        ("$\\text{Na}_2\\text{SO}_4$ 与 $\\text{KCl}$ 溶液", "不能反应，因为交换成分后没有生成沉淀、气体或水"),
        ("$\\text{BaCl}_2$ 与 $\\text{Na}_2\\text{SO}_4$ 溶液", "能反应，两者均可溶且生成既不溶于水也不溶于酸的白色沉淀 $\\text{BaSO}_4\\downarrow$"),
    ])
    return kc_spec(
        stem_zh=f"根据复分解反应发生的双条件（三驱动力：生成沉淀/气体/水；以及碱+盐、盐+盐反应物须**均可溶**），判断“{pair[0]}”能否发生复分解反应及理由：",
        stem_en=f"Evaluate whether '{pair[0]}' undergoes double displacement based on driving force and solubility preconditions:",
        correct_zh=pair[1],
        correct_en="Applies both driving-force check and reactant solubility precondition",
        distractors_zh=[
            "只要两种盐或碱混合交换成分就一定能发生反应",
            "$\\text{BaSO}_4$ 与 $\\text{AgCl}$ 都能溶于稀硝酸（$\\text{HNO}_3$）中溶解",
            "复分解反应前后元素的化合价经常发生变化",
        ],
        distractors_en=[
            "Any two mixed salts undergo double displacement",
            "BaSO4 and AgCl dissolve in dilute HNO3",
            "Valences change in double displacement",
        ],
        misc_codes=("jc_double_disp_no_driving", "jc_salt_precipitate_color_err", "jc_eq_missing_cond_arrow"),
        explanation_zh="复分解口诀：“双交换、价不变”；必须看驱动力（$\\downarrow / \\uparrow / \\text{H}_2\\text{O}$），且碱+盐、盐+盐反应时反应物都必须可溶于水；记住两大“双不溶”白淀：$\\text{BaSO}_4$ 和 $\\text{AgCl}$。",
        explanation_en="Double displacement keeps valences fixed, requires precip/gas/H2O, and base+salt / salt+salt need soluble reactants.",
        steps_zh=("先核对反应物是否均满足可溶前提（碱+盐、盐+盐）", "再做成分双交换检查是否出现沉淀、气体或水", "确认化合价保持不变"),
    )


def _jc_u09_t09_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        return kc_spec(
            stem_zh="食品袋中的生石灰（$\\text{CaO}$）干燥剂露置空气中容易先吸水再吸收二氧化碳而变质。取少量久置后的干燥剂样品加入足量稀盐酸，观察到有气泡产生，由此可以确定该样品中必然含有的物质及干燥剂吸水化学方程式是：",
            stem_en="Quicklime (CaO) desiccant exposed to air bubbles with excess HCl. Identify the confirmed product and water-absorption equation:",
            correct_zh="必然含有 $\\text{CaCO}_3$；吸水方程为 $\\text{CaO} + \\text{H}_2\\text{O} = \\text{Ca(OH)}_2$",
            correct_en="Contains CaCO3; absorption equation CaO + H2O = Ca(OH)2",
            distractors_zh=[
                "只含有未反应的生石灰 $\\text{CaO}$；$\\text{CaO} + \\text{H}_2\\text{O}$ 吸热使温度下降",
                "只含有 $\\text{Ca(OH)}_2$",
                "必然已经完全变成 $\\text{CaCO}_3$，因此加水后绝对不会再放热",
            ],
            distractors_en=[
                "Only CaO remains; absorption is endothermic",
                "Only Ca(OH)2, which bubbles with HCl",
                "Completely CaCO3 so adding water releases zero heat",
            ],
            misc_codes=("jc_alkali_deterioration_test", "jc_neutralization_heat_vs_ph", "jc_eq_atom_unbalanced"),
            explanation_zh="$\\text{CaO}$ 先与水放热反应生成 $\\text{Ca(OH)}_2$，再与 $\\text{CO}_2$ 反应生成 $\\text{CaCO}_3$。加盐酸冒气泡说明含碳酸盐（$\\text{CaCO}_3$），但仍可能部分残留 $\\text{CaO}$ 或 $\\text{Ca(OH)}_2$。",
            explanation_en="CaO absorbs H2O exothermically to Ca(OH)2, which absorbs CO2 to CaCO3; HCl bubbles confirm CaCO3.",
            steps_zh=("梳理变质链：$\\text{CaO} \\to \\text{Ca(OH)}_2 \\to \\text{CaCO}_3$", "加盐酸有气泡锁定 $\\text{CaCO}_3$", "检查吸水放热反应方程式"),
        )
    goal = rng.choice(["检验久置的 $\\text{NaOH}$ 溶液是“部分变质”还是“全部变质”", "除去 $\\text{NaOH}$ 溶液中混有的少量 $\\text{Na}_2\\text{CO}_3$ 变质杂质"])
    is_test = "检验" in goal
    ans = (
        "先加过量 $\\text{CaCl}_2$ 除尽 $\\text{CO}_3^{2-}$，静置取清液滴加酚酞试液"
        if is_test
        else "加入适量 $\\text{Ca(OH)}_2$ 溶液至不再沉淀后过滤"
    )
    wrong = (
        "直接加入 $\\text{Ca(OH)}_2$ 溶液，过滤后再往滤液滴酚酞即可检验原样品是否含 $\\text{NaOH}$"
        if is_test
        else "加入过量 $\\text{CaCl}_2$ 溶液除尽碳酸根后过滤即可得到纯净 $\\text{NaOH}$ 溶液"
    )
    return kc_spec(
        stem_zh=f"氢氧化钠露置在空气中容易与 $\\text{{CO}}_2$ 反应生成 $\\text{{Na}}_2\\text{{CO}}_3$ 而变质。针对实验任务“{goal}”，设计最规范严密的试剂与操作方案是：",
        stem_en=f"For deteriorated NaOH solution ('{goal}'), select the scientifically rigorous reagent plan:",
        correct_zh=ans,
        correct_en="Excess neutral CaCl2/BaCl2 then phenolphthalein for testing; stoichiometric Ca(OH)2 then filter for purification",
        distractors_zh=[
            wrong,
            "直接往原变质溶液里滴加无色酚酞溶液，若变红就证明没有全部变质",
            "加入稀盐酸，若只看到溶液无明显变化就说明原样品没有变质",
        ],
        distractors_en=[
            "Swapped test vs purification reagent",
            "Direct phenolphthalein proves NaOH remains",
            "Dilute HCl works directly without seeing bubbles",
        ],
        misc_codes=("jc_alkali_deterioration_test", "jc_neutralization_heat_vs_ph", "jc_indicator_acid_alkali_swap"),
        explanation_zh="核心陷阱：$\\text{Na}_2\\text{CO}_3$ 水溶液也显碱性会使酚酞变红，故检验是否还剩 $\\text{NaOH}$ 必须先用**过量中性钙/钡盐**除尽 $\\text{CO}_3^{2-}$（严禁加 $\\text{Ca(OH)}_2$ 否则自带 $\\text{OH}^-$ 干扰结果）；而除杂提纯反过来要用适量 $\\text{Ca(OH)}_2$（不引新杂）。",
        explanation_en="Na2CO3 itself is alkaline; testing needs excess neutral CaCl2/BaCl2 (never Ca(OH)2), whereas purification needs stoichiometric Ca(OH)2.",
        steps_zh=("严分“检验变质程度”与“除杂提纯”两种相反试剂策略", "检验时禁止引入外源 $\\text{OH}^-$，选过量中性 $\\text{CaCl}_2/\\text{BaCl}_2$", "除杂时禁止引入外源阴离子 $\\text{Cl}^-$，选适量 $\\text{Ca(OH)}_2$"),
    )


def _jc_u10_t01_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        return kc_spec(
            stem_zh="实验室需依次检验某混合气体中是否同时含有 $\\text{H}_2\\text{O}$(气)、$\\text{CO}_2$ 和 $\\text{CO}$，为避免前面试剂带出水汽干扰后续检水，装置连接的正确先后顺序必须是：",
            stem_en="To sequentially detect H2O(g), CO2, and CO in a gas mixture without moisture interference, what order is required?",
            correct_zh="先用无水硫酸铜检水 $\\to$ 再用澄清石灰水检并除 $\\text{CO}_2$ $\\to$ 干燥后通灼热 $\\text{CuO}$ 并再用石灰水检 $\\text{CO}$",
            correct_en="Anhydrous CuSO4 (H2O) -> limewater (CO2) -> dry & hot CuO -> limewater (CO)",
            distractors_zh=[
                "先通过澄清石灰水检验 $\\text{CO}_2$，再通过无水硫酸铜检验原气体中的水蒸气",
                "先通入灼热的氧化铜，再用澄清石灰水一次检验原本的 $\\text{CO}_2$ 和生成的 $\\text{CO}_2$",
                "直接将混合气通过浓硫酸同时完成检水与除杂后再通澄清石灰水",
            ],
            distractors_en=[
                "Limewater before anhydrous CuSO4",
                "Hot CuO before removing original CO2",
                "Use conc. H2SO4 directly to detect water",
            ],
            misc_codes=("jc_gas_dry_alkali_acid_mix", "jc_co_vs_co2_limewater", "jc_airtight_check_no_seal"),
            explanation_zh="检验混合气体口诀“检水最先、除杂中间、干燥后验尾气”：任何水溶液（如石灰水）都会带出水蒸气，故无水硫酸铜检水必须排第一；且检 $\\text{CO}$ 前必须先除尽原 $\\text{CO}_2$。",
            explanation_en="Test water first (aqueous reagents add moisture), verify CO2 & remove it completely before testing CO via hot CuO.",
            steps_zh=("检水放最前防溶液带入水汽干扰", "先检验并除尽原有 $\\text{CO}_2$", "干燥后经灼热氧化铜生成新 $\\text{CO}_2$ 证明含 $\\text{CO}$"),
        )
    gas = rng.choice([
        ("含有水蒸气和 $\\text{HCl}$ 气体的 $\\text{CO}_2$ 混合气体", "先通过饱和碳酸氢钠溶液，再通过浓硫酸"),
        ("潮湿的氨气（$\\text{NH}_3$，碱性气体）", "只能用碱石灰或 $\\text{NaOH}$ 固体干燥，严禁使用浓硫酸"),
    ])
    return kc_spec(
        stem_zh=f"气体净化遵循“先除杂、后干燥”且干燥剂不得与被干燥气体反应的原则。处理“{gas[0]}”时，最科学的顺序与干燥剂选型是：",
        stem_en=f"Choose the purification order and drying agent for '{gas[0]}':",
        correct_zh=gas[1],
        correct_en="Purify before drying using a compatible desiccant",
        distractors_zh=[
            "先通过浓硫酸干燥，再通过水或碳酸氢钠溶液除杂",
            "可用烧碱（$\\text{NaOH}$）固体来干燥 $\\text{CO}_2$ 或 $\\text{SO}_2$ 气体",
            "可用浓硫酸来干燥碱性氨气 $\\text{NH}_3$",
        ],
        distractors_en=[
            "Dry first and then pass through an aqueous scrubber",
            "Dry acidic CO2 gas using solid NaOH desiccant",
            "Dry basic NH3 gas using concentrated H2SO4",
        ],
        misc_codes=("jc_gas_dry_alkali_acid_mix", "jc_gas_apparatus_funnel_seal", "jc_airtight_check_no_seal"),
        explanation_zh="洗气溶液均会带出水蒸气，因此“检验水最先、除杂中间、干燥最后（仅除杂与干燥则先除杂后干燥）”；酸性干燥剂浓硫酸禁干 $\\text{NH}_3$，碱性干燥剂 $\\text{NaOH/CaO}$ 禁干 $\\text{CO}_2/\\text{HCl/SO}_2$。",
        explanation_en="Purify before drying (wet scrubbers add moisture); never dry acidic gases with NaOH/CaO or basic NH3 with H2SO4.",
        steps_zh=("牢记“除杂在前、干燥在后”顺序防再次润湿", "按气体酸碱性匹配浓硫酸 vs 碱石灰/生石灰", "排除被吸收反应的错误组合"),
    )


def _jc_u10_t03_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        return kc_spec(
            stem_zh="粗盐提纯除去可溶性杂质（含 $\\text{MgCl}_2$、$\\text{CaCl}_2$、$\\text{Na}_2\\text{SO}_4$）时，若依次加入过量 $\\text{NaOH}$、过量 $\\text{BaCl}_2$、过量 $\\text{Na}_2\\text{CO}_3$ 后过滤，再向滤液加适量稀盐酸，其中“过量 $\\text{Na}_2\\text{CO}_3$ 必须排在 $\\text{BaCl}_2$ 之后”的原因是：",
            stem_en="In brine purification (NaOH, BaCl2, Na2CO3, filter, HCl), why must excess Na2CO3 be added AFTER BaCl2?",
            correct_zh="$\\text{Na}_2\\text{CO}_3$ 需同时除去原杂质 $\\text{Ca}^{2+}$ 和前一步过量引入的 $\\text{Ba}^{2+}$",
            correct_en="Na2CO3 removes both original Ca2+ and excess Ba2+ from BaCl2",
            distractors_zh=[
                "先加 $\\text{Na}_2\\text{CO}_3$ 再加 $\\text{BaCl}_2$ 可以用后续稀盐酸把过量 $\\text{Ba}^{2+}$ 沉淀除掉",
                "过滤操作可以在加完稀盐酸之后统一进行以减少实验步骤",
                "加入过量 $\\text{NaOH}$ 的目的是用来除去溶液中的硫酸根离子 $\\text{SO}_4^{2-}$",
            ],
            distractors_en=[
                "HCl removes excess Ba2+ later",
                "Filter after adding HCl instead of before",
                "NaOH removes SO4^2-",
            ],
            misc_codes=("jc_impurity_intro_new_ion", "jc_double_disp_no_driving", "jc_alkali_deterioration_test"),
            explanation_zh="粗盐除杂铁律：$\\text{Na}_2\\text{CO}_3$ 必须加在 $\\text{BaCl}_2$ 之后才能一并沉淀除尽 $\\text{Ca}^{2+}$ 和多余 $\\text{Ba}^{2+}$；且必须在加稀盐酸前先过滤，否则沉淀会重新溶回盐酸中。",
            explanation_en="Na2CO3 follows BaCl2 to precipitate both Ca2+ and excess Ba2+, and precipitates must be filtered before adding HCl.",
            steps_zh=("追踪每一步过量试剂引入的新离子", "确保 $\\text{CO}_3^{2-}$ 处于 $\\text{Ba}^{2+}$ 之后以除尽后者", "过滤必须先于加盐酸中和"),
        )
    task = rng.choice([
        ("$\\text{CO}_2$ 中混有少量 $\\text{CO}$", "通过足量灼热的氧化铜（$\\text{CuO}$）粉末"),
        ("$\\text{FeSO}_4$ 溶液中混有少量 $\\text{CuSO}_4$", "加入过量铁粉充分反应后过滤"),
    ])
    return kc_spec(
        stem_zh=f"依据除杂铁律“不增（不引新杂质）、不减（不消耗主成分）、易分离”，为达到“除去{task[0]}”的目的，最规范正确的方案是：",
        stem_en=f"Select the valid purification method for '{task[0]}' (no new impurities, preserve target):",
        correct_zh=task[1],
        correct_en="Remove impurity cleanly without consuming host or adding new ions",
        distractors_zh=[
            "将混有少量 $\\text{CO}$ 的 $\\text{CO}_2$ 混合气在空气中直接点燃即可除去 $\\text{CO}$",
            "向含 $\\text{CuSO}_4$ 的 $\\text{FeSO}_4$ 溶液中加入过量 $\\text{NaOH}$ 溶液再过滤",
            "用浓 $\\text{NaOH}$ 溶液洗气除去 $\\text{CO}_2$ 中的 $\\text{HCl}$ 气体",
        ],
        distractors_en=[
            "Burn trace CO directly inside bulk CO2 gas in air",
            "Add excess NaOH solution to mixed FeSO4 and CuSO4",
            "Wash mixed CO2 and HCl gas with concentrated NaOH",
        ],
        misc_codes=("jc_impurity_intro_new_ion", "jc_alkali_deterioration_test", "jc_co_vs_co2_limewater"),
        explanation_zh="除杂三大禁区：①消耗主物质（用 $\\text{NaOH}$ 洗去 $\\text{CO}_2$ 里的 $\\text{HCl}$ 时 $\\text{CO}_2$ 也被吸收）；②引入新杂质（如加锌粉除 $\\text{CuSO}_4$ 引 $\\text{Zn}^{2+}$）；③条件无法发生（大量 $\\text{CO}_2$ 中微量 $\\text{CO}$ 点不着）。",
        explanation_en="Never consume the host substance or introduce foreign ions; pass CO2(CO) over hot CuO, or Fe powder into FeSO4(CuSO4).",
        steps_zh=("用“是否把主体物质也反应掉了”排除错误项", "检查反应后是否有未分离的新离子/新气体残留", "确定既转化或沉淀杂质又方便过滤/分离的试剂"),
    )


TEMPLATES: dict[str, KcSpecFn] = {
    "j_chem.u01.t01.s1": _jc_u01_t01_s1,
    "j_chem.u01.t05.s3": _jc_u01_t05_s3,
    "j_chem.u02.t01.s1": _jc_u02_t01_s1,
    "j_chem.u02.t04.s2": _jc_u02_t04_s2,
    "j_chem.u02.t06.s2": _jc_u02_t06_s2,
    "j_chem.u03.t01.s2": _jc_u03_t01_s2,
    "j_chem.u03.t04.s2": _jc_u03_t04_s2,
    "j_chem.u03.t07.s1": _jc_u03_t07_s1,
    "j_chem.u04.t03.s2": _jc_u04_t03_s2,
    "j_chem.u04.t06.s2": _jc_u04_t06_s2,
    "j_chem.u04.t07.s2": _jc_u04_t07_s2,
    "j_chem.u05.t01.s1": _jc_u05_t01_s1,
    "j_chem.u05.t01.s2": _jc_u05_t01_s2,
    "j_chem.u05.t01.s3": _jc_u05_t01_s3,
    "j_chem.u05.t02.s1": _jc_u05_t02_s1,
    "j_chem.u05.t02.s2": _jc_u05_t02_s2,
    "j_chem.u05.t02.s3": _jc_u05_t02_s3,
    "j_chem.u05.t03.s1": _jc_u05_t03_s1,
    "j_chem.u05.t03.s3": _jc_u05_t03_s3,
    "j_chem.u05.t04.s2": _jc_u05_t04_s2,
    "j_chem.u05.t05.s1": _jc_u05_t05_s1,
    "j_chem.u05.t06.s2": _jc_u05_t06_s2,
    "j_chem.u05.t07.s2": _jc_u05_t07_s2,
    "j_chem.u05.t08.s1": _jc_u05_t08_s1,
    "j_chem.u06.t03.s2": _jc_u06_t03_s2,
    "j_chem.u06.t04.s2": _jc_u06_t04_s2,
    "j_chem.u06.t05.s4": _jc_u06_t05_s4,
    "j_chem.u06.t07.s2": _jc_u06_t07_s2,
    "j_chem.u07.t03.s2": _jc_u07_t03_s2,
    "j_chem.u07.t04.s2": _jc_u07_t04_s2,
    "j_chem.u07.t07.s2": _jc_u07_t07_s2,
    "j_chem.u07.t08.s2": _jc_u07_t08_s2,
    "j_chem.u08.t04.s2": _jc_u08_t04_s2,
    "j_chem.u08.t05.s2": _jc_u08_t05_s2,
    "j_chem.u08.t06.s2": _jc_u08_t06_s2,
    "j_chem.u08.t08.s1": _jc_u08_t08_s1,
    "j_chem.u09.t03.s2": _jc_u09_t03_s2,
    "j_chem.u09.t04.s2": _jc_u09_t04_s2,
    "j_chem.u09.t07.s2": _jc_u09_t07_s2,
    "j_chem.u09.t09.s2": _jc_u09_t09_s2,
    "j_chem.u10.t01.s2": _jc_u10_t01_s2,
    "j_chem.u10.t03.s2": _jc_u10_t03_s2,
}
