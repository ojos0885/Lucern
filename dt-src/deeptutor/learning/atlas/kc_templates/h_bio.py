"""Bilingual diagnostic and transfer questions for high-school biology.

Each pair holds the scientific question fixed across languages. The first
option is the answer. The checkpoint and diagnostic renderers shuffle it
together with the coded distractors when presenting a question.
"""

from __future__ import annotations

from fractions import Fraction
import random

from . import KcSpecFn, KcTemplateSpec, fmt_frac, kc_spec

_Four = tuple[str, str, str, str]
_Three = tuple[str, str, str]


def _item(
    stem_zh: str,
    stem_en: str,
    zh: _Four,
    en: _Four,
    steps: _Three,
    explanation_en: str,
    codes: _Three,
) -> KcTemplateSpec:
    return kc_spec(
        stem_zh=stem_zh,
        stem_en=stem_en,
        correct_zh=zh[0],
        correct_en=en[0],
        distractors_zh=zh[1:],
        distractors_en=en[1:],
        misc_codes=codes,
        explanation_zh="".join(steps),
        explanation_en=explanation_en,
        steps_zh=steps,
    )


def _quantity(
    stem_zh: str,
    stem_en: str,
    answers: tuple[int | Fraction, int | Fraction, int | Fraction, int | Fraction],
    steps: _Three,
    explanation_en: str,
    codes: _Three,
) -> KcTemplateSpec:
    def math(value: int | Fraction) -> str:
        return f"${fmt_frac(Fraction(value))}$"

    a, b, c, d = answers
    choices = (math(a), math(b), math(c), math(d))
    return _item(stem_zh, stem_en, choices, choices, steps, explanation_en, codes)


def _hb_m1_k1(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    codes = (
        "hb_water_salt_func_mix",
        "hb_concept_wording_causal_gap",
        "hb_exp_conclusion_overreach",
    )
    if unseen:
        return _item(
            "两批同种干种子中，甲吸水后开始萌发，乙仍休眠。与乙相比，甲通常具有怎样的水分状态？",
            "Of two lots of dry seeds of the same species, one imbibes water and starts germinating while the other stays dormant. What is typical of the germinating seeds?",
            ("自由水占比更大", "结合水占比更大", "自由水全部转成结合水", "细胞内没有结合水"),
            (
                "Larger free water fraction",
                "Larger bound water fraction",
                "Conversion of all free water into bound water",
                "Absence of bound water",
            ),
            (
                "种子萌发伴随吸水。",
                "萌发时细胞内的许多反应需要水作为介质或反应物。",
                "与休眠种子相比，自由水占比通常更大。",
            ),
            "Germination involves water uptake. Active metabolism requires water as a solvent and reactant, so the free water fraction usually rises.",
            codes,
        )
    stem_zh, stem_en = rng.choice(
        (
            (
                "越冬前，冬小麦幼苗细胞中总水量近似不变，部分自由水转变为结合水。自由水与结合水的比值及通常的代谢趋势分别怎样变化？",
                "In winter wheat seedlings, some free water becomes bound water at nearly constant total water content. How do the free-to-bound water ratio and metabolic activity typically change?",
            ),
            (
                "越冬前，油菜幼苗细胞中总水量近似不变，部分自由水转变为结合水。自由水与结合水的比值及通常的代谢趋势分别怎样变化？",
                "In rapeseed seedlings, some free water becomes bound water at nearly constant total water content. How do the free-to-bound water ratio and metabolic activity typically change?",
            ),
        )
    )
    return _item(
        stem_zh,
        stem_en,
        ("比值减小，代谢减弱", "比值增大，代谢增强", "比值不变，代谢减弱", "比值减小，代谢增强"),
        (
            "Smaller ratio and lower activity",
            "Larger ratio and higher activity",
            "Unchanged ratio and lower activity",
            "Smaller ratio and higher activity",
        ),
        (
            "分子是自由水量，分母是结合水量。",
            "分子减小且分母增大，比值减小。",
            "自由水减少时，许多代谢反应通常减慢。",
        ),
        "The numerator falls while the denominator rises. Less free water is typically associated with lower metabolic activity.",
        codes,
    )


def _hb_m1_k3(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    n = rng.choice((80, 120, 150, 200))
    chains = rng.choice((2, 3, 4))
    b = n - chains
    codes = (
        "hb_peptide_bond_water_err",
        "hb_amino_r_group_atom_omit",
        "hb_protein_denat_peptide_break",
    )
    if unseen:
        return _quantity(
            f"一个由 {chains} 条直链组成的多肽共有 {b} 个肽键。若只发生氨基酸之间的脱水缩合，原来共有多少个氨基酸？",
            f"A protein has {chains} linear chains and {b} peptide bonds. How many amino acids were joined if only backbone peptide bonds formed?",
            (n, b, b + 1, b - chains),
            (
                "每条直链的氨基酸数比主链肽键数多一。",
                f"共有 {chains} 条独立的链。",
                f"原料数为 ${b}+{chains}={n}$。",
            ),
            f"Each linear chain has one more residue than peptide bonds. There are {b}+{chains}={n} residues.",
            codes,
        )
    return _item(
        f"{n} 个氨基酸形成 {chains} 条独立直链，无环化和末端修饰。主链肽键数和游离氨基数的下限依次是多少？",
        f"{n} amino acids form {chains} unmodified linear chains. Give the backbone peptide bond count and the minimum number of free amino groups, in order.",
        (f"{b} 和 {chains}", f"{n-1} 和 {chains}", f"{b} 和 1", f"{n} 和 {chains}"),
        (f"{b} and {chains}", f"{n-1} and {chains}", f"{b} and 1", f"{n} and {chains}"),
        (
            f"氨基酸总数减去肽链数得到 ${n}-{chains}={b}$ 个肽键。",
            "每条直链至少有一个游离氨基。",
            f"侧链还可能含氨基，下限为 {chains} 个。",
        ),
        f"Subtract chains from residues to get {b} backbone bonds. Each chain contributes a free amino terminus, so the minimum is {chains}.",
        codes,
    )


def _hb_m1_k4(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    codes = (
        "hb_dna_base_pair_swap",
        "hb_nucleic_hydrolysis_products",
        "hb_macromolecule_monomer_err",
    )
    if unseen:
        return _item(
            "某核酸只含常见核苷酸，彻底水解后检测到磷酸、核糖和四种碱基。若只选一种碱基来进一步支持它是 RNA，应选哪一种？",
            "A nucleic acid with canonical nucleotides yields phosphate, ribose and four bases on complete hydrolysis. Which base provides additional evidence that this is RNA?",
            ("尿嘧啶", "腺嘌呤", "鸟嘌呤", "胞嘧啶"),
            ("Uracil", "Adenine", "Guanine", "Cytosine"),
            (
                "核糖提示这种核酸可能是 RNA。",
                "腺嘌呤、鸟嘌呤和胞嘧啶为 DNA 与 RNA 所共有。",
                "尿嘧啶是这里区分两者的碱基。",
            ),
            "Ribose indicates RNA. Adenine, guanine and cytosine are common to both nucleic acids, while uracil distinguishes RNA here.",
            codes,
        )
    return _item(
        "仅比较普通 DNA 与 RNA 的四种常见核苷酸，哪种糖和碱基组合可同时出现在 DNA 的同一个核苷酸中？",
        "Among the four canonical nucleotides of DNA and RNA, which sugar and base can occur together in one DNA nucleotide?",
        ("脱氧核糖和胸腺嘧啶", "核糖和胸腺嘧啶", "脱氧核糖和尿嘧啶", "核糖和尿嘧啶"),
        (
            "Deoxyribose and thymine",
            "Ribose and thymine",
            "Deoxyribose and uracil",
            "Ribose and uracil",
        ),
        (
            "DNA 的五碳糖是脱氧核糖。",
            "常见 DNA 碱基包括胸腺嘧啶。",
            "常见 RNA 核苷酸含核糖，互补于腺嘌呤的碱基通常是尿嘧啶。",
        ),
        "DNA contains deoxyribose and can contain thymine. The corresponding canonical RNA nucleotide contains ribose and uracil.",
        codes,
    )


def _hb_m1_k5(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    codes = (
        "hb_membrane_fluid_vs_select",
        "hb_organelle_membrane_err",
        "hb_concept_wording_causal_gap",
    )
    if unseen:
        stem_zh, stem_en = rng.choice(
            (
                (
                    "荧光标记显示一部分膜蛋白在膜平面内扩散。另一记录显示水与某些离子通过膜的快慢不同。两项证据分别体现什么？",
                    "Fluorescence labeling shows some proteins moving laterally in a membrane. Another observation shows different permeabilities to water and certain ions. What do these observations illustrate, in order?",
                ),
                (
                    "活细胞成像显示一部分膜蛋白在膜平面内扩散。另一记录显示水与某些离子通过膜的快慢不同。两项证据分别体现什么？",
                    "Live cell imaging shows some proteins moving laterally in a membrane. Another observation shows different permeabilities to water and certain ions. What do these observations illustrate, in order?",
                ),
            )
        )
        return _item(
            stem_zh,
            stem_en,
            (
                "流动性和选择透过性",
                "选择透过性和流动性",
                "细胞壁弹性和流动性",
                "催化性和细胞壁弹性",
            ),
            (
                "Fluidity and selective permeability",
                "Selective permeability and fluidity",
                "Cell wall elasticity and fluidity",
                "Catalysis and cell wall elasticity",
            ),
            (
                "膜蛋白的侧向移动反映膜的流动性。",
                "不同物质通过膜的难易不同，反映选择透过性。",
                "两项观察分别涉及结构特性和功能特性。",
            ),
            "Lateral motion demonstrates fluidity. Different permeabilities illustrate a selective barrier, a functional property.",
            codes,
        )
    return _item(
        "在流动镶嵌模型中，细胞膜的基本支架是什么，哪类成分的种类和数量与膜功能的复杂程度密切相关？",
        "In the fluid mosaic model, what forms the membrane framework and which component is most closely linked to its functional diversity?",
        ("磷脂双分子层，蛋白质", "磷脂单分子层，蛋白质", "两层蛋白质，磷脂", "纤维素网，糖原"),
        (
            "Phospholipid bilayer and proteins",
            "Phospholipid monolayer and proteins",
            "Two protein sheets and phospholipids",
            "Cellulose mesh and glycogen",
        ),
        (
            "两层磷脂的疏水尾部相向排列。",
            "磷脂双分子层构成基本支架。",
            "不同膜蛋白分别参与转运、识别或催化等过程。",
        ),
        "Hydrophobic tails face inward in a phospholipid bilayer. Different membrane proteins mediate transport, recognition and catalysis.",
        codes,
    )


def _hb_m1_k6(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    codes = (
        "hb_secretory_membrane_area_err",
        "hb_organelle_membrane_err",
        "hb_endocytosis_transmembrane_err",
    )
    if unseen:
        return _item(
            "一段时间内，高尔基体接收的囊泡膜面积为 12 个单位，输出的囊泡膜面积为 9 个单位。忽略其他变化，其膜面积如何改变？",
            "During one interval the Golgi receives 12 units of vesicle membrane area and sheds 9. Ignoring other changes, how does its membrane area change?",
            ("增加 3 个单位", "减少 3 个单位", "增加 21 个单位", "减少 9 个单位"),
            ("Gain of 3 units", "Loss of 3 units", "Gain of 21 units", "Loss of 9 units"),
            (
                "囊泡与高尔基体融合使膜面积增加。",
                "高尔基体形成囊泡使膜面积减少。",
                "净变化为 $12-9=3$ 个单位。",
            ),
            "Fusion adds membrane and budding removes it. The net gain is $12-9=3$ units.",
            codes,
        )
    stem_zh, stem_en = rng.choice(
        (
            (
                "胰岛素沿经典分泌途径离开细胞。若省略运输囊泡，相关结构的先后顺序是哪一项？",
                "Insulin leaves a cell by the conventional secretory pathway. Omitting transport vesicles, what is the sequence of structures?",
            ),
            (
                "唾液淀粉酶沿经典分泌途径离开细胞。若省略运输囊泡，相关结构的先后顺序是哪一项？",
                "Salivary amylase leaves a cell by the conventional secretory pathway. Omitting transport vesicles, what is the sequence of structures?",
            ),
        )
    )
    return _item(
        stem_zh,
        stem_en,
        (
            "核糖体、内质网、高尔基体、细胞膜",
            "内质网、核糖体、细胞膜、高尔基体",
            "核糖体、高尔基体、内质网、细胞膜",
            "高尔基体、溶酶体、核糖体、细胞膜",
        ),
        (
            "Ribosome, ER, Golgi, plasma membrane",
            "ER, ribosome, plasma membrane, Golgi",
            "Ribosome, Golgi, ER, plasma membrane",
            "Golgi, lysosome, ribosome, plasma membrane",
        ),
        (
            "多肽的合成从核糖体开始。",
            "新生肽链进入内质网，随后经高尔基体加工和分选。",
            "分泌囊泡与细胞膜融合，将内容物释放到细胞外。",
        ),
        "Synthesis starts on ribosomes. The protein enters the ER, passes through the Golgi and is released by fusion of a vesicle with the plasma membrane.",
        codes,
    )


def _hb_m2_k1(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    codes = (
        "hb_osmosis_conc_dir_err",
        "hb_plasmolysis_auto_recover_err",
        "hb_membrane_fluid_vs_select",
    )
    if unseen:
        return _item(
            "成熟植物细胞质壁分离时，细胞壁与原生质层之间逐渐出现空隙。若细胞仍存活且细胞壁可透过外液，该空隙主要由什么填充？",
            "Plasmolysis leaves a gap between the cell wall and the protoplast of a living plant cell. The wall is permeable to the bathing solution. What fills the gap?",
            ("外界溶液", "细胞液", "细胞质基质", "空气"),
            ("Bathing solution", "Vacuolar sap", "Cytosol", "Air"),
            (
                "失水时原生质层收缩程度大于细胞壁。",
                "外液可通过细胞壁进入间隙。",
                "液泡中的细胞液仍由液泡膜包围。",
            ),
            "The protoplast shrinks more than the wall. External solution enters through the wall while cell sap remains inside the vacuole.",
            codes,
        )
    return _item(
        "紫色洋葱鳞片叶外表皮的活细胞在较高浓度的蔗糖溶液中发生质壁分离。短时间内蔗糖不能进入细胞，色素量不变，液泡有何变化？",
        "A living purple onion epidermal cell plasmolyzes in concentrated sucrose. Sucrose cannot enter and pigment amount stays fixed. What happens to the vacuole?",
        ("体积减小，紫色加深", "体积增大，紫色变浅", "体积减小，紫色变浅", "体积增大，紫色加深"),
        ("Smaller and darker", "Larger and paler", "Smaller and paler", "Larger and darker"),
        (
            "细胞失水，液泡体积减小。",
            "紫色色素主要存在于细胞液中。",
            "色素量不变而体积变小，颜色加深。",
        ),
        "Water loss shrinks the vacuole. The same amount of pigment in a smaller volume gives a deeper color.",
        codes,
    )


def _hb_m2_k2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    codes = (
        "hb_transport_energy_carrier",
        "hb_endocytosis_transmembrane_err",
        "hb_membrane_fluid_vs_select",
    )
    if unseen:
        return _item(
            "某细胞中葡萄糖借助载体顺浓度梯度进入细胞，载体转运不与供能反应或其他物质的梯度耦联。这是什么过程？",
            "Glucose enters a cell down its concentration gradient through a carrier. Transport is uncoupled from any energy input or gradient of another solute. Which process is this?",
            ("协助扩散", "自由扩散", "主动运输", "胞吐"),
            ("Facilitated diffusion", "Simple diffusion", "Active transport", "Exocytosis"),
            ("葡萄糖顺浓度梯度移动。", "转运需要载体却不需要额外供能。", "符合协助扩散的特点。"),
            "Downhill movement through a carrier without added energy is facilitated diffusion.",
            codes,
        )
    return _item(
        "红细胞借助钠钾泵将钾离子逆电化学梯度运入细胞，同时发生 ATP 水解。这属于哪种运输方式？",
        "A red blood cell uses the sodium-potassium pump and ATP hydrolysis to import potassium against its electrochemical gradient. What type of transport is this?",
        ("主动运输", "自由扩散", "协助扩散", "胞吞"),
        ("Active transport", "Simple diffusion", "Facilitated diffusion", "Endocytosis"),
        (
            "钾离子由膜蛋白转运。",
            "它逆电化学梯度移动，需要能量。",
            "钠钾泵把 ATP 水解与这种主动运输耦联。",
        ),
        "A membrane protein moves potassium uphill. The pump couples this active transport to ATP hydrolysis.",
        codes,
    )


def _hb_m2_k4(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    codes = (
        "hb_enzyme_eq_shift_vs_rate",
        "hb_enzyme_temp_ph_denat",
        "hb_concept_wording_causal_gap",
    )
    if unseen:
        return _item(
            "同温下两组反应物初始量相等。甲用时 4 分钟、乙用时 12 分钟达到同一平衡组成。只比较催化效果，哪项解释与记录相符？",
            "At the same temperature and starting amounts, A reaches the same equilibrium composition in four minutes as B does in twelve. What do the data support?",
            ("甲达到平衡更快", "乙达到平衡更快", "甲的平衡产量更大", "乙的平衡产量更大"),
            (
                "A reaches equilibrium faster",
                "B reaches equilibrium faster",
                "A gives more product at equilibrium",
                "B gives more product at equilibrium",
            ),
            (
                "相同的平衡组成意味着平衡产量相同。",
                "甲达到平衡的时间更短。",
                "速率差异可以解释这一记录。",
            ),
            "The endpoint is the same. A takes less time, which is consistent with a faster reaction.",
            codes,
        )
    return _item(
        "同一可逆反应的温度和起始组成相同，仅一组有能催化该反应的酶。与另一组相比，含酶组有何特点？",
        "Two samples of the same reversible reaction start with identical composition and temperature. What changes when a suitable enzyme is present in one sample?",
        (
            "活化能降低，平衡组成不变",
            "活化能降低，平衡偏向产物",
            "活化能升高，平衡偏向反应物",
            "活化能不变，平衡偏向产物",
        ),
        (
            "Lower activation energy and unchanged equilibrium composition",
            "Lower activation energy and more product at equilibrium",
            "Higher activation energy and more reactant at equilibrium",
            "Unchanged activation energy and more product at equilibrium",
        ),
        (
            "酶提供活化能较低的反应途径。",
            "正反应和逆反应都可加快。",
            "温度等条件相同，达到平衡时的组成不变。",
        ),
        "An enzyme lowers the kinetic barrier for both directions. It changes the time to equilibrium without changing the equilibrium composition.",
        codes,
    )


def _hb_m2_k5(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    codes = (
        "hb_enzyme_temp_ph_denat",
        "hb_protein_denat_peptide_break",
        "hb_control_var_multi_change",
    )
    if unseen:
        return _item(
            "某酶在低温时反应很慢，回到原温度后测得的初始速率与对照相同。哪项推断有依据？",
            "An enzyme reacts slowly in the cold but has the same initial rate as a control after rewarming. What conclusion is supported?",
            (
                "这次低温造成的影响可恢复",
                "原有酶已全部水解",
                "低温使酶永久失活",
                "低温改变了产物种类",
            ),
            (
                "The effect of this cooling is reversible",
                "All enzyme molecules were hydrolyzed",
                "Cooling permanently inactivated the enzyme",
                "Cooling changed the products",
            ),
            (
                "低温通常减慢分子运动。",
                "回温后初始速率与对照相同。",
                "现有记录支持这次低温的影响可以恢复。",
            ),
            "Cooling slows molecular motion. Recovery of the initial rate indicates a reversible effect in this example.",
            codes,
        )
    return _item(
        "胃蛋白酶在强酸性环境中活性较高。甲经强碱处理后调回适宜酸碱度，乙未受强碱处理。温度和底物相同，甲在观察期仍几乎无活性，最合理的解释是什么？",
        "Pepsin sample A is returned to favorable acidity after exposure to a strong base. Untreated sample B is active. With identical substrate and temperature, A remains almost inactive. What best explains this?",
        (
            "甲的酶空间结构受损",
            "甲中酶的最适温度必然升高",
            "甲中酶的活性恢复到乙的水平",
            "乙的底物种类与甲不同",
        ),
        (
            "Disruption of enzyme structure in A",
            "A necessarily has a higher optimum temperature",
            "Activity in A has recovered to the level in B",
            "The two samples have different substrates",
        ),
        (
            "测定时两组的酸碱度相同。",
            "强碱可能破坏酶的空间结构。",
            "调回适宜酸碱度也未见活性恢复，支持这种解释。",
        ),
        "The assay pH is the same. Persistent loss of activity after strong alkali exposure is consistent with structural damage.",
        codes,
    )


def _hb_m2_k6(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    codes = (
        "hb_atp_store_vs_turnover_err",
        "hb_nucleic_hydrolysis_products",
        "hb_concept_wording_causal_gap",
    )
    if unseen:
        return _item(
            "肌肉持续活动时，单位时间内 ATP 消耗明显增加，但细胞内 ATP 含量在短时间内变化很小。哪项解释成立？",
            "Active muscle consumes ATP faster, yet the ATP pool changes little over a short interval. What explains this observation?",
            (
                "ATP 的再生速率也上升",
                "细胞中 ATP 不再水解",
                "所有储能物质都直接给肌丝供能",
                "ATP 在消耗后不能再生",
            ),
            (
                "The rate of ATP regeneration also rises",
                "ATP hydrolysis stops",
                "All energy stores power muscle filaments directly",
                "ATP cannot be regenerated after use",
            ),
            (
                "细胞内 ATP 含量是某一时刻的存量。",
                "消耗速率与合成速率可以同时升高。",
                "两者接近时，ATP 含量就能保持相对稳定。",
            ),
            "Pool size and turnover are different quantities. A faster synthesis rate can balance faster use.",
            codes,
        )
    return _item(
        "ATP 分子中的 A 表示腺苷。它由哪两部分组成？",
        "In ATP the letter A denotes adenosine. What are its components?",
        ("腺嘌呤和核糖", "腺嘌呤和脱氧核糖", "腺嘌呤和磷酸", "鸟嘌呤和核糖"),
        (
            "Adenine and ribose",
            "Adenine and deoxyribose",
            "Adenine and phosphate",
            "Guanine and ribose",
        ),
        (
            "腺苷含一种碱基和一种五碳糖。",
            "碱基是腺嘌呤，糖是核糖。",
            "三个磷酸基团不在腺苷的组成之内。",
        ),
        "Adenosine is adenine linked to ribose. The three phosphate groups of ATP are separate from adenosine.",
        codes,
    )


def _hb_m3_k1(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    codes = ("hb_aerobic_resp_stage_loc", "hb_anaerobic_atp_stage_err", "hb_organelle_membrane_err")
    if unseen:
        return _item(
            "一种细胞有核糖体，无核膜和线粒体，能利用氧气完成有氧呼吸。哪一种结构最可能承载该细胞的有氧呼吸电子传递链？",
            "A cell has ribosomes but lacks a nuclear envelope and mitochondria. It uses oxygen for aerobic respiration. Which structure most likely houses its respiratory electron transport chain?",
            ("细胞膜", "线粒体内膜", "核糖体", "细胞壁"),
            ("Plasma membrane", "Inner mitochondrial membrane", "Ribosome", "Cell wall"),
            (
                "具有这种结构的细胞可能是原核细胞。",
                "某些原核生物也能进行有氧呼吸。",
                "相应的膜上电子传递可发生在细胞膜上。",
            ),
            "Some prokaryotes respire aerobically without mitochondria. Their plasma membrane can house the respiratory chain.",
            codes,
        )
    stem_zh, stem_en = rng.choice(
        (
            (
                "在动物肝细胞中，以葡萄糖为底物进行有氧呼吸。二氧化碳主要在哪里生成，氧气主要在哪里被消耗？",
                "During aerobic respiration of glucose in a liver cell, where is carbon dioxide produced and where is oxygen consumed, respectively?",
            ),
            (
                "在高等植物根细胞中，以葡萄糖为底物进行有氧呼吸。二氧化碳主要在哪里生成，氧气主要在哪里被消耗？",
                "During aerobic respiration of glucose in a flowering plant root cell, where is carbon dioxide produced and where is oxygen consumed, respectively?",
            ),
        )
    )
    return _item(
        stem_zh,
        stem_en,
        (
            "线粒体基质和线粒体内膜",
            "细胞质基质和线粒体外膜",
            "线粒体内膜和线粒体基质",
            "细胞质基质和线粒体基质",
        ),
        (
            "Mitochondrial matrix and inner membrane",
            "Cytosol and outer mitochondrial membrane",
            "Inner mitochondrial membrane and matrix",
            "Cytosol and mitochondrial matrix",
        ),
        (
            "葡萄糖在细胞质基质中分解为丙酮酸。",
            "丙酮酸进一步氧化时，主要在线粒体基质释放二氧化碳。",
            "氧气在线粒体内膜上的呼吸链末端参与形成水。",
        ),
        "Glycolysis is cytosolic. Most carbon dioxide is released in the mitochondrial matrix, and the inner membrane respiratory chain transfers electrons to oxygen.",
        codes,
    )


def _hb_m3_k2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    a = rng.choice((1, 2, 3, 4))
    b = rng.choice((1, 3, 5))
    oxygen = 6 * a
    co2 = oxygen + 2 * b
    codes = ("hb_resp_co2_o2_ratio", "hb_anaerobic_atp_stage_err", "hb_aerobic_resp_stage_loc")
    if unseen:
        return _quantity(
            f"酵母菌只以葡萄糖为底物，进行有氧呼吸和酒精型无氧呼吸。同期耗氧 {oxygen} mmol，释放二氧化碳 {co2} mmol。酒精型无氧呼吸消耗了多少 mmol 葡萄糖？",
            f"Yeast uses only glucose for aerobic respiration and alcoholic fermentation. It consumes {oxygen} mmol oxygen and releases {co2} mmol carbon dioxide. How many mmol of glucose are fermented?",
            (b, 2 * b, co2, 3 * b),
            (
                f"有氧呼吸产生的二氧化碳为 {oxygen} mmol。",
                f"其余 {2*b} mmol 来自酒精型无氧呼吸。",
                f"每摩尔葡萄糖产生两摩尔二氧化碳，故消耗 {b} mmol 葡萄糖。",
            ),
            f"Subtract {oxygen} mmol of aerobic carbon dioxide and divide the excess by two, giving {b} mmol of fermented glucose.",
            codes,
        )
    return _quantity(
        f"酵母菌只以葡萄糖为底物，其中 {a} mmol 用于有氧呼吸，{b} mmol 用于酒精型无氧呼吸。共释放多少 mmol 二氧化碳？",
        f"Yeast uses only glucose. It oxidizes {a} mmol aerobically and ferments {b} mmol to ethanol. What is the total carbon dioxide release in mmol?",
        (co2, oxygen, 2 * (a + b), 6 * (a + b)),
        (
            f"完全氧化 {a} mmol 葡萄糖产生 {oxygen} mmol 二氧化碳。",
            f"酒精型无氧呼吸另产生 {2*b} mmol。",
            f"二者合计 {co2} mmol。",
        ),
        f"The two pathways release six and two moles per mole of glucose, respectively. The total is {co2} mmol.",
        codes,
    )


def _hb_m3_k4(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    codes = (
        "hb_photo_c3_c5_shift_err",
        "hb_photo_o2_source_isotope_err",
        "hb_light_comp_sat_shift",
    )
    if unseen:
        stem_zh, stem_en = rng.choice(
            (
                (
                    "稳定光照下，菠菜叶片可利用的二氧化碳突然减少，其他条件短时间内不变。三碳化合物和五碳化合物怎样变化？",
                    "Under steady light, a spinach leaf suddenly receives less carbon dioxide. Other conditions remain unchanged briefly. What happens to the three-carbon pool and the five-carbon acceptor?",
                ),
                (
                    "稳定光照下，小麦叶片可利用的二氧化碳突然减少，其他条件短时间内不变。三碳化合物和五碳化合物怎样变化？",
                    "Under steady light, a wheat leaf suddenly receives less carbon dioxide. Other conditions remain unchanged briefly. What happens to the three-carbon pool and the five-carbon acceptor?",
                ),
            )
        )
        return _item(
            stem_zh,
            stem_en,
            ("三碳减少，五碳增加", "三碳增加，五碳减少", "两者均增加", "两者均减少"),
            (
                "Three-carbon pool falls and acceptor rises",
                "Three-carbon pool rises and acceptor falls",
                "Both rise",
                "Both fall",
            ),
            (
                "二氧化碳固定减慢。",
                "五碳化合物消耗减少，三碳化合物生成减少。",
                "短时间内还原和再生仍在进行，因此三碳化合物减少、五碳化合物增加。",
            ),
            "Carbon fixation slows first. Reduction and acceptor regeneration continue briefly, so the three-carbon pool falls while the five-carbon pool rises.",
            codes,
        )
    stem_zh, stem_en = rng.choice(
        (
            (
                "一株正在稳定光合的小麦突然受到遮光，二氧化碳供应暂时不变。叶绿体基质中的三碳化合物和五碳化合物在短时间内依次怎样变化？",
                "A wheat plant at steady photosynthesis is suddenly shaded while carbon dioxide supply stays constant. What are the initial changes in three-carbon compounds and the five-carbon acceptor, respectively?",
            ),
            (
                "一株正在稳定光合的水稻突然受到遮光，二氧化碳供应暂时不变。叶绿体基质中的三碳化合物和五碳化合物在短时间内依次怎样变化？",
                "A rice plant at steady photosynthesis is suddenly shaded while carbon dioxide supply stays constant. What are the initial changes in three-carbon compounds and the five-carbon acceptor, respectively?",
            ),
        )
    )
    return _item(
        stem_zh,
        stem_en,
        ("增加、减少", "减少、增加", "两者均增加", "两者均减少"),
        ("Increase and decrease", "Decrease and increase", "Both increase", "Both decrease"),
        (
            "光反应提供的 ATP 和 NADPH 减少。",
            "三碳化合物的还原和五碳化合物的再生减慢。",
            "短时间内固定二氧化碳仍在消耗五碳化合物，因而三碳化合物增加、五碳化合物减少。",
        ),
        "The light reactions provide less ATP and NADPH. Slower reduction and regeneration, with continuing carbon fixation, raise the three-carbon pool and deplete the acceptor.",
        codes,
    )


def _hb_m3_k5(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    net = rng.choice((9, 11, 13, 15))
    resp = rng.choice((2, 3, 4))
    gross = net + resp
    codes = ("hb_net_vs_gross_photo", "hb_resp_co2_o2_ratio", "hb_graph_axis_unit_misread")
    if unseen:
        return _quantity(
            f"光下叶片每小时固定二氧化碳 {gross} mg，同时呼吸释放 {resp} mg。无其他气体交换来源，叶片每小时从外界净吸收二氧化碳多少 mg？",
            f"In light a leaf fixes {gross} mg of carbon dioxide each hour and releases {resp} mg by respiration. With no other exchanges, what is net uptake in mg per hour?",
            (net, gross + resp, gross, resp),
            (
                "呼吸释放的二氧化碳抵消一部分固定量。",
                "净吸收量等于总固定量减去呼吸释放量。",
                f"每小时净吸收 ${gross}-{resp}={net}$ mg。",
            ),
            f"Net uptake is fixation minus respiratory release, {gross} minus {resp}, or {net} mg per hour.",
            codes,
        )
    return _quantity(
        f"光下叶片每小时净吸收二氧化碳 {net} mg，同期呼吸释放二氧化碳 {resp} mg。该叶片每小时的总光合固定量为多少 mg 二氧化碳？",
        f"A leaf takes up a net {net} mg of carbon dioxide per hour in light. Respiration releases {resp} mg in the same hour. What is gross fixation in mg of carbon dioxide?",
        (gross, net - resp, net, resp),
        (
            "外界读数是净吸收量。",
            "总光合固定量还包括被呼吸释放量抵消的部分。",
            f"每小时总固定量为 ${net}+{resp}={gross}$ mg。",
        ),
        f"Gross fixation equals net uptake plus simultaneous respiratory release, or {gross} mg in an hour.",
        codes,
    )


def _hb_m3_k6(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    codes = ("hb_light_comp_sat_shift", "hb_net_vs_gross_photo", "hb_graph_axis_unit_misread")
    if unseen:
        return _item(
            "某叶片净光合速率从光强 0 到 800 持续上升，此后保持在同一正值。在光强 60 时净光合速率首次为零。曲线上 60 和 800 依次对应什么？",
            "A leaf's net photosynthesis increases continuously from light intensity 0 to 800 and then stays at a positive plateau. It crosses zero at 60. What are 60 and 800, in order?",
            ("光补偿点、光饱和点", "光饱和点、光补偿点", "两个光补偿点", "两个光饱和点"),
            (
                "Compensation and saturation points",
                "Saturation and compensation points",
                "Two compensation points",
                "Two saturation points",
            ),
            (
                "净光合速率过零时，总光合速率等于呼吸速率。",
                "光强 60 对应光补偿点。",
                "平台从 800 开始，这一光强对应光饱和点。",
            ),
            "Gross photosynthesis equals respiration at 60. The plateau begins at 800, indicating light saturation under these conditions.",
            codes,
        )
    return _item(
        "同一种植物的甲、乙两组叶片呼吸速率相同，净光合速率在弱光段都随光照增强而上升。甲在光强 40 时净光合速率为零，乙此时仍净释放二氧化碳，光强 60 时才达到零。乙的光补偿点怎样变化？",
        "Leaves A and B respire at the same rate. Net carbon uptake rises with light in the low-light range. A reaches zero uptake at 40 units. B still releases carbon dioxide at 40 and reaches zero at 60. How does the compensation point change from A to B?",
        ("由 40 升至 60", "由 60 降至 40", "保持在 40", "等于光饱和点"),
        (
            "It rises from 40 to 60",
            "It falls from 60 to 40",
            "It remains at 40",
            "It coincides with the light saturation point",
        ),
        (
            "光补偿点对应净光合速率为零。",
            "乙在光强 40 时总光合速率仍低于呼吸速率。",
            "到光强 60 两者才相等，所以乙的光补偿点更高。",
        ),
        "Compensation occurs at zero net uptake. Group B needs more light to offset respiration, moving its compensation point from 40 to 60.",
        codes,
    )


def _hb_m4_k1(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    codes = (
        "hb_mitosis_meiosis_micrograph",
        "hb_mitosis_meiosis_count",
        "hb_cell_cycle_order_and_g0",
    )
    if unseen:
        return _item(
            "某细胞的有丝分裂图中，染色体已经到达两极，核膜正在重新形成，细胞中央出现细胞板。最符合哪一类细胞和时期？",
            "Mitotic chromosomes have reached the poles. Nuclear envelopes are re-forming and a cell plate is visible in the center. What cell and stage fit?",
            ("高等植物细胞末期", "动物细胞中期", "高等植物细胞前期", "动物细胞后期"),
            (
                "Higher plant in telophase",
                "Animal in metaphase",
                "Higher plant in prophase",
                "Animal in anaphase",
            ),
            (
                "染色体到达两极且核膜重建，符合末期。",
                "细胞板与植物细胞壁形成有关。",
                "两项证据共同支持高等植物细胞有丝分裂末期。",
            ),
            "Re-forming nuclei indicate telophase. The cell plate identifies a plant cell.",
            codes,
        )
    stem_zh, stem_en = rng.choice(
        (
            (
                "洋葱根尖有丝分裂图中，哪个时期最适于观察染色体形态和数目，哪个时期着丝粒分裂？",
                "In a mitotic series from onion root tips, which stage best shows chromosome shape and number, and which shows centromere division?",
            ),
            (
                "蚕豆根尖有丝分裂图中，哪个时期最适于观察染色体形态和数目，哪个时期着丝粒分裂？",
                "In a mitotic series from broad bean root tips, which stage best shows chromosome shape and number, and which shows centromere division?",
            ),
        )
    )
    return _item(
        stem_zh,
        stem_en,
        ("中期和后期", "前期和中期", "后期和末期", "末期和前期"),
        (
            "Metaphase and anaphase",
            "Prophase and metaphase",
            "Anaphase and telophase",
            "Telophase and prophase",
        ),
        (
            "中期染色体形态较稳定，着丝粒大致排列在赤道板上。",
            "后期着丝粒分裂。",
            "分开的两条姐妹染色单体各自成为一条染色体。",
        ),
        "At metaphase condensed chromosomes are aligned. Centromeres divide at anaphase, and each separated chromatid becomes a chromosome.",
        codes,
    )


def _hb_m4_k2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    n = rng.choice((3, 4, 5, 7, 8, 12))
    codes = (
        "hb_synapsis_crossover_err",
        "hb_mitosis_meiosis_count",
        "hb_dna_per_chrom_ratio_curve",
    )
    if unseen:
        return _quantity(
            f"某二倍体动物在减数第一次分裂前期已完成联会，共有 {4*n} 条染色单体，所有同源染色体均正常配对。该细胞有几个四分体？",
            f"A diploid animal cell has {4*n} chromatids after normal synapsis in prophase I. How many tetrads are present?",
            (n, 2 * n, 4 * n, 8 * n),
            (
                "每对同源染色体形成一个四分体。",
                "每个四分体有四条染色单体。",
                f"四分体数为 ${4*n}/4={n}$。",
            ),
            f"There are four chromatids in a tetrad, so the cell contains {n} tetrads.",
            codes,
        )
    return _quantity(
        f"某二倍体动物的初级精母细胞正常联会后有 {n} 个四分体。此时细胞中共有多少条染色单体？",
        f"A primary spermatocyte of a diploid animal contains {n} tetrads after normal synapsis. How many chromatids are in the cell?",
        (4 * n, 2 * n, n, 8 * n),
        (
            "一个四分体有两条同源染色体。",
            "此时每条染色体含两条染色单体。",
            f"染色单体总数为 {4*n} 条。",
        ),
        f"Each tetrad contains two homologs, each with two chromatids. The total is {4*n}.",
        codes,
    )


def _hb_m4_k3(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    x = rng.choice((6, 8, 12, 16, 20, 24))
    codes = (
        "hb_mitosis_meiosis_count",
        "hb_dna_per_chrom_ratio_curve",
        "hb_synapsis_crossover_err",
    )
    if unseen:
        return _quantity(
            f"某二倍体动物体细胞有 {x} 条染色体。减数第二次分裂中期一个次级精母细胞有多少条染色体？",
            f"A diploid animal has {x} somatic chromosomes. How many chromosomes are in one secondary spermatocyte at metaphase II?",
            (x // 2, x, 2 * x, 4 * x),
            (
                "减数第一次分裂结束时同源染色体已分离。",
                "减数第二次分裂中期着丝粒尚未分裂。",
                f"每个细胞有 {x//2} 条染色体。",
            ),
            f"Meiosis I separated homologs. Centromeres have not divided at metaphase II, leaving {x//2} chromosomes.",
            codes,
        )
    return _quantity(
        f"某二倍体动物体细胞有 {x} 条染色体。减数第一次分裂后期胞质尚未分开，整个细胞中有多少个核 DNA 分子？",
        f"A diploid animal has {x} somatic chromosomes. How many nuclear DNA molecules are in the entire cell at anaphase I before cytokinesis?",
        (2 * x, x, x // 2, 4 * x),
        (
            "进入减数分裂前 DNA 已复制。",
            "减数第一次分裂后期同源染色体分别移向两极，细胞尚未分开。",
            f"整个细胞仍有 {2*x} 个核 DNA 分子。",
        ),
        f"DNA replicated before meiosis. Although homologs separate, the undivided cell retains all {2*x} nuclear DNA molecules.",
        codes,
    )


def _hb_m4_k6(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    codes = ("hb_meiosis_non_disjunct", "hb_sex_linked_pedigree", "hb_synapsis_crossover_err")
    if unseen:
        return _item(
            "母亲为 $X^B X^B$，父亲为 $X^b Y$。孩子为 $X^B X^b Y$。无突变，只有一次减数分裂异常。哪种配子来源能解释这一结果？",
            "The mother is $X^B X^B$, the father $X^b Y$ and a child $X^B X^b Y$. With one meiotic error and no mutation, which gamete accounts for this?",
            (
                "父方减数第一次分裂异常，精子含 $X^b Y$",
                "母方减数第一次分裂异常，卵细胞含两个 $X^B$",
                "父方减数第二次分裂异常，精子含两个 Y",
                "母方减数第二次分裂异常，卵细胞无 X",
            ),
            (
                "Paternal meiosis I produced $X^b Y$ sperm",
                "Maternal meiosis I produced an egg with two $X^B$ copies",
                "Paternal meiosis II produced YY sperm",
                "Maternal meiosis II produced an egg lacking X",
            ),
            (
                "孩子的 $X^b$ 只能来自父亲。",
                "孩子的 Y 也来自父亲。",
                "两者一起进入同一精子，符合父方减数第一次分裂时 X 与 Y 未分离。",
            ),
            "The b-bearing X and the Y both came from the father. Their presence in the same sperm indicates paternal meiosis I nondisjunction.",
            codes,
        )
    return _item(
        "母亲为 $X^B X^b$，父亲为 $X^B Y$。孩子的性染色体为 $X^b X^b Y$。不计互换和突变，只有一方一次减数分裂异常。异常最可能发生在哪个时期？",
        "The mother is $X^B X^b$ and the father is $X^B Y$. A child has $X^b X^b Y$. With no crossing over or mutation and a single meiotic error, where did it occur?",
        ("母方减数第二次分裂", "母方减数第一次分裂", "父方减数第一次分裂", "父方减数第二次分裂"),
        ("Maternal meiosis II", "Maternal meiosis I", "Paternal meiosis I", "Paternal meiosis II"),
        (
            "父亲提供 Y，两个带 b 的 X 均来自母亲。",
            "没有互换时，减数第一次分裂不分离将保留两种不同的 X。",
            "两个相同的母源 X 符合减数第二次分裂异常。",
        ),
        "Both copies of the b-bearing X are maternal. Without crossing over, identical copies indicate a failure of sister separation in maternal meiosis II.",
        codes,
    )


def _hb_m4_k7(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    codes = (
        "hb_cell_diff_totipotency",
        "hb_apoptosis_autophagy_cancer_err",
        "hb_concept_wording_causal_gap",
    )
    if unseen:
        return _item(
            "在正常胚胎发育过程中，指间的部分细胞按一定程序消失，使手指彼此分开。这一现象属于什么？",
            "During normal embryonic development, cells between future digits are removed in a regulated process. What does this exemplify?",
            ("细胞凋亡", "细胞癌变", "细胞坏死", "细胞融合"),
            ("Apoptosis", "Malignant transformation", "Necrosis", "Cell fusion"),
            (
                "指间细胞的消失有特定的发育时间和位置。",
                "这种死亡受基因调控。",
                "细胞凋亡有助于形成正常的身体结构。",
            ),
            "Developmentally regulated cell death shapes the digits. This is a normal function of apoptosis.",
            codes,
        )
    return _item(
        "同一受精卵形成的神经细胞和肌细胞通常带有相同的核基因，却具有不同的结构和功能。主要原因是什么？",
        "A neuron and a muscle cell derived from one zygote usually have the same nuclear genes. What primarily explains their different structures and functions?",
        (
            "基因选择性表达",
            "分化时整套核基因被替换",
            "分化时不再合成蛋白质",
            "两类细胞使用不同遗传密码",
        ),
        (
            "Selective gene expression",
            "Replacement of the entire nuclear genome during differentiation",
            "Cessation of protein synthesis during differentiation",
            "Different genetic codes in the two cells",
        ),
        (
            "两个细胞通常保留相同的核基因。",
            "分化时部分基因表达存在差异。",
            "形成的特异性蛋白质使结构和功能出现差别。",
        ),
        "The nuclear genes are largely shared, but different subsets are expressed. Distinct proteins contribute to the different functions.",
        codes,
    )


def _hb_m5_k2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    d = rng.choice((3, 4, 5, 6, 8))
    q = Fraction(1, 2 * d)
    codes = ("hb_selfing_vs_random", "hb_segregation_gamete_vs_zygote", "hb_hw_carrier_denom")
    if unseen:
        return _quantity(
            f"一大群植物中 $Aa$ 占 $1/{d}$，其余为 $AA$。雌雄配子贡献相同且随机结合，无选择。下一代 $aa$ 的理论比例是多少？",
            f"In a large population $1/{d}$ of the plants are $Aa$ and the rest $AA$. With equal contributions to the gamete pools, random mating and no selection, what fraction of progeny is $aa$?",
            (q * q, q / 2, q, 2 * q),
            (
                "只有杂合子能产生含 a 的配子。",
                f"雌雄配子中 a 的频率均为 {q}。",
                f"随机交配得到 aa 的概率为 {q*q}。",
            ),
            f"The allele frequency in either gamete pool is {q}. Squaring gives {q*q}.",
            codes,
        )
    return _quantity(
        f"一群植物中 $Aa$ 占 $1/{d}$，其余为 $AA$。各植株均自交且贡献等量后代，无选择。下一代 $aa$ 的理论比例是多少？",
        f"A fraction $1/{d}$ of plants are $Aa$ and the rest $AA$. Each self-fertilizes and contributes equally to the next generation without selection. What fraction is $aa$?",
        (q / 2, q * q, q, 2 * q),
        (
            "只有 Aa 自交能产生 aa。",
            "在这一部分后代中 aa 占四分之一。",
            f"乘以杂合亲本的比例可得 {q/2}。",
        ),
        f"Each heterozygote produces one quarter recessive offspring. Weighting by 1/{d} gives {q/2}.",
        codes,
    )


def _hb_m5_k3(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    codes = (
        "hb_epistasis_9331_testcross_err",
        "hb_two_trait_cond_prob",
        "hb_linkage_crossover_indep_err",
    )
    if unseen:
        return _item(
            "两对独立基因中，只要有 A 或 B 就有色，仅 $aabb$ 无色。$AaBb$ 测交和自交所得有色与无色之比分别是多少？",
            "Either A or B gives pigment. Only $aabb$ lacks pigment and the loci assort independently. What are the pigmented to unpigmented ratios for a testcross and a self of $AaBb$, respectively?",
            ("$3:1$ 和 $15:1$", "$1:3$ 和 $9:7$", "$3:1$ 和 $9:7$", "$1:1$ 和 $3:1$"),
            ("$3:1$ and $15:1$", "$1:3$ and $9:7$", "$3:1$ and $9:7$", "$1:1$ and $3:1$"),
            (
                "测交子代中双隐性纯合子的比例为四分之一。",
                "自交子代中相应比例为十六分之一。",
                "因此两组有色与无色之比分别为三比一和十五比一。",
            ),
            "The double recessive has probability one quarter in the testcross and one sixteenth in the self. The corresponding ratios are three to one and fifteen to one.",
            codes,
        )
    return _item(
        "两对基因独立遗传，只有同时含 A 和 B 的个体开紫花，其余开白花。$AaBb$ 与 $aabb$ 测交，紫花与白花之比是多少？",
        "Two loci assort independently and purple flowers require at least one A and one B. Other plants flower white. What is the purple to white ratio from $AaBb$ crossed with $aabb$?",
        ("$1:3$", "$9:7$", "$3:1$", "$1:1$"),
        ("$1:3$", "$9:7$", "$3:1$", "$1:1$"),
        (
            "双杂合子产生四种等比例的配子。",
            "隐性纯合亲本只产生 ab 配子。",
            "只有 AB 配子参与形成紫花子代，故紫花与白花之比为一比三。",
        ),
        "Four gametes are equally likely from the double heterozygote. Only AB gives purple progeny with ab, yielding one purple to three white.",
        codes,
    )


def _hb_m5_k4(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    codes = ("hb_lethal_not_renorm", "hb_segregation_gamete_vs_zygote", "hb_selfing_vs_random")
    if unseen:
        return _item(
            "$Aa$ 亲本自交获得 800 个合子，其中只有 $aa$ 在胚胎期致死。按理论比例，存活子代中的 $AA$ 有多少个？",
            "An $Aa$ parent produces 800 zygotes by selfing. Only $aa$ dies as an embryo. What is the expected number of surviving $AA$ offspring?",
            ("200 个", "400 个", "600 个", "100 个"),
            ("200", "400", "600", "100"),
            (
                "题给基数是全部合子。",
                "显性纯合子占合子总数的四分之一。",
                "这一类均能存活，期望数为 $800/4=200$ 个。",
            ),
            "The denominator is all zygotes. A quarter are AA and that class survives, giving an expected count of 200.",
            codes,
        )
    return _item(
        "$Aa$ 与 $Aa$ 杂交，只有 $AA$ 胚胎无法存活。存活子代中 $Aa$ 的比例是多少？",
        "Two $Aa$ parents produce embryos and only $AA$ fails to survive. What fraction of the surviving offspring is $Aa$?",
        ("$2/3$", "$1/2$", "$1/3$", "$3/4$"),
        ("$2/3$", "$1/2$", "$1/3$", "$3/4$"),
        (
            "受精时三种基因型之比为一比二比一。",
            "排除致死的显性纯合子。",
            "两个单位的杂合子在三个单位的存活个体中占三分之二。",
        ),
        "The zygotic ratio is one to two to one. Removing the lethal class leaves two heterozygotes for every three survivors.",
        codes,
    )


def _hb_m5_k5(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    codes = ("hb_sex_linked_pedigree", "hb_pedigree_cond_joint_swap", "hb_exp_conclusion_overreach")
    if unseen:
        return _item(
            "父母均患同一种完全外显的单基因病，却生下未患病女儿。排除新突变，只考虑常染色体或 X 非同源区。哪种方式可解释？",
            "Both parents have the same fully penetrant single-gene condition and have an unaffected daughter. Exclude new mutations and consider autosomal or X-linked inheritance outside pseudoautosomal regions. Which mode fits?",
            ("常染色体显性", "常染色体隐性", "伴 X 显性", "伴 X 隐性"),
            (
                "Autosomal dominant",
                "Autosomal recessive",
                "X-linked dominant",
                "X-linked recessive",
            ),
            (
                "两个隐性患者不能产生未患病的女儿。",
                "若为伴 X 显性，父亲必把致病基因传给女儿。",
                "两个常染色体显性杂合子可以生出未患病的女儿。",
            ),
            "Two affected recessive parents cannot produce an unaffected daughter here. An affected X-linked dominant father passes the allele to every daughter. Two autosomal dominant heterozygotes fit.",
            codes,
        )
    return _item(
        "一对均未患病的夫妇生下患病女儿。只考虑完全外显的常染色体及 X、Y 非同源区单基因遗传，无新突变。哪种方式符合系谱？",
        "Unaffected parents have an affected daughter. Assume complete penetrance, no new mutations and ordinary autosomal or sex-linked inheritance at a single locus outside pseudoautosomal regions. Which mode fits?",
        ("常染色体隐性", "常染色体显性", "伴 X 隐性", "伴 X 显性"),
        ("Autosomal recessive", "Autosomal dominant", "X-linked recessive", "X-linked dominant"),
        (
            "无新突变且完全外显时，双亲均未患病可排除这两种显性方式。",
            "父亲未患病，女儿不能从他获得伴 X 隐性致病基因。",
            "两名常染色体隐性病携带者可以生出患病女儿。",
        ),
        "The unaffected parents rule out fully penetrant dominant inheritance. An unaffected father cannot supply a recessive disease allele on X, but two autosomal carriers can have an affected daughter.",
        codes,
    )


def _hb_m5_k6(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    d = rng.choice((5, 10, 20, 25, 50))
    q = Fraction(1, d)
    f = 2 * q * (1 - q)
    cond = f / (1 - q * q)
    codes = ("hb_hw_carrier_denom", "hb_pedigree_cond_joint_swap", "hb_selfing_vs_random")
    if unseen:
        return _quantity(
            f"某常染色体隐性病完全外显，遗传平衡人群中患病率为 $1/{d*d}$。随机抽取一人，不限表型，此人为杂合携带者的概率是多少？",
            f"A fully penetrant autosomal recessive disease has prevalence $1/{d*d}$ in a population at Hardy–Weinberg equilibrium. What is the heterozygote probability among all individuals?",
            (f, cond, q, q * q),
            (
                "患病率为隐性等位基因频率的平方。",
                f"隐性等位基因频率为 {q}。",
                f"全体人群的杂合子频率为 $2pq$，即 {f}。",
            ),
            f"The recessive allele frequency is {q}. In the entire population the heterozygote frequency is {f}.",
            codes,
        )
    return _quantity(
        f"某常染色体隐性病完全外显，遗传平衡人群中致病基因频率为 $1/{d}$。随机选取一名未患病者，是杂合携带者的概率是多少？",
        f"The allele for a fully penetrant autosomal recessive disease has frequency $1/{d}$ at Hardy–Weinberg equilibrium. What fraction of unaffected individuals are carriers?",
        (cond, f, q, q * q),
        (
            f"全体人群中杂合子频率为 {f}。",
            f"未患病者占 {1-q*q}。",
            f"两者相除得未患病者中的携带概率 {cond}。",
        ),
        f"The heterozygote frequency is {f}. Divide this by the unaffected fraction {1-q*q} to obtain {cond}.",
        codes,
    )


def _hb_m6_k1(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    codes = (
        "hb_phage_32p_35s_centrifuge_err",
        "hb_prokaryote_virus_mix",
        "hb_exp_conclusion_overreach",
    )
    if unseen:
        return _item(
            "经典噬菌体实验的两张示踪图显示，随亲代遗传信息进入细菌的是 DNA，蛋白质外壳主要留在外部。结合子代噬菌体的形成，结论能直接支持到哪一层？",
            "In the classic phage records, DNA enters the bacterial cell while most of the capsid stays outside. Progeny phage are formed. What conclusion does this directly support?",
            (
                "该噬菌体的遗传物质是 DNA",
                "所有病毒均以 DNA 为遗传物质",
                "该噬菌体没有蛋白质",
                "该噬菌体的遗传物质是 RNA",
            ),
            (
                "DNA carries heredity in this phage",
                "All viruses use DNA as genetic material",
                "This phage has no proteins",
                "RNA carries heredity in this phage",
            ),
            (
                "先区分进入细胞的成分和主要留在外部的成分。",
                "进入的 DNA 与子代遗传信息的传递有关。",
                "该证据支持所研究的噬菌体以 DNA 为遗传物质，不能推广到所有病毒。",
            ),
            "The incoming DNA is associated with inheritance in the phage studied. Other viruses can have different genetic material.",
            codes,
        )
    return _item(
        "在赫尔希和蔡斯的经典资料中，分别追踪噬菌体 DNA 和蛋白质的两种标记依次是什么？",
        "In the Hershey–Chase data, which labels tracked phage DNA and protein, respectively?",
        ("磷 32 和硫 35", "硫 35 和磷 32", "两者均为硫 35", "两者均为磷 32"),
        (
            "Phosphorus-32 and sulfur-35",
            "Sulfur-35 and phosphorus-32",
            "Sulfur-35 for both",
            "Phosphorus-32 for both",
        ),
        (
            "DNA 的磷酸骨架含磷。",
            "某些氨基酸含硫，普通 DNA 不含硫。",
            "在该研究的两组资料中，磷 32 示踪 DNA，硫 35 示踪蛋白质。",
        ),
        "Phosphate in DNA contains phosphorus. Some amino acids contain sulfur, absent from ordinary DNA. The two labels distinguish these components in the classic study.",
        codes,
    )


def _hb_m6_k2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    template = rng.choice(("TACGGA", "CATGAC", "TGCGTA", "AAGCTG"))
    rna = template.translate(str.maketrans("ATCG", "UAGC"))
    codes = ("hb_dna_base_pair_swap", "hb_strand_dir_unreversed", "hb_transcription_codon_mix")
    if unseen:
        source = template[::-1]
        question = f"DNA 模板链按 5′ 到 3′ 写为 {source}。转录的短片段按 5′ 到 3′ 应写成什么？"
        en = f"A template DNA segment is {source} from 5′ to 3′. Which RNA segment is transcribed, written 5′ to 3′?"
    else:
        question = (
            f"一个 DNA 模板链片段按 3′ 到 5′ 写为 {template}。转录所得 RNA 按 5′ 到 3′ 写成什么？"
        )
        en = f"A DNA template reads {template} from 3′ to 5′. What is the transcribed RNA, written 5′ to 3′?"
    values = (rna, template.replace("T", "U"), rna[::-1], rna.replace("U", "T"))
    return _item(
        question,
        en,
        values,
        values,
        (
            f"从 3′ 到 5′ 读取模板链 {template}。",
            "按碱基互补配对，模板上的 A 对应 RNA 中的 U。",
            f"从 5′ 到 3′ 得到 {rna}。",
        ),
        f"Reading {template} from 3′ to 5′ and pairing A with U produces {rna} from 5′ to 3′.",
        codes,
    )


def _hb_m6_k3(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    n = rng.choice((3, 4, 5, 6))
    total = 2**n
    hybrid = Fraction(2, total)
    codes = ("hb_semiconserv_ratio", "hb_free_dntp_formula", "hb_division_isotope_track_err")
    if unseen:
        return _quantity(
            f"一个双链 DNA 分子的两条母链均含重氮，此后只用轻氮原料完成 {n} 轮半保留复制。若将所有子代分开为单链，重链占全部单链的多少？",
            f"One DNA duplex has two heavy strands and replicates semiconservatively for {n} rounds with light nitrogen only. What fraction of the individual strands remain heavy?",
            (hybrid / 2, hybrid, 1 - hybrid, 1 - hybrid / 2),
            (
                f"复制后有 {total} 个双链分子。",
                f"共有 {2*total} 条单链，其中仍只有两条重链。",
                f"重链比例是 {hybrid/2}。",
            ),
            f"Two of {2*total} individual strands are heavy, a fraction of {hybrid/2}.",
            codes,
        )
    return _quantity(
        f"一个双链均为 $^{{15}}\\mathrm{{N}}$ 标记的 DNA 分子只用 $^{{14}}\\mathrm{{N}}$ 原料半保留复制 {n} 轮。按双链分子数计，密度梯度离心的中带占比是多少？",
        f"A DNA duplex with both strands labeled with nitrogen-15 replicates semiconservatively for {n} rounds with nitrogen-14. What fraction of duplexes is in the intermediate band?",
        (hybrid, hybrid / 2, 1 - hybrid, 1 - hybrid / 2),
        (
            "两条亲代重链保留在两个不同的双链分子中。",
            f"总分子数为 {total}。",
            f"中带含两个杂合分子，所占比例为 {hybrid}。",
        ),
        f"Each heavy parental strand pairs with a light strand. Two out of {total} molecules are hybrids, giving {hybrid}.",
        codes,
    )


def _hb_m6_k4(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    codes = ("hb_transcription_codon_mix", "hb_strand_dir_unreversed", "hb_dna_base_pair_swap")
    if unseen:
        return _item(
            "某 mRNA 的一个密码子按 $5'$ 到 $3'$ 的方向读作 GAC。只考虑标准互补配对，对应 tRNA 反密码子按 $5'$ 到 $3'$ 书写为什么？",
            "A codon reads GAC in the $5'$ to $3'$ direction. Under strict Watson–Crick pairing, which tRNA anticodon is written $5'$ to $3'$?",
            ("$5'$-GUC-$3'$", "$5'$-CUG-$3'$", "$5'$-GAC-$3'$", "$5'$-GTC-$3'$"),
            ("$5'$-GUC-$3'$", "$5'$-CUG-$3'$", "$5'$-GAC-$3'$", "$5'$-GTC-$3'$"),
            (
                "密码子和反密码子反向平行。",
                "与 GAC 对齐的互补序列为 $3'$-CUG-$5'$。",
                "改按题意从 $5'$ 端读，得到 GUC。",
            ),
            "The paired anticodon reads CUG from its three-prime end. Reading the same RNA from its five-prime end gives GUC.",
            codes,
        )
    return _item(
        "标准遗传密码中，核糖体沿 mRNA 遇到终止密码子 UGA 时，通常会发生什么？",
        "Under the standard genetic code, what normally happens when a translating ribosome reaches UGA on mRNA?",
        (
            "释放因子参与终止翻译",
            "运送甘氨酸的 tRNA 识别 UGA",
            "mRNA 在此处开始转录",
            "核糖体在此处开始复制 DNA",
        ),
        (
            "A release factor helps terminate translation",
            "A glycine tRNA decodes UGA",
            "Transcription of the mRNA begins there",
            "The ribosome starts copying DNA there",
        ),
        (
            "密码子位于 mRNA 上。",
            "标准遗传密码中的 UGA 是终止密码子。",
            "普通氨酰 tRNA 不与它对应，释放因子参与释放多肽。",
        ),
        "UGA is a stop codon in the standard code. A release factor promotes peptide release instead of a charged tRNA contributing another amino acid.",
        codes,
    )


def _hb_m6_k6(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    codes = (
        "hb_breeding_ploidy_step",
        "hb_ploidy_monoploid_vs_haploid",
        "hb_mutation_vs_recomb_err",
    )
    if unseen:
        return _item(
            "某四倍体植物形成的正常配子含两个染色体组。该配子直接发育成的个体按来源属于哪一类，它含几个染色体组？",
            "A normal gamete of a tetraploid plant has two chromosome sets. In the school convention based on origin, how is a plant developing directly from this gamete classified and how many sets does it have?",
            ("单倍体，两个组", "二倍体，两个组", "单倍体，一个组", "四倍体，四个组"),
            (
                "Haploid by origin with two sets",
                "Diploid by origin with two sets",
                "Haploid by origin with one set",
                "Tetraploid with four sets",
            ),
            (
                "题目已明确个体由配子直接发育。",
                "按来源称为单倍体。",
                "配子本来有两个染色体组，发育中未加倍，故仍是两个组。",
            ),
            "In this convention, a gamete-derived plant is called a haploid. The gamete of this tetraploid has two sets, which it retains.",
            codes,
        )
    return _item(
        "一份遗传图解显示，二倍体植株的一个正常配子单独形成植株，其染色体组数后来加倍。若不计新突变，对加倍后的常染色体基因型有何推断？",
        "A diagram shows a normal gamete of a diploid plant giving rise to a plant on its own, followed by chromosome doubling. Without new mutations, what follows for autosomal loci?",
        (
            "同一配子基因组的复制形成纯合基因型",
            "必含两亲本的全部杂合位点",
            "配子直接形成的植株已有两套同源染色体",
            "加倍会产生新的等位基因",
        ),
        (
            "Copies of a single gametic genome form a homozygous genotype",
            "All heterozygous sites of both parents are retained",
            "The original gamete already has two homologous sets",
            "Doubling creates new alleles",
        ),
        (
            "正常二倍体亲本形成的配子只有一个染色体组。",
            "由该配子发育的植株是单倍体。",
            "此时同一套染色体加倍，各相应基因座形成相同的等位基因组合。",
        ),
        "A normal gamete from a diploid carries one set. Doubling that set copies each allele, giving homozygosity at those loci.",
        codes,
    )


def _hb_m7_k1(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    codes = (
        "hb_internal_env_component_err",
        "hb_water_salt_func_mix",
        "hb_concept_wording_causal_gap",
    )
    if unseen:
        return _item(
            "组织细胞周围的部分液体进入毛细淋巴管，最终回到血液。该部分液体依次属于哪些区室？",
            "Some fluid around tissue cells enters lymphatic capillaries and later returns to the blood. Which sequence of compartments does it follow?",
            (
                "组织液、淋巴液、血浆",
                "血浆、细胞内液、淋巴液",
                "淋巴液、组织液、消化液",
                "细胞内液、血浆、组织液",
            ),
            (
                "Interstitial fluid, lymph, plasma",
                "Plasma, intracellular fluid, lymph",
                "Lymph, interstitial fluid, digestive fluid",
                "Intracellular fluid, plasma, interstitial fluid",
            ),
            (
                "组织细胞之间的细胞外液称为组织液。",
                "进入毛细淋巴管后成为淋巴液。",
                "淋巴液经淋巴循环汇入静脉血浆。",
            ),
            "Interstitial fluid entering lymphatic vessels is called lymph. It returns to the venous circulation and joins the plasma.",
            codes,
        )
    return _item(
        "下列哪一组物质在健康人体中均可作为内环境的正常成分？",
        "Which pair consists entirely of normal components of the internal environment of a healthy person?",
        (
            "血浆白蛋白、组织液中的葡萄糖",
            "红细胞内的血红蛋白、血浆白蛋白",
            "线粒体内的呼吸酶、血糖",
            "胃腔中的胃蛋白酶、组织液中的氧",
        ),
        (
            "Plasma albumin and glucose in tissue fluid",
            "Hemoglobin in red cells and plasma albumin",
            "Mitochondrial respiratory enzymes and blood glucose",
            "Pepsin in the stomach lumen and oxygen in tissue fluid",
        ),
        (
            "内环境是体内细胞直接生活的细胞外液。",
            "血浆和组织液都属于内环境。",
            "细胞内部和消化道腔内的物质不能据此列入内环境。",
        ),
        "The internal environment comprises extracellular fluids such as plasma and interstitial fluid. Red cell contents, mitochondrial enzymes and gut contents lie outside it.",
        codes,
    )


def _hb_m7_k2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    codes = ("hb_action_potential_ion", "hb_transport_energy_carrier", "hb_graph_axis_unit_misread")
    if unseen:
        return _item(
            "在典型神经纤维动作电位越过峰值后，钠通道大多失活，钾通道开放。哪种离子流直接促进复极化？",
            "After the peak of a typical nerve action potential, most sodium channels are inactivated and potassium channels are open. Which current directly promotes repolarization?",
            ("钾离子经通道外流", "钾离子经通道内流", "钠离子经通道内流", "氯离子经通道外流"),
            (
                "Outward potassium current",
                "Inward potassium current",
                "Inward sodium current",
                "Outward chloride current",
            ),
            (
                "峰值过后钠离子内流减少。",
                "钾离子经通道顺电化学梯度外流。",
                "正电荷净外移有助于膜内电位下降。",
            ),
            "Sodium entry declines and potassium exits down its electrochemical gradient. Loss of positive charge lowers the membrane potential.",
            codes,
        )
    return _item(
        "典型神经纤维静息时和动作电位快速上升时，起主要作用的离子流依次是哪两种？",
        "Which ion movements dominate at rest and during the rapid upstroke of an action potential in a typical nerve fiber?",
        (
            "静息电位主要由钾离子外流维持，动作电位上升主要由钠离子内流引起",
            "静息电位主要由钠离子内流维持，动作电位上升主要由钾离子外流引起",
            "静息电位主要由钾离子内流维持，动作电位上升主要由钠离子外流引起",
            "静息电位主要由钠离子外流维持，动作电位上升主要由钾离子内流引起",
        ),
        (
            "Resting potential from $\\text{K}^+$ efflux, action potential upstroke from $\\text{Na}^+$ influx",
            "Resting potential from $\\text{Na}^+$ influx, action potential upstroke from $\\text{K}^+$ efflux",
            "Resting potential from $\\text{K}^+$ influx, action potential upstroke from $\\text{Na}^+$ efflux",
            "Resting potential from $\\text{Na}^+$ efflux, action potential upstroke from $\\text{K}^+$ influx",
        ),
        (
            "静息时膜对钾离子通透性较高。",
            "静息电位的形成主要与钾离子外流有关。",
            "动作电位上升时钠通道大量开放，钠离子内流。",
        ),
        "Resting permeability favors outward potassium movement. On the upstroke sodium channels open and sodium enters.",
        codes,
    )


def _hb_m7_k3(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    codes = (
        "hb_synapse_one_way_err",
        "hb_endocytosis_transmembrane_err",
        "hb_action_potential_ion",
    )
    if unseen:
        return _item(
            "在一段离体神经纤维中部给予有效刺激，兴奋在纤维上向两端传播。若其中一端连接典型化学突触，信号从突触前到突触后的转换顺序是什么？",
            "An isolated axon is excited in the middle and conducts toward both ends. At a typical chemical synapse at one end, what is the sequence of signals across the junction?",
            (
                "电信号、化学信号、电信号",
                "化学信号、电信号、化学信号",
                "电信号、机械信号、电信号",
                "机械信号、化学信号、机械信号",
            ),
            (
                "Electrical, chemical, electrical",
                "Chemical, electrical, chemical",
                "Electrical, mechanical, electrical",
                "Mechanical, chemical, mechanical",
            ),
            (
                "兴奋以电信号沿神经纤维传导。",
                "递质在突触间隙中传递化学信号。",
                "受体活动可引起突触后膜电位改变。",
            ),
            "Electrical excitation promotes transmitter release. Binding of the chemical messenger alters postsynaptic membrane potential.",
            codes,
        )
    return _item(
        "两个神经元之间的典型化学突触，哪种结构配置最能说明信号通常由甲传向乙？",
        "At a typical chemical synapse between neurons A and B, what arrangement best explains transmission from A to B?",
        (
            "甲膜释放递质，乙膜有相应受体",
            "甲膜有受体，乙膜释放递质",
            "两侧都只有受体",
            "两侧都缺少递质释放结构",
        ),
        (
            "A releases transmitter and B bears matching receptors",
            "A bears matching receptors and B releases transmitter",
            "Both sides have receptors only",
            "Neither side can release transmitter",
        ),
        (
            "区分突触前膜和突触后膜。",
            "递质由突触前膜释放并扩散到突触间隙中。",
            "相应受体位于突触后膜上，结构差异使传递具有方向性。",
        ),
        "The presynaptic cell releases transmitter into the cleft. Postsynaptic receptors respond, giving transmission its direction.",
        codes,
    )


def _hb_m7_k4(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    codes = (
        "hb_blood_glucose_thermo_err",
        "hb_hormone_feedback_err",
        "hb_concept_wording_causal_gap",
    )
    if unseen:
        return _item(
            "两餐之间，血糖降低引起胰高血糖素分泌增加。下列哪种变化最有利于维持血糖？",
            "Between meals falling blood glucose stimulates glucagon secretion. Which change helps maintain blood glucose?",
            (
                "肝糖原分解并向血液补充葡萄糖",
                "肌糖原直接分解成游离葡萄糖进入血液",
                "肝脏加快把血糖转成糖原",
                "促进脂肪细胞大量摄取血糖合成脂肪",
            ),
            (
                "Liver glycogen breakdown and release of glucose into blood",
                "Direct release of free glucose into blood from muscle glycogen",
                "Faster conversion of blood glucose to liver glycogen",
                "More conversion of blood glucose to fat in adipose tissue",
            ),
            (
                "胰高血糖素的重要靶器官是肝脏。",
                "肝糖原分解有助于向血液补充葡萄糖。",
                "肌糖原主要供肌细胞自身利用。",
            ),
            "Glucagon acts on the liver. Liver glycogen supports glucose release, whereas muscle glycogen primarily fuels muscle cells.",
            codes,
        )
    return _item(
        "健康人进食后血糖浓度升高。哪类细胞分泌的哪种激素可促进组织细胞摄取和利用葡萄糖，使血糖趋于正常？",
        "Blood glucose rises after a meal in a healthy person. Which hormone and source promote glucose uptake and use to lower blood glucose?",
        (
            "胰岛 B 细胞分泌的胰岛素",
            "胰岛 A 细胞分泌的胰高血糖素",
            "甲状腺细胞分泌的甲状腺激素",
            "肾上腺髓质分泌的肾上腺素",
        ),
        (
            "Insulin from pancreatic beta cells",
            "Glucagon from pancreatic alpha cells",
            "Thyroid hormone from thyroid cells",
            "Epinephrine from the adrenal medulla",
        ),
        (
            "进食后血糖升高可促进胰岛 B 细胞分泌胰岛素。",
            "胰岛素促进部分组织摄取、利用和储存葡萄糖。",
            "血糖浓度因而趋于原有范围。",
        ),
        "Elevated glucose stimulates pancreatic beta cells. Insulin increases tissue uptake and storage, helping blood glucose return toward its usual range.",
        codes,
    )


def _hb_m7_k6(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    codes = (
        "hb_immune_humoral_cell",
        "hb_t_helper_cytotoxic_role_err",
        "hb_immune_disorder_type_mix",
    )
    if unseen:
        return _item(
            "按高中教材的体液免疫模型，甲能特异性识别相应抗原并参与再次应答，乙能大量分泌抗体而本身不再特异性识别抗原。甲、乙依次最可能是什么？",
            "In the school model of humoral immunity, cell A specifically recognizes antigen during recall. Cell B secretes abundant antibody and no longer specifically recognizes antigen itself. Which pairing fits?",
            (
                "记忆 B 细胞和浆细胞",
                "浆细胞和记忆 B 细胞",
                "辅助性 T 细胞和细胞毒性 T 细胞",
                "浆细胞和吞噬细胞",
            ),
            (
                "Memory B cell and plasma cell",
                "Plasma cell and memory B cell",
                "Helper T cell and cytotoxic T cell",
                "Plasma cell and phagocyte",
            ),
            (
                "甲要能识别抗原并参与记忆应答。",
                "乙是分泌抗体的浆细胞。",
                "抗体能特异性结合抗原，不能据此推断分泌它的浆细胞也能特异性识别抗原。",
            ),
            "A memory B cell recognizes antigen in a recall response. Plasma cells secrete specific antibodies, a function distinct from antigen recognition by the cell.",
            codes,
        )
    return _item(
        "机体再次接触同一种抗原后，常能更快产生较多抗体。哪一过程能直接解释这种变化？",
        "Why does re-exposure to the same antigen often produce a faster and larger antibody response?",
        (
            "相应记忆 B 细胞迅速增殖并分化形成浆细胞",
            "细胞毒性 T 细胞转变成浆细胞",
            "原有抗体在血浆中自行复制",
            "吞噬细胞直接分泌特异性抗体",
        ),
        (
            "Specific memory B cells rapidly proliferate and differentiate into plasma cells",
            "Cytotoxic T cells turn into plasma cells",
            "Antibodies replicate in plasma",
            "Phagocytes directly secrete specific antibodies",
        ),
        (
            "初次应答留下识别相应抗原的记忆 B 细胞。",
            "再次接触相同抗原后，这些细胞能较快增殖分化。",
            "形成的浆细胞分泌大量抗体。",
        ),
        "The primary response leaves memory B cells. On re-exposure they respond rapidly, giving rise to antibody-secreting plasma cells.",
        codes,
    )


def _hb_m8_k1(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    mark, second, both = rng.choice(
        (
            (40, 30, 10),
            (50, 30, 10),
            (60, 30, 10),
            (40, 30, 12),
            (60, 30, 12),
            (60, 40, 12),
            (60, 30, 15),
            (60, 40, 15),
            (45, 40, 15),
            (50, 36, 12),
        )
    )
    n = mark * second // both
    codes = ("hb_mark_recapture_bias", "hb_graph_axis_unit_misread", "hb_exp_conclusion_overreach")
    if unseen:
        stem = f"某封闭区域野兔的标记重捕记录中，初次标记 ${mark}$ 只，重捕 ${second}$ 只，其中有标记的 ${both}$ 只。若标记后个体更易重捕，估计数量和偏差方向是什么？"
        en = f"In a closed rabbit population ${mark}$ were marked. A second sample of ${second}$ included ${both}$ tagged animals. What is the estimate and likely bias if marked rabbits were easier to catch?"
        bias = ("偏小", "偏大", "underestimate", "overestimate")
        reason = "更易重捕会增大重捕样本的标记比例，估计值往往偏小。"
        reason_en = "Easier recapture increases the marked fraction, biasing the estimate downward."
    else:
        stem = f"池塘鱼群在调查期间数量稳定。首次标记 ${mark}$ 条，充分混合后重捕 ${second}$ 条，其中有标记的 ${both}$ 条。若部分标记脱落，估计数量和偏差方向是什么？"
        en = f"In a stable fish population ${mark}$ were tagged. After mixing, ${second}$ were caught with ${both}$ tags visible. What is the estimate and likely bias if some tags were lost?"
        bias = ("偏大", "偏小", "overestimate", "underestimate")
        reason = "标记脱落降低重捕样本的标记比例，估计值往往偏大。"
        reason_en = "Tag loss lowers the observed marked fraction and biases the estimate upward."
    return _item(
        stem,
        en,
        (
            f"${n}$，{bias[0]}",
            f"${n}$，{bias[1]}",
            f"${mark+second}$，{bias[0]}",
            f"${mark+second}$，{bias[1]}",
        ),
        (
            f"${n}$, {bias[2]}",
            f"${n}$, {bias[3]}",
            f"${mark+second}$, {bias[2]}",
            f"${mark+second}$, {bias[3]}",
        ),
        (
            "用重捕样本中的标记比例估计总体标记比例。",
            f"初次标记数乘以重捕总数，再除以重捕标记数，得到 {n}。",
            reason,
        ),
        f"Dividing {mark} by {both}/{second} gives {n}. " + reason_en,
        codes,
    )


def _hb_m8_k2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    k = rng.choice((800, 1200, 1800, 2400))
    codes = ("hb_s_curve_k_half_rate", "hb_pop_lambda_vs_growth_rate", "hb_graph_axis_unit_misread")
    if unseen:
        return _quantity(
            f"在连续的逻辑斯谛种群模型中，数量为 {k//2} 时单位时间内净增加的个体数最多。模型的环境容纳量是多少？",
            f"In a continuous logistic population model, the largest net increase per unit time occurs at {k//2} individuals. What is the carrying capacity?",
            (k, k // 2, k // 4, 2 * k),
            (
                "单位时间净增加量对应数量曲线的斜率。",
                "模型中斜率最大处的数量为环境容纳量的一半。",
                f"环境容纳量为 {k}。",
            ),
            f"The steepest slope occurs at half carrying capacity. Doubling {k//2} gives {k}.",
            codes,
        )
    return _quantity(
        f"鱼群符合连续的逻辑斯谛模型，环境容纳量为 {k} 尾。在哪个种群数量下，单位时间内自然净增加的个体数最多？",
        f"A fish population follows the continuous logistic model with carrying capacity {k}. At what size is the absolute rate of population increase greatest?",
        (k // 2, k, k // 4, 3 * k // 4),
        (
            "所求为种群增长速率。",
            "连续逻辑斯谛曲线在环境容纳量的一半处斜率最大。",
            f"对应种群数量为 {k//2} 尾。",
        ),
        f"Absolute growth peaks at half the carrying capacity, {k//2} fish.",
        codes,
    )


def _hb_m8_k3(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    codes = (
        "hb_community_niche_succession",
        "hb_exp_conclusion_overreach",
        "hb_graph_axis_unit_misread",
    )
    if unseen:
        return _item(
            "两个种群的数量曲线有周期变化，乙的峰值常晚于甲。仅凭这项资料，对二者关系应如何判断？",
            "Two populations oscillate and peaks of B often follow those of A. What can be inferred from these records alone?",
            (
                "捕食是可能解释，还需食性证据",
                "足以证明甲捕食乙",
                "足以证明二者互利共生",
                "足以排除共同环境因素的影响",
            ),
            (
                "Predation is possible and diet evidence is needed",
                "They prove that A consumes B",
                "They prove mutualism",
                "They rule out shared environmental influences",
            ),
            (
                "两条曲线给出的是数量变化的时间关系。",
                "捕食者数量可能随猎物数量滞后变化。",
                "其他因素也能造成滞后，仍需食性等独立证据。",
            ),
            "A lag can arise when consumers respond to prey abundance, but other processes can also cause a lag. Feeding evidence could distinguish them.",
            codes,
        )
    stem_zh, stem_en = rng.choice(
        (
            (
                "弃耕农田仍保留原有土壤和部分植物繁殖体，随后出现草本、灌木等优势类群的更替。判断演替类型的关键依据是什么？",
                "Abandoned farmland retains soil and some propagules. Herbs and shrubs then succeed one another. Which interpretation is supported?",
            ),
            (
                "火灾后的林地仍保留原有土壤和部分植物繁殖体，随后出现草本、灌木等优势类群的更替。判断演替类型的关键依据是什么？",
                "A forest after a fire retains soil and some propagules. Herbs and shrubs then succeed one another. Which interpretation is supported?",
            ),
        )
    )
    return _item(
        stem_zh,
        stem_en,
        (
            "有原有土壤基础，属次生演替",
            "有原有土壤基础，属初生演替",
            "出现草本植物就属初生演替",
            "人为干扰可完全阻止演替",
        ),
        (
            "Retained soil supports secondary succession",
            "Retained soil proves primary succession",
            "Herbs imply primary succession",
            "Disturbance precludes succession",
        ),
        (
            "判断演替类型要看起始条件。",
            "这里保留了原有土壤和部分繁殖体。",
            "群落在这一基础上的更替属于次生演替。",
        ),
        "The starting conditions matter. Surviving soil and propagules provide the basis for secondary succession.",
        codes,
    )


def _hb_m8_k5(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    base = rng.choice((1000, 2000, 3500, 5000))
    codes = (
        "hb_energy_flow_10_20_pct",
        "hb_assimilation_vs_ingestion_err",
        "hb_eco_engineering_principle_err",
    )
    if unseen:
        return _quantity(
            f"草、兔、狐构成唯一的捕食食物链，相邻营养级同化量之比均在 10% 到 20% 之间。狐同化 {base//25} kJ 能量，草至少同化多少 kJ？",
            f"Grass, rabbits and foxes form a single food chain. Each trophic transfer is 10% to 20% efficient. If foxes assimilate {base//25} kJ, what is the minimum grass assimilation in kJ?",
            (base, base // 5, 4 * base, base // 25),
            (
                "由上层反推下层最小同化量，两次都取最高效率。",
                "每经过一级向下反推就乘以五。",
                f"两次反推得到 {base} kJ。",
            ),
            f"Both transfers must operate at 20% to minimize the input. Multiply {base//25} by 25 to obtain {base} kJ.",
            codes,
        )
    return _quantity(
        f"植物、植食性昆虫、食虫鸟构成单一捕食链。植物同化 {base} kJ，两级传递效率各为 10% 到 20%。食虫鸟最多同化多少 kJ？",
        f"A single chain runs from plants through herbivorous insects to birds. Plants assimilate {base} kJ. Each transfer is 10% to 20% efficient. What is the maximum bird assimilation in kJ?",
        (base // 25, base // 5, base // 100, base // 10),
        (
            "从植物到鸟共有两次能量传递。",
            "求最高同化量要让两次传递效率都取百分之二十。",
            f"植物同化量乘以百分之四得到 {base//25} kJ。",
        ),
        f"Two transfers each at 20% retain 4% of {base} kJ, which is {base//25} kJ.",
        codes,
    )


def _hb_m8_k6(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    codes = (
        "hb_energy_flow_10_20_pct",
        "hb_eco_engineering_principle_err",
        "hb_assimilation_vs_ingestion_err",
    )
    if unseen:
        return _item(
            "一片草地上有草、吃草的兔、捕食兔的狐，还有分解遗体的真菌。只写由上述摄食关系构成的捕食食物链，应怎样表示？",
            "A meadow has grass, grazing rabbits, foxes that eat the rabbits, and fungi that decompose remains. Which grazing food chain follows only the stated feeding relationships?",
            ("草→兔→狐", "草→兔→狐→真菌", "真菌→草→兔", "狐→兔→草"),
            (
                "Grass → rabbit → fox",
                "Grass → rabbit → fox → fungus",
                "Fungus → grass → rabbit",
                "Fox → rabbit → grass",
            ),
            (
                "捕食食物链从生产者开始。",
                "箭头从被取食者指向取食者。",
                "题中的真菌为分解者，不列入这条捕食食物链。",
            ),
            "Start with the producer and draw arrows toward consumers. Decomposer fungi are outside this grazing chain.",
            codes,
        )
    return _item(
        "在以光合作用为能量输入的森林生态系统中，碳原子和能量的去向怎样比较？",
        "In a forest powered by photosynthesis, how do carbon atoms and energy move?",
        (
            "碳可在生物群落和无机环境间循环，能量单向流动并逐级递减",
            "碳和能量都在营养级间完整循环",
            "能量由分解者全部送回生产者",
            "碳只能沿捕食链单向流动",
        ),
        (
            "Carbon cycles between organisms and the environment while energy flows one way and declines across trophic levels",
            "Carbon and energy both cycle completely between trophic levels",
            "Decomposers return all energy to producers",
            "Carbon moves only one way through grazing food chains",
        ),
        (
            "生产者固定二氧化碳。",
            "呼吸等过程使碳以二氧化碳等形式回到无机环境。",
            "能量传递时有一部分以热的形式散失，因而逐级递减。",
        ),
        "Producers fix carbon and respiration returns carbon dioxide to the environment. Energy dissipates as heat at successive trophic levels.",
        codes,
    )


def _hb_u01_t03_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    codes = ("hb_water_salt_func_mix", "hb_graph_axis_unit_misread", "hb_exp_conclusion_overreach")
    if unseen:
        stem_zh, stem_en = rng.choice(
            (
                (
                    "豌豆干种子吸水萌发，某时刻自由水占总水的 80%，其余为结合水。此时自由水与结合水的比值是多少？",
                    "In germinating pea seeds, 80% of the water is free and the rest is bound. What is the ratio of free to bound water?",
                ),
                (
                    "大豆干种子吸水萌发，某时刻自由水占总水的 80%，其余为结合水。此时自由水与结合水的比值是多少？",
                    "In germinating soybean seeds, 80% of the water is free and the rest is bound. What is the ratio of free to bound water?",
                ),
            )
        )
        return _item(
            stem_zh,
            stem_en,
            ("$4:1$", "$1:4$", "$4:5$", "$5:4$"),
            ("$4:1$", "$1:4$", "$4:5$", "$5:4$"),
            (
                "总水量由自由水和结合水两部分组成。",
                "结合水占 20%。",
                "自由水与结合水之比为 $80:20=4:1$。",
            ),
            "The bound fraction is 20%. Comparing free water with bound water gives $80:20=4:1$.",
            codes,
        )
    stem_zh, stem_en = rng.choice(
        (
            (
                "小麦幼苗在低温下总含水量变化不大，但细胞中自由水占总水的比例由 85% 降至 75%。自由水与结合水的比值和代谢强度通常怎样变化？",
                "The free water fraction in wheat seedlings drops from 85% to 75% in the cold with little change in total water. How do the free-to-bound water ratio and metabolic activity typically change?",
            ),
            (
                "油菜幼苗在低温下总含水量变化不大，但细胞中自由水占总水的比例由 85% 降至 75%。自由水与结合水的比值和代谢强度通常怎样变化？",
                "The free water fraction in rapeseed seedlings drops from 85% to 75% in the cold with little change in total water. How do the free-to-bound water ratio and metabolic activity typically change?",
            ),
        )
    )
    return _item(
        stem_zh,
        stem_en,
        ("比值下降，代谢减弱", "比值上升，代谢减弱", "比值上升，代谢增强", "比值不变，代谢增强"),
        (
            "Lower ratio and lower activity",
            "Higher ratio and lower activity",
            "Higher ratio and higher activity",
            "Unchanged ratio and higher activity",
        ),
        (
            "结合水的比例由 15% 升至 25%。",
            "自由水与结合水的比值由 $85/15$ 降至 $75/25$。",
            "自由水可作为溶剂和反应物，比值下降通常伴随代谢减弱。",
        ),
        "The bound fraction rises from 15% to 25%. The free-to-bound ratio drops from $85/15$ to $75/25$, usually accompanying slower metabolism.",
        codes,
    )


def _hb_u01_t06_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    n = rng.choice((80, 100, 150, 180, 200))
    chains = rng.choice((2, 3, 4))
    mean = rng.choice((110, 120, 125))
    codes = (
        "hb_peptide_bond_water_err",
        "hb_amino_r_group_atom_omit",
        "hb_protein_denat_peptide_break",
    )
    if unseen:
        return _quantity(
            f"{n} 个氨基酸先脱水形成 {chains} 条独立的直链多肽，每条链再首尾相接形成一个环，均只形成主链肽键。两阶段共脱去多少个水分子？",
            f"{n} amino acids form {chains} separate linear peptides. Each then closes into a ring through a backbone peptide bond. How many water molecules are released in total?",
            (n, n - chains, n - 1, n + chains),
            (
                f"形成直链时共生成 {n-chains} 个肽键。",
                f"每条链首尾相接再形成一个肽键，共新增 {chains} 个。",
                f"每形成一个肽键脱去一个水分子，合计 {n} 个。",
            ),
            f"Linear chains account for {n-chains} bonds and ring closure adds {chains}. Each bond releases one water molecule.",
            codes,
        )
    b = n - chains
    mass = n * mean
    reduced = mass - 18 * b
    return _quantity(
        f"{n} 个平均相对分子质量为 {mean} 的氨基酸脱水缩合，形成含 {chains} 条直链的蛋白质。只考虑主链肽键形成时脱水，每个水分子的相对分子质量为 18。该蛋白质相对分子质量是多少？",
        f"{n} amino acids of mean relative molecular mass {mean} form {chains} linear chains. Only water of relative molecular mass 18 is lost in backbone peptide bond formation. What is the protein's relative molecular mass?",
        (reduced, mass - 18 * n, mass - 18 * (n - 1), mass),
        (
            f"肽键数为 ${n}-{chains}={b}$。",
            f"脱去 {b} 个水分子，相对分子质量合计减少 {18*b}。",
            f"总量由 {mass} 减至 {reduced}。",
        ),
        f"The {b} bonds release {b} water molecules. Subtracting {18*b} from {mass} gives {reduced}.",
        codes,
    )


def _hb_u02_t02_s1(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    codes = (
        "hb_organelle_membrane_err",
        "hb_prokaryote_virus_mix",
        "hb_nucleus_control_center_err",
    )
    if unseen:
        stem_zh, stem_en = rng.choice(
            (
                (
                    "比较洋葱地下根尖分生区细胞与绿色叶肉细胞，哪一对细胞器在两者中都承担蛋白质合成或有氧呼吸相关功能？",
                    "Compare underground root meristem and green mesophyll cells in onion. Which pair participates in protein synthesis or respiration in both cell types?",
                ),
                (
                    "比较蚕豆地下根尖分生区细胞与绿色叶肉细胞，哪一对细胞器在两者中都承担蛋白质合成或有氧呼吸相关功能？",
                    "Compare underground root meristem and green mesophyll cells in broad bean. Which pair participates in protein synthesis or respiration in both cell types?",
                ),
            )
        )
        return _item(
            stem_zh,
            stem_en,
            ("核糖体和线粒体", "叶绿体和核糖体", "中心体和叶绿体", "叶绿体和线粒体"),
            (
                "Ribosomes and mitochondria",
                "Chloroplasts and ribosomes",
                "Centrosomes and chloroplasts",
                "Chloroplasts and mitochondria",
            ),
            (
                "根尖分生区细胞通常没有叶绿体。",
                "两种细胞的核糖体都可合成蛋白质。",
                "两种细胞中的线粒体都参与有氧呼吸。",
            ),
            "Underground root meristem cells generally lack chloroplasts. Both cell types use ribosomes for protein synthesis and mitochondria for respiration.",
            codes,
        )
    stem_zh, stem_en = rng.choice(
        (
            (
                "在水稻叶肉细胞中，哪一对细胞器都由双层膜包围并含有自身的 DNA？",
                "In rice mesophyll, which two organelles each have a double membrane envelope and their own DNA?",
            ),
            (
                "在菠菜叶肉细胞中，哪一对细胞器都由双层膜包围并含有自身的 DNA？",
                "In spinach mesophyll, which two organelles each have a double membrane envelope and their own DNA?",
            ),
        )
    )
    return _item(
        stem_zh,
        stem_en,
        ("线粒体和叶绿体", "线粒体和高尔基体", "内质网和叶绿体", "液泡和核糖体"),
        (
            "Mitochondria and chloroplasts",
            "Mitochondria and Golgi",
            "Endoplasmic reticulum and chloroplasts",
            "Vacuoles and ribosomes",
        ),
        (
            "核糖体没有膜，内质网、高尔基体和液泡为单层膜结构。",
            "线粒体与叶绿体均有外膜和内膜。",
            "两者内部都含有自身的 DNA。",
        ),
        "Ribosomes lack a membrane. The ER, Golgi and vacuoles have one bounding membrane. Mitochondria and chloroplasts each have two and contain DNA.",
        codes,
    )


def _hb_u02_t05_s1(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    codes = (
        "hb_osmosis_conc_dir_err",
        "hb_membrane_fluid_vs_select",
        "hb_plasmolysis_auto_recover_err",
    )
    if unseen:
        stem_zh, stem_en = rng.choice(
            (
                (
                    "渗透装置的隔膜只允许水通过，蔗糖溶液一侧液面高于纯水侧且高度差保持稳定。关于此时水的运动，哪项解释合理？",
                    "A membrane passes only water. The level of a sucrose solution stays above that of pure water at a constant difference. What explains water movement at equilibrium?",
                ),
                (
                    "渗透装置的隔膜只允许水通过，麦芽糖溶液一侧液面高于纯水侧且高度差保持稳定。关于此时水的运动，哪项解释合理？",
                    "A membrane passes only water. The level of a maltose solution stays above that of pure water at a constant difference. What explains water movement at equilibrium?",
                ),
            )
        )
        return _item(
            stem_zh,
            stem_en,
            (
                "双向水流速率相等，液柱压力差抵消渗透驱动力",
                "水完全停止跨膜",
                "只有纯水侧的水向溶液侧移动",
                "两侧溶质浓度相等且都为零",
            ),
            (
                "Equal opposing fluxes as pressure balances osmosis",
                "All molecular movement across the membrane stops",
                "Water moves only toward the solution",
                "Solute concentrations are both zero",
            ),
            (
                "半透膜两侧仍有水分子交换。",
                "较高液柱造成的压力差抵消了渗透作用导致的净移动趋势。",
                "双向移动速率相等，液面差保持稳定。",
            ),
            "Molecules still cross in both directions. Hydrostatic pressure balances the osmotic driving force, so equal opposing fluxes leave the level difference unchanged.",
            codes,
        )
    stem_zh, stem_en = rng.choice(
        (
            (
                "U 形管两臂的蔗糖溶液初始等高、温度相同，甲侧浓度低，乙侧浓度高。隔膜只允许水通过，初始净水流和液面的变化怎样？",
                "A U-tube holds sucrose solutions at the same initial height and temperature. Side A is more dilute than B and only water can cross the membrane. What happens initially?",
            ),
            (
                "U 形管两臂的麦芽糖溶液初始等高、温度相同，甲侧浓度低，乙侧浓度高。隔膜只允许水通过，初始净水流和液面的变化怎样？",
                "A U-tube holds maltose solutions at the same initial height and temperature. Side A is more dilute than B and only water can cross the membrane. What happens initially?",
            ),
        )
    )
    return _item(
        stem_zh,
        stem_en,
        (
            "水净流向乙，乙液面升高",
            "水净流向甲，甲液面升高",
            "水净流向乙，甲液面升高",
            "无净水流，两侧等高",
        ),
        (
            "Net water movement to B and a rise in B",
            "Net water movement to A and a rise in A",
            "Net water movement to B and a rise in A",
            "No net movement and equal heights",
        ),
        (
            "只允许水通过的隔膜可视为半透膜。",
            "两侧液面初始等高，渗透作用使水从较稀的甲侧净移向乙侧。",
            "乙侧液面随之升高。",
        ),
        "Initially there is no opposing pressure head. Osmosis moves water from dilute A toward B and the level in B rises.",
        codes,
    )


def _hb_u02_t09_s1(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    codes = (
        "hb_enzyme_temp_ph_denat",
        "hb_control_var_multi_change",
        "hb_protein_denat_peptide_break",
    )
    if unseen:
        stem_zh, stem_en = rng.choice(
            (
                (
                    "在相同温度及底物充足时，某酶在 pH 为 5、7、9 时的初始速率依次为 12、48、16 个单位。仅据这些记录，哪项结论成立？",
                    "At constant temperature with excess substrate, initial rates at pH 5, 7 and 9 are 12, 48 and 16 units. Which claim is supported by these records alone?",
                ),
                (
                    "在相同温度及底物充足时，某酶在 pH 为 5、7、9 时的初始速率依次为 15、45、11 个单位。仅据这些记录，哪项结论成立？",
                    "At constant temperature with excess substrate, initial rates at pH 5, 7 and 9 are 15, 45 and 11 units. Which claim is supported by these records alone?",
                ),
            )
        )
        return _item(
            stem_zh,
            stem_en,
            (
                "三个测定点中 pH 为 7 时速率最高",
                "最适 pH 精确等于 7",
                "pH 为 5 时酶已完全失活",
                "酸碱度越高，酶活性越高",
            ),
            (
                "The highest of the three rates is at pH 7",
                "The exact optimum is pH 7",
                "The enzyme is completely inactive at pH 5",
                "Activity rises throughout as pH rises",
            ),
            (
                "在已测的三个点中，pH 为 7 时酶活性最高。",
                "其余两点仍有活性。",
                "没有相邻酸碱度的更多数据，不能确定精确最适值。",
            ),
            "The middle point has the highest measured activity. Both other rates are positive, and three discrete points do not establish the exact optimum.",
            codes,
        )
    stem_zh, stem_en = rng.choice(
        (
            (
                "某蛋白酶分为三份，甲曾短暂处于低温，乙曾长时间处于高温，丙为对照。回到相同适宜条件后，初始反应速率依次为 98、2、100 个单位。哪项解释最合理？",
                "Portions A, B and C of a protease were briefly cooled, heated for a long time and left untreated, respectively. After all return to favorable conditions, their initial rates are 98, 2 and 100 units. What is the best interpretation?",
            ),
            (
                "某蛋白酶分为三份，甲曾短暂处于低温，乙曾长时间处于高温，丙为对照。回到相同适宜条件后，初始反应速率依次为 99、1、100 个单位。哪项解释最合理？",
                "Portions A, B and C of a protease were briefly cooled, heated for a long time and left untreated, respectively. After all return to favorable conditions, their initial rates are 99, 1 and 100 units. What is the best interpretation?",
            ),
        )
    )
    return _item(
        stem_zh,
        stem_en,
        (
            "甲的活性基本恢复，乙的空间结构可能已受损",
            "甲已不可逆失活，乙的活性完全恢复",
            "三组酶的活性均已恢复",
            "乙的速率低就能证明所有肽键均已断裂",
        ),
        (
            "A largely recovers and B may have structural damage",
            "A loses activity irreversibly and B fully recovers",
            "All three have recovered fully",
            "The low rate in B proves that every peptide bond broke",
        ),
        (
            "回到相同条件再测速，可以比较温度处理的后续影响。",
            "甲的速率和对照接近，乙的速率仍很低。",
            "高温可能使酶的空间结构受损，不能由此断言肽键全部断裂。",
        ),
        "Measuring under the same conditions reveals persistence of the effect. The cooled sample recovers, while the heated sample may have denatured without peptide bond hydrolysis.",
        codes,
    )


def _hb_u03_t02_s1(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    codes = (
        "hb_aerobic_resp_stage_loc",
        "hb_anaerobic_atp_stage_err",
        "hb_atp_store_vs_turnover_err",
    )
    if unseen:
        stem_zh, stem_en = rng.choice(
            (
                (
                    "酵母菌进行有氧呼吸时，一部分氧气中的氧原子成为水中的氧。按教材三阶段模型，这一步与哪种物质氧化及哪个部位直接有关？",
                    "During aerobic respiration in yeast, oxygen is reduced to water. In the three-stage model, oxidation of which carrier and which location are associated with this step?",
                ),
                (
                    "洋葱根尖细胞进行有氧呼吸时，一部分氧气中的氧原子成为水中的氧。按教材三阶段模型，这一步与哪种物质氧化及哪个部位直接有关？",
                    "During aerobic respiration in onion root tip cells, oxygen is reduced to water. In the three-stage model, oxidation of which carrier and which location are associated with this step?",
                ),
            )
        )
        return _item(
            stem_zh,
            stem_en,
            ("NADH，线粒体内膜", "NADPH，叶绿体基质", "葡萄糖，细胞质基质", "丙酮酸，线粒体外膜"),
            (
                "NADH and the inner mitochondrial membrane",
                "NADPH and the chloroplast stroma",
                "Glucose and the cytosol",
                "Pyruvate and the outer mitochondrial membrane",
            ),
            (
                "有氧呼吸前两个阶段生成 NADH 等还原性物质。",
                "第三阶段在线粒体内膜上经电子传递，氧气最终被还原成水。",
                "光合作用碳反应通常使用的还原性辅酶是 NADPH。",
            ),
            "NADH supplies electrons for mitochondrial respiration. Oxygen accepts electrons to form water at the inner membrane. Photosynthetic carbon reduction instead uses NADPH.",
            codes,
        )
    stem_zh, stem_en = rng.choice(
        (
            (
                "在小鼠肝细胞中，葡萄糖有氧呼吸的第二阶段主要发生在哪里，是否生成二氧化碳和 ATP？",
                "In a mouse liver cell, where does the second stage of aerobic glucose respiration mainly occur and what does it produce?",
            ),
            (
                "在蚕豆根细胞中，葡萄糖有氧呼吸的第二阶段主要发生在哪里，是否生成二氧化碳和 ATP？",
                "In a broad bean root cell, where does the second stage of aerobic glucose respiration mainly occur and what does it produce?",
            ),
        )
    )
    return _item(
        stem_zh,
        stem_en,
        (
            "在线粒体基质，生成二氧化碳和少量 ATP",
            "在线粒体内膜，消耗二氧化碳和 ATP",
            "在细胞质基质，产生大量 ATP",
            "在线粒体基质，只利用氧气生成水",
        ),
        (
            "Mitochondrial matrix, carbon dioxide and a small amount of ATP",
            "Inner mitochondrial membrane, consumption of carbon dioxide and ATP",
            "Cytosol, a large amount of ATP",
            "Mitochondrial matrix, only reduction of oxygen to water",
        ),
        (
            "细胞质基质中产生的丙酮酸进入线粒体。",
            "第二阶段主要在线粒体基质释放二氧化碳，产生 NADH 等还原性物质和少量 ATP。",
            "第三阶段在线粒体内膜利用氧气并产生大量 ATP。",
        ),
        "Pyruvate enters mitochondria. Its oxidation releases carbon dioxide and yields NADH and a small amount of ATP. Most ATP forms during the inner-membrane stage.",
        codes,
    )


def _hb_u03_t07_s3(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    codes = ("hb_photo_c3_c5_shift_err", "hb_photo_o2_source_isotope_err", "hb_net_vs_gross_photo")
    if unseen:
        stem_zh, stem_en = rng.choice(
            (
                (
                    "小麦叶片光照保持适宜，二氧化碳供应突然大幅减少。短时间内仍有原来的光反应供能。叶绿体基质中 $C_3$、$C_5$ 和 ATP 的含量依次怎样变化？",
                    "A wheat leaf suddenly receives much less carbon dioxide at steady favorable light. Light reactions briefly maintain their output. What happens to stromal $C_3$, $C_5$ and ATP, in order?",
                ),
                (
                    "大豆叶片光照保持适宜，二氧化碳供应突然大幅减少。短时间内仍有原来的光反应供能。叶绿体基质中 $C_3$、$C_5$ 和 ATP 的含量依次怎样变化？",
                    "A soybean leaf suddenly receives much less carbon dioxide at steady favorable light. Light reactions briefly maintain their output. What happens to stromal $C_3$, $C_5$ and ATP, in order?",
                ),
            )
        )
        return _item(
            stem_zh,
            stem_en,
            ("减少、增加、增加", "增加、减少、减少", "增加、增加、增加", "减少、减少、增加"),
            ("Fall, rise, rise", "Rise, fall, fall", "Rise, rise, rise", "Fall, fall, rise"),
            (
                "二氧化碳减少使固定反应减慢，三碳化合物生成减少。",
                "五碳化合物再生仍在继续，消耗却减少。",
                "短时间内碳反应消耗的 ATP 减少，所以三碳化合物减少，五碳化合物与 ATP 增加。",
            ),
            "Lower fixation supplies fewer three-carbon compounds and consumes less five-carbon acceptor. With continuing light reactions, ATP use falls relative to supply and its pool rises.",
            codes,
        )
    stem_zh, stem_en = rng.choice(
        (
            (
                "小麦叶片正在稳定光合，二氧化碳供应保持不变，光照突然大幅减弱。短时间内叶绿体中 $C_3$、$C_5$、ATP 的含量变化依次是什么？",
                "A wheat leaf is photosynthesizing steadily. Light suddenly drops while carbon dioxide supply stays fixed. How do chloroplast $C_3$, $C_5$ and ATP pools initially change, respectively?",
            ),
            (
                "棉花叶片正在稳定光合，二氧化碳供应保持不变，光照突然大幅减弱。短时间内叶绿体中 $C_3$、$C_5$、ATP 的含量变化依次是什么？",
                "A cotton leaf is photosynthesizing steadily. Light suddenly drops while carbon dioxide supply stays fixed. How do chloroplast $C_3$, $C_5$ and ATP pools initially change, respectively?",
            ),
        )
    )
    return _item(
        stem_zh,
        stem_en,
        ("增加、减少、减少", "减少、增加、增加", "增加、增加、减少", "减少、减少、增加"),
        ("Rise, fall, fall", "Fall, rise, rise", "Rise, rise, fall", "Fall, fall, rise"),
        (
            "类囊体薄膜上的光反应减慢，ATP 和 NADPH 的供应减少。",
            "叶绿体基质中三碳化合物的还原和五碳化合物的再生变慢。",
            "二氧化碳仍被固定，因此三碳化合物增加，五碳化合物和 ATP 减少。",
        ),
        "Less light lowers ATP and NADPH supply at thylakoid membranes. Reduction and regeneration in the stroma slow, leaving more three-carbon compounds and less acceptor and ATP.",
        codes,
    )


def _hb_u03_t08_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    net = rng.choice((7, 9, 11, 13))
    resp = rng.choice((2, 3, 4))
    gross = net + resp
    codes = ("hb_net_vs_gross_photo", "hb_half_leaf_dark_light_calc", "hb_graph_axis_unit_misread")
    if unseen:
        start = rng.choice((15, 18, 20))
        return _quantity(
            f"两瓶等量水生植物的初始溶氧量均为 {start} mg。一小时后明瓶为 {start+net} mg，暗瓶为 {start-resp} mg。设明暗呼吸相同，无其他氧交换。明瓶一小时总光合产氧量为多少 mg？",
            f"Two sealed bottles with equal aquatic plants each start with {start} mg of dissolved oxygen. After an hour the light bottle has {start+net} mg and the dark bottle {start-resp} mg. Respiration is equal and there are no other exchanges. What is gross oxygen production in mg?",
            (gross, net, resp, net - resp),
            (
                f"暗瓶减少 {resp} mg，代表呼吸消耗。",
                f"明瓶净增加 {net} mg。",
                f"总光合产氧量是明瓶净增加量加上呼吸消耗量，等于 {gross} mg。",
            ),
            f"The dark bottle loses {resp} mg while the light bottle gains {net} mg net. Gross oxygen production is {gross} mg.",
            codes,
        )
    hours = rng.choice((2, 3, 4))
    return _quantity(
        f"某叶片在恒定光照下每小时净吸收二氧化碳 {net} mg。暗中每小时呼吸释放 {resp} mg，假定光下呼吸速率相同。连续光照 {hours} 小时的总光合固定量为多少 mg 二氧化碳？",
        f"A leaf takes up a net {net} mg of carbon dioxide per hour. Dark respiration releases {resp} mg per hour and is assumed unchanged in the light. What mass of carbon dioxide in mg is fixed in total over {hours} hours of steady light?",
        (gross * hours, net * hours, (net - resp) * hours, resp * hours),
        (
            f"净吸收速率为每小时 {net} mg。",
            f"加上呼吸释放量，得到总光合速率为每小时 {gross} mg。",
            f"乘以 {hours} 小时，共固定 {gross*hours} mg 二氧化碳。",
        ),
        f"Gross fixation is {net}+{resp}={gross} mg per hour. Over {hours} hours this gives {gross*hours} mg.",
        codes,
    )


def _hb_u04_t02_s1(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    codes = (
        "hb_mitosis_meiosis_count",
        "hb_mitosis_meiosis_micrograph",
        "hb_dna_per_chrom_ratio_curve",
    )
    if unseen:
        stem_zh, stem_en = rng.choice(
            (
                (
                    "某动物细胞正常完成有丝分裂的核分裂过程，形成两个子核，但胞质分裂没有完成。若亲代体细胞有 8 条染色体，两个子核内的染色体数各相当于亲代体细胞的多少？",
                    "An animal cell completes mitotic nuclear division but fails cytokinesis. The original somatic cell had 8 chromosomes. What is the chromosome count in each daughter nucleus relative to that original count?",
                ),
                (
                    "某动物细胞正常完成有丝分裂的核分裂过程，形成两个子核，但胞质分裂没有完成。若亲代体细胞有 12 条染色体，两个子核内的染色体数各相当于亲代体细胞的多少？",
                    "An animal cell completes mitotic nuclear division but fails cytokinesis. The original somatic cell had 12 chromosomes. What is the chromosome count in each daughter nucleus relative to that original count?",
                ),
                (
                    "某动物细胞正常完成有丝分裂的核分裂过程，形成两个子核，但胞质分裂没有完成。若亲代体细胞有 16 条染色体，两个子核内的染色体数各相当于亲代体细胞的多少？",
                    "An animal cell completes mitotic nuclear division but fails cytokinesis. The original somatic cell had 16 chromosomes. What is the chromosome count in each daughter nucleus relative to that original count?",
                ),
            )
        )
        return _item(
            stem_zh,
            stem_en,
            (
                "各为亲代的 1 倍",
                "各为亲代的 2 倍",
                "各为亲代的一半",
                "一个为亲代的 2 倍，另一个为零",
            ),
            (
                "One times the original in each",
                "Twice the original in each",
                "Half the original in each",
                "Twice the original in one and none in the other",
            ),
            (
                "有丝分裂后期分开的染色体均分到两极。",
                "形成的两个子核各自得到一套与亲代体细胞等量的染色体。",
                "未完成胞质分裂只改变这里的细胞个数，不改变已经分配给各子核的染色体数。",
            ),
            "Mitotic chromosome segregation gives each daughter nucleus the original chromosome count. Failure of cytokinesis leaves both nuclei in one cell.",
            codes,
        )
    stem_zh, stem_en = rng.choice(
        (
            (
                "蚕豆根尖有丝分裂后期，着丝粒已分裂，胞质尚未分开。与同一细胞的中期相比，整细胞的染色体数和核 DNA 分子数如何变化？",
                "In a broad bean root tip at mitotic anaphase, centromeres have divided but cytokinesis is incomplete. Compared to metaphase, how have chromosome and nuclear DNA counts in the entire cell changed?",
            ),
            (
                "洋葱根尖有丝分裂后期，着丝粒已分裂，胞质尚未分开。与同一细胞的中期相比，整细胞的染色体数和核 DNA 分子数如何变化？",
                "In a onion root tip at mitotic anaphase, centromeres have divided but cytokinesis is incomplete. Compared to metaphase, how have chromosome and nuclear DNA counts in the entire cell changed?",
            ),
        )
    )
    return _item(
        stem_zh,
        stem_en,
        ("染色体数加倍，核 DNA 数不变", "两者都加倍", "染色体数不变，核 DNA 数减半", "两者都减半"),
        (
            "Chromosome count doubles and DNA count stays constant",
            "Both double",
            "Chromosome count stays constant and DNA count halves",
            "Both halve",
        ),
        (
            "每个着丝粒对应一条染色体。",
            "有丝分裂后期着丝粒分裂，分开的姐妹染色单体分别成为染色体。",
            "期间没有新的 DNA 复制，整细胞核 DNA 分子数不变。",
        ),
        "When centromeres divide, each former chromatid becomes a chromosome. No DNA replication or complete cell division occurs in this interval.",
        codes,
    )


def _hb_u04_t05_s1(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    codes = (
        "hb_cell_diff_totipotency",
        "hb_concept_wording_causal_gap",
        "hb_exp_conclusion_overreach",
    )
    if unseen:
        stem_zh, stem_en = rng.choice(
            (
                (
                    "在神经细胞和肝细胞中均能检测到编码某呼吸酶的 mRNA，却只在肝细胞中检测到大量白蛋白 mRNA。哪项解释有依据？",
                    "Both neurons and liver cells have mRNA for a respiratory enzyme, but abundant albumin mRNA is detected only in liver cells. What is supported?",
                ),
                (
                    "在肌细胞和肝细胞中均能检测到编码某呼吸酶的 mRNA，却只在肝细胞中检测到大量白蛋白 mRNA。哪项解释有依据？",
                    "Both muscle cells and liver cells have mRNA for a respiratory enzyme, but abundant albumin mRNA is detected only in liver cells. What is supported?",
                ),
            )
        )
        return _item(
            stem_zh,
            stem_en,
            (
                "两类细胞表达的基因有重叠，也有差异",
                "两类细胞表达的基因完全不同",
                "前一种细胞已丢失所有呼吸酶基因",
                "只要有相同 mRNA，两类细胞就不会分化",
            ),
            (
                "The sets of expressed genes overlap but differ",
                "The expressed gene sets are completely distinct",
                "The first cell type has lost all respiratory enzyme genes",
                "Shared mRNA prevents differentiation",
            ),
            (
                "呼吸酶的 mRNA 反映两种细胞有共同表达的基因。",
                "白蛋白 mRNA 的差异反映特定基因的表达水平不同。",
                "细胞分化并不要求所有基因的表达都不同。",
            ),
            "Respiratory enzyme transcripts show shared expression. Different albumin levels illustrate cell-specific expression during differentiation.",
            codes,
        )
    stem_zh, stem_en = rng.choice(
        (
            (
                "同一个体的有核红细胞前体能大量合成血红蛋白，唾液腺腺泡细胞能合成淀粉酶。两种细胞均含这两种蛋白质的编码基因。差异的主要原因是什么？",
                "Nucleated red cell precursors synthesize hemoglobin and salivary acinar cells synthesize amylase in the same individual. Both have the genes for both proteins. What accounts for the difference?",
            ),
            (
                "同一个体的有核红细胞前体能大量合成血红蛋白，胰腺腺泡细胞能合成淀粉酶。两种细胞均含这两种蛋白质的编码基因。差异的主要原因是什么？",
                "Nucleated red cell precursors synthesize hemoglobin and pancreatic acinar cells synthesize amylase in the same individual. Both have the genes for both proteins. What accounts for the difference?",
            ),
        )
    )
    return _item(
        stem_zh,
        stem_en,
        (
            "相关基因的选择性表达",
            "红细胞前体丢失淀粉酶基因",
            "腺泡细胞丢失血红蛋白基因",
            "两者使用的遗传密码不同",
        ),
        (
            "Selective gene expression",
            "Loss of the amylase gene in the red cell precursor",
            "Loss of the hemoglobin gene in the acinar cell",
            "Use of different genetic codes",
        ),
        (
            "两类细胞通常由同一受精卵分裂分化而来。",
            "两种基因均存在，表达水平却可以不同。",
            "基因的选择性表达使细胞合成不同的特异性蛋白质。",
        ),
        "The two cell types share the genes, but their expression levels differ. Differential gene expression gives each cell type a distinct protein profile.",
        codes,
    )


def _hb_u05_t02_s1(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    codes = (
        "hb_mitosis_meiosis_count",
        "hb_synapsis_crossover_err",
        "hb_segregation_gamete_vs_zygote",
    )
    if unseen:
        return _item(
            "一个 $AaBb$ 初级精母细胞正常完成减数分裂，两对基因位于非同源染色体上，不发生互换和突变。若一个精细胞为 AB，其余三个精细胞中 AB、Ab、aB、ab 的数量依次是多少？",
            "One $AaBb$ primary spermatocyte completes normal meiosis. Loci are on different chromosomes, with no crossing over or mutation. One product is AB. Among the other three, how many are AB, Ab, aB and ab, respectively?",
            ("1、0、0、2", "0、1、1、1", "2、0、0、1", "0、2、1、0"),
            ("1, 0, 0, 2", "0, 1, 1, 1", "2, 0, 0, 1", "0, 2, 1, 0"),
            (
                "减数第一次分裂产生两个次级精母细胞，所含这两对基因互补。",
                "已有一个精细胞为 AB，说明同一侧为 AB，另一侧为 ab。",
                "无互换时各次级精母细胞产生两个基因型相同的精细胞，因此还剩一个 AB 和两个 ab。",
            ),
            "One secondary spermatocyte carries AB and the other ab. Without crossing over, the two products of each are identical at these loci, leaving one AB and two ab.",
            codes,
        )
    stem_zh, stem_en = rng.choice(
        (
            (
                "某二倍体动物体细胞有 8 条染色体。正常减数第一次分裂后期和减数第二次分裂后期，在一个细胞内分别发生什么分离？",
                "A diploid animal has 8 somatic chromosomes. What separates in a cell during anaphase I and anaphase II, respectively?",
            ),
            (
                "某二倍体动物体细胞有 12 条染色体。正常减数第一次分裂后期和减数第二次分裂后期，在一个细胞内分别发生什么分离？",
                "A diploid animal has 12 somatic chromosomes. What separates in a cell during anaphase I and anaphase II, respectively?",
            ),
            (
                "某二倍体动物体细胞有 16 条染色体。正常减数第一次分裂后期和减数第二次分裂后期，在一个细胞内分别发生什么分离？",
                "A diploid animal has 16 somatic chromosomes. What separates in a cell during anaphase I and anaphase II, respectively?",
            ),
        )
    )
    return _item(
        stem_zh,
        stem_en,
        (
            "先分离同源染色体，再分离姐妹染色单体",
            "先分离姐妹染色单体，再分离同源染色体",
            "两次都分离同源染色体",
            "两次都分离姐妹染色单体",
        ),
        (
            "Homologs first and sister chromatids second",
            "Sister chromatids first and homologs second",
            "Homologs at both divisions",
            "Sister chromatids at both divisions",
        ),
        (
            "减数第一次分裂后期同源染色体分离，非同源染色体自由组合。",
            "两次分裂之间没有新的核 DNA 复制。",
            "减数第二次分裂后期着丝粒分裂，姐妹染色单体分离。",
        ),
        "Homologs separate at anaphase I with independent assortment of different pairs. There is no intervening replication. Sister chromatids separate at anaphase II.",
        codes,
    )


def _hb_u05_t03_s1(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    n = rng.choice((3, 4, 5, 6, 7, 8, 12))
    x = 2 * n
    codes = (
        "hb_mitosis_meiosis_count",
        "hb_dna_per_chrom_ratio_curve",
        "hb_synapsis_crossover_err",
    )
    if unseen:
        values = (f"{n}, {x}, {x}", f"{x}, {2*x}, {2*x}", f"{n}, 0, {n}", f"{x}, 0, {x}")
        return _item(
            f"某动物体细胞的染色体数 $2n={x}$。正常完成减数第一次分裂后，一个次级精母细胞在减数第二次分裂中期的染色体、染色单体、核 DNA 分子数依次是多少？",
            f"A diploid animal has $2n={x}$. What are the chromosome, chromatid and nuclear DNA molecule counts in one secondary spermatocyte at metaphase II after normal meiosis I?",
            values,
            values,
            (
                f"同源染色体在减数第一次分裂时分开，每个子细胞有 {n} 条染色体。",
                "中期每条染色体仍含两条姐妹染色单体。",
                f"染色单体和核 DNA 分子各有 {x} 个。",
            ),
            f"The secondary spermatocyte has {n} duplicated chromosomes with {x} chromatids and {x} nuclear DNA molecules.",
            codes,
        )
    values = (f"{x}, 0, {x}", f"{n}, {x}, {x}", f"{x}, {2*x}, {2*x}", f"{2*x}, 0, {2*x}")
    return _item(
        f"某动物体细胞的染色体数 $2n={x}$。正常减数第二次分裂后期，胞质分裂尚未完成。整个细胞内染色体、染色单体、核 DNA 分子数依次是多少？",
        f"A diploid animal has $2n={x}$. At normal anaphase II before cytokinesis, what are the chromosome, chromatid and nuclear DNA molecule counts in the entire cell?",
        values,
        values,
        (
            f"减数第二次分裂中期有 {n} 条染色体。",
            f"着丝粒分裂后有 {x} 条染色体，不再计染色单体。",
            f"整个细胞中核 DNA 分子数仍为 {x}。",
        ),
        f"Centromeres split, giving {x} individual chromosomes. The school counting convention records zero attached chromatids and {x} DNA molecules.",
        codes,
    )


def _hb_u06_t01_s1(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    codes = (
        "hb_mendel_hypo_deduct_step_err",
        "hb_control_var_multi_change",
        "hb_blank_vs_mutual_control_err",
    )
    if unseen:
        stem_zh, stem_en = rng.choice(
            (
                (
                    "两组豌豆杂交记录使用相同的高茎和矮茎纯合品系，一组以甲为母本，另一组交换父母本。比较两组结果，能直接检验什么？",
                    "Two reciprocal pea crosses use the same pure lines with tall and short stems. What does comparing the two groups directly test?",
                ),
                (
                    "两组豌豆杂交记录使用相同的紫花和白花纯合品系，一组以甲为母本，另一组交换父母本。比较两组结果，能直接检验什么？",
                    "Two reciprocal pea crosses use the same pure lines with purple and white flowers. What does comparing the two groups directly test?",
                ),
            )
        )
        return _item(
            stem_zh,
            stem_en,
            (
                "亲本性别互换是否影响子代性状",
                "每个性状是否都由两个基因控制",
                "所有豌豆是否都为杂合子",
                "豌豆能否进行无性生殖",
            ),
            (
                "Whether switching parental roles changes progeny phenotype",
                "Whether every trait is controlled by two genes",
                "Whether all peas are heterozygous",
                "Whether peas can reproduce asexually",
            ),
            (
                "正反交使用相同的两个亲本品系。",
                "两组的差别在于各品系充当父本还是母本。",
                "比较子代性状可以检验交换亲本角色的影响。",
            ),
            "The parental lines are held fixed while maternal and paternal roles are exchanged. Comparing offspring tests for a reciprocal difference.",
            codes,
        )
    stem_zh, stem_en = rng.choice(
        (
            (
                "孟德尔用纯种高茎和矮茎豌豆进行杂交。豌豆通常闭花受粉，若母本在接受父本花粉前已有自身花粉完成受精，所得数据会受到什么干扰？",
                "Mendel crossed true-breeding peas with tall and short stems. Peas normally self-pollinate before their flowers open. What bias arises if some ovules of the maternal plant have already been fertilized by its own pollen?",
            ),
            (
                "孟德尔用纯种紫花和白花豌豆进行杂交。豌豆通常闭花受粉，若母本在接受父本花粉前已有自身花粉完成受精，所得数据会受到什么干扰？",
                "Mendel crossed true-breeding peas with purple and white flowers. Peas normally self-pollinate before their flowers open. What bias arises if some ovules of the maternal plant have already been fertilized by its own pollen?",
            ),
        )
    )
    return _item(
        stem_zh,
        stem_en,
        (
            "母本自交子代混入杂交子代",
            "父本自交子代必定混入",
            "母本产生的所有配子都发生突变",
            "母本不再产生卵细胞",
        ),
        (
            "Selfed maternal progeny enter the sample",
            "Selfed paternal progeny necessarily enter the sample",
            "All maternal gametes mutate",
            "The maternal plant stops producing eggs",
        ),
        (
            "豌豆容易在花开放前完成自花传粉。",
            "部分卵细胞若已与自身花粉产生的精子结合，相应种子来自自交。",
            "这些子代会干扰对杂交结果的判断。",
        ),
        "Closed-flower self-pollination can produce selfed seed on the maternal plant. Including such offspring obscures the cross.",
        codes,
    )


def _hb_u06_t01_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    codes = (
        "hb_mendel_hypo_deduct_step_err",
        "hb_exp_conclusion_overreach",
        "hb_concept_wording_causal_gap",
    )
    if unseen:
        stem_zh, stem_en = rng.choice(
            (
                (
                    "孟德尔式的测交记录中，两个表型分别有 98 和 102 株。若假说预测二者等概率，对这份记录的合理评价是什么？",
                    "A Mendelian testcross yielded 98 and 102 plants of two phenotypes. The hypothesis predicts equal probabilities. What is a reasonable inference?",
                ),
                (
                    "孟德尔式的测交记录中，两个表型分别有 204 和 196 株。若假说预测二者等概率，对这份记录的合理评价是什么？",
                    "A Mendelian testcross yielded 204 and 196 plants of two phenotypes. The hypothesis predicts equal probabilities. What is a reasonable inference?",
                ),
            )
        )
        return _item(
            stem_zh,
            stem_en,
            (
                "实测结果与一比一的预测相符，支持假说",
                "未恰好各占一半就应否定假说",
                "仅凭这次记录可证明所有性状均独立遗传",
                "统计实测数就是提出假说",
            ),
            (
                "The counts are consistent with the prediction and support the hypothesis",
                "Any departure from exact equality refutes the hypothesis",
                "This proves independent inheritance for all traits",
                "Counting offspring is the formulation of a hypothesis",
            ),
            (
                "把实测结果与预期比例比较属于检验。",
                "有限样本的实际数量允许存在随机波动。",
                "这里的结果接近一比一，支持所检验的假说。",
            ),
            "Testing compares observations with predictions. Modest sampling fluctuations are consistent with equal probabilities and support the hypothesis.",
            codes,
        )
    stem_zh, stem_en = rng.choice(
        (
            (
                "孟德尔假设杂合子产生两种等量配子，据此预期测交后代中高茎与矮茎个体比例为一比一。尚未观察测交结果，作出这一预测属于哪一步？",
                "Assuming that a heterozygote makes equal numbers of two gamete types, Mendel predicted a one-to-one ratio of tall to short offspring in a testcross before observing them. Which step is this?",
            ),
            (
                "孟德尔假设杂合子产生两种等量配子，据此预期测交后代中显性与隐性个体比例为一比一。尚未观察测交结果，作出这一预测属于哪一步？",
                "Assuming that a heterozygote makes equal numbers of two gamete types, Mendel predicted a one-to-one ratio of dominant to recessive offspring in a testcross before observing them. Which step is this?",
            ),
        )
    )
    return _item(
        stem_zh,
        stem_en,
        ("演绎推理", "提出观察问题", "测交实验检验", "对实测结果做统计"),
        (
            "Deduction",
            "Posing an observational question",
            "Experimental testing",
            "Summarizing observed data",
        ),
        (
            "假说给出杂合子产生的配子类型和比例。",
            "测交亲本中隐性纯合子只产生一种配子。",
            "从假说推演出可检验的子代比例属于演绎推理。",
        ),
        "The hypothesis specifies gamete frequencies. Combining them with the single tester gamete type yields a prediction by deduction.",
        codes,
    )


def _hb_u06_t02_s1(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    codes = (
        "hb_segregation_gamete_vs_zygote",
        "hb_synapsis_crossover_err",
        "hb_mitosis_meiosis_count",
    )
    if unseen:
        return _item(
            "某植物的叶绿体性状主要表现为母系遗传，而核基因 Aa 在配子中约为一比一。为何不能把叶绿体性状的遗传直接套用核基因的分离定律？",
            "A plant has mainly maternal inheritance of a chloroplast trait, while its nuclear Aa locus segregates equally in gametes. Why does Mendelian segregation of nuclear alleles not directly predict the organelle trait?",
            (
                "叶绿体基因不位于细胞核的成对同源染色体上",
                "叶绿体中没有任何 DNA",
                "核基因不会随染色体分离",
                "叶绿体由父母双方平均分给每个配子",
            ),
            (
                "Chloroplast genes are outside the paired nuclear homologs",
                "Chloroplasts have no DNA",
                "Nuclear genes do not segregate with chromosomes",
                "Both parents supply equal chloroplasts to every gamete",
            ),
            (
                "分离定律的细胞学基础涉及成对同源染色体。",
                "叶绿体有自己的 DNA。",
                "叶绿体基因随细胞质遗传的特点还受配子中细胞质来源和分配的影响。",
            ),
            "Segregation of nuclear alleles follows homologs. Chloroplasts have their own DNA, and the inheritance of their genes depends on cytoplasmic contributions.",
            codes,
        )
    stem_zh, stem_en = rng.choice(
        (
            (
                "豌豆一个核基因座的基因型为 Aa，基因座与着丝粒之间不发生互换。正常减数分裂中，A 和 a 进入不同子细胞的直接基础是什么？",
                "A nuclear locus in pea is heterozygous Aa, with no crossing over between that locus and the centromere. What directly separates A and a into different cells during normal meiosis?",
            ),
            (
                "玉米一个核基因座的基因型为 Aa，基因座与着丝粒之间不发生互换。正常减数分裂中，A 和 a 进入不同子细胞的直接基础是什么？",
                "A nuclear locus in maize is heterozygous Aa, with no crossing over between that locus and the centromere. What directly separates A and a into different cells during normal meiosis?",
            ),
        )
    )
    return _item(
        stem_zh,
        stem_en,
        (
            "减数第一次分裂后期同源染色体分离",
            "减数第一次分裂前期核 DNA 再次复制",
            "有丝分裂后期同源染色体配对",
            "受精时雌雄配子随机结合",
        ),
        (
            "Homolog separation at anaphase I",
            "Another round of DNA replication in prophase I",
            "Pairing of homologs at mitotic anaphase",
            "Random union of gametes at fertilization",
        ),
        (
            "等位基因 A 和 a 位于一对同源染色体上。",
            "题设排除了基因座与着丝粒之间的互换。",
            "减数第一次分裂后期同源染色体分离，使两种等位基因分开。",
        ),
        "The alleles are on homologs. With no intervening crossover, separation of homologs at anaphase I separates the alleles.",
        codes,
    )


def _hb_u06_t02_s3(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    codes = (
        "hb_mendel_hypo_deduct_step_err",
        "hb_exp_conclusion_overreach",
        "hb_segregation_gamete_vs_zygote",
    )
    if unseen:
        stem_zh, stem_en = rng.choice(
            (
                (
                    "一头表型显性的公牛与一头隐性纯合母牛生下 2 头显性小牛。假定性状由一对常染色体基因控制且完全显性。能否据此判定公牛是纯合子？",
                    "A bull with a dominant phenotype and a homozygous recessive cow have two calves, all showing the dominant trait. Assume a single autosomal locus with complete dominance. Is the bull proven homozygous?",
                ),
                (
                    "一头表型显性的公牛与一头隐性纯合母牛生下 3 头显性小牛。假定性状由一对常染色体基因控制且完全显性。能否据此判定公牛是纯合子？",
                    "A bull with a dominant phenotype and a homozygous recessive cow have three calves, all showing the dominant trait. Assume a single autosomal locus with complete dominance. Is the bull proven homozygous?",
                ),
                (
                    "一头表型显性的公牛与一头隐性纯合母牛生下 4 头显性小牛。假定性状由一对常染色体基因控制且完全显性。能否据此判定公牛是纯合子？",
                    "A bull with a dominant phenotype and a homozygous recessive cow have four calves, all showing the dominant trait. Assume a single autosomal locus with complete dominance. Is the bull proven homozygous?",
                ),
            )
        )
        return _item(
            stem_zh,
            stem_en,
            (
                "不能，杂合公牛也可能得到这样的有限样本",
                "能，因为杂合公牛的子代必然全部隐性",
                "能，因为杂合公牛无法传递显性基因",
                "不能，因为公牛一定是隐性纯合子",
            ),
            (
                "No, a heterozygous bull can give this small sample",
                "Yes, all offspring of a heterozygote must be recessive",
                "Yes, a heterozygous bull cannot transmit the dominant allele",
                "No, the bull must be homozygous recessive",
            ),
            (
                "显性公牛可能是纯合子或杂合子。",
                "若为杂合子，测交时每头小牛表现显性的概率为二分之一。",
                "有限次都表现显性仍有可能，不能据此确定纯合。",
            ),
            "A heterozygous bull has a one-half chance of a dominant calf on each such mating. All dominant calves in a small sample cannot establish homozygosity.",
            codes,
        )
    stem_zh, stem_en = rng.choice(
        (
            (
                "两株纯合豌豆的某一相对性状不同。性状由一对核基因控制且完全显性，正反交的子一代均表现甲亲本的性状。以下推断何者成立？",
                "Two homozygous pea lines differ in one trait controlled by a single nuclear locus with complete dominance. All offspring in reciprocal crosses resemble parent A. What follows?",
            ),
            (
                "两株纯合番茄的某一相对性状不同。性状由一对核基因控制且完全显性，正反交的子一代均表现甲亲本的性状。以下推断何者成立？",
                "Two homozygous tomato lines differ in one trait controlled by a single nuclear locus with complete dominance. All offspring in reciprocal crosses resemble parent A. What follows?",
            ),
        )
    )
    return _item(
        stem_zh,
        stem_en,
        (
            "甲的性状为显性，子一代为杂合子",
            "甲的性状为隐性，子一代为纯合子",
            "乙的性状为显性，子一代为杂合子",
            "两亲本的基因型相同",
        ),
        (
            "A shows the dominant trait and the offspring are heterozygous",
            "A shows the recessive trait and the offspring are homozygous",
            "B shows the dominant trait and the offspring are heterozygous",
            "The parents have the same genotype",
        ),
        (
            "相对性状不同的两个纯合亲本提供不同的等位基因。",
            "子一代为杂合子。",
            "完全显性时，杂合子表现出的甲亲本性状为显性性状。",
        ),
        "The two pure lines contribute different alleles. The heterozygous offspring display A's phenotype, which is dominant.",
        codes,
    )


def _hb_u06_t03_s1(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    # The three genotypes contribute to the two mating systems in different ways.
    copies = rng.choice((1, 2, 3, 4))
    pop = 2 * copies + 3
    aa = Fraction(1, pop)
    h = Fraction(2 * copies, pop)
    q = aa + h / 2
    selfed = aa + h / 4
    codes = ("hb_selfing_vs_random", "hb_hw_carrier_denom", "hb_segregation_gamete_vs_zygote")
    if unseen:
        return _quantity(
            f"某大群体中 AA、Aa、aa 植株数量之比为 2∶{2*copies}∶1。雌雄配子中各基因型亲本按数量等比例贡献，群体随机交配，无选择。子代 aa 的比例是多少？",
            f"In a large plant population, AA, Aa and aa occur in the ratio 2 to {2*copies} to 1. All plants contribute equally to both gamete pools. With random mating and no selection, what fraction of progeny is aa?",
            (q * q, selfed, q, 2 * q * (1 - q)),
            (
                "随机交配先比较雌雄配子中的等位基因频率。",
                f"aa 亲本只贡献 a，Aa 亲本贡献一半 a，故两类配子中 a 的频率均为 {q}。",
                f"两个配子独立结合，得到 aa 的概率为 {q*q}。",
            ),
            f"Each gamete pool contains a at frequency {q}. Random mating gives aa with probability {q*q}.",
            codes,
        )
    return _quantity(
        f"某群体中 AA、Aa、aa 植株数之比为 2∶{2*copies}∶1。每株自交且贡献等量后代，无选择。子代中 aa 的理论比例是多少？",
        f"A plant population has AA, Aa and aa in the ratio 2 to {2*copies} to 1. Each parent selfs and contributes equally without selection. What is the expected aa fraction?",
        (selfed, q * q, h / 4, q),
        (
            f"aa 亲本贡献的子代全为 aa，占全部子代的 {aa}。",
            f"Aa 自交产生的 aa 占全部子代的 {h/4}。",
            f"群体自交后 aa 的比例为两项之和 {selfed}。",
        ),
        f"Weight the separate selfed families. The aa parents contribute {aa} and heterozygotes contribute {h/4}, for a total of {selfed}.",
        codes,
    )


def _hb_u06_t03_s3(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    n = rng.choice((2, 3, 4, 5, 6))
    power = 2**n
    h = Fraction(2, power + 1)
    codes = ("hb_selfing_vs_random", "hb_lethal_not_renorm", "hb_pedigree_cond_joint_swap")
    if unseen:
        return _quantity(
            f"由 Aa 出发，连续自交 {n} 代，每代在繁殖前淘汰 aa，各存活植株贡献等量后代。第 {n} 代淘汰后再自交一次，在新生子代淘汰前，aa 的比例是多少？",
            f"Start with Aa and self for {n} generations, removing aa before reproduction and giving each survivor equal weight. After selection in generation {n}, self once more. What fraction is aa before the new selection?",
            (h / 4, h / 2, h, Fraction(1, 4 * power)),
            (
                "每次自交后，杂合亲本的后代有一半为杂合子，四分之一被淘汰。",
                f"若上代杂合比例为 H，淘汰后变为 $2H/(4-H)$，从 1 递推 {n} 代得 {h}。",
                f"新生 aa 的比例为该值的四分之一，即 {h/4}。",
            ),
            f"The selected heterozygote frequency follows $H'=2H/(4-H)$ from 1. After {n} rounds it is {h}. One quarter of that gives {h/4}.",
            codes,
        )
    return _quantity(
        f"起始群体全为 Aa。连续自交 {n} 代，每代淘汰全部 aa，剩余亲本贡献相同。第 {n} 代刚淘汰后，杂合子的比例是多少？",
        f"Starting with all Aa, the population selfs for {n} generations. Each generation excludes aa, with equal contribution by survivors. What fraction is heterozygous after selection in generation {n}?",
        (h, Fraction(1, power), h / 2, 1 - h),
        (
            "设繁殖前的杂合比例为 H，自交后杂合子占 H 的一半，aa 占 H 的四分之一。",
            "淘汰 aa 后要除以存活比例，所以新的杂合比例为 $2H/(4-H)$。",
            f"初始 H 为 1，递推 {n} 次后得到 {h}。",
        ),
        f"The Aa fraction before selection is $H/2$ and the surviving fraction is $1-H/4$. Iterating their ratio from 1 gives {h}.",
        codes,
    )


def _hb_u06_t05_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    codes = (
        "hb_epistasis_9331_testcross_err",
        "hb_two_trait_cond_prob",
        "hb_linkage_crossover_indep_err",
    )
    if unseen:
        stem_zh, stem_en = rng.choice(
            (
                (
                    "两个独立位点中，只要有 A 就为甲型，无 A 而有 B 为乙型，双隐性为丙型。双杂合子自交产生 $12:3:1$ 的表型比。改为 AaBb 与 aabb 测交，甲、乙、丙之比是多少？",
                    "Two independent loci give type I with A, type II with B but no A, and type III when both are recessive. Selfing a double heterozygote gives $12:3:1$. What is the I to II to III ratio for AaBb crossed with aabb?",
                ),
                (
                    "两个独立位点中，只要有 A 就为甲型，无 A 而有 B 为乙型，双隐性为丙型。两个 AaBb 个体杂交产生 $12:3:1$ 的表型比。改为 AaBb 与 aabb 测交，甲、乙、丙之比是多少？",
                    "Two independent loci give type I with A, type II with B but no A, and type III when both are recessive. Crossing two AaBb individuals gives $12:3:1$. What is the I to II to III ratio for AaBb crossed with aabb?",
                ),
            )
        )
        return _item(
            stem_zh,
            stem_en,
            ("$2:1:1$", "$12:3:1$", "$1:2:1$", "$1:1:2$"),
            ("$2:1:1$", "$12:3:1$", "$1:2:1$", "$1:1:2$"),
            (
                "从自交变式转到测交时要按四种等可能的配子重新分组。",
                "AB 和 Ab 与 ab 结合都形成甲型。",
                "aB 对应乙型，ab 对应丙型，因此比例为二比一比一。",
            ),
            "The four equally frequent testcross classes regroup by phenotype. AB and Ab yield I, aB yields II and ab yields III.",
            codes,
        )
    stem_zh, stem_en = rng.choice(
        (
            (
                "在豌豆的一个简化模型中，A 和 B 所在位点独立分配，仅 A 和 B 都存在才形成有色表型。双杂合子自交有色与无色约为 $9:7$，该双杂合子与双隐性纯合子测交时有色与无色之比是多少？",
                "In a simplified pea model, independently assorting loci require both A and B for pigment. Selfing a double heterozygote gives a $9:7$ ratio of pigmented to unpigmented offspring. What is the testcross ratio in the same order?",
            ),
            (
                "在玉米的一个简化模型中，A 和 B 所在位点独立分配，仅 A 和 B 都存在才形成有色表型。双杂合子自交有色与无色约为 $9:7$，该双杂合子与双隐性纯合子测交时有色与无色之比是多少？",
                "In a simplified maize model, independently assorting loci require both A and B for pigment. Selfing a double heterozygote gives a $9:7$ ratio of pigmented to unpigmented offspring. What is the testcross ratio in the same order?",
            ),
        )
    )
    return _item(
        stem_zh,
        stem_en,
        ("$1:3$", "$9:7$", "$3:1$", "$1:1$"),
        ("$1:3$", "$9:7$", "$3:1$", "$1:1$"),
        (
            "双杂合子的四种配子等可能。",
            "测交的另一亲本只能提供 ab 配子。",
            "只有 AB 与 ab 结合得到有色子代，所以比例为一比三。",
        ),
        "The tester supplies ab. Only AB among four equally likely gametes complements it to give pigment, yielding one pigmented to three unpigmented.",
        codes,
    )


def _hb_u06_t06_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    codes = ("hb_lethal_not_renorm", "hb_selfing_vs_random", "hb_two_trait_cond_prob")
    if unseen:
        state = rng.choice(("AABB", "aabb"))
        first, second = state[:2], state[2:]
        return _quantity(
            f"两个常染色体位点独立遗传，AaBb 与 AaBb 交配。凡在第一位点为 {first} 或在第二位点为 {second} 的胚胎均不能存活，其余全部存活。存活子代中 AaBb 的比例是多少？",
            f"In AaBb by AaBb with two independent autosomal loci, a genotype of {first} at the first locus or {second} at the second is lethal. All others survive. What fraction of survivors is AaBb?",
            (Fraction(4, 9), Fraction(1, 4), Fraction(9, 16), Fraction(2, 3)),
            (
                "每个位点都有一种纯合子致死，杂合子在该位点的存活个体中占三分之二。",
                "两位点独立，且存活要求两处各自满足条件。",
                "两个条件概率相乘，双杂合子在存活个体中占九分之四。",
            ),
            "At each locus two of the three surviving parts are heterozygotes. Independence gives four ninths for the double heterozygote.",
            codes,
        )
    lethal = rng.choice(("aa", "AA"))
    return _quantity(
        f"杂合子 Aa 之间交配，只有 {lethal} 胚胎致死。第一代存活个体随机交配，雌雄基因型频率相同，第二代仍有相同的纯合致死效应。第二代存活个体中 Aa 的比例是多少？",
        f"An Aa by Aa cross has only {lethal} embryonic lethality. The survivors mate randomly, with identical genotype frequencies in both sexes. The same lethality acts again. What fraction of second-generation survivors is Aa?",
        (Fraction(1, 2), Fraction(4, 9), Fraction(2, 3), Fraction(1, 3)),
        (
            "第一代存活个体中 Aa 占三分之二，致死纯合子所对应等位基因的频率为三分之一。",
            "随机交配后 Aa 占合子的九分之四，致死纯合子占九分之一。",
            "在八份存活个体中有四份杂合子，所求为二分之一。",
        ),
        "The allele associated with the lethal homozygote has frequency one third. The next zygotes are four ninths heterozygous and eight ninths viable, so half the survivors are heterozygous.",
        codes,
    )


def _hb_u06_t06_s4(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    codes = (
        "hb_lethal_not_renorm",
        "hb_segregation_gamete_vs_zygote",
        "hb_blank_vs_mutual_control_err",
    )
    if unseen:
        return _item(
            "在一对基因控制的性状中，Aa 与 aa 互为父母本的两组杂交，存活后代均为 Aa 与 aa 各半。Aa 自交所得存活个体中 Aa 与 aa 为二比一，未发现 AA。若只考虑一种致死或败育机制，哪项最符合？",
            "Reciprocal crosses between Aa and aa give equal surviving Aa and aa progeny. Selfed Aa plants yield surviving Aa and aa in a two-to-one ratio and no AA. Which single viability effect fits?",
            ("AA 合子致死", "所有 A 雄配子败育", "所有 a 雌配子败育", "Aa 杂合子致死"),
            (
                "Lethality of AA zygotes",
                "Loss of all A-bearing pollen",
                "Loss of all a-bearing eggs",
                "Lethality of heterozygous zygotes",
            ),
            (
                "正反交中 Aa 均能传递两种等位基因。",
                "自交时原本的 AA、Aa、aa 比例为一比二比一。",
                "只有 AA 这一合子类型未存活可解释两组资料。",
            ),
            "Both gamete types succeed in reciprocal crosses. Removing AA from the selfed one-to-two-to-one ratio leaves two Aa per aa.",
            codes,
        )
    return _item(
        "某植物 A 对 a 完全显性。若只有含 A 的雄配子全部败育，雌配子和合子均正常，Aa 作父本与 aa 作母本的杂交和二者的反交中，显性子代比例依次是多少？",
        "A is completely dominant over a. Only A-bearing male gametes are inviable. Female gametes and zygotes are viable. What fraction is dominant with Aa as pollen parent and aa as maternal parent, then in the reciprocal cross?",
        ("0 和 $1/2$", "$1/2$ 和 0", "两组均为 $1/2$", "两组均为 0"),
        ("0 and $1/2$", "$1/2$ and 0", "$1/2$ in both", "0 in both"),
        (
            "Aa 作父本时能受精的雄配子只含 a。",
            "反交时杂合母本能产生等量的 A 和 a 雌配子。",
            "所以父母本互换会使显性子代比例由零变为二分之一。",
        ),
        "Only a pollen succeeds from the heterozygote. In the reciprocal cross the heterozygous mother contributes A half the time.",
        codes,
    )


def _hb_u06_t07_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    codes = (
        "hb_sex_limited_vs_influenced_err",
        "hb_sex_linked_pedigree",
        "hb_segregation_gamete_vs_zygote",
    )
    if unseen:
        return _item(
            "一项从性遗传资料显示，常染色体杂合子 Hh 雄性有角、雌性无角，hh 两性均无角。Hh 与 hh 交配，雌雄比例相等。子代中有角雄性占全部子代的多少？",
            "In a sex-influenced autosomal trait, Hh males have horns while Hh females and both sexes of hh lack horns. In an Hh by hh cross with equal sex probabilities, what fraction of all offspring are horned males?",
            ("$1/4$", "$1/2$", "$3/4$", "0"),
            ("$1/4$", "$1/2$", "$3/4$", "0"),
            (
                "杂合亲本传出 H 的概率为二分之一。",
                "子代为雄性的概率也为二分之一。",
                "两个条件独立，同时满足的概率为四分之一。",
            ),
            "An offspring must both inherit H and be male. The two independent probabilities of one half give one quarter.",
            codes,
        )
    stem_zh, stem_en = rng.choice(
        (
            (
                "某动物斑纹由一对常染色体基因控制。HH 均为深色，hh 均为浅色，Hh 雄性深色而雌性浅色。Hh 与 Hh 交配，雄性中及雌性中深色个体的比例分别是多少？",
                "A single autosomal locus controls marking color. HH is dark and hh light in both sexes. Hh is dark in males and light in females. In an Hh by Hh cross, what fractions of males and females, respectively, are dark?",
            ),
            (
                "某动物毛色由一对常染色体基因控制。HH 均为深色，hh 均为浅色，Hh 雄性深色而雌性浅色。Hh 与 Hh 交配，雄性中及雌性中深色个体的比例分别是多少？",
                "A single autosomal locus controls coat color. HH is dark and hh light in both sexes. Hh is dark in males and light in females. In an Hh by Hh cross, what fractions of males and females, respectively, are dark?",
            ),
        )
    )
    return _item(
        stem_zh,
        stem_en,
        ("$3/4$ 和 $1/4$", "$1/4$ 和 $3/4$", "两者均为 $1/2$", "两者均为 $3/4$"),
        ("$3/4$ and $1/4$", "$1/4$ and $3/4$", "$1/2$ for both", "$3/4$ for both"),
        (
            "常染色体基因在两性中的基因型比例均为一比二比一。",
            "雄性中 HH 和 Hh 都为深色，合计四分之三。",
            "雌性只有 HH 为深色，占四分之一，这是从性遗传的情形。",
        ),
        "Each sex has the same one-to-two-to-one genotype ratio. Males show the dark phenotype with HH or Hh, females only with HH.",
        codes,
    )


def _hb_u06_t08_s1(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    codes = (
        "hb_mendel_hypo_deduct_step_err",
        "hb_exp_conclusion_overreach",
        "hb_sex_linked_pedigree",
    )
    if unseen:
        return _item(
            "摩尔根用果蝇眼色与性别的遗传关系提出白眼基因位于 X 染色体上。若从该假说先推算后代眼色与性别的组合，再与实测结果比较，这一过程体现什么方法？",
            "Morgan proposed an X-linked white-eye allele in flies. What method is illustrated by predicting combinations of eye color and sex from the hypothesis and then comparing them with observations?",
            ("假说演绎法", "只凭类比作出最终判定", "直接观察核苷酸序列", "由出现频数定义显隐性"),
            (
                "Hypothetico-deductive testing",
                "A final decision from analogy alone",
                "Direct nucleotide sequencing",
                "Defining dominance by frequency",
            ),
            (
                "摩尔根提出白眼基因位于 X 染色体上的假说。",
                "从该假说预测特定杂交组合的结果属于演绎。",
                "将预测与观察比较，构成对假说的实验检验。",
            ),
            "The proposed location implies testable cross outcomes. Comparing the predictions with observations tests the hypothesis.",
            codes,
        )
    return _item(
        "萨顿注意到等位基因的分离与同源染色体的分离有平行关系。据此提出基因位于染色体上，所用的主要推理方式是什么？",
        "Sutton noted parallels between allele segregation and homolog separation. What reasoning led to the proposed location of genes on chromosomes?",
        ("类比推理", "通过直接观察分辨单个基因", "只做数量平均", "由测交结果直接读取 DNA 序列"),
        (
            "Reasoning by analogy",
            "Direct visual identification of individual genes",
            "Averaging counts alone",
            "Reading a DNA sequence from a testcross",
        ),
        (
            "已观察到的是基因与染色体在传递行为上的平行关系。",
            "由这些相似性推测两者的联系属于类比推理。",
            "基因定位的假说还需要独立证据检验。",
        ),
        "The similar behavior suggested a relationship by analogy. Independent tests were needed to establish the proposed location.",
        codes,
    )


def _hb_u06_t08_s3(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    codes = (
        "hb_xy_zw_homolog_region_err",
        "hb_sex_linked_pedigree",
        "hb_blank_vs_mutual_control_err",
    )
    if unseen:
        return _item(
            "果蝇红眼对白眼完全显性，基因可能位于常染色体或 X 非同源区。仅有纯合红眼雌蝇与白眼雄蝇交配的记录，子一代两性均红眼。能否据此排除其中一种定位？",
            "Red eyes dominate white. The fly locus is autosomal or on the nonhomologous part of X. A homozygous red female crossed with a white male yields red offspring of both sexes. Does this exclude either location?",
            (
                "不能，两种假说均预测两性全红眼",
                "能，只能是常染色体遗传",
                "能，只能是伴 X 遗传",
                "能，两种定位均被排除",
            ),
            (
                "No, both hypotheses predict red offspring of both sexes",
                "Yes, only autosomal inheritance fits",
                "Yes, only X linkage fits",
                "Yes, both locations are excluded",
            ),
            (
                "常染色体假说下，子一代为红眼杂合子。",
                "伴 X 假说下，两性子代都从纯合红眼母本获得红眼等位基因。",
                "这一杂交结果相同，缺少反交等进一步证据。",
            ),
            "An autosomal cross gives red heterozygotes. Under X linkage all receive a red allele from their mother. A reciprocal cross can distinguish these possibilities.",
            codes,
        )
    return _item(
        "果蝇红眼对白眼完全显性。基因只可能位于常染色体或 X 非同源区。白眼雌蝇与来自纯合红眼品系的雄蝇交配，女儿全红眼、儿子全白眼。该结果支持哪种定位？",
        "Red eyes are completely dominant to white in flies. The locus is either autosomal or on the nonhomologous part of X. A white-eyed female and a male from a pure red line have all red daughters and all white sons. Which location is supported?",
        ("位于 X 非同源区", "位于常染色体", "位于 Y 非同源区", "只存在于细胞质"),
        ("Nonhomologous region of X", "Autosome", "Nonhomologous region of Y", "Cytoplasm only"),
        (
            "若为常染色体遗传，纯合亲本的子一代应均为红眼。",
            "若基因在 X 非同源区，儿子从母亲获得白眼等位基因，女儿从父亲获得红眼等位基因。",
            "在题设的两种可能中，后者与实验资料相符。",
        ),
        "An autosomal pure-line cross would give red offspring of both sexes. Sons receive their X from the mother, while daughters also inherit the paternal red allele, supporting X linkage.",
        codes,
    )


def _hb_u06_t09_s1(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    codes = ("hb_sex_linked_pedigree", "hb_xy_zw_homolog_region_err", "hb_pedigree_cond_joint_swap")
    if unseen:
        stem_zh, stem_en = rng.choice(
            (
                (
                    "某性状由 Y 染色体非同源区上的单个基因决定，完全外显，无新突变。表现该性状的男性有 2 个儿子和一个女儿。哪些子女从他那里获得相应基因？",
                    "A fully penetrant trait maps to the nonhomologous region of Y. An affected father has two sons and a daughter. Without new mutations, which children inherit the allele from him?",
                ),
                (
                    "某性状由 Y 染色体非同源区上的单个基因决定，完全外显，无新突变。表现该性状的男性有 3 个儿子和一个女儿。哪些子女从他那里获得相应基因？",
                    "A fully penetrant trait maps to the nonhomologous region of Y. An affected father has three sons and a daughter. Without new mutations, which children inherit the allele from him?",
                ),
                (
                    "某性状由 Y 染色体非同源区上的单个基因决定，完全外显，无新突变。表现该性状的男性有 4 个儿子和一个女儿。哪些子女从他那里获得相应基因？",
                    "A fully penetrant trait maps to the nonhomologous region of Y. An affected father has four sons and a daughter. Without new mutations, which children inherit the allele from him?",
                ),
            )
        )
        return _item(
            stem_zh,
            stem_en,
            ("全部儿子，女儿没有", "全部女儿，儿子没有", "全部子女", "半数儿子和半数女儿"),
            (
                "All sons and no daughters",
                "All daughters and no sons",
                "All children",
                "Half of each sex",
            ),
            (
                "伴 Y 遗传的基因在 Y 的非同源区。",
                "父亲把 Y 传给儿子，把 X 传给女儿。",
                "所以每个儿子都得到该基因，女儿得不到。",
            ),
            "Fathers transmit Y to sons and X to daughters. Every son and no daughter receives this Y-linked allele.",
            codes,
        )
    return _item(
        "在完全外显、无新突变的伴 X 隐性遗传病家系中，某女性患病。只考虑 X 非同源区的一个基因，哪一项是她的父亲和儿子必须满足的条件？",
        "A woman has a fully penetrant X-linked recessive condition. The locus lies outside the pseudoautosomal region and there are no new mutations. What must hold for her father and sons?",
        (
            "父亲患病，所有儿子患病",
            "父亲未患病，所有儿子患病",
            "父亲患病，儿子均未患病",
            "父亲未患病，儿子均未患病",
        ),
        (
            "Her father and all her sons are affected",
            "Her father is unaffected and all her sons are affected",
            "Her father is affected and none of her sons is affected",
            "Her father and all her sons are unaffected",
        ),
        (
            "该女性的两条 X 染色体都带隐性致病基因。",
            "其中一条来自父亲，因此父亲患病。",
            "每个儿子的 X 都由她提供，故儿子都患病。",
        ),
        "Both X chromosomes carry the recessive allele. Her father provided one and each son receives one, so her father and all sons are affected.",
        codes,
    )


def _hb_u06_t10_s1(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    codes = ("hb_sex_linked_pedigree", "hb_exp_conclusion_overreach", "hb_pedigree_cond_joint_swap")
    if unseen:
        return _item(
            "某完全外显的单基因病系谱中，患病父亲与未患病母亲有一个患病儿子和一个未患病女儿。若无新突变，以下哪种遗传方式肯定不符合？",
            "A fully penetrant single-gene condition affects a father and his son but spares the mother and daughter. With no new mutations, which mode is excluded?",
            ("伴 X 显性遗传", "常染色体显性遗传", "常染色体隐性遗传", "伴 X 隐性遗传"),
            (
                "X-linked dominant",
                "Autosomal dominant",
                "Autosomal recessive",
                "X-linked recessive",
            ),
            (
                "父亲把自己的 X 染色体传给全部女儿。",
                "若为伴 X 显性遗传，患病父亲的女儿均应患病。",
                "系谱中有未患病女儿，故排除该方式。",
            ),
            "An affected father with an X-linked dominant allele transmits it to every daughter. The unaffected daughter contradicts this model.",
            codes,
        )
    return _item(
        "某系谱中，未患病的父母生有一个患病儿子和一个未患病女儿。假定完全外显、无新突变，仅考虑常染色体或 X 非同源区的单基因遗传。仍有哪些可能？",
        "In a pedigree two unaffected parents have an affected son and an unaffected daughter. Assume full penetrance, no new mutations and a single autosomal or X-linked locus outside pseudoautosomal regions. What remains possible?",
        ("常染色体隐性和伴 X 隐性", "只有常染色体显性", "只有伴 X 显性", "常染色体显性和伴 X 显性"),
        (
            "Autosomal recessive and X-linked recessive",
            "Only autosomal dominant",
            "Only X-linked dominant",
            "Autosomal dominant and X-linked dominant",
        ),
        (
            "双亲均未患病，按题设可排除两种显性方式。",
            "两个常染色体隐性携带者可能生出患病儿子。",
            "伴 X 隐性携带者母亲与未患病父亲也有这种可能，现有信息尚不能唯一判型。",
        ),
        "The parents exclude the dominant models. Two autosomal carriers or an X-linked carrier mother with an unaffected father could produce this family.",
        codes,
    )


def _hb_u06_t10_s3(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    codes = ("hb_pedigree_cond_joint_swap", "hb_sex_linked_pedigree", "hb_two_trait_cond_prob")
    if unseen:
        return _item(
            "某伴 X 隐性病家系中，母亲为杂合携带者，父亲未患病。假设完全外显，男女性别等概率。已知子代是男孩时患病的概率与全部子代中患病男孩的概率依次是多少？",
            "A woman carries a fully penetrant X-linked recessive condition and the father is unaffected. Sexes are equally likely. What are the disease probability among sons and the probability of an affected son among all births, in order?",
            ("$1/2$ 和 $1/4$", "$1/4$ 和 $1/2$", "$1/2$ 和 $1/2$", "$1/4$ 和 $1/4$"),
            ("$1/2$ and $1/4$", "$1/4$ and $1/2$", "$1/2$ and $1/2$", "$1/4$ and $1/4$"),
            (
                "男孩的 X 染色体来自母亲。",
                "母亲把带致病基因的 X 传给男孩的概率为二分之一。",
                "求全部子代中患病男孩的概率，还要乘以男孩的概率，得到四分之一。",
            ),
            "Sons receive their X from their mother, so half inherit the allele. Multiplying by the chance of a boy gives one quarter of all births.",
            codes,
        )
    return _item(
        "一对夫妇均为某常染色体隐性病的杂合携带者，完全外显。男女性别等概率且与该病独立。下一胎是患病男孩的概率与已知是男孩时患病的概率依次是多少？",
        "Both parents carry a fully penetrant autosomal recessive condition. Sex is independent and equally likely. What are the chance of an affected boy among all births and the chance of disease given a boy, in that order?",
        ("$1/8$ 和 $1/4$", "$1/4$ 和 $1/8$", "$1/4$ 和 $1/4$", "$1/8$ 和 $1/2$"),
        ("$1/8$ and $1/4$", "$1/4$ and $1/8$", "$1/4$ and $1/4$", "$1/8$ and $1/2$"),
        (
            "两个携带者生育患儿的概率为四分之一。",
            "患病男孩是联合事件，再乘二分之一得到八分之一。",
            "已知是男孩时患病概率仍为四分之一。",
        ),
        "Disease probability is one quarter. The joint probability includes a factor of one half for sex, while conditioning on male sex leaves the one-quarter risk unchanged.",
        codes,
    )


def _hb_u06_t11_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    p = Fraction(1, rng.choice((3, 4, 5)))
    q = Fraction(1, rng.choice((6, 8, 10)))
    joint = p * q
    any_disease = p + q - joint
    one = any_disease - joint
    codes = (
        "hb_two_trait_cond_prob",
        "hb_pedigree_cond_joint_swap",
        "hb_concept_wording_causal_gap",
    )
    if unseen:
        return _quantity(
            f"某夫妇子代患甲病、乙病的概率分别为 {p}、{q}，两病独立遗传。子代至少患一病的概率是多少？",
            f"The probabilities of two independently inherited diseases in a child are {p} and {q}. What is the chance of at least one disease?",
            (any_disease, one, p + q, joint),
            (
                f"独立遗传时两病均患的概率为 {joint}。",
                "两个患病概率相加会把同时患两病的部分重复计算一次。",
                f"减去重复部分，至少患一病的概率为 {any_disease}。",
            ),
            f"Add the probabilities and subtract the overlap {joint} once, giving {any_disease}.",
            codes,
        )
    return _quantity(
        f"两种疾病独立遗传。某夫妇子代患甲病的概率为 {p}，患乙病的概率为 {q}。子代只患一病的概率是多少？",
        f"A child has probabilities {p} and {q} of two independently inherited diseases. What is the probability of exactly one disease?",
        (one, any_disease, p + q, joint),
        (
            f"只患甲病的概率为 {p*(1-q)}。",
            f"只患乙病的概率为 {q*(1-p)}。",
            f"两种情形互斥，概率相加得到 {one}。",
        ),
        f"Add the disjoint probabilities {p*(1-q)} and {q*(1-p)} to obtain {one}.",
        codes,
    )


def _hb_u06_t12_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    d = rng.choice((4, 5, 8, 10, 20, 25))
    q = Fraction(1, d)
    hetero = 2 * q * (1 - q)
    carrier = hetero / (1 - q * q)
    codes = ("hb_hw_carrier_denom", "hb_pedigree_cond_joint_swap", "hb_two_trait_cond_prob")
    if unseen:
        return _quantity(
            f"遗传平衡人群中某完全外显的常染色体隐性病患病率为 $1/{d*d}$。一名已知的杂合携带者与从未患病人群中随机抽取的无亲缘关系者婚配。子代患此病的概率是多少？",
            f"A fully penetrant autosomal recessive disorder has prevalence $1/{d*d}$ at Hardy–Weinberg equilibrium. One parent is a known carrier, the other unrelated and randomly chosen among unaffected individuals. What is the risk to a child?",
            (carrier / 4, hetero / 4, carrier, q / 2),
            (
                f"由患病率开平方得到致病基因频率 {q}。",
                f"遗传平衡人群中，未患病者为携带者的条件概率为 {carrier}。",
                f"双亲均为携带者时患儿概率为四分之一，故所求为 {carrier/4}。",
            ),
            f"The allele frequency is {q}. The unrelated unaffected parent is a carrier with probability {carrier}. Multiply by one quarter to get {carrier/4}.",
            codes,
        )
    return _quantity(
        f"某遗传平衡人群中，完全外显的常染色体隐性病患病率为 $1/{d*d}$。在未患病者中随机抽取一人，求其为杂合携带者的条件概率。",
        f"A fully penetrant autosomal recessive condition has frequency $1/{d*d}$ in a population at Hardy–Weinberg equilibrium. What is the conditional carrier frequency among unaffected individuals?",
        (carrier, hetero, q, 2 * q),
        (
            f"致病基因频率为 {q}。",
            f"杂合子占全部人群的 {hetero}，未患病者占 {1-q*q}。",
            f"以未患病者为分母，杂合携带概率为 {carrier}。",
        ),
        f"Divide the heterozygote frequency {hetero} by the unaffected fraction {1-q*q}. The result is {carrier}.",
        codes,
    )


def _hb_u07_t01_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    codes = (
        "hb_phage_32p_35s_centrifuge_err",
        "hb_exp_conclusion_overreach",
        "hb_control_var_multi_change",
    )
    if unseen:
        return _item(
            "两组经典噬菌体示踪记录都以本组总信号为 100%。甲的主要信号与细菌同在，乙的主要信号与外壳同在。为什么不能把两组信号相加，当作 DNA 的相对含量？",
            "Two classic phage tracer records each normalize their own signal to 100%. Most A signal accompanies bacteria and most B signal accompanies coats. Why can their percentages not be added to give the DNA mass fraction?",
            (
                "两组追踪不同成分，各自以本组总信号为分母",
                "两组均仅示踪 DNA",
                "两组均仅示踪蛋白质",
                "所有放射性百分数都等于分子的质量百分数",
            ),
            (
                "Different components are tracked with separate denominators",
                "Both labels track only DNA",
                "Both labels track only protein",
                "Every radioactive percentage is a molecular mass fraction",
            ),
            (
                "磷和硫分别示踪不同的成分。",
                "每组信号百分数表示本组标记物的分布。",
                "分母不同，不能把两个百分数相加解释为 DNA 的质量分数。",
            ),
            "The two tracers follow different components. Fractions normalized separately to each group's signal cannot be added to obtain a DNA mass fraction.",
            codes,
        )
    return _item(
        "经典噬菌体实验记录中，甲组标记 DNA 骨架，乙组标记外壳蛋白中的含硫氨基酸。在理想模型中，哪一组示踪信息与主要放射性位置相符？",
        "In the classic phage study, group A tracked the DNA backbone and group B tracked sulfur-containing residues in coat proteins. Which label and main signal location match the idealized results?",
        (
            "甲为磷 32，主要在含细菌的沉淀物",
            "甲为硫 35，主要在含细菌的沉淀物",
            "乙为磷 32，主要在上清液",
            "乙为硫 35，主要在含细菌的沉淀物",
        ),
        (
            "A used phosphorus-32, mostly in the bacterial pellet",
            "A used sulfur-35, mostly in the bacterial pellet",
            "B used phosphorus-32, mostly in the supernatant",
            "B used sulfur-35, mostly in the bacterial pellet",
        ),
        (
            "DNA 的磷酸骨架可由磷 32 示踪。",
            "进入细菌的 DNA 主要随细菌出现在沉淀物中。",
            "蛋白质外壳的硫 35 信号则主要出现在上清液中。",
        ),
        "Phosphorus-32 follows phage DNA into bacteria in the pellet. Sulfur-35 follows the coats mainly in the supernatant.",
        codes,
    )


def _hb_u07_t02_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    dna = rng.choice(("TACCGT", "CGTATA", "ACTGCT", "GATTGC", "TCTAAC"))
    coding = dna.translate(str.maketrans("ATCG", "TAGC"))
    mrna = coding.replace("T", "U")
    codes = ("hb_strand_dir_unreversed", "hb_dna_base_pair_swap", "hb_transcription_codon_mix")
    if unseen:
        seq = coding[::-1]
        stem = f"某段 DNA 的非模板链即编码链按 3′ 到 5′ 写为 {seq}。不计加工，相应 mRNA 按 5′ 到 3′ 应读作什么？"
        en = f"The DNA coding strand reads {seq} from 3′ to 5′. Ignoring processing, what is the mRNA in the 5′ to 3′ direction?"
        steps = (
            f"先改写编码链方向，从 5′ 到 3′ 得到 {coding}。",
            "编码链与转录产物同向对应，mRNA 用 U 代替 T。",
            f"答案为 {mrna}。",
        )
    else:
        stem = f"某段 DNA 的模板链按 3′ 到 5′ 写为 {dna}。不计加工，转录得到的 mRNA 按 5′ 到 3′ 应读作什么？"
        en = f"A template DNA segment reads {dna} from 3′ to 5′. Ignoring processing, what is the transcribed mRNA, read 5′ to 3′?"
        steps = (
            "模板链与 mRNA 反向平行。",
            "按碱基互补配对，模板链上的 A 与 U 配对，T 与 A 配对。",
            f"从 5′ 到 3′ 得到 {mrna}。",
        )
    vals = (mrna, mrna[::-1], dna.replace("T", "U"), coding)
    return _item(
        stem,
        en,
        vals,
        vals,
        steps,
        f"The coding strand is {coding} in the 5′ to 3′ direction. Substituting U for T gives {mrna}, complementary to the template.",
        codes,
    )


def _hb_u07_t09_s3(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    codes = (
        "hb_mutation_vs_recomb_err",
        "hb_synapsis_crossover_err",
        "hb_gene_mut_phenotype_change",
    )
    if unseen:
        return _item(
            "资料甲显示基因内一个碱基对被另一碱基对替换，资料乙显示减数第一次分裂前期同源染色体非姐妹染色单体在同一位置交换对应片段，形成新的等位基因组合。甲、乙分别是什么？",
            "Record A shows a base pair substitution in a gene. Record B shows reciprocal exchange of corresponding segments between nonsister chromatids of homologs in prophase I, producing new allele combinations. How are these classified?",
            (
                "基因突变、基因重组",
                "基因重组、基因突变",
                "染色体数目变异、基因突变",
                "基因重组、染色体易位",
            ),
            (
                "Mutation and recombination",
                "Recombination and mutation",
                "Chromosome number change and mutation",
                "Recombination and translocation",
            ),
            (
                "甲改变了一个基因的碱基序列，属于基因突变。",
                "乙属于同源染色体非姐妹染色单体的互换。",
                "形成新的等位基因组合属于基因重组。",
            ),
            "A changes a gene sequence. B reshuffles existing alleles by crossing over between homologous chromosomes.",
            codes,
        )
    return _item(
        "原有 A 和 a、B 和 b 两对等位基因位于非同源染色体上。正常减数分裂中，哪一事件可造成这两对基因的重组？",
        "Loci A/a and B/b are on different chromosome pairs. Which event generates recombination of their alleles in ordinary meiosis?",
        (
            "减数第一次分裂后期非同源染色体自由组合",
            "有丝分裂后期姐妹染色单体平均分开",
            "转录时合成 mRNA",
            "翻译时形成肽键",
        ),
        (
            "Independent assortment of nonhomologous chromosomes at anaphase I",
            "Equal segregation of sister chromatids at mitotic anaphase",
            "Transcription of mRNA",
            "Formation of peptide bonds during translation",
        ),
        (
            "两对基因位于不同的同源染色体对上。",
            "减数第一次分裂时，不同对的同源染色体分离方向相互独立。",
            "原有等位基因因而形成新组合，不需要发生基因突变。",
        ),
        "Independent orientation of homolog pairs followed by segregation allows new combinations of existing alleles without mutation.",
        codes,
    )


def _hb_u08_t01_s1(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    codes = ("hb_internal_env_component_err", "hb_osmosis_conc_dir_err", "hb_water_salt_func_mix")
    if unseen:
        return _item(
            "人体某物质从红细胞内释放到血浆后，其所在区室发生改变。按正常生理位置，以下哪一项属于内环境成分？",
            "A substance moving from inside a red cell to plasma changes compartments. Which listed substance is in the internal environment at its normal location?",
            ("血浆中的葡萄糖", "红细胞内的血红蛋白", "小肠腔中的消化酶", "线粒体内的呼吸酶"),
            (
                "Plasma glucose",
                "Hemoglobin inside red cells",
                "Digestive enzymes in the intestinal lumen",
                "Respiratory enzymes in mitochondria",
            ),
            (
                "内环境包括血浆、组织液、淋巴液等细胞外液。",
                "红细胞和线粒体内部均不在这个范围内。",
                "消化道腔与外界相通，只有血浆中的葡萄糖符合这里的条件。",
            ),
            "Extracellular fluid includes plasma. The interior of a red cell, mitochondria and the gut lumen are outside this compartment.",
            codes,
        )
    stem_zh, stem_en = rng.choice(
        (
            (
                "正常人体骨骼肌周围的组织液与血浆、淋巴液之间，哪一组方向符合教材的内环境交换模型？",
                "In the textbook model for healthy skeletal muscle, what is the direction of exchange between plasma, interstitial fluid and lymph?",
            ),
            (
                "正常人体皮下结缔组织周围的组织液与血浆、淋巴液之间，哪一组方向符合教材的内环境交换模型？",
                "In the textbook model for healthy subcutaneous connective tissue, what is the direction of exchange between plasma, interstitial fluid and lymph?",
            ),
        )
    )
    return _item(
        stem_zh,
        stem_en,
        (
            "血浆与组织液双向交换，部分组织液进入毛细淋巴管",
            "血浆只能流向组织液，淋巴液直接流入组织细胞",
            "组织液全部进入细胞，细胞内液直接变成血浆",
            "毛细淋巴管中的液体单向流回组织间隙",
        ),
        (
            "Two-way plasma and tissue fluid exchange, with some tissue fluid entering lymphatic capillaries",
            "Plasma only moves into tissue fluid and lymph directly enters cells",
            "All tissue fluid enters cells and cytosol becomes plasma directly",
            "Lymphatic capillaries drain only back into tissue spaces",
        ),
        (
            "血浆与组织液之间可以双向交换物质。",
            "部分组织液进入毛细淋巴管，成为淋巴液。",
            "淋巴液经淋巴循环回流到血液，三者共同参与内环境的物质交换。",
        ),
        "Plasma and interstitial fluid exchange substances. Some interstitial fluid becomes lymph and returns to the venous circulation.",
        codes,
    )


def _hb_u08_t04_s1(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    codes = ("hb_action_potential_ion", "hb_transport_energy_carrier", "hb_graph_axis_unit_misread")
    if unseen:
        return _item(
            "某离体神经纤维膜内电位由负值迅速升高并越过零点，这是典型动作电位的上升阶段。此时主导的离子流和跨膜方式是什么？",
            "A nerve fiber's membrane potential rapidly rises from a negative value through zero during a typical action potential. Which ion flux and transport mode dominate this phase?",
            (
                "$\\text{Na}^+$ 经通道内流，协助扩散",
                "$\\text{Na}^+$ 经泵内流，主动运输",
                "$\\text{K}^+$ 经通道外流，协助扩散",
                "$\\text{K}^+$ 经泵外流，主动运输",
            ),
            (
                "$\\text{Na}^+$ influx through channels by facilitated diffusion",
                "$\\text{Na}^+$ influx via a pump by active transport",
                "$\\text{K}^+$ efflux through channels by facilitated diffusion",
                "$\\text{K}^+$ efflux via a pump by active transport",
            ),
            (
                "动作电位上升时膜对钠离子的通透性增大。",
                "钠离子顺电化学梯度经钠通道内流。",
                "这种跨膜方式属于协助扩散。",
            ),
            "During the upstroke, open sodium channels permit sodium influx down its electrochemical gradient. This is facilitated diffusion.",
            codes,
        )
    return _item(
        "典型神经纤维的静息电位主要取决于钾离子，动作电位上升的峰值主要受钠离子影响。分别适度提高细胞外钾离子浓度、降低细胞外钠离子浓度，其余条件不变且仍可兴奋。两次变化各有什么影响？",
        "A typical resting nerve membrane is mainly permeable to potassium. Sodium entry dominates the action potential peak. In separate trials extracellular potassium rises modestly or extracellular sodium falls, with excitability retained. How do resting potential magnitude and peak voltage change, respectively?",
        (
            "静息电位绝对值减小，动作电位峰值降低",
            "静息电位绝对值增大，动作电位峰值升高",
            "静息电位绝对值增大，动作电位峰值降低",
            "静息电位绝对值减小，动作电位峰值升高",
        ),
        (
            "Smaller resting magnitude and lower peak",
            "Larger resting magnitude and higher peak",
            "Larger resting magnitude and lower peak",
            "Smaller resting magnitude and higher peak",
        ),
        (
            "外液钾离子浓度升高使钾离子外流的驱动力减弱。",
            "静息电位趋向较少负值，绝对值减小。",
            "外液钠离子浓度降低使钠离子内流的驱动力减弱，动作电位峰值降低。",
        ),
        "More external potassium reduces the driving force for potassium loss, making rest less negative. Less external sodium reduces inward drive and lowers the peak.",
        codes,
    )


def _hb_u08_t09_s1(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    codes = (
        "hb_graded_vs_feedback_axis_err",
        "hb_hormone_feedback_err",
        "hb_blood_glucose_thermo_err",
    )
    if unseen:
        return _item(
            "在甲状腺分级调节的简化模型中，甲状腺对促甲状腺激素的响应减弱，导致甲状腺激素水平下降。下丘脑和垂体功能正常，负反馈减弱后，垂体分泌的 TSH 怎样变化？",
            "In a simplified thyroid axis model, a weaker thyroid response to TSH reduces thyroid hormone levels. The hypothalamus and pituitary function normally. How does reduced feedback affect pituitary output?",
            ("TSH 增加", "TSH 减少", "甲状腺改为直接分泌 TSH", "垂体改为分泌甲状腺激素"),
            (
                "TSH increases",
                "TSH decreases",
                "The thyroid begins secreting TSH",
                "The pituitary begins secreting thyroid hormone",
            ),
            (
                "甲状腺激素对下丘脑和垂体有负反馈作用。",
                "甲状腺激素水平下降使这种抑制减弱。",
                "垂体分泌的促甲状腺激素因而增加。",
            ),
            "Thyroid hormone normally inhibits upstream secretion. As thyroid hormone falls, that inhibition eases and pituitary TSH rises.",
            codes,
        )
    return _item(
        "正常甲状腺轴中，下丘脑分泌 TRH 促进垂体分泌 TSH，TSH 促进甲状腺分泌甲状腺激素。若仅血中甲状腺激素水平升高并发挥负反馈作用，TRH 与 TSH 的分泌量通常怎样变化？",
        "In the normal thyroid axis, hypothalamic TRH stimulates pituitary TSH, which promotes thyroid hormone secretion. If only circulating thyroid hormone initially rises, what does negative feedback do to TRH and TSH secretion?",
        ("两者均减少", "两者均增加", "TRH 增加，TSH 减少", "TRH 减少，TSH 增加"),
        ("Both decrease", "Both increase", "TRH rises and TSH falls", "TRH falls and TSH rises"),
        (
            "下丘脑、垂体和甲状腺构成分级调节轴。",
            "甲状腺激素升高可反馈抑制下丘脑和垂体。",
            "TRH 和 TSH 的分泌量都会减少。",
        ),
        "The thyroid axis is hierarchical. Increased thyroid hormone inhibits both hypothalamic TRH and pituitary TSH secretion.",
        codes,
    )


def _hb_u09_t02_s1(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    codes = (
        "hb_immune_humoral_cell",
        "hb_t_helper_cytotoxic_role_err",
        "hb_concept_wording_causal_gap",
    )
    if unseen:
        return _item(
            "体液免疫示意图中，甲能接受抗原呈递细胞传递的信息，并通过表面分子和细胞因子帮助乙增殖分化。乙的部分后代成为分泌抗体的丙。甲、乙、丙依次是哪三类细胞？",
            "In a humoral response, A receives information from an antigen-presenting cell and helps B proliferate and differentiate via surface signals and cytokines. Some descendants of B become antibody-secreting C cells. Which sequence fits?",
            (
                "辅助性 T 细胞、B 细胞、浆细胞",
                "细胞毒性 T 细胞、浆细胞、B 细胞",
                "B 细胞、辅助性 T 细胞、记忆 B 细胞",
                "浆细胞、记忆 T 细胞、吞噬细胞",
            ),
            (
                "Helper T cell, B cell, plasma cell",
                "Cytotoxic T cell, plasma cell, B cell",
                "B cell, helper T cell, memory B cell",
                "Plasma cell, memory T cell, phagocyte",
            ),
            (
                "分泌抗体的丙是浆细胞。",
                "能增殖分化形成浆细胞的乙是 B 细胞。",
                "为 B 细胞提供活化信号并分泌细胞因子的甲是辅助性 T 细胞。",
            ),
            "Plasma cells secrete antibodies. Activated B cells produce plasma cells with help from helper T cells.",
            codes,
        )
    return _item(
        "按教材中需要辅助性 T 细胞参与的体液免疫模型，B 细胞接触相应抗原后，哪一事件为 B 细胞的活化提供第二个信号？",
        "In the school model of T-dependent humoral immunity, a B cell has contacted its antigen. What provides the second activation signal?",
        (
            "辅助性 T 细胞表面的特定分子与 B 细胞结合",
            "浆细胞直接与靶细胞融合",
            "细胞毒性 T 细胞释放抗体",
            "记忆 B 细胞吞噬全部抗原",
        ),
        (
            "Specific molecules on a helper T cell bind the B cell",
            "A plasma cell fuses directly with a target cell",
            "A cytotoxic T cell releases antibodies",
            "Memory B cells engulf all the antigen",
        ),
        (
            "抗原与 B 细胞接触提供第一个信号。",
            "辅助性 T 细胞表面的特定分子与 B 细胞结合，提供第二个信号。",
            "辅助性 T 细胞分泌的细胞因子还能促进 B 细胞增殖、分化。",
        ),
        "Antigen binding provides the first signal. Contact with specific helper T cell surface molecules gives the second. Cytokines also promote B cell proliferation and differentiation.",
        codes,
    )


def _hb_u09_t05_s3(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    codes = (
        "hb_auxin_polar_transport",
        "hb_blank_vs_mutual_control_err",
        "hb_control_var_multi_change",
    )
    if unseen:
        return _item(
            "直立燕麦胚芽鞘的尖端可接受单侧光，尖端以下的伸长区用不透光材料围住，但不限制伸长。与整个胚芽鞘均受同侧光照的对照相比，两者的生长方向最可能怎样？",
            "In an upright oat coleoptile the tip receives unilateral light but the elongation zone below is shielded without restricting growth. An unshielded control receives the same light. How do they grow?",
            ("两者均向光弯曲", "仅遮住伸长区的一组背光弯曲", "仅对照组停止生长", "两者均背光弯曲"),
            (
                "Both bend toward light",
                "Only the shielded group bends away from light",
                "Only the control stops growing",
                "Both bend away from light",
            ),
            (
                "向光性实验要区分感受刺激和发生弯曲的部位。",
                "两组胚芽鞘的尖端均能感受单侧光。",
                "遮盖伸长区没有阻断生长信号，故两组均可向光弯曲。",
            ),
            "The tip detects unilateral light and the zone below elongates. Both tips receive the directional cue, allowing both coleoptiles to bend toward it.",
            codes,
        )
    stem_zh, stem_en = rng.choice(
        (
            (
                "燕麦胚芽鞘直立，光仅从左侧照来。甲用不透光小帽遮住尖端，乙用等形透明小帽罩住尖端，两者下部均未遮挡。假定小帽不妨碍生长，哪种结果符合向光性模型？",
                "Upright oat coleoptiles receive light only from the left. A has an opaque cap on its tip, B an otherwise identical clear cap. Neither cap impedes growth. What does the phototropism model predict?",
            ),
            (
                "燕麦胚芽鞘直立，光仅从右侧照来。甲用不透光小帽遮住尖端，乙用等形透明小帽罩住尖端，两者下部均未遮挡。假定小帽不妨碍生长，哪种结果符合向光性模型？",
                "Upright oat coleoptiles receive light only from the right. A has an opaque cap on its tip, B an otherwise identical clear cap. Neither cap impedes growth. What does the phototropism model predict?",
            ),
        )
    )
    return _item(
        stem_zh,
        stem_en,
        ("甲直立生长，乙向光弯曲", "甲向光弯曲，乙直立生长", "两者均背光弯曲", "两者均停止生长"),
        (
            "A grows straight and B bends toward light",
            "A bends toward light and B grows straight",
            "Both bend away from light",
            "Both stop growing",
        ),
        (
            "胚芽鞘尖端是感受单侧光的主要部位。",
            "甲的尖端被遮光，不能感受光照方向，仍可直立生长。",
            "乙的尖端可感光，背光侧伸长较快，胚芽鞘向光弯曲。",
        ),
        "The tip senses light direction. Opaque shielding removes the directional signal without stopping growth. Faster elongation on the shaded side of B bends it toward the light.",
        codes,
    )


def _hb_u09_t06_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    codes = (
        "hb_auxin_high_inhib_vs_low_prom",
        "hb_auxin_polar_transport",
        "hb_plant_hormone_env_phytochrome",
    )
    if unseen:
        stem_zh, stem_en = rng.choice(
            (
                (
                    "某植物根段在无外源生长素、低浓度、中浓度和高浓度组中的平均伸长量依次为 10、16、12、6 mm，其余条件相同。按与对照组比较的结果，哪项判断合理？",
                    "Root segments elongate by 10, 16, 12 and 6 mm in control, low, intermediate and high auxin groups, respectively. Other conditions match. Which interpretation is supported?",
                ),
                (
                    "某植物根段在无外源生长素、低浓度、中浓度和高浓度组中的平均伸长量依次为 10、18、14、5 mm，其余条件相同。按与对照组比较的结果，哪项判断合理？",
                    "Root segments elongate by 10, 18, 14 and 5 mm in control, low, intermediate and high auxin groups, respectively. Other conditions match. Which interpretation is supported?",
                ),
            )
        )
        return _item(
            stem_zh,
            stem_en,
            (
                "低、中浓度促进，高浓度抑制",
                "中浓度已抑制，高浓度仍促进",
                "三种浓度均抑制",
                "从低到高促进作用一直增强",
            ),
            (
                "Low and intermediate promote, high inhibits",
                "Intermediate inhibits, high promotes",
                "All three concentrations inhibit",
                "Promotion increases throughout",
            ),
            (
                "无外源生长素的根段伸长 10 mm，作为对照。",
                "低、中浓度组都高于对照，中浓度组只是促进程度较弱。",
                "高浓度组低于对照，才表现为抑制。",
            ),
            "Compare each treatment to the 10 mm control. The intermediate group is still promoted despite declining from the low group. Only the highest concentration inhibits elongation.",
            codes,
        )
    return _item(
        "水平放置的幼苗中，重力使根和茎的近地侧生长素浓度较高。该浓度抑制根的近地侧伸长，但比远地侧更能促进茎伸长。根和茎的弯曲方向分别怎样？",
        "In a horizontal seedling, gravity raises auxin concentration on the lower sides of roots and shoots. This inhibits elongation in the lower root and promotes elongation more strongly in the lower shoot. How do they bend?",
        ("根向地，茎背地", "根背地，茎向地", "两者均向地", "两者均背地"),
        (
            "Root downward and shoot upward",
            "Root upward and shoot downward",
            "Both downward",
            "Both upward",
        ),
        (
            "根和茎对生长素的敏感性不同。",
            "根的近地侧伸长慢，根向地弯曲。",
            "茎的近地侧伸长快，茎背地弯曲。",
        ),
        "The more sensitive root grows more slowly on its lower side and bends downward. Faster growth on the lower shoot side bends the shoot upward.",
        codes,
    )


def _hb_u10_t01_s3(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    n = rng.choice((240, 300, 360, 480))
    m = n // 5
    recapture = rng.choice((30, 40, 50, 60))
    marked = recapture // 5
    codes = ("hb_mark_recapture_bias", "hb_graph_axis_unit_misread", "hb_quadrat_sampling_edge_err")
    if unseen:
        return _quantity(
            f"某封闭区域标记重捕调查中，初次标记 {m} 只，第二次捕获 {recapture} 只，按标记比例估计种群数量为 {n} 只。假定调查期间个体充分混合且捕获机会相同，重捕样本中有多少只带标记？",
            f"In a closed, well-mixed population, {m} individuals were tagged and the second sample contained {recapture}. Equal capture probabilities were assumed. The proportional estimate was {n}. How many in the second sample carried a tag?",
            (marked, recapture, 3 * marked, marked * 2),
            (
                "重捕样本中的标记比例用来估计总体标记比例。",
                f"由估计总数反推，该比例为 {m}/{n}，即五分之一。",
                f"第二次捕获 {recapture} 只，所以有 {marked} 只带标记。",
            ),
            f"Multiply the second catch of {recapture} by the marked fraction {m}/{n}, giving {marked}.",
            codes,
        )
    return _quantity(
        f"某封闭区域以标记重捕法调查野兔，初次标记 {m} 只，重捕 {recapture} 只，其中带标记的有 {marked} 只。种群稳定、标记未脱落且捕获机会相同。按比例估计该种群有多少只？",
        f"In a stable, well-mixed rabbit population, {m} rabbits were marked. A second catch of {recapture} included {marked} marked rabbits. With no tag loss and equal capture probabilities, what is the proportional estimate?",
        (n, m, m + recapture, n // 2),
        (
            f"重捕样本中标记个体占 {marked}/{recapture}。",
            "用初次标记数除以这一比例，得到标记重捕法的数量估计。",
            f"估计数量为 {n} 只。",
        ),
        f"Divide {m} by the marked fraction {marked}/{recapture} to obtain {n} rabbits.",
        codes,
    )


def _hb_u10_t02_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    k = rng.choice((400, 600, 800, 1000, 1200))
    codes = ("hb_s_curve_k_half_rate", "hb_pop_lambda_vs_growth_rate", "hb_graph_axis_unit_misread")
    if unseen:
        r = Fraction(1, 5)
        return _quantity(
            f"某种群的 S 型增长速率为 $dN/dt=0.2N(1-N/{k})$，时间按年计。单位时间的最大净增加量为每年多少个个体？",
            f"A population follows $dN/dt=0.2N(1-N/{k})$, with time in years. What is the maximum absolute rate of increase in individuals per year?",
            (int(k * r / 4), int(k * r / 2), int(k * r), k // 2),
            (
                "增长速率是关于种群数量的开口向下的二次函数。",
                f"在数量等于环境容纳量一半即 {k//2} 时取最大值。",
                f"代入原式，最大净增加量为每年 {k//20} 个个体。",
            ),
            f"The rate peaks at {k//2} individuals. Evaluating the rate there gives {k//20} individuals per year.",
            codes,
        )
    return _item(
        f"连续的 S 型增长模型满足 $dN/dt=rN(1-N/K)$，其中 $r>0$，环境容纳量 K 为 {k}。关于增长速率和相对增长率，下列哪项准确？",
        f"Consider $dN/dt=rN(1-N/K)$ with $r>0$ and carrying capacity {k}. Which statement about absolute and per capita growth is accurate?",
        (
            f"数量为 {k//2} 时增长速率最大，正种群数量范围内相对增长率随数量上升而下降",
            f"数量为 {k//2} 时相对增长率最大",
            f"数量为 {k} 时增长速率最大",
            "增长速率与相对增长率随数量同步增加",
        ),
        (
            f"Absolute growth peaks at {k//2} and per capita growth falls as positive population size increases",
            f"Per capita growth peaks at {k//2}",
            f"Absolute growth peaks at {k}",
            "Both rates increase together as the population grows",
        ),
        (
            f"增长速率在数量为 K 的一半，即 {k//2} 时最大。",
            "相对增长率等于增长速率除以正的种群数量。",
            "所得 $r(1-N/K)$ 随数量增加而减小。",
        ),
        f"Absolute increase peaks at {k//2}. Dividing by positive N gives the decreasing per capita rate $r(1-N/K)$.",
        codes,
    )


def _hb_u10_t07_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    intake = rng.choice((300, 400, 500, 600))
    feces = intake // 5
    respiration = intake // 2
    total = intake - feces
    production = total - respiration
    codes = (
        "hb_assimilation_vs_ingestion_err",
        "hb_energy_flow_10_20_pct",
        "hb_graph_axis_unit_misread",
    )
    if unseen:
        return _quantity(
            f"某初级消费者同化量为 {total} kJ，用于生长、发育和繁殖的能量为 {production} kJ，粪便所含的食物能量为 {feces} kJ。该消费者呼吸消耗的能量为多少 kJ？",
            f"A primary consumer assimilates {total} kJ, allocates {production} kJ to production and passes {feces} kJ of food energy in feces. How much energy in kJ does respiration use?",
            (respiration, respiration - feces, respiration + feces, total),
            (
                "粪便所含的未同化食物能量归在上一营养级的同化量中。",
                "已知本级同化量，不再扣除粪便量。",
                f"同化量减生长、发育和繁殖所用能量，得呼吸消耗 {respiration} kJ。",
            ),
            f"Fecal energy has been excluded from assimilation. Respiration uses {total} minus {production}, or {respiration} kJ.",
            codes,
        )
    return _quantity(
        f"某草食动物摄入 {intake} kJ 食物，粪便中未被同化的能量为 {feces} kJ，呼吸消耗 {respiration} kJ。按教材能量收支模型，用于生长、发育和繁殖的能量为多少 kJ？",
        f"A herbivore ingests {intake} kJ, loses {feces} kJ in feces and uses {respiration} kJ in respiration. Under the school energy budget, how many kJ go into growth, development and reproduction?",
        (production, intake - respiration, total, feces),
        (
            f"摄入量减粪便量，得同化量 {total} kJ。",
            "同化量分为呼吸消耗和用于生长、发育、繁殖的能量。",
            f"扣除呼吸消耗后剩 {production} kJ。",
        ),
        f"Assimilation is {total} kJ after fecal losses. Subtract respiration to obtain {production} kJ of production.",
        codes,
    )


def _hb_u11_t03_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    avg = rng.choice((64, 80, 96, 100, 120))
    delta = rng.choice((2, 3, 4))
    codes = (
        "hb_microbe_culture_dilution_err",
        "hb_graph_axis_unit_misread",
        "hb_exp_conclusion_overreach",
    )
    if unseen:
        return _quantity(
            f"一张平板计数资料表记录三个等量样本的菌落数为 {avg-delta}、{avg}、{avg+delta}。假定每个菌落都来自一个双细胞团，形成菌落的活细胞均被计入。平均每个样本对应多少个这样的活细胞？",
            f"Three equal samples have colony counts of {avg-delta}, {avg} and {avg+delta}. Assume each colony represents a pair of viable cells and all such pairs are counted. How many viable cells does the mean count represent per sample?",
            (avg * 2, avg, 3 * avg, avg // 2),
            (
                f"三个样本的平均菌落数为 {avg}。",
                "按假设每个菌落对应两个活细胞。",
                f"平均每份对应 {2*avg} 个活细胞，说明一个菌落未必只代表一个细胞。",
            ),
            f"The mean is {avg} colonies. Two viable cells per colony correspond to {2*avg} cells per sample.",
            codes,
        )
    factor = rng.choice((100, 200, 500))
    return _quantity(
        f"某平板菌落计数报告中，三份平行记录为 {avg-delta}、{avg}、{avg+delta}。各份代表的原样体积均为 $1/{factor}$ mL。按三份平均值，每毫升原样估计含多少个菌落形成单位？",
        f"Three replicate colony counts are {avg-delta}, {avg} and {avg+delta}. Each record represents $1/{factor}$ mL of the original sample. How many colony-forming units per mL does the mean imply?",
        (avg * factor, avg * factor * 3, avg, (avg + delta) * factor),
        (
            f"三份的平均菌落数为 {avg}。",
            f"要从每份换算到每毫升原样，平均值应乘以 {factor}。",
            f"结果为每毫升 {avg*factor} 个菌落形成单位，不能据此断定活细胞数与它完全相同。",
        ),
        f"Divide the mean count of {avg} by the represented volume. The estimate is {avg*factor} colony-forming units per mL, which can differ from a live cell count.",
        codes,
    )


def _hb_u11_t08_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    codes = (
        "hb_animal_cell_mab_screen_err",
        "hb_exp_conclusion_overreach",
        "hb_immune_humoral_cell",
    )
    if unseen:
        return _item(
            "资料显示某抗体来自同一个细胞克隆，能结合甲蛋白，在相同条件下未观察到与乙、丙蛋白的结合。关于单克隆抗体，哪项结论最严谨？",
            "An antibody from a single clone binds protein A but shows no observed binding to B or C under matched conditions. What conclusion about this monoclonal antibody is supported?",
            (
                "现有记录支持对甲的识别具有一定特异性",
                "现有记录证明它能结合所有蛋白质",
                "仅凭细胞持续增殖即可推知它只识别甲",
                "未与乙结合就能判定它不能结合任何抗原",
            ),
            (
                "The data support selective recognition of A among the proteins tested",
                "The data establish binding to every protein",
                "Continuous cell growth alone establishes exclusive recognition of A",
                "Absence of binding to B excludes binding to any antigen",
            ),
            (
                "同一细胞克隆说明抗体的来源。",
                "针对不同蛋白质的结合记录才说明识别特性。",
                "在所比较的三者中，资料支持这种单克隆抗体对甲的特异性识别。",
            ),
            "Clonal origin and binding specificity are distinct. The comparison supports selective recognition of A within the tested set.",
            codes,
        )
    return _item(
        "单克隆抗体的材料分析中，某杂交瘤细胞群能持续增殖并分泌抗体。仅凭这两条记录，仍无法确定哪一项？",
        "In a monoclonal antibody case study, a hybridoma population proliferates continuously and secretes antibodies. Which point is still undetermined from those two observations?",
        (
            "抗体能否特异性结合指定抗原",
            "细胞在记录期内能否增殖",
            "细胞是否具有分泌抗体的能力",
            "样本中是否存在能增殖的细胞",
        ),
        (
            "Whether the antibody binds the specified antigen selectively",
            "Whether the cells proliferated during the observation",
            "Whether the cells can secrete antibody",
            "Whether the sample contains proliferating cells",
        ),
        (
            "细胞增殖记录说明其具有增殖能力。",
            "抗体分泌记录表明它能产生抗体。",
            "抗体能否特异性结合指定抗原是另一个问题，需要相应的结合证据。",
        ),
        "Growth and secretion are observed. Binding to the intended antigen is a different property and requires binding evidence.",
        codes,
    )


def _hb_u12_t02_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    length = rng.choice((3000, 4000, 5000, 6000))
    start = length // 10
    mid = start + length // 2
    codes = (
        "hb_restrict_enzyme_rev_cut",
        "hb_pcr_cycle_count_electro_err",
        "hb_graph_axis_unit_misread",
    )
    if unseen:
        return _item(
            f"某长 {length} bp 的线性 DNA 图谱有两个内部断点，距左端 {start} 和 {mid} bp。断开后片段均可分辨，片段数和最长片段长度是多少？",
            f"A linear DNA map of {length} bp has internal breaks {start} and {mid} bp from the left end. If all fragments are resolved, what are their number and maximum length?",
            (
                f"3 个，{length//2} bp",
                f"2 个，{length//2} bp",
                f"3 个，{length-mid} bp",
                f"2 个，{mid} bp",
            ),
            (
                f"3 fragments, {length//2} bp",
                f"2 fragments, {length//2} bp",
                f"3 fragments, {length-mid} bp",
                f"2 fragments, {mid} bp",
            ),
            (
                "线性 DNA 的两个内部断点把原分子分成三段。",
                f"从左到右分别为 {start}、{mid-start} 和 {length-mid} bp。",
                f"最长片段为 {mid-start} bp，三段长度之和为 {length} bp。",
            ),
            f"The linear map gives intervals of {start}, {mid-start} and {length-mid} bp. The middle interval is longest.",
            codes,
        )
    return _item(
        f"长 {length} bp 的环形 DNA 在一幅双酶切图谱中有两个不同断点，坐标为 {start} 和 {mid} bp。两处均已完全断开。若等长线性片段共迁移，片段数和不同带位数分别是多少？",
        f"A circular DNA map of {length} bp shows two distinct breaks at {start} and {mid} bp. Both are complete. If equal linear fragments migrate together, how many fragments and distinct bands result?",
        ("2 个片段，1 个带位", "2 个片段，2 个带位", "3 个片段，2 个带位", "1 个片段，1 个带位"),
        (
            "2 fragments, 1 band",
            "2 fragments, 2 bands",
            "3 fragments, 2 bands",
            "1 fragment, 1 band",
        ),
        (
            "环形 DNA 的两处断点形成两个片段。",
            f"两段均为 {length//2} bp，长度之和等于原分子长度。",
            "两段等长，故在所给条件下只有一个带位。",
        ),
        f"Two breaks in a circle yield two arcs of {length//2} bp each. The equal fragments share one band.",
        codes,
    )


def _hb_u12_t06_s3(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    n = rng.choice((4, 5, 6, 7, 8))
    total = 2**n
    exact = total - 2 * n
    codes = ("hb_pcr_cycle_count_electro_err", "hb_free_dntp_formula", "hb_semiconserv_ratio")
    if unseen:
        return _quantity(
            f"理想 PCR 倍增模型从 1 个两端都已等于目标边界的双链 DNA 开始。经历 {n} 轮，每轮双链数加倍。末态共有多少个目标长度双链分子？",
            f"An ideal PCR counting model starts with one duplex already matching both target boundaries. Duplexes double for {n} rounds. How many target-length duplexes are present at the end?",
            (total, exact, total - 2, total - 1),
            (
                "初始双链的两端就是目标边界。",
                "理想复制产生的全部双链都与目标等长。",
                f"每轮加倍，{n} 轮后为 {total} 个。",
            ),
            f"The starting duplex is already exact. All {total} duplexes after {n} doublings have the target length.",
            codes,
        )
    return _quantity(
        f"教材的理想 PCR 计数模型从 1 个两端均超出目标范围的长双链 DNA 分子开始。完成 {n} 轮倍增后，两条链都与目标区间等长的双链分子有多少个？",
        f"In an ideal PCR counting model one starting duplex extends beyond both target boundaries. After {n} doublings, how many duplexes have two strands of exactly the target length?",
        (exact, total, total - 2, total - n),
        (
            f"理想倍增后共有 {total} 个双链分子。",
            f"两条初始长链各自对应的非目标长度双链数每轮增加一个，合计 {2*n} 个。",
            f"扣除它们，目标长度双链为 ${total}-{2*n}={exact}$ 个。",
        ),
        f"Of {total} duplexes, {2*n} still include a longer strand. Subtraction gives {exact} exact-length duplexes.",
        codes,
    )


def _hb_u12_t07_s1(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    codes = ("hb_pcr_primer_dir_err", "hb_strand_dir_unreversed", "hb_dna_base_pair_swap")
    if unseen:
        return _item(
            "一幅链方向示意图中，已有的短 DNA 链右端标为 5′，左端为 3′，它与模板链互补。若把它视为引物，教材中 DNA 合成方向的判断是哪一项？",
            "A paired DNA primer in a diagram has its 5′ end on the right and 3′ end on the left. Which description matches DNA synthesis?",
            (
                "向左延伸，新链从 5′ 到 3′ 增长",
                "向左延伸，新链从 3′ 到 5′ 增长",
                "向右延伸，新链从 5′ 到 3′ 增长",
                "模板和新链同向平行",
            ),
            (
                "Leftward extension with growth from 5′ to 3′",
                "Leftward extension with growth from 3′ to 5′",
                "Rightward extension with growth from 5′ to 3′",
                "Parallel strands with the same polarity",
            ),
            (
                "引物的 3′ 端是延伸端。",
                "该端位于图的左侧，所以延伸指向左方。",
                "图中左右朝向改变，子链仍按 5′ 到 3′ 方向增长。",
            ),
            "The free 3′ end is on the left. Growth is leftward on the diagram and retains its chemical 5′ to 3′ direction.",
            codes,
        )
    return _item(
        "一幅 PCR 原理图中，模板链从左到右为 3′ 至 5′。引物与它反向平行配对。在图中继续合成的子链，其延伸端和增长方向分别是什么？",
        "In a PCR concept diagram, a template runs from 3′ on the left to 5′ on the right. A primer pairs antiparallel to it. Which end of the daughter strand grows and in what direction on the page?",
        ("3′ 端，向右", "5′ 端，向右", "3′ 端，向左", "5′ 端，向左"),
        (
            "3′ end toward the right",
            "5′ end toward the right",
            "3′ end toward the left",
            "5′ end toward the left",
        ),
        (
            "模板链与引物反向平行。",
            "引物左端为 5′，右端为 3′。",
            "DNA 聚合酶只能在 3′ 端接入核苷酸，所以子链向右延伸。",
        ),
        "The primer runs from 5′ on the left to 3′ on the right. Polymerase adds to the 3′ end, so the daughter strand grows rightward.",
        codes,
    )


TEMPLATES: dict[str, KcSpecFn] = {
    "h_bio.m1.k1": _hb_m1_k1,
    "h_bio.m1.k3": _hb_m1_k3,
    "h_bio.m1.k4": _hb_m1_k4,
    "h_bio.m1.k5": _hb_m1_k5,
    "h_bio.m1.k6": _hb_m1_k6,
    "h_bio.m2.k1": _hb_m2_k1,
    "h_bio.m2.k2": _hb_m2_k2,
    "h_bio.m2.k4": _hb_m2_k4,
    "h_bio.m2.k5": _hb_m2_k5,
    "h_bio.m2.k6": _hb_m2_k6,
    "h_bio.m3.k1": _hb_m3_k1,
    "h_bio.m3.k2": _hb_m3_k2,
    "h_bio.m3.k4": _hb_m3_k4,
    "h_bio.m3.k5": _hb_m3_k5,
    "h_bio.m3.k6": _hb_m3_k6,
    "h_bio.m4.k1": _hb_m4_k1,
    "h_bio.m4.k2": _hb_m4_k2,
    "h_bio.m4.k3": _hb_m4_k3,
    "h_bio.m4.k6": _hb_m4_k6,
    "h_bio.m4.k7": _hb_m4_k7,
    "h_bio.m5.k2": _hb_m5_k2,
    "h_bio.m5.k3": _hb_m5_k3,
    "h_bio.m5.k4": _hb_m5_k4,
    "h_bio.m5.k5": _hb_m5_k5,
    "h_bio.m5.k6": _hb_m5_k6,
    "h_bio.m6.k1": _hb_m6_k1,
    "h_bio.m6.k2": _hb_m6_k2,
    "h_bio.m6.k3": _hb_m6_k3,
    "h_bio.m6.k4": _hb_m6_k4,
    "h_bio.m6.k6": _hb_m6_k6,
    "h_bio.m7.k1": _hb_m7_k1,
    "h_bio.m7.k2": _hb_m7_k2,
    "h_bio.m7.k3": _hb_m7_k3,
    "h_bio.m7.k4": _hb_m7_k4,
    "h_bio.m7.k6": _hb_m7_k6,
    "h_bio.m8.k1": _hb_m8_k1,
    "h_bio.m8.k2": _hb_m8_k2,
    "h_bio.m8.k3": _hb_m8_k3,
    "h_bio.m8.k5": _hb_m8_k5,
    "h_bio.m8.k6": _hb_m8_k6,
    "h_bio.u01.t03.s2": _hb_u01_t03_s2,
    "h_bio.u01.t06.s2": _hb_u01_t06_s2,
    "h_bio.u02.t02.s1": _hb_u02_t02_s1,
    "h_bio.u02.t05.s1": _hb_u02_t05_s1,
    "h_bio.u02.t09.s1": _hb_u02_t09_s1,
    "h_bio.u03.t02.s1": _hb_u03_t02_s1,
    "h_bio.u03.t07.s3": _hb_u03_t07_s3,
    "h_bio.u03.t08.s2": _hb_u03_t08_s2,
    "h_bio.u04.t02.s1": _hb_u04_t02_s1,
    "h_bio.u04.t05.s1": _hb_u04_t05_s1,
    "h_bio.u05.t02.s1": _hb_u05_t02_s1,
    "h_bio.u05.t03.s1": _hb_u05_t03_s1,
    "h_bio.u06.t01.s1": _hb_u06_t01_s1,
    "h_bio.u06.t01.s2": _hb_u06_t01_s2,
    "h_bio.u06.t02.s1": _hb_u06_t02_s1,
    "h_bio.u06.t02.s3": _hb_u06_t02_s3,
    "h_bio.u06.t03.s1": _hb_u06_t03_s1,
    "h_bio.u06.t03.s3": _hb_u06_t03_s3,
    "h_bio.u06.t05.s2": _hb_u06_t05_s2,
    "h_bio.u06.t06.s2": _hb_u06_t06_s2,
    "h_bio.u06.t06.s4": _hb_u06_t06_s4,
    "h_bio.u06.t07.s2": _hb_u06_t07_s2,
    "h_bio.u06.t08.s1": _hb_u06_t08_s1,
    "h_bio.u06.t08.s3": _hb_u06_t08_s3,
    "h_bio.u06.t09.s1": _hb_u06_t09_s1,
    "h_bio.u06.t10.s1": _hb_u06_t10_s1,
    "h_bio.u06.t10.s3": _hb_u06_t10_s3,
    "h_bio.u06.t11.s2": _hb_u06_t11_s2,
    "h_bio.u06.t12.s2": _hb_u06_t12_s2,
    "h_bio.u07.t01.s2": _hb_u07_t01_s2,
    "h_bio.u07.t02.s2": _hb_u07_t02_s2,
    "h_bio.u07.t09.s3": _hb_u07_t09_s3,
    "h_bio.u08.t01.s1": _hb_u08_t01_s1,
    "h_bio.u08.t04.s1": _hb_u08_t04_s1,
    "h_bio.u08.t09.s1": _hb_u08_t09_s1,
    "h_bio.u09.t02.s1": _hb_u09_t02_s1,
    "h_bio.u09.t05.s3": _hb_u09_t05_s3,
    "h_bio.u09.t06.s2": _hb_u09_t06_s2,
    "h_bio.u10.t01.s3": _hb_u10_t01_s3,
    "h_bio.u10.t02.s2": _hb_u10_t02_s2,
    "h_bio.u10.t07.s2": _hb_u10_t07_s2,
    "h_bio.u11.t03.s2": _hb_u11_t03_s2,
    "h_bio.u11.t08.s2": _hb_u11_t08_s2,
    "h_bio.u12.t02.s2": _hb_u12_t02_s2,
    "h_bio.u12.t06.s3": _hb_u12_t06_s3,
    "h_bio.u12.t07.s1": _hb_u12_t07_s1,
}
