"""Junior-high Biology (`j_bio`) deterministic parameterized KC templates.

Covers all 16 placement anchors and core sub-KCs across cells/microscopy,
plant photosynthesis & respiration, human physiology/regulation, genetics,
and ecosystems (strictly junior-high curriculum scope).
"""

from __future__ import annotations

from collections.abc import Sequence
import random

from . import KcSpecFn, KcTemplateSpec, kc_spec

_Pair = tuple[str, str]


def _q(
    stem: _Pair,
    choices: Sequence[str | _Pair],
    why: _Pair,
    codes: tuple[str, str, str],
    steps: tuple[str, ...] | str = (),
    *,
    answer: int = 0,
) -> KcTemplateSpec:
    pairs = [(x, x) if isinstance(x, str) else x for x in choices]
    zh, en = pairs.pop(answer)
    normalized_steps = (steps,) if isinstance(steps, str) else tuple(steps)
    return kc_spec(
        stem_zh=stem[0],
        stem_en=stem[1],
        correct_zh=zh,
        correct_en=en,
        distractors_zh=[z for z, _ in pairs],
        distractors_en=[e for _, e in pairs],
        explanation_zh=why[0],
        explanation_en=why[1],
        misc_codes=codes,
        steps_zh=normalized_steps,
    )


def _jb_u01_t01_s1(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    eyepiece = rng.choice([5, 10, 16])
    obj = rng.choice([10, 40])
    total = eyepiece * obj
    if unseen:
        return _q(
            (
                f"某同学用目镜 {eyepiece}×、物镜 10× 观察洋葱表皮细胞后，转动转换器换用 40× 物镜。视野内细胞体积、细胞数目和视野亮度的变化依次是：",
                f"After viewing onion epidermal cells with a {eyepiece}× eyepiece and 10× objective, a student switches to a 40× objective. How do cell size, cell count, and field brightness change?",
            ),
            [
                ("细胞变大、数目变少、视野变暗", "Larger cells, fewer cells, dimmer field"),
                ("细胞变大、数目变多、视野变亮", "Larger cells, more cells, brighter field"),
                ("细胞变小、数目变多、视野变暗", "Smaller cells, more cells, dimmer field"),
                ("细胞变大、数目变少、视野变亮", "Larger cells, fewer cells, brighter field"),
            ],
            (
                "从低倍镜换高倍镜，总放大倍数增大 4 倍，单个细胞物像变大，视野范围缩小故数目变少，通光量减小故视野变暗。",
                "Switching from 10× to 40× increases magnification 4-fold, making cells larger while reducing the field of view (fewer cells) and entering light (dimmer).",
            ),
            ("hb_concept_wording_causal_gap", "formula_misapplied", "hb_exp_conclusion_overreach"),
            ("先比较换镜前后总放大倍数的变化。", "放大倍数越大，看到的范围越小、细胞越少且越暗。"),
        )
    return _q(
        (
            f"使用光学显微镜观察装片时，目镜标有 {eyepiece}×，物镜标有 {obj}×，则该物像的总放大倍数为：",
            f"Under a light microscope with a {eyepiece}× eyepiece and a {obj}× objective lens, what is the total magnification?",
        ),
        [
            (f"{total} 倍", f"{total}×"),
            (f"{eyepiece + obj} 倍", f"{eyepiece + obj}×"),
            (f"{total // 2} 倍", f"{total // 2}×"),
            (f"{total * 2} 倍", f"{total * 2}×"),
        ],
        (
            f"显微镜总放大倍数等于目镜放大倍数与物镜放大倍数之积：{eyepiece} × {obj} = {total} 倍（非两者相加）。",
            f"Total magnification equals eyepiece × objective = {eyepiece} × {obj} = {total}×, not their sum.",
        ),
        ("formula_misapplied", "hb_concept_wording_causal_gap", "hb_exp_conclusion_overreach"),
        ("读出目镜和物镜上的倍数。", "总放大倍数 = 目镜倍数 × 物镜倍数。"),
    )


def _jb_u01_t01_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    dirs = [
        ("左上方", "upper-left", "右下方", "lower-right", "左下方", "lower-left", "右上方", "upper-right"),
        ("右上方", "upper-right", "左下方", "lower-left", "左上方", "upper-left", "右下方", "lower-right"),
        ("左下方", "lower-left", "右上方", "upper-right", "右下方", "lower-right", "左上方", "upper-left"),
        ("右下方", "lower-right", "左上方", "upper-left", "右上方", "upper-right", "左下方", "lower-left"),
    ]
    d = rng.choice(dirs[2:] if unseen else dirs[:2])
    if unseen:
        return _q(
            (
                f"显微镜视野中有一只草履虫正在向{d[0]}游动，且已接近视野边缘。为防止其游出视野，应将玻片向哪个方向移动？",
                f"A paramecium under a microscope is swimming toward the {d[1]} edge of the field. Which direction should you move the slide to keep it centered?",
            ),
            [
                (d[0], d[1]),
                (d[2], d[3]),
                (d[4], d[5]),
                (d[6], d[7]),
            ],
            (
                f"显微镜成上下左右均倒立的虚像，遵循“偏哪移哪”原则，物像偏往{d[0]}时，应将玻片向{d[0]}移动。",
                f"Because a light microscope forms an inverted image, move the slide in the same apparent direction ({d[1]}) to bring the specimen back to center.",
            ),
            ("converse_confusion", "hb_concept_wording_causal_gap", "hb_exp_conclusion_overreach"),
            ("确认物像在视野中的偏移方向。", "倒像规律决定“偏哪移哪”。"),
        )
    return _q(
        (
            f"在光学显微镜视野中观察到目标细胞位于{d[0]}，欲将其移至视野中央，应将玻片标本向哪个方向移动？",
            f"A target cell appears in the {d[1]} corner of the microscope field. Which direction should you move the slide to center it?",
        ),
        [
            (d[0], d[1]),
            (d[2], d[3]),
            (d[4], d[5]),
            (d[6], d[7]),
        ],
        (
            f"显微镜所成物像为倒像，玻片移动方向与物像移动方向相反；物像偏在{d[0]}，向{d[0]}移动玻片即可移回中央。",
            f"Since the microscope image is inverted, moving the slide toward the {d[1]} shifts the image toward the center.",
        ),
        ("converse_confusion", "hb_concept_wording_causal_gap", "hb_exp_conclusion_overreach"),
        ("记住显微镜倒立成像特点。", "物像偏在哪个方向，就向哪个方向移动玻片。"),
    )


def _jb_u01_t02_s1(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        return _q(
            (
                "观察洋葱鳞片叶内表皮细胞和人的口腔上皮细胞临时装片，前者有而后者没有的结构组合是：",
                "Comparing onion inner epidermal cells with human cheek epithelial cells, which structures are present in the onion cells but absent in cheek cells?",
            ),
            [
                ("细胞壁和液泡（内表皮细胞不含叶绿体）", "Cell wall and large central vacuole (inner epidermis lacks chloroplasts)"),
                ("细胞壁、液泡和叶绿体", "Cell wall, vacuole, and chloroplasts"),
                ("细胞膜和线粒体", "Cell membrane and mitochondria"),
                ("细胞核和细胞质", "Nucleus and cytoplasm"),
            ],
            (
                "洋葱鳞片叶内表皮位于地下、不见光，属于植物细胞因此有细胞壁和液泡，但不含叶绿体；动植物细胞共有细胞膜、细胞质、细胞核和线粒体。",
                "Onion inner epidermal cells are non-green plant cells, so they have a cell wall and vacuole but lack chloroplasts.",
            ),
            ("domain_boundary_omitted", "hb_concept_wording_causal_gap", "hb_exp_conclusion_overreach"),
            ("先区分动物细胞和植物细胞的基本差异。", "再注意并非所有植物细胞都有叶绿体（如根尖和洋葱内表皮细胞不含叶绿体）。"),
        )
    return _q(
        (
            "与动物细胞相比，绿色植物叶肉细胞特有的基本结构组合是：",
            "Compared with animal cells, which set of structures is characteristic of green plant leaf mesophyll cells?",
        ),
        [
            ("细胞壁、液泡和叶绿体", "Cell wall, large vacuole, and chloroplasts"),
            ("细胞膜、细胞核和线粒体", "Cell membrane, nucleus, and mitochondria"),
            ("细胞壁、线粒体和细胞质", "Cell wall, mitochondria, and cytoplasm"),
            ("液泡、细胞膜和细胞核", "Vacuole, cell membrane, and nucleus"),
        ],
        (
            "动植物细胞都具有细胞膜、细胞质、细胞核和线粒体；绿色植物叶肉细胞还特有细胞壁、大液泡和叶绿体。",
            "Both animal and plant cells share cell membrane, cytoplasm, nucleus, and mitochondria; green mesophyll cells additionally possess cell wall, central vacuole, and chloroplasts.",
        ),
        ("hb_concept_wording_causal_gap", "domain_boundary_omitted", "hb_exp_conclusion_overreach"),
        ("列出动植物细胞共有的结构。", "排除共有结构后即得植物叶肉细胞特有结构：细胞壁、液泡、叶绿体。"),
    )


def _jb_u01_t03_s1(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    chrom = rng.choice([12, 16, 20, 46])
    splits = rng.choice([2, 3]) if unseen else 1
    cells = 2 ** splits
    return _q(
        (
            f"某生物体细胞含有 {chrom} 条染色体。该细胞连续正常分裂 {splits} 次后，共形成多少个新细胞？每个新细胞内含有的染色体数目是多少条？",
            f"A somatic cell with {chrom} chromosomes undergoes {splits} normal mitotic division(s). How many cells form, and how many chromosomes does each new cell contain?",
        ),
        [
            (f"{cells} 个新细胞，每个含 {chrom} 条染色体", f"{cells} cells, each with {chrom} chromosomes"),
            (f"{cells} 个新细胞，每个含 {chrom // 2} 条染色体", f"{cells} cells, each with {chrom // 2} chromosomes"),
            (f"{cells} 个新细胞，每个含 {chrom * 2} 条染色体", f"{cells} cells, each with {chrom * 2} chromosomes"),
            (f"{cells + 2} 个新细胞，每个含 {chrom} 条染色体", f"{cells + 2} cells, each with {chrom} chromosomes"),
        ],
        (
            f"细胞分裂时染色体先复制加倍再平均分配到两个新细胞中，因此新细胞与原细胞染色体数目完全相同（仍为 {chrom} 条）；分裂 {splits} 次产生 2^{splits} = {cells} 个细胞。",
            f"Chromosomes replicate and divide equally during cell division, keeping the count at {chrom} per cell across all 2^{splits} = {cells} daughter cells.",
        ),
        ("hb_mitosis_meiosis_count", "formula_misapplied", "hb_concept_wording_causal_gap"),
        ("体细胞分裂 1 次数量翻倍，n 次后为 2^n 个。", "染色体先复制再均分，数目保持不变。"),
    )


def _jb_u02_t01_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    return _q(
        (
            "园林工人在移栽大型树木时，常剪去部分枝叶并选择阴天或傍晚进行，其主要生物学目的是：",
            "When transplanting large trees, gardeners often prune some branches/leaves and work on cloudy days or evenings. What is the main biological reason?",
        ),
        [
            ("降低蒸腾作用，减少植物体内水分散失以提高成活率", "Reduce transpiration to limit water loss and improve survival"),
            ("彻底停止呼吸作用以保存有机物", "Completely halt respiration to preserve organic nutrients"),
            ("增大光合作用速率以促进根系快速伸长", "Maximize photosynthesis to accelerate root elongation"),
            ("阻止导管向上运输水分和无机盐", "Block xylem from transporting water and mineral salts upward"),
        ],
        (
            "移栽时幼根和根毛受损、吸水能力下降；剪叶与遮阴可减弱叶片气孔的蒸腾散水，避免植株萎蔫死亡。",
            "Transplanting damages root hairs and lowers water uptake; pruning leaves and shading reduces stomatal transpiration.",
        ),
        ("hb_concept_wording_causal_gap", "hb_exp_conclusion_overreach", "hb_water_salt_func_mix"),
        ("移栽损伤根毛导致吸水减少。", "必须同步减少叶片蒸腾失水以维持水分平衡。"),
    )


def _jb_u02_t02_s1(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        return _q(
            (
                "在“绿叶在光下制造有机物”实验中，将叶片放入盛有酒精的小烧杯中隔水加热，其目的是：",
                "In the starch-in-light leaf experiment, why is the leaf boiled in alcohol inside a water bath?",
            ),
            [
                ("安全溶解叶绿素，避免绿色干扰后续碘液显色观察", "Safely dissolve chlorophyll so green pigment does not mask iodine staining"),
                ("直接溶解淀粉使叶片变白", "Dissolve starch directly to bleach the leaf"),
                ("杀死细胞以促进二氧化碳吸收", "Kill cells to accelerate carbon dioxide uptake"),
                ("防止碘液受热挥发失效", "Prevent iodine solution from evaporating"),
            ],
            (
                "叶绿素能溶于酒精而不溶于水；隔水加热可防止酒精直接遇明火燃烧，脱去绿色后滴加碘液变蓝现象才清晰可见。",
                "Alcohol dissolves chlorophyll while water-bath heating prevents flammable alcohol from igniting, making the iodine blue-black test clear.",
            ),
            ("hb_blank_vs_mutual_control_err", "hb_control_var_multi_change", "hb_exp_conclusion_overreach"),
            ("回忆实验四步：暗处理→遮光对照→酒精隔水脱色→滴碘液。", "叶绿素呈绿色会掩盖蓝色，需用酒精水浴安全脱色。"),
        )
    return _q(
        (
            "做“绿叶在光下制造有机物”实验前，先将天竺葵放在黑暗处一昼夜（暗处理），这样做的目的是：",
            "Before testing whether green leaves make starch in light, why is the potted plant placed in darkness for 24 hours?",
        ),
        [
            ("将叶片中原有的淀粉运走耗尽，排除原有淀粉对实验结果的干扰", "Deplete pre-existing starch in the leaves so it does not confound the test"),
            ("让叶片充分吸收二氧化碳以提高光合速率", "Allow leaves to absorb extra CO2 to boost photosynthesis"),
            ("使叶绿体中的叶绿素全部转化为酒精", "Convert all chlorophyll in chloroplasts into alcohol"),
            ("完全停止叶片细胞的呼吸作用", "Completely stop cellular respiration in the leaf"),
        ],
        (
            "暗处理使叶片只进行呼吸作用而不进行光合作用，从而把原有淀粉转运和消耗掉，保证后续检出的淀粉确为光照期间新合成的。",
            "Dark treatment stops photosynthesis while respiration consumes existing starch, ensuring any starch later detected was newly synthesized under light.",
        ),
        ("hb_blank_vs_mutual_control_err", "hb_control_var_multi_change", "hb_exp_conclusion_overreach"),
        ("对照实验需控制无关变量。", "暗处理消除叶片原有淀粉这一干扰因素。"),
    )


def _jb_u02_t02_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    return _q(
        (
            "关于绿色植物光合作用的场所、原料和能量转化，下列叙述完全正确的是：",
            "Which statement accurately describes the site, raw materials, and energy conversion of photosynthesis?",
        ),
        [
            ("在叶绿体中，以二氧化碳和水为原料，将光能转化为储存在有机物中的化学能", "In chloroplasts, uses CO2 and water to convert light energy into chemical energy stored in organics"),
            ("在线粒体中，以氧气和有机物为原料，释放能量供生命活动利用", "In mitochondria, uses oxygen and organics to release energy for life processes"),
            ("在叶绿体中，不需要光照也能持续把水分解并合成淀粉", "In chloroplasts, continuously synthesizes starch from water even without light"),
            ("在叶片所有表皮细胞中均可进行，且只释放二氧化碳", "Occurs in all epidermal cells and releases only carbon dioxide"),
        ],
        (
            "光合作用场所是叶绿体，条件是光，原料是二氧化碳和水，产物是有机物（储存化学能）和氧气。",
            "Photosynthesis occurs in chloroplasts under light, turning CO2 and H2O into organic nutrients (chemical energy) and O2.",
        ),
        ("hb_net_vs_gross_photo", "hb_resp_co2_o2_ratio", "hb_concept_wording_causal_gap"),
        ("核对光合作用反应式：CO2 + H2O --(光/叶绿体)--> 有机物(储能) + O2。", "注意表皮细胞（除保卫细胞外）不含叶绿体。"),
    )


def _jb_u02_t03_s1(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        return _q(
            (
                "新疆哈密瓜格外甜，重要原因是当地白天光照强、夜间气温低。从光合作用与呼吸作用关系分析，夜间低温的作用是：",
                "Hami melons grown in Xinjiang are unusually sweet due to sunny days and cold nights. How do cold nights increase sugar accumulation?",
            ),
            [
                ("减弱夜间呼吸作用，减少白天合成有机物的消耗，从而增加有机物净积累", "Slows nighttime respiration, reducing consumption of daytime sugars and increasing net accumulation"),
                ("增强夜间光合作用，合成更多葡萄糖", "Boosts nighttime photosynthesis to produce extra glucose"),
                ("完全抑制叶片气孔白天吸收二氧化碳", "Stops stomata from absorbing CO2 during the day"),
                ("加快线粒体分解淀粉的速率", "Speeds up mitochondrial breakdown of starch"),
            ],
            (
                "夜间无光不进行光合作用，但植物仍进行呼吸作用消耗有机物；低温抑制呼吸酶活性，减少夜间消耗，使昼夜净积累量更高。",
                "No photosynthesis occurs at night, while respiration continues; cooler nights slow respiration and preserve more sugars.",
            ),
            ("hb_net_vs_gross_photo", "hb_resp_co2_o2_ratio", "hb_concept_wording_causal_gap"),
            ("有机物净积累 = 白天光合合成 - 全天呼吸消耗。", "夜间低温降低了呼吸消耗。"),
        )
    return _q(
        (
            "下列关于绿色植物呼吸作用的说法，正确的是：",
            "Which statement about cellular respiration in green plants is correct?",
        ),
        [
            ("所有活细胞在有光和无光条件下都能进行，主要场所是线粒体", "Occurs in all living cells both day and night, mainly in mitochondria"),
            ("只在夜晚无光时进行，白天只进行光合作用", "Occurs only at night, while only photosynthesis occurs during the day"),
            ("主要场所是叶绿体，吸收二氧化碳并释放氧气", "Occurs mainly in chloroplasts, absorbing CO2 and releasing O2"),
            ("把光能直接转化为化学能储存起来", "Directly converts light energy into stored chemical energy"),
        ],
        (
            "呼吸作用是所有活细胞的基本特征，有光无光均在进行，主要在线粒体内分解有机物、消耗氧气并释放生命活动所需能量。",
            "Respiration runs continuously day and night in all living cells (chiefly mitochondria), oxidizing organic matter to release usable energy.",
        ),
        ("hb_resp_co2_o2_ratio", "hb_net_vs_gross_photo", "hb_concept_wording_causal_gap"),
        ("辨析光合（需光、叶绿体、储能）与呼吸（全天候、线粒体、释能）。",),
    )


def _jb_u03_t01_s1(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    items = [
        ("淀粉", "Starch", "口腔", "mouth", "葡萄糖", "glucose", "氨基酸", "amino acids", "甘油和脂肪酸", "glycerol and fatty acids"),
        ("蛋白质", "Protein", "胃", "stomach", "氨基酸", "amino acids", "葡萄糖", "glucose", "麦芽糖", "maltose"),
        ("脂肪", "Fat", "小肠", "small intestine", "甘油和脂肪酸", "glycerol and fatty acids", "葡萄糖", "glucose", "氨基酸", "amino acids"),
    ]
    item = rng.choice(items[1:] if unseen else items[:2])
    return _q(
        (
            f"人体消化道中，{item[0]}开始进行化学性消化的部位以及最终在小肠内被分解成的可吸收小分子依次是：",
            f"In the human digestive tract, where does chemical digestion of {item[1]} begin, and what is its final absorbable product in the small intestine?",
        ),
        [
            (f"{item[2]}；{item[4]}", f"{item[3]}; {item[5]}"),
            (f"{item[2]}；{item[6]}", f"{item[3]}; {item[7]}"),
            (f"食道；{item[4]}", f"esophagus; {item[5]}"),
            (f"大肠；{item[8]}", f"large intestine; {item[9]}"),
        ],
        (
            f"{item[0]}在{item[2]}开始初步化学消化，最终在小肠内彻底分解为{item[4]}并被小肠绒毛吸收。",
            f"{item[1]} begins chemical digestion in the {item[3]} and is completely broken down into {item[5]} in the small intestine.",
        ),
        ("hb_concept_wording_causal_gap", "hb_water_salt_func_mix", "domain_boundary_omitted"),
        ("淀粉：口腔→葡萄糖；蛋白质：胃→氨基酸；脂肪：小肠→甘油+脂肪酸。",),
    )


def _jb_u03_t02_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        return _q(
            (
                "若患者手臂静脉注射消炎药治疗肺部感染，药物随血液循环最先到达心脏的哪个腔？",
                "An antibiotic is injected into an arm vein to treat a lung infection. Which chamber of the heart does the drug enter first?",
            ),
            [
                ("右心房", "Right atrium"),
                ("左心房", "Left atrium"),
                ("左心室", "Left ventricle"),
                ("右心室", "Right ventricle"),
            ],
            (
                "上肢静脉血经上腔静脉汇入右心房，再经右心室和肺动脉输送至肺部毛细血管。",
                "Venous blood from the arm flows via the superior vena cava into the right atrium first, then to the right ventricle and lungs.",
            ),
            ("converse_confusion", "hb_concept_wording_causal_gap", "hb_exp_conclusion_overreach"),
            ("体循环静脉血经上/下腔静脉回流至右心房。", "血液在心脏内始终沿“心房→心室→动脉”单向流动。"),
        )
    return _q(
        (
            "人体心脏四个腔中，心壁肌肉最厚且负责将含氧丰富的动脉血泵向全身各处的是：",
            "Among the four chambers of the human heart, which has the thickest muscular wall and pumps oxygenated blood to the entire body?",
        ),
        [
            ("左心室", "Left ventricle"),
            ("右心室", "Right ventricle"),
            ("左心房", "Left atrium"),
            ("右心房", "Right atrium"),
        ],
        (
            "左心室连接主动脉，负责体循环长距离泵血至全身组织，因此其心肌壁最厚；右心室仅负责较短的肺循环。",
            "The left ventricle pumps blood into the aorta across the entire systemic circulation, so its muscular wall is thickest.",
        ),
        ("converse_confusion", "hb_concept_wording_causal_gap", "hb_exp_conclusion_overreach"),
        ("结构与功能相适应：输送距离越远，心室肌壁越厚。",),
    )


def _jb_u03_t03_s1(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        return _q(
            (
                "某人手指被针扎后能清晰感到疼痛，但手无法缩回。结合反射弧结构分析，受损部位最可能是：",
                "After a pinprick on a finger, a patient clearly feels pain but cannot pull the hand back. Which part of the reflex arc is most likely damaged?",
            ),
            [
                ("传出神经或效应器", "Efferent (motor) nerve or effector"),
                ("感受器", "Sensory receptor"),
                ("传入神经", "Afferent (sensory) nerve"),
                ("大脑皮层痛觉中枢", "Pain center in cerebral cortex"),
            ],
            (
                "能感到疼痛说明感受器、传入神经和上传至大脑皮层的通路完好；不能缩手说明神经中枢发出的指令未能通过传出神经到达效应器。",
                "Feeling pain proves the receptor and afferent pathway are intact; inability to move points to damage in the efferent nerve or effector.",
            ),
            ("converse_confusion", "hb_concept_wording_causal_gap", "hb_exp_conclusion_overreach"),
            ("反射弧顺序：感受器→传入神经→神经中枢→传出神经→效应器。", "有感觉说明前半段完好，无动作说明后半段受损。"),
        )
    return _q(
        (
            "完成缩手反射的神经结构是反射弧，神经冲动在反射弧中传导的正确顺序是：",
            "What is the correct order of nerve impulse transmission along a reflex arc?",
        ),
        [
            ("感受器 → 传入神经 → 神经中枢 → 传出神经 → 效应器", "Receptor → afferent nerve → nerve center → efferent nerve → effector"),
            ("效应器 → 传入神经 → 神经中枢 → 传出神经 → 感受器", "Effector → afferent nerve → nerve center → efferent nerve → receptor"),
            ("感受器 → 传出神经 → 神经中枢 → 传入神经 → 效应器", "Receptor → efferent nerve → nerve center → afferent nerve → effector"),
            ("神经中枢 → 感受器 → 传入神经 → 传出神经 → 效应器", "Nerve center → receptor → afferent nerve → efferent nerve → effector"),
        ],
        (
            "反射弧由感受器接收刺激产生冲动，经传入神经送至神经中枢整合，再经传出神经传到效应器作出反应。",
            "Impulses travel strictly from receptor → afferent nerve → nerve center → efferent nerve → effector.",
        ),
        ("converse_confusion", "hb_concept_wording_causal_gap", "hb_exp_conclusion_overreach"),
        ("抓住起止两端：感受器接刺激，效应器做反应。",),
    )


def _jb_u04_t01_s1(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    return _q(
        (
            "关于细胞核、染色体、DNA 和基因之间的层级包含关系，从大到小排列正确的是：",
            "Which ordering correctly ranks nucleus, chromosome, DNA, and gene from largest to smallest?",
        ),
        [
            ("细胞核 > 染色体 > DNA > 基因", "Nucleus > Chromosome > DNA > Gene"),
            ("细胞核 > DNA > 染色体 > 基因", "Nucleus > DNA > Chromosome > Gene"),
            ("染色体 > 细胞核 > DNA > 基因", "Chromosome > Nucleus > DNA > Gene"),
            ("细胞核 > 染色体 > 基因 > DNA", "Nucleus > Chromosome > Gene > DNA"),
        ],
        (
            "细胞核内含有染色体，染色体主要由 DNA 和蛋白质组成，基因是 DNA 分子上具有特定遗传效应的片段。",
            "Chromosomes reside in the nucleus and are composed of DNA and proteins; genes are functional segments along DNA.",
        ),
        ("hb_concept_wording_causal_gap", "domain_boundary_omitted", "hb_exp_conclusion_overreach"),
        ("染色体由 DNA 与蛋白质构成，基因是 DNA 上的片段。",),
    )


def _jb_u04_t02_s1(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    trait = rng.choice([("双眼皮", "单眼皮", "double eyelids", "single eyelids"), ("能卷舌", "不能卷舌", "tongue rolling", "non-rolling")])
    return _q(
        (
            f"一对均为{trait[0]}的夫妇生下了一个{trait[1]}的孩子（控制该性状的基因用 A/a 表示）。据此可直接推知显性性状和父母基因组成分别是：",
            f"Two parents who both have {trait[2]} have a child with {trait[3]} (alleles A/a). What are the dominant trait and both parents' genotypes?",
        ),
        [
            (f"{trait[0]}为显性；父母均为杂合体 Aa", f"{trait[2]} is dominant; both parents are heterozygous Aa"),
            (f"{trait[1]}为显性；父母均为纯合体 aa", f"{trait[3]} is dominant; both parents are homozygous aa"),
            (f"{trait[0]}为显性；父母分别为纯合 AA 与杂合 Aa", f"{trait[2]} is dominant; parents are AA and Aa"),
            (f"{trait[1]}为显性；父母均为杂合体 Aa", f"{trait[3]} is dominant; both parents are heterozygous Aa"),
        ],
        (
            f"“无中生有为隐性”：双亲均表现为{trait[0]}却生出{trait[1]}孩子，故{trait[1]}为隐性（aa），父母各提供一个 a 基因且本身显性，必均为 Aa。",
            f"When two parents sharing a trait produce a child with the alternate trait, the child's trait ({trait[3]}) is recessive (aa), so both parents must be heterozygous Aa.",
        ),
        ("hb_selfing_vs_random", "converse_confusion", "hb_concept_wording_causal_gap"),
        ("用“无中生有为隐性”先定隐性性状。", "隐性子代 aa 的两个 a 必分别来自父亲和母亲。"),
    )


def _jb_u04_t02_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        return _q(
            (
                "已知控制有耳垂（A）对无耳垂（a）为显性。若父亲基因组成为 Aa、母亲基因组成为 aa，则他们生出有耳垂孩子的概率是：",
                "Free earlobes (A) are dominant over attached earlobes (a). If father is Aa and mother is aa, what is the probability of a child with free earlobes?",
            ),
            [
                ("50%（1/2）", "50% (1/2)"),
                ("25%（1/4）", "25% (1/4)"),
                ("75%（3/4）", "75% (3/4)"),
                ("100%", "100%"),
            ],
            (
                "Aa 产生 A、a 两种配子各占 1/2，aa 只产生 a 配子，组合后子代为 Aa（有耳垂）占 1/2，aa（无耳垂）占 1/2。",
                "Crossing Aa × aa yields 50% Aa (dominant) and 50% aa (recessive).",
            ),
            ("hb_selfing_vs_random", "formula_misapplied", "hb_sex_linked_pedigree"),
            ("写出亲代配子类型：Aa → A, a；aa → a。", "列棋盘得 Aa : aa = 1 : 1。"),
        )
    return _q(
        (
            "已知能卷舌（A）对不能卷舌（a）为显性。一对基因组成为 Aa 的夫妇生育孩子，孩子表现为不能卷舌（aa）的概率为：",
            "Tongue rolling (A) is dominant over non-rolling (a). If both parents are Aa, what is the probability their child is a non-roller (aa)?",
        ),
        [
            ("25%（1/4）", "25% (1/4)"),
            ("50%（1/2）", "50% (1/2)"),
            ("75%（3/4）", "75% (3/4)"),
            ("0%", "0%"),
        ],
        (
            "Aa × Aa 的子代基因型比例为 AA : Aa : aa = 1 : 2 : 1，故表现为隐性性状 aa 的概率为 1/4（25%）。",
            "Aa × Aa produces AA : Aa : aa = 1 : 2 : 1, giving a 1/4 (25%) chance of recessive aa.",
        ),
        ("hb_selfing_vs_random", "formula_misapplied", "hb_sex_linked_pedigree"),
        ("Aa × Aa 组合共有 AA、Aa、Aa、aa 四种等可能结果。", "aa 占 1/4 = 25%。"),
    )


def _jb_u04_t02_s3(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    return _q(
        (
            "一对夫妇第一胎生了女孩，他们计划生育第二胎。关于人类生殖细胞性染色体与第二胎生男孩的概率，正确的是：",
            "A couple's first child is a girl. Regarding human sex chromosomes and the probability that their second child is a boy, which is correct?",
        ),
        [
            ("父亲产生含 X 和含 Y 两种精子比例 1:1，第二胎生男孩概率仍为 50%", "Father produces X and Y sperm in a 1:1 ratio, so the probability of a boy remains 50%"),
            ("因第一胎是女孩，第二胎生男孩概率上升至 75%", "Because the first child was a girl, the chance of a boy rises to 75%"),
            ("母亲卵细胞决定孩子性别，含 Y 卵细胞结合即生男孩", "The mother's egg determines sex via Y-bearing eggs"),
            ("正常男性体细胞染色体组成为 22 条 + XY", "Normal male somatic cells have 22 chromosomes + XY"),
        ],
        (
            "女性只产生含 X 的卵细胞，男性产生含 X 和含 Y 两种精子且数量均等；每次受精都是独立随机事件，生男生女机会均为 50%。",
            "Eggs carry only X while sperm carry X or Y equally; each fertilization is an independent event with a 50% chance of a boy.",
        ),
        ("hb_sex_linked_pedigree", "formula_misapplied", "hb_concept_wording_causal_gap"),
        ("人类体细胞有 23 对（46 条）染色体，精子含 22 条+X 或 22 条+Y。", "每次生育独立，生男生女均为 1/2。"),
    )


def _jb_u04_t03_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        return _q(
            (
                "在食物链“草 → 兔 → 狐”所处生态系统中，若农田受到难分解重金属（如汞）污染，一段时间后体内重金属浓度最高的生物是：",
                "In a grassland food chain 'Grass → Rabbit → Fox' contaminated by persistent heavy metals (e.g., mercury), which organism accumulates the highest concentration?",
            ),
            [
                ("狐（营养级最高，生物富集作用最强）", "Fox (highest trophic level experiences greatest bioaccumulation)"),
                ("草（直接从土壤吸收，浓度最高）", "Grass (absorbs directly from soil, highest concentration)"),
                ("兔（数量适中，浓度最高）", "Rabbit (intermediate trophic level)"),
                ("三者体内重金属浓度完全相等", "All three have identical concentrations"),
            ],
            (
                "不易分解且难排出的有毒物质沿食物链逐级积累（生物富集），营养级越高的消费者体内残留浓度越高，故狐体内最高。",
                "Persistent toxins biomagnify up the food chain, reaching their highest concentration in top consumers (the fox).",
            ),
            ("converse_confusion", "hb_concept_wording_causal_gap", "hb_s_curve_k_half_rate"),
            ("能量沿食物链逐级递减，而难分解有毒物质沿食物链逐级富集递增。",),
        )
    return _q(
        (
            "下列四条食物链的书写中，完全符合生物学规范的是：",
            "Which of the following food chains is written strictly according to biological conventions?",
        ),
        [
            ("草 → 蝗虫 → 青蛙 → 蛇", "Grass → Locust → Frog → Snake"),
            ("阳光 → 草 → 兔 → 狼", "Sunlight → Grass → Rabbit → Wolf"),
            ("草 ← 兔 ← 狐", "Grass ← Rabbit ← Fox"),
            ("草 → 鼠 → 蛇 → 细菌", "Grass → Mouse → Snake → Bacteria"),
        ],
        (
            "食物链必须从生产者（绿色植物）开始，终点是最高级消费者，箭头由被捕食者指向捕食者，且不包含阳光（非生物部分）和细菌/真菌（分解者）。",
            "A food chain must start with a producer, point from prey to predator, and exclude abiotic factors (sunlight) and decomposers (bacteria).",
        ),
        ("converse_confusion", "hb_concept_wording_causal_gap", "hb_s_curve_k_half_rate"),
        ("四检查：起点是生产者、无阳光、无分解者、箭头指向捕食者。",),
    )


TEMPLATES: dict[str, KcSpecFn] = {
    "j_bio.u01.t01.s1": _jb_u01_t01_s1,
    "j_bio.u01.t01.s2": _jb_u01_t01_s2,
    "j_bio.u01.t02.s1": _jb_u01_t02_s1,
    "j_bio.u01.t03.s1": _jb_u01_t03_s1,
    "j_bio.u02.t01.s2": _jb_u02_t01_s2,
    "j_bio.u02.t02.s1": _jb_u02_t02_s1,
    "j_bio.u02.t02.s2": _jb_u02_t02_s2,
    "j_bio.u02.t03.s1": _jb_u02_t03_s1,
    "j_bio.u03.t01.s1": _jb_u03_t01_s1,
    "j_bio.u03.t02.s2": _jb_u03_t02_s2,
    "j_bio.u03.t03.s1": _jb_u03_t03_s1,
    "j_bio.u04.t01.s1": _jb_u04_t01_s1,
    "j_bio.u04.t02.s1": _jb_u04_t02_s1,
    "j_bio.u04.t02.s2": _jb_u04_t02_s2,
    "j_bio.u04.t02.s3": _jb_u04_t02_s3,
    "j_bio.u04.t03.s2": _jb_u04_t03_s2,
}

__all__ = ["TEMPLATES"]
