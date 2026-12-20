"""Seven evidence comparisons. Each of the 23 concepts opens its own row."""

from __future__ import annotations

from typing import Any

from .lesson_board import _board

# Offline fallback and English edition. The Chinese pack has additional self-checks.
_TOPICS = (
    (
        (
            "细胞学说与生命系统",
            ("观察对象", "看到的证据", "适用范围"),
            "看见的结构能支持多大的结论？把显微镜下的证据和更大范围的判断分开。",
            (
                (
                    "植物与动物",
                    "都由细胞构成",
                    "共同基础",
                    "不同组织里的细胞形态各异。它们共有细胞结构，不能据此认定功能也相同。",
                ),
                (
                    "心肌细胞",
                    "心肌组织",
                    "心脏",
                    "心脏中还包含其他组织。由多种组织配合完成特定功能，才构成一个器官。",
                ),
                (
                    "病毒颗粒",
                    "无细胞结构",
                    "不能直接套用",
                    "细胞学说解释细胞性生命的共同基础。病毒颗粒缺少细胞结构，不能把它当成一种小细胞。",
                ),
            ),
        ),
        (
            "Cells and levels of organization",
            ("Object", "Evidence", "Scope"),
            "A conclusion can only reach as far as the observations that support it.",
            (
                (
                    "Plants and animals",
                    "Made of cells",
                    "Shared basis",
                    "Cells vary in shape and function across tissues. Their shared organization is the point of comparison.",
                ),
                (
                    "Muscle cell",
                    "Muscle tissue",
                    "Heart",
                    "The heart also contains other tissues. Several tissues work together to make an organ.",
                ),
                (
                    "Virus particle",
                    "No cell structure",
                    "Outside scope",
                    "Cell theory describes cellular life. A virus particle lacks the organization of a cell.",
                ),
            ),
        ),
    ),
    (
        (
            "细胞类型和显微视野",
            ("比较情形", "观察到什么", "先判断什么"),
            "看不到结构时，先分清是生物本身的差异，还是视野与分辨能力的限制。",
            (
                (
                    "细胞类型",
                    "无核膜包围的核",
                    "仍可能有代谢",
                    "原核细胞没有成形的细胞核，仍有核糖体。不能从缺少某种细胞器推出没有对应的全部代谢活动。",
                ),
                (
                    "换高倍物镜",
                    "视野变窄",
                    "先让目标居中",
                    "目标在低倍视野边缘时，换高倍后很容易移到视野之外。换镜后用细准焦调节。",
                ),
                (
                    "总倍数翻倍",
                    "视野直径减半",
                    "面积约为原来¼",
                    "均匀分布的细胞若铺满视野，数量随面积变化。若只沿直径排成一行，数量约减半。",
                ),
            ),
        ),
        (
            "Cells and microscopic views",
            ("Comparison", "Observation", "Interpretation"),
            "A missing feature in an image can reflect the specimen or the resolving power of the microscope.",
            (
                (
                    "Cell type",
                    "No nuclear envelope",
                    "Still metabolizes",
                    "Prokaryotic cells lack a membrane-bound nucleus. They have ribosomes and carry out metabolism.",
                ),
                (
                    "Higher power",
                    "Narrower field",
                    "Center first",
                    "An object near the edge can disappear from view at higher power. Use fine focus after switching objectives.",
                ),
                (
                    "Double the power",
                    "Half the diameter",
                    "¼ of the area",
                    "With a uniform sheet of cells, the count scales with area. For one line of cells across the diameter, it scales with length.",
                ),
            ),
        ),
    ),
    (
        (
            "细胞中的水和元素",
            ("问题", "需比较的量", "容易忽略的条件"),
            "换了分母、含水状态或对照条件，结论也可能随之改变。",
            (
                (
                    "鲜重与干重",
                    "同一元素的质量",
                    "分母不同",
                    "某元素的质量保持不变，干燥后样品总质量减小，它所占的比例就会上升。",
                ),
                (
                    "自由水与结合水",
                    "相对比例",
                    "代谢状态",
                    "活跃组织中自由水所占比例通常较高。这个比较要限定在可比的组织和条件内。",
                ),
                (
                    "缺素与正常植株",
                    "生长差异",
                    "其他因素相同",
                    "若两组光照也不相同，就不能把全部差异都归因于某种无机盐。",
                ),
            ),
        ),
        (
            "Water and elements in cells",
            ("Question", "Compare", "Watch for"),
            "A shift in the denominator or the comparison group can change the conclusion.",
            (
                (
                    "Fresh vs dry",
                    "Mass of one element",
                    "Different totals",
                    "If the mass of an element stays fixed and the sample loses water, the percentage of that element rises.",
                ),
                (
                    "Water in cells",
                    "Free vs bound",
                    "Metabolic state",
                    "A higher fraction of free water often accompanies active metabolism. Compare similar tissues under similar conditions.",
                ),
                (
                    "Mineral supply",
                    "Growth difference",
                    "Other factors",
                    "Different light levels would also affect growth. The mineral alone could no longer explain the difference.",
                ),
            ),
        ),
    ),
    (
        (
            "储能物质与物质转化",
            ("物质与阶段", "结构或去向", "如何判断"),
            "区分储存、动用和转化。物质的总量和它在样品中的比例是两个量。",
            (
                (
                    "麦芽糖与蔗糖",
                    "都是二糖",
                    "还原性不同",
                    "麦芽糖有能表现还原性的游离端。只知道二者都是二糖，还不能判断还原性。",
                ),
                (
                    "脂肪与磷脂",
                    "储能与构膜",
                    "结构有别",
                    "磷脂有亲水的头和疏水的尾，适合构成膜的双层骨架。脂肪主要用于储能。",
                ),
                (
                    "种子萌发初期",
                    "储备物被消耗",
                    "干重可下降",
                    "未开始有效光合作用时，种子吸水会增大鲜重，呼吸消耗储备物又会使干重下降。",
                ),
            ),
        ),
        (
            "Energy reserves and their uses",
            ("Material", "Feature", "Interpretation"),
            "Track what is stored, released or converted. Distinguish a total amount from a percentage.",
            (
                (
                    "Two disaccharides",
                    "Same class",
                    "Different reactivity",
                    "Maltose has a free reducing end. Sucrose does not. The number of sugar units alone does not settle the question.",
                ),
                (
                    "Fats vs phospholipids",
                    "Store vs form layers",
                    "Structure matters",
                    "Phospholipids have a water-attracting head and water-avoiding tails. This arrangement favors bilayers.",
                ),
                (
                    "Early germination",
                    "Reserves used",
                    "Dry mass can fall",
                    "Water uptake can raise fresh mass even as respiration consumes reserves and reduces dry mass.",
                ),
            ),
        ),
    ),
    (
        (
            "怎样看待显色证据",
            ("观察", "能支持的判断", "还缺什么"),
            "同一个颜色可以有多种来源。判断样品成分前，先看背景色和对照是否支持结论。",
            (
                (
                    "样品显蓝黑色",
                    "可能有淀粉",
                    "显色依据",
                    "淀粉与碘形成的特征颜色可以支持存在淀粉的判断，不能用来判断所有糖的总量。",
                ),
                (
                    "样品本来有色",
                    "背景可干扰",
                    "样品自身颜色",
                    "要比较的是相对原色产生的变化。样品原有的深色可能掩盖微弱的显色差异。",
                ),
                (
                    "局部橘色小滴",
                    "可能为脂滴",
                    "形态与位置",
                    "观察时需区分边界清楚的小滴与弥散在背景里的颜色。单凭整幅图偏橘色，证据不够。",
                ),
                (
                    "对照结果异常",
                    "暂不能下结论",
                    "参照是否可靠",
                    "对照本身没有给出预期现象，样品未显色就不能单独证明目标成分不存在。",
                ),
            ),
        ),
        (
            "How strong is the color evidence?",
            ("Observation", "What it supports", "Look for"),
            "Several effects can produce the same apparent color. Check the sample background and controls.",
            (
                (
                    "Blue-black color",
                    "Starch may be present",
                    "Specific signal",
                    "A characteristic iodine–starch color supports the presence of starch. It does not measure all sugars.",
                ),
                (
                    "Colored sample",
                    "Possible masking",
                    "Original color",
                    "The change relative to the original sample matters. A dark background can hide a weak color difference.",
                ),
                (
                    "Orange droplets",
                    "Possible lipid",
                    "Shape and location",
                    "Clearly bounded droplets differ from a diffuse orange background. The overall tint alone is inconclusive.",
                ),
                (
                    "Control fails",
                    "Inconclusive",
                    "Trustworthy reference",
                    "If the expected control response is missing, the sample result cannot establish absence.",
                ),
            ),
        ),
    ),
    (
        (
            "氨基酸、肽键与原子守恒",
            ("先画结构", "再数连接", "最后核对"),
            "先分清主链、末端和侧链。每一种原子都要有去处，不能只套一个减法公式。",
            (
                (
                    "氨基酸通式",
                    "共用中心碳",
                    "侧链各异",
                    "常见组成蛋白质的氨基酸，其氨基和羧基都连接在同一个中心碳上。侧链决定许多性质。",
                ),
                (
                    "五个残基排成一条链",
                    "四个肽键",
                    "少四个水分子",
                    "用五个圆点画一条直链，相邻两点连一次。四次脱水使相对分子质量总计减少 72。",
                ),
                (
                    "首尾再相连",
                    "多一个肽键",
                    "再少一个水分子",
                    "首尾成环要再脱去一个水分子。另形成一对二硫键时，比较的是少两个氢原子。",
                ),
                (
                    "数氮原子",
                    "先扣侧链上的氮",
                    "再数主链单元",
                    "每个普通残基向主链贡献一个氮原子。侧链也含氮时，直接用总氮数会高估残基数。",
                ),
            ),
        ),
        (
            "Counting bonds, atoms and residues",
            ("Structure", "Count", "Cross-check"),
            "Trace the backbone, ends and side chains before counting bonds or atoms.",
            (
                (
                    "Amino acid",
                    "Same central carbon",
                    "Side chains vary",
                    "A typical protein amino acid has its amino and carboxyl groups on the same central carbon. Side chains distinguish the residues.",
                ),
                (
                    "Five in one chain",
                    "Four peptide bonds",
                    "Four waters lost",
                    "Draw five dots in a line and join neighbors. Four condensations lower the relative molecular mass by 72 in total.",
                ),
                (
                    "Close the ring",
                    "One more bond",
                    "One more water",
                    "Joining the ends costs another water molecule. Forming a disulfide bond instead removes two hydrogen atoms.",
                ),
                (
                    "Nitrogen count",
                    "Subtract side-chain N",
                    "Count backbone N",
                    "Each ordinary residue contributes one backbone nitrogen. Side-chain nitrogens inflate a count based on total nitrogen.",
                ),
            ),
        ),
    ),
    (
        (
            "蛋白质的结构变化",
            ("改变什么", "保持什么", "怎样区分"),
            "把链的顺序、空间形状、溶解状态和实际断键分开讨论。",
            (
                (
                    "交换残基顺序",
                    "种类和总数",
                    "排列顺序改变",
                    "同一组残基可以有多种排列，排列不同可能改变折叠方式和功能。",
                ),
                (
                    "盐析或变性",
                    "主链可仍完整",
                    "溶解性或空间结构",
                    "盐析主要改变溶解状态，变性涉及空间结构的变化。出现沉淀并不能说明肽键已经断裂。",
                ),
                (
                    "一条链变为四段",
                    "残基总数不变",
                    "断三个肽键",
                    "直链每切断一个肽键多一段，每次水解用一个水分子。四段比原先多三段。",
                ),
            ),
        ),
        (
            "Protein structure and change",
            ("What changes", "What stays", "Distinguish"),
            "Sequence, folding, solubility and bond cleavage describe different aspects of a protein.",
            (
                (
                    "Reorder residues",
                    "Same composition",
                    "New sequence",
                    "The same set of residues can be ordered differently. A new sequence may change folding and function.",
                ),
                (
                    "Loss of solubility",
                    "Backbone may remain",
                    "Folding vs solubility",
                    "Salting out mainly changes solubility. Denaturation changes folding. A precipitate alone is no evidence of peptide bond cleavage.",
                ),
                (
                    "One chain to four",
                    "Same residue count",
                    "Three bonds broken",
                    "Each peptide bond cut in a straight chain adds one segment and uses one water molecule. Four segments mean three cuts.",
                ),
            ),
        ),
    ),
)

_CONCEPTS = {
    "u01.t01.s1": (0, 1, "细胞学说的证据与适用范围", "细胞学说与生命系统的结构层次"),
    "u01.t01.s2": (0, 2, "生命系统的结构层次", "细胞学说与生命系统的结构层次"),
    "u01.t01.s3": (0, 3, "病毒与细胞的边界", "细胞学说与生命系统的结构层次"),
    "u01.t02.s1": (1, 1, "原核细胞与真核细胞的核膜、细胞器和代谢能力", "细胞类型与显微视野"),
    "u01.t02.s2": (1, 2, "高倍显微镜的换镜与调焦", "细胞类型与显微视野"),
    "u01.t02.s3": (1, 3, "倒像与视野细胞数", "细胞类型与显微视野"),
    "u01.t03.s1": (2, 1, "元素种类与鲜、干重占比", "细胞中的元素、水和无机盐"),
    "u01.t03.s2": (2, 2, "自由水与结合水的相对含量及代谢关系", "细胞中的元素、水和无机盐"),
    "u01.t03.s3": (2, 3, "无机盐功能的缺素对照", "细胞中的元素、水和无机盐"),
    "u01.t04.s1": (3, 1, "糖的种类与还原性", "糖类、脂质与种子物质变化"),
    "u01.t04.s2": (3, 2, "脂质的结构与功能", "糖类、脂质与种子物质变化"),
    "u01.t04.s3": (3, 3, "萌发和成熟中的物质变化", "糖类、脂质与种子物质变化"),
    "u01.t05.s1": (4, 1, "显色反应的检测对象", "生物组织成分的显色与对照"),
    "u01.t05.s2": (4, 2, "材料本色与显色条件", "生物组织成分的显色与对照"),
    "u01.t05.s3": (4, 3, "脂肪观察与异常显色", "生物组织成分的显色与对照"),
    "u01.t05.s4": (4, 4, "组合显色与对照证据", "生物组织成分的显色与对照"),
    "u01.t06.s1": (5, 1, "组成蛋白质的氨基酸", "氨基酸、肽键和原子守恒"),
    "u01.t06.s2": (5, 2, "直链多肽的脱水缩合、肽键数与相对分子质量", "氨基酸、肽键和原子守恒"),
    "u01.t06.s3": (5, 3, "环状多肽的肽键数与二硫键形成时的质量变化", "氨基酸、肽键和原子守恒"),
    "u01.t06.s4": (5, 4, "由主链和侧链的氮、氧原子守恒推算残基数", "氨基酸、肽键和原子守恒"),
    "u01.t07.s1": (6, 1, "蛋白质结构多样性的来源", "蛋白质的结构变化与水解"),
    "u01.t07.s2": (6, 2, "变性、盐析与水解", "蛋白质的结构变化与水解"),
    "u01.t07.s3": (6, 3, "肽链切段与水解耗水", "蛋白质的结构变化与水解"),
}


def build_cell_evidence(params: dict[str, Any]) -> str:
    topic, row, name, chapter = _CONCEPTS.get(params.get("lesson"), _CONCEPTS["u01.t01.s1"])
    en = params.get("_language") == "en"
    if not en:
        from .h_bio_g6 import _topic_view

        view = _topic_view({"title_zh": name, "subtitle_zh": chapter}, "paper")
        if view:
            return view

    zh, english = _TOPICS[topic]
    selected = {"_language": "en" if en else "zh", "row": row}
    return _board(selected, {"u01.t01.s1": ((name, *zh[1:]), english)}, "bio")
