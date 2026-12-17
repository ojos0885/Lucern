"""Junior-high Chemistry (`j_chem`) KC templates covering all 42 anchor & flagship Sub-KCs.

Strictly junior curriculum scope (0 high-school leaks: no mol, 22.4 L, K_a, K_sp, or hc_* codes).
"""

from __future__ import annotations

from collections.abc import Sequence
import random

from . import KcSpecFn, KcTemplateSpec, kc_spec

_Pair = tuple[str, str]


def _question(
    stem: _Pair,
    choices: Sequence[str | _Pair],
    why: _Pair,
    codes: tuple[str, str, str],
    steps: tuple[str, ...] = (),
    *,
    answer: int = 0,
) -> KcTemplateSpec:
    """Keep translations, chemical notation and the scoring key together.

    Strings are shared notation. Pairs give the Chinese and English wording.
    Codes follow the three remaining choices in order before shuffling.
    """
    pairs = [(x, x) if isinstance(x, str) else x for x in choices]
    zh, en = pairs.pop(answer)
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
        steps_zh=steps,
    )


def _jc_u01_t01_s1(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    events = [
        ("冰块融化", "ice melting", False),
        ("纸张燃烧", "paper burning", True),
        ("玻璃破碎", "glass shattering", False),
        ("铁钉生锈", "iron rusting", True),
        ("干冰升华", "dry ice subliming", False),
        ("苹果腐烂", "an apple rotting", True),
        ("铜器表面生成铜绿", "a copper object developing a green patina", True),
        ("灯丝通电发光", "a filament glowing in a sealed light bulb", False),
    ]
    left = rng.choice(events[4:6] if unseen else events[:2])
    right = rng.choice(events[6:] if unseen else events[2:4])
    choices = [
        ("两者都没有生成新物质", "Neither forms a new substance"),
        ("只有后者生成新物质", "Only the second forms a new substance"),
        ("只有前者生成新物质", "Only the first forms a new substance"),
        ("两者都生成了新物质", "Both form new substances"),
    ]
    i = 2 * int(left[2]) + int(right[2])
    kinds = ("物理变化", "化学变化")
    labels = ("physical", "chemical")
    return _question(
        (
            f"比较{left[0]}和{right[0]}，按物理变化和化学变化的本质区别，哪项判断正确？",
            f"Compare {left[1]} with {right[1]}. Which statement distinguishes physical and chemical changes correctly?",
        ),
        choices,
        (
            f"{left[0]}属于{kinds[left[2]]}，{right[0]}属于{kinds[right[2]]}。判断的关键是变化后有没有生成新物质。",
            f"The first change is {labels[left[2]]} and the second is {labels[right[2]]}. A chemical change forms a new substance.",
        ),
        ("jc_phys_vs_chem_change", "jc_change_phenom_as_proof", "jc_reversible_means_phys"),
        (
            "分别确定两个过程开始时的物质。",
            "逐个判断产物的种类是否改变。",
            "发光、放热或难以恢复原状都不能单独作为发生化学变化的证据。",
        ),
        answer=i,
    )


def _jc_u01_t05_s3(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    volume = rng.choice([18, 36, 42])
    above = rng.choice([True, False])
    view = ("俯视", "from above") if above else ("仰视", "from below")
    steps = (
        "量筒放平，观察水的凹液面最低点。",
        "量筒的刻度向上增大，先判断视线通过哪条刻度线。",
        "读数固定时，实际量取量的偏差与读数偏差相反。",
    )
    if unseen:
        return _question(
            (
                f"两支相同的 50 mL 量筒分别量水。甲仰视、乙俯视，读数都是 {volume} mL。改为平视，谁的实际体积较大？",
                f"Two identical 50 mL measuring cylinders contain water. A reads {volume} mL from below and B reads {volume} mL from above. Compare the actual volumes.",
            ),
            [
                (
                    f"甲大于 {volume} mL，乙小于 {volume} mL",
                    f"A exceeds {volume} mL and B is below it",
                ),
                (
                    f"乙大于 {volume} mL，甲小于 {volume} mL",
                    f"B exceeds {volume} mL and A is below it",
                ),
                (f"两者都是 {volume} mL", f"Both equal {volume} mL"),
                (f"两者都小于 {volume} mL", f"Both are below {volume} mL"),
            ],
            (
                "仰视读数偏小，甲的实际水量较多。俯视读数偏大，乙的实际水量较少。",
                "A reading from below is too low, so A contains more. A reading from above is too high, so B contains less.",
            ),
            ("jc_cylinder_read_inverted", "jc_quant_ratio_unit_err", "jc_lab_apparatus_safety_err"),
            steps,
        )
    return _question(
        (
            f"某同学用 50 mL 量筒量水，{view[0]}凹液面最低点。读数有何偏差？若照此读到 {volume} mL，筒内实际体积相对于目标值又有何偏差？",
            f"A student reads the bottom of the meniscus {view[1]} in a 50 mL cylinder. How are the reading and the actual volume when filled to an apparent {volume} mL biased, respectively?",
        ),
        [
            ("读数偏大，实际体积偏小", "Reading high, volume low"),
            ("读数偏小，实际体积偏大", "Reading low, volume high"),
            ("两者都偏大", "Both high"),
            ("两者都偏小", "Both low"),
        ],
        (
            "俯视时视线经过较高刻度，读数偏大，达到目标读数时水量不足。仰视时两项偏差正好相反。",
            "Viewing from above projects the meniscus onto a higher mark, so the cylinder is underfilled. Viewing from below has the opposite effect.",
        ),
        ("jc_cylinder_read_inverted", "jc_quant_ratio_unit_err", "jc_lab_apparatus_safety_err"),
        steps,
        answer=0 if above else 1,
    )


def _jc_u02_t01_s1(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    scale = rng.choice([1, 2, 3, 5])
    total, oxygen, nitrogen = 100 * scale, 21 * scale, 78 * scale
    if unseen:
        stem = (
            f"同温同压下，某份干燥空气含氧气约 {oxygen} mL。按氧气占 21%、氮气占 78% 估算，原空气和其中氮气的体积依次为多少？",
            f"Dry air contains about {oxygen} mL of oxygen at the same temperature and pressure. Using 21% oxygen and 78% nitrogen by volume, estimate the air and nitrogen volumes, in order.",
        )
        pairs = [(total, nitrogen), (total, total - oxygen), (nitrogen, total), (total, oxygen)]
    else:
        stem = (
            f"在同温同压下，{total} mL 干燥空气中的氧气和氮气体积依次最接近哪一组？",
            f"At the same temperature and pressure, estimate the oxygen and nitrogen volumes in {total} mL of dry air, in order.",
        )
        pairs = [
            (oxygen, nitrogen),
            (nitrogen, oxygen),
            (oxygen, total - oxygen),
            (scale, nitrogen),
        ]
    return _question(
        stem,
        [f"$({a}, {b})$ mL" for a, b in pairs],
        (
            f"干燥空气按体积计，氧气约占 21%，氮气约占 78%。所以 {total} mL 空气中约有 {oxygen} mL 氧气、{nitrogen} mL 氮气，还有其他气体。",
            f"Dry air is about 21% oxygen and 78% nitrogen by volume. Thus {total} mL contains about {oxygen} mL oxygen and {nitrogen} mL nitrogen, with other gases making up the rest.",
        ),
        ("jc_air_o2_mass_vs_vol", "jc_quant_ratio_unit_err", "jc_formula_mass_frac_100"),
        (
            "先确认题目给的是空气还是某种组分的体积。",
            "用组分的体积分数把它与空气总体积联系起来。",
            "氮气和氧气以外还含有稀有气体等，不能把剩下的全算成氮气。",
        ),
    )


def _jc_u02_t04_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    events = [
        (
            "红磷在空气中燃烧",
            "red phosphorus burning in air",
            "产生大量白烟",
            "produces abundant white smoke",
        ),
        (
            "细铁丝在氧气中燃烧",
            "iron wire burning in oxygen",
            "火星四射，生成黑色固体",
            "scatters sparks and forms a black solid",
        ),
        (
            "镁条在空气中燃烧",
            "magnesium burning in air",
            "发出耀眼白光，留下白色固体",
            "emits brilliant white light and leaves a white solid",
        ),
        (
            "木炭在氧气中燃烧",
            "charcoal burning in oxygen",
            "发出白光，产生使澄清石灰水变浑浊的气体",
            "glows brightly and produces a gas that clouds limewater",
        ),
        (
            "硫在氧气中燃烧",
            "sulfur burning in oxygen",
            "发出明亮的蓝紫色火焰",
            "burns with a bright blue-violet flame",
        ),
        (
            "硫在空气中燃烧",
            "sulfur burning in air",
            "发出微弱的淡蓝色火焰",
            "burns with a faint pale blue flame",
        ),
    ]
    idx = rng.choice([3, 4, 5] if unseen else [0, 1, 2])
    z, en, obs, desc = events[idx]
    incorrect = [(v[2], v[3]) for j, v in enumerate(events) if j != idx]
    if not idx:
        incorrect = [("出现大量白雾", "produces abundant white mist"), *rng.sample(incorrect, 2)]
    else:
        incorrect = rng.sample(incorrect, 3)
    return _question(
        (f"查看{z}的实验记录，哪条现象描述符合观察结果？", f"Which observation matches {en}?"),
        [(obs, desc), *incorrect],
        (
            f"{z}时，{obs}。记录现象要区分光和火焰，也要区分固体小颗粒形成的烟与液滴形成的雾。",
            f"The sample {desc}. Distinguish light from a flame, and smoke made of solid particles from mist made of droplets.",
        ),
        ("jc_o2_burn_smoke_vs_fog", "jc_obs_conclusion_as_phenom", "jc_o2_combust_vs_support"),
        (
            "确认燃烧物和气体环境。",
            "对照发光、火焰颜色及生成物的外观。",
            "现象写直接观察到的变化，物质名称留给结论。",
        ),
    )


def _jc_u02_t06_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    steps = (
        "确定两组反应物的种类和起始量。",
        "比较相同时间的产气量，再比较完全反应后的产气量。",
        "检验催化剂还应比较它在反应前后的质量和化学性质。",
    )
    if unseen:
        mass = rng.choice([20, 30, 40])
        return _question(
            (
                f"两份各 {mass} g、质量分数相同的过氧化氢溶液，只有甲加了少量二氧化锰。其他条件相同，如何比较开始时的产氧速率和完全分解后的产氧总量？",
                f"Two {mass} g portions of the same hydrogen peroxide solution differ only in that A contains a little manganese dioxide. Compare initial oxygen production rates and final oxygen amounts after complete decomposition.",
            ),
            [
                ("甲较快，总量相等", "A faster, equal totals"),
                ("甲较快，甲总量大", "A faster, larger total in A"),
                ("乙较快，总量相等", "B faster, equal totals"),
                ("速率相同，甲总量小", "Equal rates, smaller total in A"),
            ],
            (
                "二氧化锰能加快过氧化氢分解。两份过氧化氢质量相等，完全分解后产生的氧气总量相等。",
                "Manganese dioxide speeds decomposition. Equal initial amounts of peroxide give equal amounts of oxygen on completion.",
            ),
            ("jc_o2_catalyst_mass_change", "jc_decomp_vs_comb_type", "jc_exp_control_var_missing"),
            steps,
        )
    substance, en = rng.choice(
        [
            ("过氧化氢分解", "hydrogen peroxide decomposition"),
            ("氯酸钾受热分解", "thermal decomposition of potassium chlorate"),
        ]
    )
    return _question(
        (
            f"研究二氧化锰对{substance}的催化作用，已经证实反应加快。还要核验哪两项性质？",
            f"Manganese dioxide speeds up {en}. What else must be checked to establish its catalytic role?",
        ),
        [
            ("反应前后质量和化学性质", "Mass and chemical properties before and after"),
            ("反应前后形状和体积", "Shape and volume before and after"),
            ("反应后颜色和颗粒大小", "Final colour and particle size"),
            ("反应中温度和容器形状", "Temperature and container shape during reaction"),
        ],
        (
            "除了改变反应速率，催化剂在反应前后还应保持质量和化学性质不变，仅比较外观不够。",
            "A catalyst changes the reaction rate and retains its mass and chemical properties after the reaction. Appearance alone cannot establish this.",
        ),
        ("jc_o2_catalyst_mass_change", "jc_decomp_vs_comb_type", "jc_exp_control_var_missing"),
        steps,
    )


def _jc_u03_t01_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    observations = [
        ("花香能从花园飘到远处", "a floral scent spreading from a garden", 0),
        (
            "一定量氧气被压缩后体积明显减小",
            "a fixed amount of oxygen occupying less volume under pressure",
            1,
        ),
        (
            "在其他条件相同时，品红在较热的水中扩散得较快",
            "a dye diffusing faster in warmer water under otherwise identical conditions",
            2,
        ),
        (
            "水和酒精混合后冷却至原温度，体积小于二者原体积之和",
            "water and ethanol contracting on mixing after returning to the original temperature",
            1,
        ),
        (
            "密闭容器中两种互不反应的气体逐渐混合均匀",
            "two unreactive gases mixing in a sealed vessel",
            0,
        ),
        (
            "相同条件下，温度较高时氧气分子的平均运动速率较大",
            "the average speed of oxygen molecules increasing with temperature",
            2,
        ),
    ]
    z, e, index = rng.choice(observations[3:] if unseen else observations[:3])
    explanations = [
        ("分子在不断做无规则运动", "Molecules move randomly and continuously"),
        (
            "分子之间存在间隔，间隔可以改变",
            "There is space between molecules, and the spacing can change",
        ),
        ("升高温度使分子的热运动加快", "Heating increases molecular thermal motion"),
        ("每个分子的质量随外界条件改变", "The mass of each molecule changes with the surroundings"),
    ]
    return _question(
        (
            f"从分子角度看，{z}。哪一条最能解释这个现象？",
            f"What molecular property best explains {e}?",
        ),
        explanations,
        (
            f"这一现象主要说明{explanations[index][0]}。同一种分子的大小和质量不会因为扩散或压缩而明显改变。",
            f"{explanations[index][1]}. Diffusion or compression need not change the mass or size of each molecule.",
        ),
        ("jc_molecule_expand_heat", "jc_phys_vs_chem_change", "jc_atom_vs_molecule_div"),
        (
            "找出改变的宏观量。",
            "区分分子本身和分子之间的距离。",
            "扩散要考虑运动，体积变化要看间隔，比较快慢还要考虑温度。",
        ),
        answer=index,
    )


def _jc_u03_t04_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    steps = (
        "把各层电子数相加。",
        "质子数决定元素种类，质子数与电子总数之差决定电荷。",
        "区分中性原子的最外层电子数和形成离子后的电子排布。",
    )
    if unseen:
        z, layers, charge = rng.choice(
            [(11, (2, 8), 1), (16, (2, 8, 8), -2), (8, (2, 8), -2), (12, (2, 8), 2)]
        )
        return _question(
            (
                f"某微粒的结构示意图中，核内有 {z} 个质子，各层电子数由内向外为 {layers}。以一个元电荷为单位，它所带的电荷量是多少？",
                f"A particle has {z} protons and shell populations {layers}, from the inside out. Find its signed charge in elementary units.",
            ),
            ["$+1$", "$+2$", "$-1$", "$-2$"],
            (
                f"核外共有 {sum(layers)} 个电子。质子数减电子数为 {charge:+d}，正值表示阳离子，负值表示阴离子。",
                f"Subtract {sum(layers)} electrons from {z} protons to obtain charge {charge:+d}.",
            ),
            (
                "jc_electron_shell_rule_err",
                "jc_ion_diagram_neutral_mix",
                "jc_atom_struct_proton_id",
            ),
            steps,
            answer=[1, 2, -1, -2].index(charge),
        )
    z, layers, idx = rng.choice(
        [(12, (2, 8, 2), 0), (17, (2, 8, 7), 1), (10, (2, 8), 2), (20, (2, 8, 8, 2), 0)]
    )
    return _question(
        (
            f"结构示意图中核内质子数为 {z}，各层电子数从内到外为 {layers}。该原子所属元素及常见得失电子特点是什么？",
            f"A diagram shows {z} protons and electron shell populations {layers} from inside out. Classify the element and its usual electron transfer behaviour.",
        ),
        [
            ("金属，易失去两个电子", "Metal, tends to lose two electrons"),
            ("非金属，易得到一个电子", "Nonmetal, tends to gain one electron"),
            ("稀有气体，化学性质稳定", "Noble gas, chemically stable"),
            ("金属，易得到两个电子", "Metal, tends to gain two electrons"),
        ],
        (
            f"电子总数等于质子数。该原子最外层有 {layers[-1]} 个电子。镁、钙常失两个电子，氯常得一个电子，氖的最外层已排满。",
            f"The atom has {layers[-1]} outer electrons. Magnesium and calcium tend to lose two, chlorine gains one, and neon has a full shell.",
        ),
        ("jc_electron_shell_rule_err", "jc_ion_diagram_neutral_mix", "jc_atom_struct_proton_id"),
        steps,
        answer=idx,
    )


def _jc_u03_t07_s1(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    samples = [
        ("水", "water", "H2O", 3),
        ("二氧化碳", "carbon dioxide", "CO2", 3),
        ("氨", "ammonia", "NH3", 4),
        ("甲烷", "methane", "CH4", 5),
        ("过氧化氢", "hydrogen peroxide", "H2O2", 4),
        ("乙醇", "ethanol", "C2H5OH", 9),
    ]
    z, en, sub, atoms = rng.choice(samples[3:] if unseen else samples[:3])
    elements = 3 if sub == "C2H5OH" else 2
    return _question(
        (
            rf"由{z}的化学式 $\ce{{ {sub} }}$ 判断，哪项既说明物质的元素组成，又说明一个分子的原子构成？",
            rf"Using the formula of {en}, $\ce{{ {sub} }}$, which statement describes both elemental composition and the atoms in one molecule?",
        ),
        [
            (
                f"由 {elements} 种元素组成，每个分子含 {atoms} 个原子",
                f"{elements} elements and {atoms} atoms per molecule",
            ),
            (
                f"由 {atoms} 种元素组成，每个分子含 {elements} 个原子",
                f"{atoms} elements and {elements} atoms per molecule",
            ),
            (
                f"由 {elements} 个元素组成，每个分子含 {atoms} 个分子",
                f"{elements} individual elements and {atoms} molecules in one molecule",
            ),
            (
                f"由 {elements} 种元素组成，每个分子含 {elements} 个原子",
                f"{elements} elements and {elements} atoms per molecule",
            ),
        ],
        (
            f"质子数相同的一类原子属于同一种元素。式中不同元素符号有 {elements} 种，各处下标相加得每个分子有 {atoms} 个原子，未标下标的按 1 计。",
            f"There are {elements} distinct element symbols. Add the subscripts, counting an omitted subscript as one, to get {atoms} atoms per molecule.",
        ),
        ("jc_element_vs_atom_macro_micro", "jc_atom_vs_molecule_div", "jc_formula_subscript_mix"),
        (
            "宏观组成用元素的种类表示。",
            "微观构成要说明每个分子中原子的个数。",
            "同一元素在不同位置出现时合并计数。",
        ),
    )


def _jc_u04_t03_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    steps = (
        "先按与电源正负极的连接关系识别两个电极。",
        "相同温度和压强下，生成氢气和氧气的体积比约为 2∶1。",
        "体积比与质量比要分别计算，水中氢、氧元素质量比约为 1∶8。",
    )
    if unseen:
        o = rng.choice([6, 10, 14, 16])
        return _question(
            (
                f"电解水时，负极一侧收集到 {2*o} mL 气体。同温同压下忽略气体溶解和损失，正极气体的体积及正、负两极气体的质量比依次是多少？取 H 为 1、O 为 16。",
                f"Water electrolysis gives {2*o} mL of gas at the negative electrode. At equal temperature and pressure with no losses, find the positive electrode gas volume and the positive-to-negative gas mass ratio. Use H = 1 and O = 16.",
            ),
            [f"{a} mL, ${b}$" for a, b in [(o, "8:1"), (o, "1:2"), (4 * o, "8:1"), (2 * o, "1:8")]],
            (
                f"同温同压下，正极的氧气约为负极氢气体积的一半，即 {o} mL。氧气与氢气的质量比为 16∶2，即 8∶1。",
                f"The oxygen volume is half the hydrogen volume, or {o} mL. Oxygen and hydrogen masses are in the ratio 16:2, or 8:1.",
            ),
            (
                "jc_electrolysis_h2_o2_pole",
                "jc_formula_elem_mass_vs_count",
                "jc_quant_ratio_unit_err",
            ),
            steps,
        )
    pole, en, idx = rng.choice([("正", "positive", 0), ("负", "negative", 1)])
    return _question(
        (
            f"电解水的装置中，与电源{pole}极相连的电极产生什么气体？同温同压下，它的体积约是另一侧的多少？",
            f"What gas forms at the {en} electrode during water electrolysis? Compare its volume with the other gas at the same temperature and pressure.",
        ),
        [
            ("氧气，约一半", "Oxygen, about half"),
            ("氢气，约两倍", "Hydrogen, about twice"),
            ("氢气，约一半", "Hydrogen, about half"),
            ("氧气，约两倍", "Oxygen, about twice"),
        ],
        (
            r"电解水的反应为 $\ce{2H2O} \xrightarrow{\text{通电}} \ce{2H2↑ + O2}\uparrow$。正极产生的氧气能使带火星的木条复燃，负极产生氢气。水由氢、氧两种元素组成。",
            "Oxygen at the positive electrode relights a glowing splint. Hydrogen at the negative electrode has about twice the volume. Water contains hydrogen and oxygen.",
        ),
        ("jc_electrolysis_h2_o2_pole", "jc_element_vs_atom_macro_micro", "jc_atom_vs_molecule_div"),
        steps,
        answer=idx,
    )


def _jc_u04_t06_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    examples = [
        ("KMnO4", "Mn", 1, 4, 1),
        ("Fe2O3", "Fe", 0, 3, 2),
        ("SO2", "S", 0, 2, 1),
        ("NaClO", "Cl", 1, 1, 1),
        ("K2MnO4", "Mn", 2, 4, 1),
        ("N2O5", "N", 0, 5, 2),
    ]
    sub, atom, metal, ox, count = rng.choice(examples[3:] if unseen else examples[:3])
    state = int((2 * ox - metal) / count)
    return _question(
        (
            rf"在 $\ce{{ {sub} }}$ 中，氧为 −2 价，若含钠或钾则均为 +1 价。{atom} 元素的化合价是多少？",
            rf"In $\ce{{ {sub} }}$ oxygen is −2, and any sodium or potassium is +1. Find the oxidation state of {atom}.",
        ),
        [f"${x:+d}$" for x in (state, -state, state + 1, -2 if state != 2 else -1)],
        (
            f"设化合价为 x。化合物中各元素化合价的代数和为零，得 ${metal}+{count}x-2\\times {ox}=0$，解得 x 为 +{state}。",
            f"The sum of oxidation states is zero. Solve ${metal}+{count}x-2\\times {ox}=0$ to obtain +{state}.",
        ),
        ("jc_valence_sum_nonzero", "jc_valence_vs_ion_notation", "jc_formula_subscript_mix"),
        (
            "数清各元素在化学式中的原子个数。",
            "将每种化合价乘以相应原子个数。",
            "用代数和为零求出未知价态并检查正负号。",
        ),
    )


def _jc_u04_t07_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    samples = [
        ("硫酸铁", "iron(III) sulfate", "Fe", "SO4", 3, 2),
        ("氢氧化钙", "calcium hydroxide", "Ca", "OH", 2, 1),
        ("碳酸铵", "ammonium carbonate", "NH4", "CO3", 1, 2),
        ("硝酸铜", "copper(II) nitrate", "Cu", "NO3", 2, 1),
        ("硫酸铝", "aluminium sulfate", "Al", "SO4", 3, 2),
        ("氢氧化镁", "magnesium hydroxide", "Mg", "OH", 2, 1),
    ]
    z, en, a, b, x, y = rng.choice(samples[3:] if unseen else samples[:3])

    def group(t: str, count: int) -> str:
        if count == 1:
            return t
        polyatomic = t in {"SO4", "OH", "NH4", "CO3", "NO3"}
        return (f"({t})" if polyatomic else t) + str(count)

    target = group(a, y) + group(b, x)
    raw = [target, a + b, group(a, x) + group(b, y), group(a, 3) + group(b, 4)]
    return _question(
        (
            rf"写出{z}的化学式，其中 $\ce{{ {a} }}$ 为 +{x} 价，$\ce{{ {b} }}$ 为 −{y} 价。哪项书写规范？",
            rf"Choose the formula of {en}. Use +{x} for $\ce{{ {a} }}$ and −{y} for $\ce{{ {b} }}$.",
        ),
        [rf"$\ce{{ {v} }}$" for v in raw],
        (
            rf"正负化合价代数和为零，最简个数比为 {y}∶{x}。原子团超过一个时要加括号，得到 $\ce{{ {target} }}$。",
            rf"The smallest ratio that balances the charges is {y}:{x}. Put parentheses around repeated polyatomic groups to get $\ce{{ {target} }}$.",
        ),
        ("jc_formula_subscript_mix", "jc_valence_sum_nonzero", "jc_valence_vs_ion_notation"),
        (
            "按名称确定正价部分和负价部分。",
            "求使化合价代数和为零的最简正整数比。",
            "下标只表示相应微粒的个数，写在整个原子团的括号之后。",
        ),
    )


def _jc_u05_t01_s1(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    steps = (
        "先区分投入量和实际参加反应的质量。",
        "把反应后剩余的原料从投入量中扣除。",
        "比较消耗的反应物总质量与新生成的物质总质量。",
    )
    if unseen:
        m, spare = rng.choice([(3, 1), (6, 2), (9, 1), (12, 3)])
        return _question(
            (
                f"在密闭容器中，{m+spare} g 镁与 {2*m//3} g 氧气反应，只生成氧化镁。氧气恰好用完，剩余镁 {spare} g。生成氧化镁多少克？",
                f"In a sealed vessel, {m+spare} g of Mg reacts with {2*m//3} g of oxygen to give only MgO. All oxygen is consumed and {spare} g of Mg remains. Find the mass of MgO.",
            ),
            [f"{x} g" for x in (5 * m // 3, 5 * m // 3 + spare, m, 5 * m // 3 - spare)],
            (
                f"实际消耗镁 {m} g 和氧气 {2*m//3} g。生成的氧化镁为 {5*m//3} g，剩余镁仍在容器中。",
                f"The {m} g of Mg consumed combines with {2*m//3} g of oxygen. The {5*m//3} g of MgO excludes the leftover Mg.",
            ),
            ("jc_eq_table_mass_excess", "jc_mass_conserv_open_gas", "jc_mass_conserv_phys_apply"),
            steps,
        )
    example, en = rng.choice(
        [
            ("冰融化成水", "ice melting"),
            ("水蒸气凝结成水", "steam condensing"),
            ("碘升华", "iodine subliming"),
        ]
    )
    return _question(
        (
            f"在密闭装置中观察到{example}，前后总质量相等。用这个实验验证化学反应中的质量守恒定律，缺少什么关键条件？",
            f"During {en} in a sealed vessel the total mass stays the same. What is missing for this experiment to test mass conservation in a chemical reaction?",
        ),
        [
            ("有新物质生成", "Formation of a new substance"),
            ("有气体进入装置", "Gas entering the vessel"),
            ("物质体积保持不变", "Constant volume of the substance"),
            ("反应前后温度发生变化", "A change of temperature during the reaction"),
        ],
        (
            "物态改变时物质的种类未变，密闭体系总质量也不变。要验证化学反应中的质量关系，还需发生化学变化。",
            "A change of state preserves both substance identity and total mass in a closed system. Testing the chemical law requires a reaction.",
        ),
        ("jc_mass_conserv_open_gas", "jc_mass_conserv_phys_apply", "jc_phys_vs_chem_change"),
        steps,
    )


def _jc_u05_t01_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    steps = (
        "标出天平上称量的部分。",
        "判断是否有物质进入或离开称量范围。",
        "用进入的质量减去逸出的质量求示数变化。",
    )
    if unseen:
        z, en, product, pen = rng.choice(
            [
                ("铜粉在空气中加热", "heating copper in air", "氧化铜", "copper(II) oxide"),
                ("铁丝在氧气中燃烧", "burning iron in oxygen", "四氧化三铁", "magnetite"),
            ]
        )
        dm = rng.choice([0.2, 0.4, 0.8])
        return _question(
            (
                f"{z}生成{product}。冷却后全部固体比原金属重 {dm:g} g，固体无损失。怎样解释这一变化？",
                f"After {en} to form {pen}, the cooled solid weighs {dm:g} g more than the metal. No solid was lost. What explains the gain?",
            ),
            [
                (f"有 {dm:g} g 氧气参与反应", f"{dm:g} g of oxygen reacted"),
                (f"一共生成 {dm:g} g 氧化物", f"Exactly {dm:g} g of oxide formed"),
                (f"有 {dm:g} g 气体从固体逸出", f"{dm:g} g of gas escaped from the solid"),
                ("金属原子在加热时变重", "The metal atoms became heavier on heating"),
            ],
            (
                "单独称固体时，起初未称入的氧气转化为氧化物中的氧。固体增加的质量就是消耗的氧气质量。",
                "The initial weighing excluded oxygen. The added mass of the solid equals the oxygen incorporated into the oxide.",
            ),
            ("jc_mass_conserv_phys_apply", "jc_mass_conserv_open_gas", "jc_atom_vs_molecule_div"),
            steps,
        )
    solid, en = rng.choice(
        [("大理石", "marble"), ("碳酸钠", "sodium carbonate"), ("碳酸氢钠", "sodium bicarbonate")]
    )
    return _question(
        (
            f"在敞口烧杯中让{solid}与稀盐酸反应。最初称量包括两种试剂和烧杯，忽略蒸发及飞溅。气泡逸出后天平示数怎样变化？",
            f"In an open beaker, {en} reacts with dilute HCl. Initially the beaker and both reagents are weighed together. Ignore evaporation and splashing. What happens as bubbles escape?",
        ),
        [
            ("减小，减少量为逸出气体的质量", "Drops by the mass of gas lost"),
            ("不变，逸出的气体仍由天平称量", "Stays the same since escaped gas is still weighed"),
            ("增大，烧杯中生成了盐", "Rises because salt forms in the beaker"),
            ("减小，减少量等于消耗的固体质量", "Drops by the mass of solid consumed"),
        ],
        (
            "二氧化碳逸出后离开称量范围。把逸出的气体质量计入反应后的总质量，仍满足质量守恒。",
            "Carbon dioxide leaves the weighed system. Including the escaped gas restores the mass balance.",
        ),
        ("jc_mass_conserv_open_gas", "jc_mass_conserv_phys_apply", "jc_phys_vs_chem_change"),
        steps,
    )


def _jc_u05_t01_s3(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    steps = (
        "对密闭装置先做气密性检查，避免气体泄漏。",
        "将盛有反应物的容器和集气部件一起称量。",
        "比较同温下装置排开空气的体积，分析浮力差异。",
    )
    if unseen:
        dz = rng.choice([("明显鼓起", "inflates noticeably", 0), ("由鼓起变为瘪下", "deflates", 1)])
        return _question(
            (
                f"密闭锥形瓶口的气球因反应{dz[0]}，装置总质量不变。恢复至室温后，只考虑空气浮力的变化，天平示数与起初相比怎样？",
                f"The balloon on a sealed flask {dz[1]} due to a reaction. The mass is unchanged. Back at room temperature, how does the balance reading change due to air buoyancy alone?",
            ),
            [
                ("略小，浮力增大", "Slightly lower as buoyancy increases"),
                ("略大，浮力减小", "Slightly higher as buoyancy decreases"),
                ("不变，浮力只取决于装置质量", "Unchanged because only mass determines buoyancy"),
                (
                    "明显减小，气球内的气体未被称入",
                    "Much lower because gas in the balloon is excluded",
                ),
            ],
            (
                "气球体积增大时排开更多空气，向上的浮力增大，天平承受的压力减小。气球变小时变化方向相反。",
                "A larger balloon displaces more air, increasing the upward buoyant force and lowering the reading. Deflation reverses this effect.",
            ),
            (
                "jc_exp_control_var_missing",
                "jc_mass_conserv_phys_apply",
                "jc_mass_conserv_open_gas",
            ),
            steps,
            answer=dz[2],
        )
    z, en = rng.choice([("放出二氧化碳", "releases carbon dioxide"), ("消耗氧气", "uses oxygen")])
    return _question(
        (
            f"用天平研究一个{z}的反应。怎样安排称量，才能把参与反应的气体也计入，并减小温差造成的误差？",
            f"A reaction {en}. How can the gas be included in the weighing while limiting temperature effects?",
        ),
        [
            (
                "用气密性良好、能安全缓冲压强的装置，恢复到室温后整体复称",
                "Reweigh the whole gas-tight assembly with pressure accommodation at room temperature",
            ),
            (
                "敞口反应，只称反应后的固体",
                "React in an open vessel and weigh only the final solid",
            ),
            (
                "反应后再把集气部件装上并称量",
                "Attach the gas collector only after reaction and weigh",
            ),
            ("反应前称整套装置，反应后趁热称量", "Weigh the assembly first and reweigh while hot"),
        ],
        (
            "称量边界要包含气体，反应前后用同一套装置并恢复到相同温度。若用气球缓冲压强，还要注意浮力变化。",
            "Keep the gas inside the weighed assembly and compare at the same temperature. A flexible balloon may also change buoyancy.",
        ),
        ("jc_mass_conserv_open_gas", "jc_airtight_check_no_seal", "jc_exp_control_var_missing"),
        steps,
    )


def _jc_u05_t02_s1(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    samples = [
        ("水通电分解", "water electrolysis", 2, 3),
        ("氢气在氧气中点燃生成水", "hydrogen burning in oxygen to form water", 3, 2),
        (
            "氢气和氯气在光照下生成氯化氢",
            "hydrogen reacting with chlorine in light to give hydrogen chloride",
            2,
            2,
        ),
        (
            "甲烷完全燃烧生成二氧化碳和水蒸气",
            "complete combustion of methane to carbon dioxide and steam",
            3,
            3,
        ),
        (
            "过氧化氢在二氧化锰催化下分解",
            "manganese dioxide catalysing hydrogen peroxide decomposition",
            2,
            3,
        ),
        (
            "一氧化碳在氧气中点燃生成二氧化碳",
            "carbon monoxide burning in oxygen to form carbon dioxide",
            3,
            2,
        ),
    ]
    z, en, before, after = rng.choice(samples[3:] if unseen else samples[:3])
    return _question(
        (
            f"以{z}为例，按最简整数比比较参加反应和新生成的分子。分子总数和各元素原子总数怎样变化？",
            f"For {en}, compare the molecules consumed and formed in the smallest whole-number ratio. How do molecule counts and atom counts for each element change?",
        ),
        [
            ("分子总数增多，各元素原子数不变", "More molecules, unchanged atom counts"),
            ("分子总数减少，各元素原子数不变", "Fewer molecules, unchanged atom counts"),
            ("分子总数不变，各元素原子数不变", "Equal molecule counts, unchanged atom counts"),
            ("分子种类改变，各元素的原子数也改变", "New molecular species and changed atom counts"),
        ],
        (
            f"反应中原子重新组合，各元素的原子数守恒。依最简整数比，{before} 个反应物分子转化为 {after} 个生成物分子。",
            f"Atoms rearrange with each element conserved. In the simplest ratio, {before} reactant molecules yield {after} product molecules.",
        ),
        ("jc_mass_conserv_phys_apply", "jc_atom_vs_molecule_div", "jc_element_vs_atom_macro_micro"),
        (
            "按物质名称写化学式。",
            "按各元素原子守恒求最简整数系数。",
            "只对由分子构成的物质用系数之和比较分子数。",
        ),
        answer=0 if after > before else 1 if before > after else 2,
    )


def _jc_u05_t02_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    steps = (
        "将每个化学式中的原子数乘以相应系数。",
        "从总数中扣去已知物质提供的原子。",
        "用剩余的原子数除以未知物质的系数。",
    )
    if unseen:
        metal, product, count, n, many = rng.choice(
            [("FeS2", "Fe2O3", 4, 11, 8), ("ZnS", "ZnO", 2, 3, 2)]
        )
        return _question(
            (
                rf"高温下，{count} 个 $\ce{{ {metal} }}$ 化学式单位与 {n} 个氧分子恰好反应，只生成 2 个 $\ce{{ {product} }}$ 化学式单位和 {many} 个气体 X 分子。X 的化学式是什么？",
                rf"At high temperature, {count} formula units of $\ce{{ {metal} }}$ consume {n} oxygen molecules, forming only 2 formula units of $\ce{{ {product} }}$ and {many} molecules of gas X. Identify X.",
            ),
            [r"$\ce{ SO2 }$", r"$\ce{ SO3 }$", r"$\ce{ S2 }$", r"$\ce{ O2 }$"],
            (
                f"扣除金属氧化物中的氧，分给 X 的只有 {many} 个硫原子和 {2*many} 个氧原子。每个 X 分子含一个硫原子和两个氧原子。",
                f"After accounting for the metal oxide, {many} S atoms and {2*many} O atoms remain in {many} molecules, giving one S and two O per molecule.",
            ),
            ("jc_eq_atom_unbalanced", "jc_eq_elem_infer_oxygen_miss", "jc_formula_subscript_mix"),
            steps,
        )
    count, o, c, h, target, wrong = rng.choice(
        [
            (1, 5, 3, 4, "C3H8", ["C3H4", "C3H8O", "C3H8O2"]),
            (2, 3, 2, 4, "CH4O", ["C2H8O2", "CH4", "CH2O"]),
            (2, 7, 4, 6, "C2H6", ["C4H12", "C2H6O", "C2H3"]),
        ]
    )
    return _question(
        (
            f"点燃后，{count} 个 X 分子与 {o} 个氧分子恰好反应，只得到 {c} 个二氧化碳分子和 {h} 个水分子。X 的分子式是什么？",
            f"On ignition, {count} molecule(s) of X react with {o} oxygen molecules to form only {c} carbon dioxide molecules and {h} water molecules. Find the formula of X.",
        ),
        [rf"$\ce{{ {x} }}$" for x in (target, *wrong)],
        (
            f"生成物中有 {c} 个碳、{2*h} 个氢和 {2*c+h} 个氧原子。扣除氧气提供的 {2*o} 个氧原子，再按 {count} 个 X 分子均分各元素的原子。",
            f"Products contain {c} C, {2*h} H and {2*c+h} O atoms. Subtract {2*o} oxygen atoms supplied by oxygen gas and divide each remaining count by {count}.",
        ),
        ("jc_eq_atom_unbalanced", "jc_formula_subscript_mix", "jc_eq_elem_infer_oxygen_miss"),
        steps,
    )


def _jc_u05_t02_s3(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    samples = [
        (3.2, 4.4, 3.6, 1, 4, 1),
        (4.6, 8.8, 5.4, 2, 6, 1),
        (3, 8.8, 5.4, 2, 6, 0),
        (4.4, 13.2, 7.2, 3, 8, 0),
    ]
    m, co, water, c, h, o = rng.choice(samples[2:] if unseen else samples[:2])
    cm, hm = 1.2 * c, 0.1 * h
    ratio = ("1:3" if h == 6 and o == 0 else f"{c}:{h}") + (":1" if o else "")
    symbols = "C:H:O" if o else "C:H"
    return _question(
        (
            rf"某纯燃料 {m:g} g 在足量氧气中完全燃烧，只得到 {co:g} g $\ce{{ CO2 }}$ 和 {water:g} g $\ce{{ H2O }}$。已知相对原子质量 C 为 12、H 为 1、O 为 16。燃料含哪些元素？其原子个数最简比是多少？",
            rf"Complete combustion of {m:g} g of a pure fuel in excess oxygen gives only {co:g} g $\ce{{ CO2 }}$ and {water:g} g $\ce{{ H2O }}$. Use C = 12, H = 1 and O = 16. Find the elements and their simplest atomic ratio.",
        ),
        [
            rf"$\mathrm{{{symbols}}}={ratio}$",
            (rf"$\mathrm{{C:H}}={c}:{h}$" if o else rf"$\mathrm{{C:H:O}}={c}:{h}:1$"),
            rf"$\mathrm{{C:H:O}}={c}:{h}:{int(2*c+h/2)}$",
            rf"$\mathrm{{C:H}}={12*c}:{h}$",
        ],
        (
            rf"碳为 ${co:g}\times12/44={cm:g}$ g，氢为 ${water:g}\times2/18={hm:g}$ g。样品中氧的质量为 {1.6*o:g} g。各元素质量除以相对原子质量再化简，得 {ratio}。",
            f"Carbon accounts for {cm:g} g and hydrogen for {hm:g} g. Oxygen in the fuel accounts for {1.6*o:g} g. Divide by relative atomic masses and simplify to obtain {ratio}.",
        ),
        (
            "jc_eq_elem_infer_oxygen_miss",
            "jc_mass_conserv_open_gas",
            "jc_formula_elem_mass_vs_count",
        ),
        (
            "碳和氢全部来自燃料。",
            "生成物中的氧还可能来自助燃的氧气，用样品质量扣除碳和氢来判断。",
            "质量比转为原子个数比时要除以各自的相对原子质量。",
        ),
    )


def _jc_u05_t03_s1(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    samples = [
        (r"$\ce{C + O2} \xrightarrow{\text{点燃}} \ce{ CO2 }$", "carbon", "1:1:1", "12:32:44"),
        (r"$\ce{2H2 + O2} \xrightarrow{\text{点燃}} \ce{2H2O}$", "hydrogen", "2:1:2", "4:32:36"),
        (r"$\ce{2Mg + O2} \xrightarrow{\text{点燃}} \ce{2MgO}$", "magnesium", "2:1:2", "48:32:80"),
        (
            r"$\ce{4P + 5O2} \xrightarrow{\text{点燃}} \ce{2P2O5}$",
            "phosphorus",
            "4:5:2",
            "124:160:284",
        ),
    ]
    eq, name, coeff, mass = rng.choice(samples[2:] if unseen else samples[:2])
    return _question(
        (
            f"读方程式 {eq} 时，按式中从左到右的顺序，化学计量数之比和质量比各是多少？取 H 为 1、C 为 12、O 为 16、Mg 为 24、P 为 31。",
            f"For combustion of {name}, {eq.replace('点燃','ignition')}, give the coefficient ratio and mass ratio in order. Use H = 1, C = 12, O = 16, Mg = 24 and P = 31.",
        ),
        [f"${a}$, ${b}$" for a, b in [(coeff, mass), (mass, coeff), (coeff, coeff), (mass, mass)]],
        (
            f"把加号读作“和”，箭头读作“生成”。式前系数之比为 {coeff}，各系数乘相应相对原子质量或相对分子质量后得质量比 {mass}。",
            f"Read the plus sign as 'and' and the arrow as 'yields'. The coefficients have ratio {coeff}. Multiplying by the respective relative masses gives {mass}.",
        ),
        ("jc_eq_stoich_ratio_coef_miss", "jc_formula_elem_mass_vs_count", "jc_eq_atom_unbalanced"),
        (
            "明确反应物、反应条件和生成物。",
            "将没有写出的系数补作 1。",
            "分别用系数乘相应的相对质量，再核对反应前后的总质量。",
        ),
    )


def _jc_u05_t03_s3(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    # Product, reaction, flag and justification are specific to the stated reactants.
    samples = [
        (
            "铁和硫酸铜溶液反应",
            "iron reacts with copper(II) sulfate solution",
            "Cu",
            2,
            "铁已是固体，析出铜时不再标沉淀符号。",
            "Iron is already solid, so copper gets no precipitation mark.",
        ),
        (
            "碳在充足的氧气中点燃",
            "carbon burns in excess oxygen",
            "CO2",
            2,
            "反应物中有氧气，生成的二氧化碳不标气体符号。",
            "Oxygen is a gaseous reactant, so carbon dioxide needs no gas arrow.",
        ),
        (
            "碳酸钠溶液与氯化钙溶液混合",
            "solutions of sodium carbonate and calcium chloride mix",
            "CaCO3",
            1,
            "两种反应物都在溶液中，生成的碳酸钙是沉淀。",
            "Both reactants are dissolved. Calcium carbonate precipitates.",
        ),
        (
            "碳在高温下还原氧化铜",
            "carbon reduces copper(II) oxide at high temperature",
            "CO2",
            0,
            "两种反应物都是固体，生成二氧化碳气体。",
            "Both reactants are solids and carbon dioxide gas forms.",
        ),
        (
            "加热高锰酸钾制氧气",
            "heating potassium permanganate produces oxygen",
            "O2",
            0,
            "固体高锰酸钾分解放出氧气，反应物中没有气体。",
            "Oxygen is released from solid potassium permanganate with no gaseous reactant.",
        ),
        (
            "硫酸铜溶液与氢氧化钠溶液混合",
            "solutions of copper(II) sulfate and sodium hydroxide mix",
            "Cu(OH)2",
            1,
            "两种反应物均已溶于水，生成难溶的蓝色氢氧化铜。",
            "Two dissolved reagents form a blue precipitate of copper(II) hydroxide.",
        ),
        (
            "一氧化碳在氧气中点燃",
            "carbon monoxide burns in oxygen",
            "CO2",
            2,
            "反应物中已有气体，生成的二氧化碳不标气体符号。",
            "There are gaseous reactants, so carbon dioxide needs no gas arrow.",
        ),
    ]
    z, en, sub, idx, why, reason = rng.choice(samples[3:] if unseen else samples[:3])
    return _question(
        (
            rf"{z}，按初中化学方程式的书写习惯，生成物 $\ce{{ {sub} }}$ 后应怎样标注气体或沉淀符号？",
            rf"When {en}, which gas or precipitate mark follows $\ce{{ {sub} }}$ under the school equation convention?",
        ),
        [
            r"$\uparrow$",
            r"$\downarrow$",
            ("不标符号", "Neither mark"),
            ("同时标两种符号", "Both marks"),
        ],
        (why, reason),
        ("jc_eq_missing_cond_arrow", "jc_formula_subscript_mix", "jc_eq_atom_unbalanced"),
        (
            "辨清每种反应物的状态。",
            "若反应物中没有气体而生成气体，标气体符号。",
            "在溶液中反应且反应物中无固体，生成难溶物时标沉淀符号。",
        ),
        answer=idx,
    )


def _jc_u05_t04_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    samples = [
        (
            "高温下一氧化碳把氧化铁还原为铁，另一产物为二氧化碳",
            "At high temperature carbon monoxide reduces iron(III) oxide to iron, forming carbon dioxide",
            "Fe2O3, CO, Fe, CO2",
            "1:3:2:3",
            ["1:1:2:1", "1:3:1:3", "2:6:4:6"],
            "一个氧化铁化学式单位含两个铁原子，三个氧原子分别转移给三个一氧化碳分子。",
            "Each formula unit gives two Fe atoms and transfers three O atoms to three CO molecules.",
        ),
        (
            "乙醇点燃后完全燃烧",
            "Ethanol burns completely on ignition",
            "C2H5OH, O2, CO2, H2O",
            "1:3:2:3",
            ["1:4:2:3", "1:3:2:2", "2:6:4:6"],
            "一个乙醇分子给出两个碳、六个氢。生成物共需七个氧，扣除乙醇中的一个氧后需三个氧分子。",
            "Two carbon dioxide molecules and three water molecules require seven O atoms. Ethanol supplies one, leaving three oxygen molecules.",
        ),
        (
            "甲烷点燃后完全燃烧",
            "Methane burns completely on ignition",
            "CH4, O2, CO2, H2O",
            "1:2:1:2",
            ["1:1:1:2", "1:3:1:4", "2:4:2:4"],
            "每个甲烷分子对应一个二氧化碳分子和两个水分子，右边四个氧原子需要两个氧分子。",
            "One carbon dioxide and two water molecules contain four O atoms, supplied by two oxygen molecules.",
        ),
        (
            "铝在氧气中点燃生成氧化铝",
            "Aluminium burns in oxygen to form aluminium oxide",
            "Al, O2, Al2O3",
            "4:3:2",
            ["2:3:1", "2:1:1", "8:6:4"],
            "氧的下标为 2 和 3，最小公倍数为 6。取三个氧分子、两个氧化铝化学式单位，需四个铝原子。",
            "Six is the smallest common multiple of two and three. Three oxygen molecules yield two oxide units with four Al atoms.",
        ),
    ]
    z, en, subs, target, others, why, reason = rng.choice(samples[2:] if unseen else samples[:2])
    order = ", ".join(rf"$\ce{{ {t} }}$" for t in subs.split(", "))
    return _question(
        (
            f"{z}。按 {order} 的顺序，配平后的最简正整数系数比是多少？",
            f"{en}. In the order {order}, give the smallest whole-number coefficient ratio.",
        ),
        [f"${x}$" for x in (target, *others)],
        (why, reason),
        ("jc_eq_atom_unbalanced", "jc_formula_subscript_mix", "jc_eq_stoich_ratio_coef_miss"),
        (
            "固定各物质的化学式，只调整前面的系数。",
            "先找原子来源和去向明确的元素。",
            "逐元素复查，再约去各系数的公因数。",
        ),
    )


def _jc_u05_t05_s1(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    fuel, product, name, en = (
        ("H2", "H2O", "氢气", "hydrogen")
        if unseen
        else ("CO", "CO2", "一氧化碳", "carbon monoxide")
    )
    n = rng.choice([2, 3, 4])
    spare = rng.choice([1, 2, 3])
    initial, oxygen = (2 * n + spare, n) if unseen else (2 * n, n + spare)
    rest = fuel if unseen else "O2"
    return _question(
        (
            rf"微观图中，点燃前有 {initial} 个{name}分子和 {oxygen} 个氧分子，反应后有 {2*n} 个 $\ce{{ {product} }}$ 分子和 {spare} 个 $\ce{{ {rest} }}$ 分子。按 $\ce{{ {fuel} }}$、$\ce{{ O2 }}$、$\ce{{ {product} }}$ 的顺序，消耗量与生成量的分子个数比是多少？",
            rf"Before ignition, a diagram shows {initial} {en} molecules and {oxygen} oxygen molecules. Afterwards it shows {2*n} molecules of $\ce{{ {product} }}$ and {spare} of $\ce{{ {rest} }}$. Give the consumed and formed molecule ratio in the order $\ce{{ {fuel} }}$, $\ce{{ O2 }}$, $\ce{{ {product} }}$.",
        ),
        ["$2:1:2$", f"${initial}:{oxygen}:{2*n}$", "$1:1:1$", "$2:1:1$"],
        (
            f"先扣去前后都有的 {spare} 个剩余分子。实际参加反应和新生成的分子个数比为 {2*n}∶{n}∶{2*n}，化简得 2∶1∶2。",
            f"Cancel the {spare} unchanged molecules. The counts {2*n}:{n}:{2*n} reduce to 2:1:2.",
        ),
        ("jc_eq_micro_unused_particle", "jc_eq_atom_unbalanced", "jc_formula_subscript_mix"),
        (
            "按微粒形状和颜色辨认分子。",
            "逐种相减，排除剩余分子。",
            "用各物质分子数的变化量求最简整数比。",
        ),
    )


def _jc_u05_t06_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    steps = (
        "分别把反应前和反应后的四个质量相加，用总质量相等求未知数。",
        "某物质质量增加表示生成，质量减少表示消耗，质量不变不能单独证明催化作用。",
        "按实际反应物和生成物的种类数判型，用质量变化量求比。",
    )
    n = rng.choice([1, 2, 3, 4])
    if unseen:
        x = 4 + 9 * n
        return _question(
            (
                f"密闭容器中只发生一个反应。甲、乙、丙、丁的质量（g）从 {17*n+2}、3、4、5 依次变为 2、{3+8*n}、x、5。求 x、反应类型以及新生成的乙、丙的质量比。",
                f"One reaction in a closed vessel changes the masses (g) of A, B, C, D from {17*n+2}, 3, 4, 5 to 2, {3+8*n}, x, 5. Find x, the reaction type and the B:C mass ratio formed.",
            ),
            [
                (f"{x}，分解，8∶9", f"{x}, decomposition, 8:9"),
                (f"{9*n}，分解，8∶9", f"{9*n}, decomposition, 8:9"),
                (f"{x}，化合，8∶9", f"{x}, combination, 8:9"),
                (f"{x}，分解，{3+8*n}∶{x}", f"{x}, decomposition, {3+8*n}:{x}"),
            ],
            (
                f"甲减少 {17*n} g，乙增加 {8*n} g，所以丙增加 {9*n} g，最终有 {x} g。一种物质分解成两种，生成质量比为 8∶9。",
                f"A loses {17*n} g and B gains {8*n} g, so C gains {9*n} g to reach {x} g. One reactant decomposes into two products in an 8:9 mass ratio.",
            ),
            ("jc_eq_table_mass_excess", "jc_decomp_vs_comb_type", "jc_eq_stoich_ratio_coef_miss"),
            steps,
        )
    return _question(
        (
            f"密闭容器中只发生一个反应。甲、乙、丙、丁的质量（g）从 {2*n+1}、5、3、{n+2} 依次变为 1、5、x、2。求 x、反应类型及消耗的甲、丁的质量比。",
            f"One reaction in a sealed vessel changes masses (g) of A, B, C, D from {2*n+1}, 5, 3, {n+2} to 1, 5, x, 2. Find x, the reaction type and the A:D mass ratio consumed.",
        ),
        [
            (f"{3+3*n}，化合，2∶1", f"{3+3*n}, combination, 2:1"),
            (f"{3*n}，化合，2∶1", f"{3*n}, combination, 2:1"),
            (f"{3+3*n}，分解，2∶1", f"{3+3*n}, decomposition, 2:1"),
            (f"{3+3*n}，化合，{2*n+1}∶{n+2}", f"{3+3*n}, combination, {2*n+1}:{n+2}"),
        ],
        (
            f"甲、丁分别消耗 {2*n} g 和 {n} g，丙由 3 g 增至 {3+3*n} g。两种物质生成一种，属于化合反应。乙质量未变，不能据此认定它是催化剂。",
            f"A and D lose {2*n} g and {n} g. C increases to {3+3*n} g. Two reactants combine to form one product. An unchanged mass alone cannot identify B as a catalyst.",
        ),
        ("jc_eq_table_mass_excess", "jc_decomp_vs_comb_type", "jc_eq_stoich_ratio_coef_miss"),
        steps,
    )


def _jc_u05_t07_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    n = rng.choice([1, 2, 3, 4, 5])
    steps = (
        "把碳酸钙、氧化钙和二氧化碳的系数分别乘以相对分子质量。",
        "质量比为 100∶56∶44，各物质的质量按同一倍数变化。",
        "用固体剩余量和气体质量的和复核原料质量。",
    )
    if unseen:
        return _question(
            (
                f"纯碳酸钙高温完全分解，收集到全部二氧化碳 {11*n} g。消耗的碳酸钙与生成的氧化钙各多少克？取 Ca 为 40、C 为 12、O 为 16。",
                f"Complete thermal decomposition of pure calcium carbonate yields {11*n} g of carbon dioxide with full recovery. Find the masses of carbonate consumed and calcium oxide formed. Use Ca = 40, C = 12, O = 16.",
            ),
            [f"{x*n} g, {y*n} g" for x, y in [(25, 14), (25, 11), (14, 25), (22, 11)]],
            (
                f"碳酸钙、氧化钙、二氧化碳的质量比为 25∶14∶11。二氧化碳为 {11*n} g，所以投料 {25*n} g，剩余氧化钙 {14*n} g。",
                f"The mass ratio carbonate:oxide:carbon dioxide is 25:14:11. For {11*n} g of gas, {25*n} g of carbonate yields {14*n} g of oxide.",
            ),
            ("jc_eq_stoich_ratio_coef_miss", "jc_eq_atom_unbalanced", "jc_formula_mr_add_mul_err"),
            steps,
        )
    return _question(
        (
            f"高温煅烧 {25*n} g 纯碳酸钙至完全分解。理论上可得二氧化碳多少克？取 Ca 为 40、C 为 12、O 为 16。",
            f"How much carbon dioxide is released when {25*n} g of pure calcium carbonate fully decomposes on strong heating? Use Ca = 40, C = 12 and O = 16.",
        ),
        [f"{a*n} g" for a in (11, 14, 25, 3)],
        (
            rf"$\ce{{ CaCO3 }} \xrightarrow{{\text{{高温}}}} \ce{{CaO + CO2}}\uparrow$。每 100 g 碳酸钙生成 44 g 二氧化碳，故得 {11*n} g。",
            f"Strong heating releases 44 g of carbon dioxide per 100 g of calcium carbonate, giving {11*n} g here.",
        ),
        ("jc_eq_stoich_ratio_coef_miss", "jc_eq_atom_unbalanced", "jc_formula_mr_add_mul_err"),
        steps,
    )


def _jc_u05_t08_s1(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    steps = (
        "辨明样品中的有效成分和不反应的杂质。",
        "用纯碳酸钙与二氧化碳的质量比 100∶44 换算。",
        "由样品求纯物质乘纯度，由纯物质求样品除以纯度。",
    )
    purity = rng.choice([50, 75, 80, 90])
    m = rng.choice([50, 100, 150])
    pure = m * purity / 100
    gas = 0.44 * pure
    if unseen:
        return _question(
            (
                f"某批石灰石中碳酸钙的质量分数为 {purity}%，杂质不与稀盐酸反应。与足量稀盐酸反应制得 {gas:g} kg 二氧化碳，理论上需多少石灰石？取 Ca 为 40、C 为 12、O 为 16。",
                f"Limestone contains {purity}% calcium carbonate by mass. Impurities are inert to dilute HCl. How much limestone gives {gas:g} kg of carbon dioxide in excess dilute HCl? Use Ca = 40, C = 12, O = 16.",
            ),
            [f"{x:g} kg" for x in (m, pure, pure * purity / 100, 0.44 * m)],
            (
                f"先用二氧化碳的质量乘 100/44 得纯碳酸钙 {pure:g} kg。再除以 {purity}%，需石灰石 {m} kg。",
                f"Multiply the gas mass by 100/44 to obtain {pure:g} kg of calcium carbonate. Divide by {purity}% to obtain {m} kg of limestone.",
            ),
            (
                "jc_eq_stoich_impurity_raw",
                "jc_formula_mass_frac_100",
                "jc_eq_stoich_ratio_coef_miss",
            ),
            steps,
        )
    return _question(
        (
            f"取 {m} g 石灰石与足量稀盐酸反应。样品含碳酸钙 {purity}%（质量分数），杂质不参与反应。理论上放出多少克二氧化碳？取 Ca 为 40、C 为 12、O 为 16。",
            f"A {m} g sample of limestone containing {purity}% calcium carbonate by mass reacts with excess dilute HCl. Impurities do not react. How many grams of carbon dioxide form? Use Ca = 40, C = 12, O = 16.",
        ),
        [
            f"{x:g} g"
            for x in (gas, 0.44 * m, pure, 0.44 * (m - pure) if purity != 50 else 0.56 * pure)
        ],
        (
            f"样品含碳酸钙 {pure:g} g。每 100 g 碳酸钙生成 44 g 二氧化碳，故气体质量为 {gas:g} g。",
            f"The sample contains {pure:g} g of calcium carbonate. Each 100 g yields 44 g of carbon dioxide, giving {gas:g} g.",
        ),
        ("jc_eq_stoich_impurity_raw", "jc_eq_stoich_ratio_coef_miss", "jc_formula_mass_frac_100"),
        steps,
    )


def _jc_u06_t03_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    steps = (
        "先记录纸花和气体的干湿状态。",
        "用对照排除水或干燥二氧化碳单独变色的解释。",
        "结合酸能使紫色石蕊变红和碳酸的不稳定性解释颜色变化。",
    )
    if unseen:
        z, en = rng.choice(
            [
                ("湿润的紫色石蕊纸花", "a damp purple litmus flower"),
                ("湿润的紫色石蕊试纸", "damp purple litmus paper"),
            ]
        )
        return _question(
            (
                f"纯二氧化碳使{z}变红。取出后微热并使二氧化碳充分逸出，冷却后颜色怎样变化？",
                f"Pure carbon dioxide turns {en} red. After gentle warming to drive off carbon dioxide and cooling, which change is expected?",
            ),
            [
                ("恢复紫色，碳酸分解", "Purple returns as carbonic acid decomposes"),
                ("变为蓝色，生成了碱", "It turns blue as a base forms"),
                ("保持红色，形成了稳定的强酸", "It stays red due to a stable strong acid"),
                (
                    "变为白色，二氧化碳具有漂白性",
                    "It turns white because carbon dioxide bleaches it",
                ),
            ],
            (
                "二氧化碳和水反应生成的碳酸不稳定。微热时碳酸分解，二氧化碳逸出，石蕊恢复紫色。",
                "Carbonic acid formed from carbon dioxide and water decomposes on warming. As carbon dioxide escapes, the purple colour returns.",
            ),
            (
                "jc_indicator_acid_alkali_swap",
                "jc_co2_water_acid_direct",
                "jc_obs_conclusion_as_phenom",
            ),
            steps,
        )
    var, en, idx = rng.choice(
        [
            ("只有水就能使纸花变红", "water alone makes the flower red", 0),
            ("干燥的二氧化碳能直接使干纸花变红", "dry carbon dioxide turns a dry flower red", 1),
        ]
    )
    return _question(
        (
            f"湿润的紫色石蕊纸花在二氧化碳中变红。要直接排除“{var}”这一解释，应补做哪项对照并观察到什么？",
            f"A moist purple litmus flower turns red in carbon dioxide. Which control directly rules out the idea that {en}?",
        ),
        [
            ("只喷蒸馏水，纸花仍为紫色", "Spray distilled water alone and observe purple"),
            (
                "干纸花放入干燥二氧化碳中，仍为紫色",
                "Place a dry flower in dry carbon dioxide and observe purple",
            ),
            ("纸花喷稀醋酸后变红", "Spray dilute acetic acid and observe red"),
            (
                "另取纸花先喷水再放入二氧化碳，变红",
                "Repeat with water and carbon dioxide and observe red",
            ),
        ],
        (
            "纯水和干燥二氧化碳各自单独作用都不能使干纸花变红。要排除某个因素单独起作用，须直接观察只有该因素时的颜色。",
            "Neither water nor dry carbon dioxide alone turns dry purple litmus red. Test the proposed factor in isolation.",
        ),
        ("jc_co2_water_acid_direct", "jc_exp_control_var_missing", "jc_obs_conclusion_as_phenom"),
        steps,
        answer=idx,
    )


def _jc_u06_t04_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    steps = (
        "块状石灰石或大理石与稀盐酸反应，速度便于控制。",
        "二氧化碳密度大于空气，能溶于水，常用向上排空气法收集。",
        "检验气体的成分与判断集气瓶是否装满是两个任务。",
    )
    if unseen:
        gas, en, idx = rng.choice([("二氧化碳", "carbon dioxide", 0), ("氧气", "oxygen", 1)])
        return _question(
            (
                f"已确认制得的是{gas}。用向上排空气法收集时，哪项操作和现象可用于验满？",
                f"The gas is known to be {en}. When collecting it by upward displacement of air, how do you tell that the jar is full?",
            ),
            [
                ("燃着的木条置于瓶口，火焰熄灭", "A burning splint goes out at the mouth"),
                ("带火星的木条置于瓶口，木条复燃", "A glowing splint relights at the mouth"),
                ("燃着的木条伸至瓶底，火焰熄灭", "A flame goes out at the bottom"),
                ("带火星的木条伸至瓶底，木条复燃", "A glowing splint relights at the bottom"),
            ],
            (
                "气体从瓶底逐渐充满，验满要在瓶口判断。二氧化碳不支持木条燃烧，氧气能使带火星的木条复燃。",
                "The gas fills from the bottom, so check at the mouth. Carbon dioxide extinguishes a burning splint and oxygen relights a glowing one.",
            ),
            ("jc_o2_combust_vs_support", "jc_co2_collect_water_err", "jc_obs_conclusion_as_phenom"),
            steps,
            answer=idx,
        )
    rock, en = rng.choice([("大理石", "marble"), ("石灰石", "limestone")])
    return _question(
        (
            f"用块状{rock}和稀盐酸制二氧化碳。常用什么方法收集？怎样检验制得的气体是二氧化碳？",
            f"Carbon dioxide is prepared from pieces of {en} and dilute HCl. Which usual collection method and identification test should be paired?",
        ),
        [
            (
                "向上排空气，通入澄清石灰水使其变浑浊",
                "Displace air upwards and observe limewater turning cloudy",
            ),
            (
                "向下排空气，通入澄清石灰水使其变浑浊",
                "Displace air downwards and observe limewater turning cloudy",
            ),
            ("排水，用带火星的木条检验复燃", "Collect over water and relight a glowing splint"),
            (
                "向上排空气，仅凭火焰熄灭确认成分",
                "Displace air upwards and rely on flame extinction alone",
            ),
        ],
        (
            r"$\ce{CaCO3 + 2HCl -> CaCl2 + H2O + CO2}\uparrow$。二氧化碳比空气密度大，能溶于水。将气体通入澄清石灰水看是否变浑浊，其他气体也可能使火焰熄灭。",
            "Carbon dioxide is denser than air and dissolves in water. It turns limewater cloudy. Flame extinction alone is not specific.",
        ),
        ("jc_co2_collect_water_err", "jc_o2_combust_vs_support", "jc_obs_conclusion_as_phenom"),
        steps,
    )


def _jc_u06_t05_s4(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    data = [
        (
            "两种固体加热",
            "two heated solids",
            "极易溶于水，比空气轻，与空气不反应",
            "very soluble in water, lighter than air and unreactive with air",
            0,
        ),
        (
            "两种固体加热",
            "two heated solids",
            "难溶于水且不与水反应，遇空气易反应",
            "sparingly soluble and inert in water but reactive with air",
            1,
        ),
        (
            "固体与液体在常温下反应",
            "a solid reacting with a liquid at room temperature",
            "易溶于水，比空气重，与空气不反应",
            "soluble in water, denser than air and inert to air",
            2,
        ),
        (
            "固体与液体在常温下反应",
            "a solid reacting with a liquid at room temperature",
            "难溶于水且不与水反应，密度与空气接近",
            "sparingly soluble and inert in water with a density close to air",
            3,
        ),
    ]
    state, en, props, pen, idx = rng.choice(data[2:] if unseen else data[:2])
    return _question(
        (
            f"装置选择模拟题。制取气体 X 的条件是{state}。已知 X 的性质为{props}。哪一组发生装置和收集方法最合适？",
            f"In an apparatus simulation, gas X is produced using {en}. X is {pen}. Select a generator and collection method.",
        ),
        [
            ("固固加热，向下排空气", "Heat solids, displace air downwards"),
            ("固固加热，排水", "Heat solids, collect over water"),
            ("固液不加热，向上排空气", "Unheated solid and liquid, displace air upwards"),
            ("固液不加热，排水", "Unheated solid and liquid, collect over water"),
        ],
        (
            f"根据“{state}”选发生装置。X {props}，要兼顾溶解性、与水或空气的反应以及与空气的密度差。",
            f"The generator must suit {en}. Since X is {pen}, compare its solubility, reactivity and relative density before choosing collection.",
        ),
        ("jc_gas_apparatus_funnel_seal", "jc_co2_collect_water_err", "jc_airtight_check_no_seal"),
        (
            "由反应物状态、是否加热选择发生装置。",
            "难溶于水且不与水反应的气体可用排水法。",
            "用排空气法时要判断与空气是否反应以及相对密度。",
        ),
        answer=idx,
    )


def _jc_u06_t07_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        z, en, idx = rng.choice(
            [
                (
                    "锅中少量食用油着火，盖严锅盖",
                    "covering a small pan of burning cooking oil with its lid",
                    0,
                ),
                ("在林火蔓延方向预先清出隔离带", "clearing a firebreak ahead of a forest fire", 1),
                (
                    "用足量水冷却正在燃烧的普通木材",
                    "using plenty of water to cool burning untreated wood",
                    2,
                ),
            ]
        )
        return _question(
            (
                f"在消防示意图中，{z}。这一措施主要破坏了哪一项燃烧条件？",
                f"In a fire safety diagram, what is the main effect of {en}?",
            ),
            [
                ("隔绝氧气", "Excluding oxygen"),
                ("移走可燃物", "Removing fuel"),
                ("使温度降到着火点以下", "Cooling below the ignition point"),
                ("降低可燃物的着火点", "Lowering the ignition point"),
            ],
            (
                "锅盖隔绝空气，隔离带移走可燃物，水能吸热使木材降温。降温改变的是实际温度，着火点是物质在一定条件下的性质。",
                "A lid excludes air, a firebreak removes fuel and water cools wood. Cooling lowers the actual temperature while the ignition point is a material property under stated conditions.",
            ),
            (
                "jc_exp_control_var_missing",
                "jc_obs_conclusion_as_phenom",
                "jc_combustion_lower_ignition",
            ),
            ("明确可燃物是什么。", "分析供氧或可燃物是否被切断。", "区分实际温度与着火点。"),
            answer=idx,
        )
    comparison, en, idx = rng.choice(
        [
            (
                "同一铜片上，接触空气的白磷燃烧而红磷不燃烧",
                "white phosphorus burns in air but red phosphorus on the same copper plate does not",
                0,
            ),
            (
                "相同温度的白磷，接触空气时燃烧，隔绝空气时不燃烧",
                "at the same temperature white phosphorus burns in air but not when air is excluded",
                1,
            ),
        ]
    )
    return _question(
        (
            f"观看燃烧条件的模拟实验。温度高于白磷的着火点，低于红磷的着火点。观察到{comparison}。这组对照直接支持什么结论？",
            f"A simulation runs above the ignition point of white phosphorus and below that of red phosphorus. It shows that {en}. Which conclusion does this comparison directly support?",
        ),
        [
            ("温度要达到相应可燃物的着火点", "The fuel must reach its ignition point"),
            ("磷在空气中燃烧需要接触氧气", "Burning phosphorus in air needs access to oxygen"),
            ("红磷不属于可燃物", "Red phosphorus is noncombustible"),
            ("铜片能降低两种磷的着火点", "The copper plate lowers both ignition points"),
        ],
        (
            "比较同温同供氧的两种磷，要看温度是否达到各自的着火点。比较同温的两份白磷，供氧差异才是所研究的因素。",
            "At equal temperature and oxygen supply, compare the two ignition points. At equal temperature with the same fuel, vary oxygen access.",
        ),
        (
            "jc_exp_control_var_missing",
            "jc_obs_conclusion_as_phenom",
            "jc_combustion_lower_ignition",
        ),
        (
            "找出两组共同条件。",
            "辨认差异是氧气接触情况还是着火点。",
            "将结论限定在这组对照能说明的范围。",
        ),
        answer=idx,
    )


def _jc_u07_t03_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    acid, en, salt = rng.choice(
        [
            ("稀盐酸", "dilute hydrochloric acid", "FeCl2"),
            ("稀硫酸", "dilute sulfuric acid", "FeSO4"),
        ]
    )
    steps = (
        "比较金属在活动性顺序中与氢的位置。",
        "铁与稀盐酸或稀硫酸反应生成亚铁盐。",
        "比较产氢量时要先确定酸是否足量和金属的质量关系。",
    )
    if unseen:
        return _question(
            (
                f"等质量的镁、锌、铁、铜分别与足量{acid}充分反应。最终产生氢气的质量从大到小怎样排列？取 Mg 为 24、Fe 为 56、Zn 为 65、Cu 为 64。",
                f"Equal masses of magnesium, zinc, iron and copper each react with excess {en}. Rank final hydrogen masses from largest to smallest. Use Mg = 24, Fe = 56, Zn = 65 and Cu = 64.",
            ),
            [
                r"$\mathrm{Mg>Fe>Zn>Cu}$",
                r"$\mathrm{Mg>Zn>Fe>Cu}$",
                r"$\mathrm{Mg>Fe>Cu>Zn}$",
                r"$\mathrm{Mg=Zn=Fe>Cu}$",
            ],
            (
                "铜不能从这种稀酸中置换出氢。另三种金属每生成 2 g 氢气，分别消耗 24 g 镁、56 g 铁或 65 g 锌。等质量时每生成等量氢气所需的金属越少，最终产氢越多。",
                "Copper releases no hydrogen here. Forming 2 g of hydrogen takes 24 g Mg, 56 g Fe or 65 g Zn. For equal masses, a smaller metal mass per 2 g gives more hydrogen.",
            ),
            (
                "jc_metal_acid_curve_slope_h2",
                "jc_metal_activity_cu_acid",
                "jc_eq_stoich_ratio_coef_miss",
            ),
            steps,
        )
    return _question(
        (
            f"将洁净的铁片投入足量{acid}中，铁完全反应。短时间内可观察到什么，所得溶液中含哪种铁盐？",
            f"A clean iron strip reacts completely with excess {en}. Give the initial observations and identify the iron salt.",
        ),
        [
            (
                rf"有气泡，溶液呈浅绿色，含 $\ce{{ {salt} }}$",
                rf"Bubbles and a pale green solution containing $\ce{{ {salt} }}$",
            ),
            ("有气泡，溶液呈黄色，含三价铁盐", "Bubbles and a yellow iron(III) solution"),
            ("无气泡，溶液仍无色，铁片不变", "No bubbles, no colour change and unchanged iron"),
            ("有红色固体析出，溶液呈蓝色", "Red solid deposited and a blue solution"),
        ],
        (
            rf"铁在金属活动性顺序中位于氢前，能置换出氢气。铁生成二价的亚铁盐 $\ce{{ {salt} }}$，含亚铁离子的溶液呈浅绿色。",
            rf"Iron precedes hydrogen in the activity series. It releases hydrogen and forms $\ce{{ {salt} }}$, giving the pale green colour of iron(II) ions.",
        ),
        ("jc_metal_fe_fe3_in_acid", "jc_metal_activity_cu_acid", "jc_eq_missing_cond_arrow"),
        steps,
    )


def _jc_u07_t04_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    steps = (
        "看盐是否可溶，再比较两种金属的活动性。",
        "在初中常见水溶液中，钾、钙、钠优先与水反应，不能照搬金属置换规律。",
        "用析出的金属质量减去溶解的金属质量，求固体的质量变化。",
    )
    if unseen:
        z, en, ion, mass, gain = rng.choice(
            [
                ("铁片浸入硫酸铜溶液", "iron in copper(II) sulfate solution", "Cu", 56, 64),
                ("铜丝浸入硝酸银溶液", "copper in silver nitrate solution", "Ag", 64, 216),
                ("锌片浸入硫酸铜溶液", "zinc in copper(II) sulfate solution", "Cu", 65, 64),
            ]
        )
        return _question(
            (
                f"将{z}，溶解 {mass/100:g} g 金属，析出物全部附着，洗净干燥后称量。固体质量改变多少？取 Zn 为 65、Fe 为 56、Cu 为 64、Ag 为 108。",
                f"With {en}, {mass/100:g} g of metal dissolves and all deposits adhere. After washing and drying, what is the change in solid mass? Use Zn = 65, Fe = 56, Cu = 64 and Ag = 108.",
            ),
            [f"{x/100:+g} g" for x in (gain - mass, mass - gain, gain, -mass)],
            (
                rf"依置换反应的系数和相对原子质量，每溶解 {mass} g 金属就析出 {gain} g $\ce{{ {ion} }}$。本次析出 {gain/100:g} g，固体质量变化为 {(gain-mass)/100:+g} g。",
                rf"Every {mass} g dissolved deposits {gain} g $\ce{{ {ion} }}$. Here {gain/100:g} g deposits, giving a mass change of {(gain-mass)/100:+g} g.",
            ),
            ("jc_metal_mass_change_sol", "jc_eq_stoich_ratio_coef_miss", "jc_eq_table_mass_excess"),
            steps,
        )
    metal, en = rng.choice([("钾", "potassium"), ("钙", "calcium"), ("钠", "sodium")])
    return _question(
        (
            f"纸上推演金属与盐溶液的反应。按初中常见水溶液模型，为什么不能用{metal}从硫酸铜溶液中直接置换出铜？",
            f"In the school model of aqueous metal reactions, why is {en} unsuitable for directly displacing copper from aqueous copper(II) sulfate?",
        ),
        [
            (
                f"{metal}先与水反应，生成的碱还会与铜盐反应",
                f"{en.capitalize()} reacts with water first and the base can react with the copper salt",
            ),
            (f"{metal}的活动性弱于铜", f"{en.capitalize()} is less active than copper"),
            ("硫酸铜不溶于水", "Copper(II) sulfate is insoluble in water"),
            (
                f"{metal}排在氢之后，不能与水反应",
                f"{en.capitalize()} is below hydrogen and cannot react with water",
            ),
        ],
        (
            f"{metal}在水溶液中先与水反应，生成氢气和相应的氢氧化物。铜离子可形成蓝色氢氧化铜沉淀，不能把蓝色沉淀认作金属铜。",
            f"{en.capitalize()} reacts with water to produce hydrogen and a hydroxide. Copper(II) ions can form a blue hydroxide precipitate distinct from metallic copper.",
        ),
        ("jc_metal_k_ca_na_salt_trap", "jc_double_disp_no_driving", "jc_metal_activity_cu_acid"),
        steps,
    )


def _jc_u07_t07_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    steps = (
        "先标出较不活泼的金属，它的离子优先被还原。",
        "用滤液中仍存在的金属离子排除能继续与其反应的固体。",
        "把恰好反应与过量分开讨论，复查滤渣和滤液能否共存。",
    )
    if unseen:
        observation, en, idx = rng.choice(
            [
                (
                    "滤渣加稀盐酸有气泡，滤液中未检出亚铁离子",
                    "The residue bubbles with dilute HCl and no iron(II) ions remain in the filtrate",
                    0,
                ),
                (
                    "滤液中检出亚铁离子和铜离子",
                    "Both iron(II) and copper(II) ions remain in the filtrate",
                    1,
                ),
                (
                    "滤渣加稀盐酸有气泡，滤液中检出亚铁离子",
                    "The residue bubbles with dilute HCl and iron(II) ions remain in the filtrate",
                    2,
                ),
            ]
        )
        return _question(
            (
                f"向硫酸铜和硫酸亚铁的混合溶液中加入一定量锌粉，充分反应后过滤。{observation}。滤渣的组成如何？",
                f"Zinc powder reacts fully with a mixture of copper(II) and iron(II) sulfates before filtration. {en}. Describe the residue.",
            ),
            [
                ("有铜和铁，无法确定是否有锌", "Copper and iron, zinc status unknown"),
                ("只有铜", "Copper only"),
                ("只有铜和铁", "Copper and iron only"),
                ("只有铁和锌", "Iron and zinc only"),
            ],
            (
                "按题设顺序，锌先置换铜，再置换铁。仍有铜离子时滤渣中不能有铁或锌。仍有亚铁离子时不能剩锌，若滤渣遇稀盐酸放气则有铁。两种离子都耗尽时锌可能恰好用完或过量。",
                "Zinc displaces copper first and then iron. Copper ions exclude both iron and zinc metal. Iron(II) ions exclude residual zinc, so bubbles then indicate iron. Once both ions are depleted, zinc may or may not remain.",
            ),
            (
                "jc_metal_filtrate_order_err",
                "jc_metal_activity_cu_acid",
                "jc_metal_activity_exp_design",
            ),
            steps,
            answer=idx,
        )
    kind, en, idx = rng.choice(
        [
            ("滴加稀盐酸无沉淀", "no precipitate", 0),
            ("滴加稀盐酸有白色沉淀", "a white precipitate", 1),
        ]
    )
    return _question(
        (
            f"将适量锌粉加入硝酸铜和硝酸银的混合溶液中，充分反应后过滤。滤液呈蓝色，取少量{kind}。哪项推断最完整？",
            f"Zinc reacts with a solution containing both copper(II) and silver nitrates. The blue filtrate gives {en} on adding dilute HCl. Which inference is most complete?",
        ),
        [
            (
                "滤渣一定有银，不能确定是否有铜，锌已耗尽",
                "Silver is present, copper is uncertain and zinc is consumed",
            ),
            (
                "滤渣只有银，滤液仍有银离子和铜离子",
                "Only silver in the residue, with silver and copper(II) ions in solution",
            ),
            ("滤渣有银和未反应的锌", "Silver and unreacted zinc in the residue"),
            (
                "滤渣一定有银和铜，滤液没有铜离子",
                "Both silver and copper in the residue and no copper ions in solution",
            ),
        ],
        (
            "蓝色说明还有铜离子，锌已耗尽。若产生氯化银沉淀，银离子尚有剩余，滤渣只有银。若无沉淀，可能恰好只置换完银，也可能又置换出部分铜。",
            "Blue indicates remaining copper(II) ions, so no zinc remains. Silver chloride shows silver ions remain and only silver was deposited. With no precipitate, silver ions are depleted and copper deposition is uncertain.",
        ),
        ("jc_metal_filtrate_order_err", "jc_metal_fe_fe3_in_acid", "jc_metal_activity_cu_acid"),
        steps,
        answer=idx,
    )


def _jc_u07_t08_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    n = rng.choice([1, 2, 3, 4])
    steps = (
        "矿石质量乘氧化铁的质量分数，求纯氧化铁质量。",
        "氧化铁中铁的质量分数为 112/160，利用铁元素质量守恒。",
        "生铁还含有碳等元素，从纯铁质量反推生铁质量要除以含铁率。",
    )
    given, result = (175 * n, 300 * n) if unseen else (300 * n, 175 * n)
    z = (
        f"要炼得 {given} t 生铁，需要多少吨这种矿石"
        if unseen
        else f"用 {given} t 这种矿石能炼得多少吨生铁"
    )
    en = (
        f"How many tonnes of ore give {given} t of pig iron"
        if unseen
        else f"How many tonnes of pig iron can {given} t of ore yield"
    )
    return _question(
        (
            rf"赤铁矿石含 $\ce{{ Fe2O3 }}$ 80%，其余成分不含铁。高炉冶炼的生铁含铁 96%，铁元素无损失。{z}？取 Fe 为 56、O 为 16。",
            rf"Hematite ore contains 80% $\ce{{ Fe2O3 }}$ and no other iron source. Pig iron contains 96% iron. With no iron losses, {en.lower()}? Use Fe = 56 and O = 16.",
        ),
        [f"{x:g} t" for x in (result, 168 * n, 240 * n, given)],
        (
            f"焦炭供热并参与形成一氧化碳，石灰石参与造渣。按铁元素守恒，{300*n} t 矿石含氧化铁 {240*n} t，其中含铁 {168*n} t，恰对应 {175*n} t 生铁。",
            f"Coke provides heat and helps produce carbon monoxide. Limestone assists slag formation. The {300*n} t of ore contains {240*n} t of iron oxide and {168*n} t of iron, corresponding to {175*n} t of pig iron.",
        ),
        ("jc_alloy_pure_metal_prop", "jc_eq_stoich_impurity_raw", "jc_eq_stoich_ratio_coef_miss"),
        steps,
    )


def _jc_u08_t04_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    steps = (
        "读清溶解度曲线对应的温度和纵坐标单位。",
        "以 100 g 水为基准，按实际水量换算最多能溶解的质量。",
        "区分投入量、实际溶解量和杯底剩余的固体。",
    )
    if unseen:
        sub, en, idx = rng.choice(
            [("硝酸钾", "potassium nitrate", 0), ("氢氧化钙", "calcium hydroxide", 1)]
        )
        direction, trend = ("增大", "increases") if idx == 0 else ("减小", "decreases")
        return _question(
            (
                f"曲线显示，在所研究的温度范围内，{sub}的溶解度随温度升高而{direction}。将其澄清饱和溶液降温至另一温度，充分达到平衡，水无损失。结果怎样？",
                f"The solubility of {en} {trend} with temperature over the interval studied. Cool its clear saturated solution within this interval to equilibrium, with no water loss. What happens?",
            ),
            [
                ("有晶体析出，余液饱和", "Crystals form and the solution stays saturated"),
                ("不析晶，变为不饱和溶液", "No crystals and the solution becomes unsaturated"),
                ("有晶体析出，余液不饱和", "Crystals form and the solution becomes unsaturated"),
                ("无晶体析出，余液仍饱和", "No crystals and the solution stays saturated"),
            ],
            (
                f"{sub}的溶解度随温度升高而{direction}。降温时溶解度变化方向相反。若能溶解的质量减小，超出的溶质析出；若能溶解的质量增大，原溶液变为不饱和。",
                f"The solubility of {en} {trend} as temperature rises. Cooling reverses the trend. Lower capacity causes crystallisation and higher capacity gives an unsaturated solution.",
            ),
            (
                "jc_caoh2_cooling_precipitate",
                "jc_sat_vs_concentrated_mix",
                "jc_sol_curve_no_mass_compare",
            ),
            steps,
            answer=idx,
        )
    s, w, extra = rng.choice([(40, 50, 5), (60, 50, 10), (30, 200, 10), (25, 200, 15)])
    m = int(s * w / 100)
    return _question(
        (
            f"两条溶解度曲线相交时，甲和乙的溶解度都是 {s} g。该温度下将 {m+extra} g 甲加入 {w} g 水中，充分搅拌达到平衡。溶液质量和剩余固体质量各是多少？",
            f"At the intersection of two curves, the solubility of each solid is {s} g per 100 g of water. Stir {m+extra} g of the first solid into {w} g water at that temperature to equilibrium. Give the solution mass and undissolved mass.",
        ),
        [
            f"{a} g, {b} g"
            for a, b in [(w + m, extra), (w + m + extra, 0), (m, extra), (w + extra, m)]
        ],
        (
            f"交点表示该温度下溶解度相同。题中的 {w} g 水只能溶解 {m} g 甲，所得溶液为 {w+m} g。杯底的 {extra} g 固体不计入溶液质量。",
            f"The intersection gives equal solubilities. The water dissolves {m} g, giving {w+m} g of solution and leaving {extra} g of solid outside the solution.",
        ),
        (
            "jc_sat_vs_concentrated_mix",
            "jc_solubility_per_100g_solution",
            "jc_sol_curve_no_mass_compare",
        ),
        steps,
    )


def _jc_u08_t05_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    s, p = rng.choice([(25, 20), (60, 37.5), (100, 50), (150, 60)])
    steps = (
        "同温下饱和溶液中溶质与水的质量比是 S∶100。",
        "溶质质量分数的分母为溶液质量，要加上溶质质量。",
        "从质量分数反推溶解度时，要把水的质量换算到 100 g。",
    )
    if unseen:
        return _question(
            (
                f"某温度下固体 M 的饱和水溶液中只含一种溶质，溶质质量分数为 {p:g}%。M 在这一温度下的溶解度为多少克？",
                f"A saturated aqueous solution contains only M as solute at {p:g}% by mass. What is the solubility of M in grams per 100 g water at this temperature?",
            ),
            [f"{x:g} g" for x in (s, p, 100 + s, 100 - p if p != 50 else 25)],
            (
                f"100 g 饱和溶液中有 {p:g} g 溶质和 {100-p:g} g 水。按 100 g 水换算，溶解度为 {s} g。",
                f"The {p:g} g of solute in 100 g solution accompanies {100-p:g} g water. Scaling to 100 g water gives {s} g.",
            ),
            (
                "jc_solubility_per_100g_solution",
                "jc_sat_vs_concentrated_mix",
                "jc_dilute_solvent_not_solution",
            ),
            steps,
        )
    return _question(
        (
            f"某温度下，物质 M 在水中的溶解度是 {s} g。该温度下它的饱和溶液中溶质质量分数是多少？",
            f"At a given temperature M has solubility {s} g per 100 g water. What is the solute mass percentage in the saturated solution?",
        ),
        [
            f"{x:g}%"
            for x in (p, s if s < 100 else 90, 100 - p if p != 50 else 25, p / 2 if p != 50 else 75)
        ],
        (
            rf"饱和时 {s} g 溶质与 100 g 水形成 {100+s} g 溶液，质量分数为 ${s}/{100+s}\times100\%={p:g}\%$。",
            f"Dissolving {s} g in 100 g water gives {100+s} g solution. The mass percentage is {p:g}%.",
        ),
        (
            "jc_solubility_per_100g_solution",
            "jc_sat_vs_concentrated_mix",
            "jc_dilute_solvent_not_solution",
        ),
        steps,
    )


def _jc_u08_t06_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    steps = (
        "先按目标配方求纯溶质和水的质量。",
        "逐项判断实际加入的溶质或水比计划多还是少。",
        "均一溶液若只损失一部分，剩下部分的溶质质量分数不变。",
    )
    if unseen:
        m, p = rng.choice([(100, 19.6), (200, 9.8), (250, 19.6), (400, 9.8)])
        x = round(m * p / 98)
        return _question(
            (
                f"纸上分析稀释误差。用 98% 的浓硫酸配制 {m} g 质量分数为 {p:g}% 的稀硫酸。理论上需多少浓硫酸？若按目标刻度仰视量取浓硫酸而水量正确，实际质量分数怎样变化？",
                f"On paper, calculate the mass of 98% sulfuric acid solution needed for {m} g of {p:g}% solution. If the stock is measured to the mark while looking up at the meniscus and the water amount is correct, how is the final mass percentage affected?",
            ),
            [
                (f"{x} g，偏大", f"{x} g, high"),
                (f"{x} g，偏小", f"{x} g, low"),
                (f"{0.98*x:g} g，偏大", f"{0.98*x:g} g, high"),
                (f"{m-x} g，不变", f"{m-x} g, unchanged"),
            ],
            (
                f"用溶质质量守恒得浓硫酸用量 {x} g。仰视读数偏小，量到指定读数时实际浓硫酸偏多，配出溶液偏浓。规范稀释时应将浓硫酸沿器壁缓慢加入水中并不断搅拌。",
                f"Conservation of solute gives {x} g of stock. Viewing from below underreads the volume, so too much stock is used. In proper dilution, add acid slowly to water with continuous stirring.",
            ),
            (
                "jc_cylinder_read_inverted",
                "jc_formula_mass_frac_100",
                "jc_dilute_solvent_not_solution",
            ),
            steps,
        )
    error, en, idx, why, reason = rng.choice(
        [
            (
                "俯视量筒，读到目标刻度便停止加水",
                "stop adding water at the target reading while viewing from above",
                0,
                "读数偏大使实际量取的水偏少。",
                "An overreading means too little water.",
            ),
            (
                "溶解用的烧杯中还留有少量水",
                "use a beaker containing some extra water",
                1,
                "烧杯中的水使溶剂偏多。",
                "The residual water adds extra solvent.",
            ),
            (
                "配好后向试剂瓶转移时洒出少量均匀溶液",
                "spill some well-mixed solution during transfer to a bottle",
                2,
                "溶质和水按原比例损失。",
                "Solute and water are lost in the same proportion.",
            ),
            (
                "游码示数大于零时，把食盐放在右盘而砝码放在左盘",
                "reverse the salt and weights on a two-pan balance with a nonzero rider reading",
                1,
                "左盘砝码质量等于右盘食盐质量与游码示数之和，实际食盐偏少。",
                "The left weights balance salt plus the rider reading, so too little salt is used.",
            ),
        ]
    )
    return _question(
        (
            f"用食盐和水配制 100 g 溶质质量分数为 6% 的溶液。只有一处操作失误，即{error}。所得溶液的溶质质量分数怎样变化？",
            f"To prepare 100 g of 6% salt solution, you {en}. With all other steps correct, what happens to the mass percentage?",
        ),
        [
            ("高于 6%", "Above 6%"),
            ("低于 6%", "Below 6%"),
            ("等于 6%", "Equal to 6%"),
            ("无法判断偏差方向", "Direction cannot be determined"),
        ],
        (
            f"目标是 6 g 食盐和 94 g 水。{why}按溶质质量占溶液质量的比例判断。",
            f"The target is 6 g salt and 94 g water. {reason} Compare the mass of salt with the total solution mass.",
        ),
        ("jc_prep_solution_error_dir", "jc_cylinder_read_inverted", "jc_balance_left_right_swap"),
        steps,
        answer=idx,
    )


def _jc_u08_t08_s1(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    steps = (
        "按初温下溶解度把原饱和溶液折算成溶质和水。",
        "根据水量和终温下溶解度计算仍能溶解的质量。",
        "确认析出的是无水晶体，用溶质的质量差求析晶量。",
    )
    if unseen:
        evap = rng.choice([40, 60, 80, 100])
        return _question(
            (
                f"某温度下 X 的溶解度为 25 g。从 250 g 饱和溶液中恒温蒸发 {evap} g 水，达到平衡后析出无水晶体多少克？",
                f"At constant temperature the solubility of X is 25 g per 100 g water. Evaporate {evap} g water from 250 g of saturated solution and allow it to equilibrate. Find the anhydrous crystal mass.",
            ),
            [f"{v:g} g" for v in (evap / 4, evap / 5, evap, 50)],
            (
                f"原溶液含水 200 g，溶质 50 g。每蒸发 100 g 水就少溶解 25 g 溶质，故析出 {evap/4:g} g 无水晶体。",
                f"Initially there are 200 g water and 50 g solute. Removing water reduces capacity by 25 g per 100 g lost. Thus {evap/4:g} g crystallises.",
            ),
            (
                "jc_sol_curve_no_mass_compare",
                "jc_solubility_per_100g_solution",
                "jc_dilute_solvent_not_solution",
            ),
            steps,
        )
    n = rng.choice([1, 1.5, 2, 2.5])
    return _question(
        (
            f"X 在高温和低温下的溶解度分别为 60 g 和 20 g。将 {160*n:g} g 高温饱和溶液冷却到该低温，无水分损失。达到平衡后析出无水晶体多少克？",
            f"X has solubilities of 60 and 20 g per 100 g water at two temperatures. Cool {160*n:g} g of the hotter saturated solution to the lower temperature without water loss. Find the anhydrous crystal mass at equilibrium.",
        ),
        [f"{v*n:g} g" for v in (40, 64, 60, 20)],
        (
            f"原溶液有水 {100*n:g} g，溶质 {60*n:g} g。冷却后水量不变，只能溶解 {20*n:g} g，故析出 {40*n:g} g。",
            f"Initially {100*n:g} g of water holds {60*n:g} g of X. After cooling only {20*n:g} g remains dissolved, leaving {40*n:g} g of crystals.",
        ),
        (
            "jc_sol_curve_no_mass_compare",
            "jc_solubility_per_100g_solution",
            "jc_dilute_solvent_not_solution",
        ),
        steps,
    )


def _jc_u09_t03_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    hcl = rng.choice([True, False])
    acid, en = ("稀盐酸", "dilute hydrochloric acid") if hcl else ("稀硫酸", "dilute sulfuric acid")
    oxide, salt, colour, col, eq = (
        (
            ("CuO", "CuCl2", "蓝", "blue", "CuO + 2HCl -> CuCl2 + H2O")
            if hcl
            else ("CuO", "CuSO4", "蓝", "blue", "CuO + H2SO4 -> CuSO4 + H2O")
        )
        if unseen
        else (
            ("Fe2O3", "FeCl3", "黄", "yellow", "Fe2O3 + 6HCl -> 2FeCl3 + 3H2O")
            if hcl
            else ("Fe2O3", "Fe2(SO4)3", "黄", "yellow", "Fe2O3 + 3H2SO4 -> Fe2(SO4)3 + 3H2O")
        )
    )
    return _question(
        (
            rf"把少量纯 $\ce{{ {oxide} }}$ 粉末加入足量{acid}中，反应后溶液较稀。所得金属盐、溶液颜色和是否放气应怎样描述？",
            rf"A small amount of pure $\ce{{ {oxide} }}$ powder reacts with excess {en}. Identify the salt, the colour of the dilute solution and whether gas evolves.",
        ),
        [
            (rf"$\ce{{ {salt} }}$，{colour}色，无气泡", rf"$\ce{{ {salt} }}$, {col}, no bubbles"),
            (rf"$\ce{{ {salt} }}$，{colour}色，有气泡", rf"$\ce{{ {salt} }}$, {col}, bubbles"),
            (rf"$\ce{{ {salt} }}$，浅绿色，无气泡", rf"$\ce{{ {salt} }}$, pale green, no bubbles"),
            ("不生成盐，溶液无色，无气泡", "No salt, colourless, no bubbles"),
        ],
        (
            rf"$\ce{{{eq}}}$。金属元素的化合价保持不变，反应生成盐和水。所得稀溶液呈{colour}色，不生成氢气。",
            rf"$\ce{{{eq}}}$. The metal retains its oxidation state. The dilute salt solution is {col}. Water forms and no hydrogen is evolved.",
        ),
        ("jc_metal_activity_cu_acid", "jc_metal_fe_fe3_in_acid", "jc_double_disp_no_driving"),
        (
            "辨别金属单质和金属氧化物。",
            "按原金属元素的化合价确定盐的化学式。",
            "由生成物判断溶液颜色及有无气体生成。",
        ),
    )


def _jc_u09_t04_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    cases = [
        (
            "将氢氧化钠溶液滴入硫酸铜溶液",
            "adding sodium hydroxide solution to copper(II) sulfate solution",
            "CuSO4 + 2NaOH -> Na2SO4 + Cu(OH)2",
            0,
            "Cu(OH)2",
        ),
        (
            "向足量氢氧化钠溶液通入少量二氧化碳",
            "passing a little carbon dioxide into excess sodium hydroxide solution",
            "CO2 + 2NaOH -> Na2CO3 + H2O",
            1,
            "Na2CO3",
        ),
        (
            "向澄清石灰水中加入碳酸钠溶液",
            "adding sodium carbonate solution to clear limewater",
            "Ca(OH)2 + Na2CO3 -> 2NaOH + CaCO3",
            2,
            "CaCO3",
        ),
        (
            "向澄清石灰水中通入少量二氧化碳",
            "passing a little carbon dioxide into clear limewater",
            "Ca(OH)2 + CO2 -> H2O + CaCO3",
            2,
            "CaCO3",
        ),
        (
            "向澄清石灰水中滴入稀盐酸",
            "adding dilute hydrochloric acid to clear limewater",
            "Ca(OH)2 + 2HCl -> CaCl2 + 2H2O",
            3,
            "CaCl2",
        ),
    ]
    z, en, eq, idx, sub = rng.choice(cases[2:] if unseen else cases[:2])
    marker = r"\downarrow" if idx in (0, 2) else ""
    return _question(
        (
            f"{z}。哪项给出了生成物之一及反应时的沉淀情况？",
            f"Consider {en}. Which option correctly identifies one product and whether a precipitate forms?",
        ),
        [
            (r"$\ce{Cu(OH)2}$，蓝色沉淀", r"$\ce{Cu(OH)2}$, blue precipitate"),
            (r"$\ce{ Na2CO3 }$，无沉淀", r"$\ce{ Na2CO3 }$, no precipitate"),
            (r"$\ce{ CaCO3 }$，白色沉淀", r"$\ce{ CaCO3 }$, white precipitate"),
            (r"$\ce{ CaCl2 }$，无沉淀", r"$\ce{ CaCl2 }$, no precipitate"),
        ],
        (
            rf"方程式为 $\ce{{{eq}}}{marker}$。由 $\ce{{ {sub} }}$ 的溶解性判断是否有沉淀。反应没有明显现象时还可另取样品检验生成物。",
            rf"The equation is $\ce{{{eq}}}{marker}$. Use the solubility of $\ce{{ {sub} }}$ to predict precipitation. A product test can help when there is no visible change.",
        ),
        ("jc_salt_precipitate_color_err", "jc_eq_missing_cond_arrow", "jc_double_disp_no_driving"),
        (
            "先判断与碱反应的是酸、盐还是非金属氧化物。",
            "根据反应物用量确定产物。",
            "核对化学式和系数，再根据溶解性标注沉淀。",
        ),
        answer=idx,
    )


def _jc_u09_t07_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        p, group, alt, reason = rng.choice(
            [
                (
                    2,
                    r"$\ce{Na+}$, $\ce{K+}$, $\ce{NO3-}$, $\ce{CO3^2-}$",
                    r"$\ce{H+}$",
                    ("酸性溶液中的氢离子消耗碳酸根。", "Acid consumes carbonate."),
                ),
                (
                    12,
                    r"$\ce{Cu^2+}$, $\ce{K+}$, $\ce{NO3-}$, $\ce{Cl-}$",
                    r"$\ce{OH-}$",
                    ("碱性溶液中的氢氧根与铜离子生成沉淀。", "Hydroxide precipitates copper(II)."),
                ),
            ]
        )
        return _question(
            (
                f"25 ℃ 时，某溶液的 pH 为 {p}。哪组离子能在其中大量共存？",
                f"At 25 °C a solution has pH {p}. Which group of ions can coexist in appreciable concentrations?",
            ),
            [
                r"$\ce{Na+}$, $\ce{K+}$, $\ce{Cl-}$, $\ce{NO3-}$",
                group,
                r"$\ce{Ag+}$, $\ce{Na+}$, $\ce{Cl-}$, $\ce{NO3-}$",
                r"$\ce{Ba^2+}$, $\ce{K+}$, $\ce{SO4^2-}$, $\ce{Cl-}$",
            ],
            (
                f"先考虑 pH 暗示的 {alt}。{reason[0]}氯化银、硫酸钡均难溶。钠、钾、氯和硝酸根离子之间没有这些反应。",
                f"Include the implied {alt}. {reason[1]} Silver chloride and barium sulfate precipitate. Sodium, potassium, chloride and nitrate are compatible.",
            ),
            (
                "jc_ion_coexist_hidden_jchem",
                "jc_salt_precipitate_color_err",
                "jc_double_disp_no_driving",
            ),
            (
                "用 pH 判断溶液的酸碱性。",
                "补入隐含的氢离子或氢氧根离子。",
                "检查有无生成沉淀、气体或水的反应。",
            ),
        )
    pair, idx, z, en = rng.choice(
        [
            (
                r"$\ce{ Na2SO4 }$, $\ce{ KCl }$",
                0,
                "交换成分后所得物质均可溶，离子都仍在溶液中。",
                "All possible salts stay dissolved and ions remain in solution.",
            ),
            (
                r"$\ce{ BaCl2 }$, $\ce{ Na2SO4 }$",
                1,
                "钡离子和硫酸根离子生成难溶的硫酸钡。",
                "Barium and sulfate ions form insoluble barium sulfate.",
            ),
            (
                r"$\ce{ Na2CO3 }$, $\ce{ HCl }$",
                2,
                "足量稀盐酸使碳酸钠生成二氧化碳和水。",
                "Excess dilute hydrochloric acid gives carbon dioxide and water from carbonate.",
            ),
            (
                r"$\ce{ KOH }$, $\ce{ HCl }$",
                3,
                "氢氧根离子与氢离子结合生成水。",
                "Hydroxide and hydrogen ions form water.",
            ),
        ]
    )
    return _question(
        (
            f"将 {pair} 这两种物质的稀水溶液混合，第二种过量。复分解反应能否发生？依据是什么？",
            f"Mix dilute aqueous solutions of {pair}, using an excess of the second. Does a metathesis reaction occur, and why?",
        ),
        [
            ("不能，没有沉淀、气体或水生成", "No, there is no precipitate, gas or water"),
            ("能，生成白色沉淀", "Yes, a white precipitate forms"),
            ("能，生成气体和水", "Yes, gas and water form"),
            ("能，生成水且无气体或沉淀", "Yes, water forms without gas or precipitation"),
        ],
        (z, en),
        ("jc_double_disp_no_driving", "jc_salt_precipitate_color_err", "jc_eq_missing_cond_arrow"),
        (
            "判断两种物质在水中提供哪些离子。",
            "考虑交换成分后生成的物质。",
            "检查有无沉淀、气体或水生成。",
        ),
        answer=idx,
    )


def _jc_u09_t09_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    steps = (
        "露置后的样品按氢氧化钠和碳酸钠两种可能成分分析。",
        "用过量中性氯化钙溶液沉淀碳酸根，避免额外引入氢氧根。",
        "过滤后用酚酞检验滤液中是否还含有氢氧化钠。",
    )
    if unseen:
        colour, en, idx = rng.choice([("变红", "turns pink", 0), ("仍无色", "stays colourless", 1)])
        return _question(
            (
                f"露置的氢氧化钠溶液中，溶质只可能是氢氧化钠和碳酸钠。按初中定性检验模型，加入过量中性氯化钙溶液有白色沉淀，过滤后向滤液滴酚酞，溶液{colour}。怎样判定变质程度？",
                f"An exposed sample may contain only NaOH and sodium carbonate. In the school qualitative model excess neutral calcium chloride produces a white precipitate. With phenolphthalein the filtrate {en}. What is the extent of conversion?",
            ),
            [
                ("部分变质", "Partial conversion"),
                ("完全变质", "Complete conversion"),
                ("尚未变质", "No conversion"),
                (
                    "白色沉淀为氯化钠，无法判断",
                    "Inconclusive because the white solid is sodium chloride",
                ),
            ],
            (
                "白色碳酸钙沉淀说明已经变质。按题设除尽碳酸根后，酚酞变红说明尚有氢氧化钠，仍无色说明氢氧化钠已耗尽。",
                "Calcium carbonate confirms conversion. After carbonate removal, pink indicates remaining hydroxide. Colourless indicates full conversion in this model.",
            ),
            (
                "jc_alkali_deterioration_test",
                "jc_neutralization_heat_vs_ph",
                "jc_indicator_acid_alkali_swap",
            ),
            steps,
            answer=idx,
        )
    base, en = rng.choice(
        [
            ("氢氧化钠溶液", "sodium hydroxide solution"),
            ("溶于水的氢氧化钠固体样品", "a dissolved solid NaOH sample"),
        ]
    )
    return _question(
        (
            f"已知{base}因吸收二氧化碳而含有碳酸钠，其他溶质只可能是氢氧化钠。检验是否还含氢氧化钠时，哪一步处理后再向滤液滴酚酞最合理？",
            f"Carbon dioxide exposure has left sodium carbonate in {en}. The only other possible solute is NaOH. What treatment should precede testing the filtrate with phenolphthalein for remaining NaOH?",
        ),
        [
            ("加入过量中性氯化钙溶液后过滤", "Add excess neutral calcium chloride and filter"),
            ("加入过量石灰水后过滤", "Add excess limewater and filter"),
            ("加入过量稀盐酸后过滤", "Add excess dilute HCl and filter"),
            ("只加水稀释后过滤", "Simply dilute with water and filter"),
        ],
        (
            r"碳酸钠溶液本身也能使酚酞变红。用 $\ce{Na2CO3 + CaCl2 -> 2NaCl + CaCO3}\downarrow$ 除去碳酸根。石灰水会引入氢氧根，过量酸会消耗待检的碱。",
            "Carbonate itself is alkaline. Calcium chloride precipitates carbonate. Limewater introduces hydroxide, while excess acid consumes the hydroxide being tested.",
        ),
        (
            "jc_alkali_deterioration_test",
            "jc_neutralization_heat_vs_ph",
            "jc_indicator_acid_alkali_swap",
        ),
        steps,
    )


def _jc_u10_t01_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        z, en = rng.choice([("氮气", "nitrogen"), ("氧气", "oxygen"), ("氩气", "argon")])
        return _question(
            (
                f"某瓶{z}中只可能混有水蒸气和二氧化碳。要分别检验这两种杂质，怎样安排顺序才能避免试剂干扰？",
                f"A sample of {en} can contain only water vapour and carbon dioxide as impurities. Which order tests for both without interference?",
            ),
            [
                ("先用无水硫酸铜，再用澄清石灰水", "Anhydrous copper(II) sulfate, then limewater"),
                ("先用澄清石灰水，再用无水硫酸铜", "Limewater, then anhydrous copper(II) sulfate"),
                ("先通过干燥剂，再检验水蒸气", "Dry before testing for water"),
                (
                    "先通过氢氧化钠溶液，再检验二氧化碳",
                    "Pass through sodium hydroxide solution before testing for carbon dioxide",
                ),
            ],
            (
                "白色无水硫酸铜遇水变蓝。先检验原有水蒸气，再通入澄清石灰水检验二氧化碳，可避免把洗气时带出的水误判为原有水分。",
                "Water turns white anhydrous copper(II) sulfate blue. Test for original water before aqueous limewater can introduce moisture.",
            ),
            (
                "jc_gas_dry_alkali_acid_mix",
                "jc_exp_control_var_missing",
                "jc_co2_alkali_pressure_proof",
            ),
            (
                "列出两种待检气体。",
                "判断有无试剂会引入水或消耗待检气体。",
                "检验原有水分要排在水溶液之前。",
            ),
        )
    z, en, idx = rng.choice([("二氧化碳", "carbon dioxide", 0), ("氨气", "ammonia", 1)])
    return _question(
        (
            f"在气体净化示意图中，{z}已完成必要的除杂，仍含水蒸气。哪项说明与干燥剂选择相符？",
            f"In a gas purification diagram, {en} is free of nonaqueous impurities. How should you choose the drying agent?",
        ),
        [
            (
                "可选浓硫酸，碱石灰会吸收目标气体",
                "Concentrated sulfuric acid is suitable, soda lime absorbs the gas",
            ),
            (
                "可选碱石灰，浓硫酸会消耗目标气体",
                "Soda lime is suitable, concentrated sulfuric acid consumes the gas",
            ),
            ("两种干燥剂都不会消耗目标气体", "Neither agent consumes the target gas"),
            (
                "干燥后再通入蒸馏水除去最后的水蒸气",
                "Bubble through distilled water after drying to remove residual vapour",
            ),
        ],
        (
            "干燥剂要吸水且不消耗目标气体。二氧化碳能与碱反应，氨气能与硫酸反应。若除杂要通过水溶液，通常把干燥安排在最后。",
            "The drying agent must remove water and leave the gas intact. Carbon dioxide reacts with bases and ammonia reacts with sulfuric acid. Dry after aqueous washing.",
        ),
        ("jc_gas_dry_alkali_acid_mix", "jc_gas_apparatus_funnel_seal", "jc_impurity_intro_new_ion"),
        (
            "先确认要保留的气体及其性质。",
            "排除会与目标气体反应的干燥剂。",
            "检查气体通过后续装置时会不会再次带入水。",
        ),
        answer=idx,
    )


def _jc_u10_t03_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        salt, en = rng.choice([("氯化钡", "barium chloride"), ("硝酸钡", "barium nitrate")])
        return _question(
            (
                f"氯化钠溶液混有少量氯化钙和硫酸钠。拟先加过量{salt}，再加过量碳酸钠，过滤后用适量稀盐酸除去剩余碳酸钠。哪项评价准确？",
                f"NaCl solution contains calcium chloride and sodium sulfate. Add excess {en}, then excess sodium carbonate, filter and remove residual carbonate with the required amount of dilute HCl. Evaluate the plan.",
            ),
            [
                (
                    "顺序合理，碳酸钠还能除去过量的钡离子，未引入新的杂质离子",
                    "Suitable, carbonate removes excess barium ions and leaves no new impurity ions",
                ),
                (
                    "碳酸钠能除去过量的钡离子，但引入的硝酸根仍会留在溶液中",
                    "Carbonate removes excess barium but the introduced nitrate remains",
                ),
                (
                    "应先除去钙离子，再加过量钡盐后直接过滤即可",
                    "Remove calcium first and simply filter after adding excess barium salt",
                ),
                (
                    "应在过滤前加过量稀盐酸以除尽沉淀",
                    "Add excess dilute HCl before filtration to dissolve all precipitates",
                ),
            ],
            (
                "钡离子沉淀硫酸根，接着碳酸根同时沉淀钙、钡离子。宜用氯化钡，硝酸钡带来的硝酸根在后续步骤中无法除去。过滤后再处理多余碳酸钠。",
                "Barium precipitates sulfate. Carbonate then precipitates both calcium and residual barium. Barium chloride works, while barium nitrate leaves nitrate. Filter before treating excess carbonate.",
            ),
            ("jc_impurity_intro_new_ion", "jc_flowchart_anchor_miss", "jc_double_disp_no_driving"),
            (
                "列出每一步新引入的离子。",
                "确认下一步能除去过量试剂。",
                "在加酸前除去可溶于酸的沉淀。",
            ),
            answer=0 if salt == "氯化钡" else 1,
        )
    z, en, idx = rng.choice(
        [
            (
                "硫酸亚铁溶液中的少量硫酸铜",
                "a little copper(II) sulfate from iron(II) sulfate solution",
                0,
            ),
            (
                "氢氧化钠溶液中的少量碳酸钠",
                "a little sodium carbonate from sodium hydroxide solution",
                1,
            ),
        ]
    )
    return _question(
        (
            f"要除去{z}，又不消耗主要溶质或留下新杂质，应选择哪种方案？",
            f"How can you remove {en} without consuming the main solute or leaving new impurities?",
        ),
        [
            ("加入过量铁粉，充分反应后过滤", "Add excess iron powder, allow reaction and filter"),
            ("加入恰好足量的澄清石灰水后过滤", "Add just enough limewater and filter"),
            ("加入过量氯化钡溶液后过滤", "Add excess barium chloride solution and filter"),
            ("只用滤纸过滤两次", "Filter twice through paper alone"),
        ],
        (
            "铁置换铜后生成硫酸亚铁，过量铁与铜均可过滤。石灰水恰好除去碳酸钠时得到碳酸钙沉淀和氢氧化钠。普通过滤不能除去已溶解的盐。",
            "Iron displaces copper to form iron(II) sulfate, leaving filterable metals. A measured amount of limewater converts sodium carbonate to calcium carbonate and sodium hydroxide. Paper alone cannot filter dissolved salts.",
        ),
        (
            "jc_impurity_intro_new_ion",
            "jc_alkali_deterioration_test",
            "jc_crude_salt_glass_rod_role",
        ),
        (
            "先明确要保留的溶质。",
            "检查试剂会不会消耗主要成分或生成新杂质。",
            "确定能否把生成物和多余试剂分离出去。",
        ),
        answer=idx,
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
