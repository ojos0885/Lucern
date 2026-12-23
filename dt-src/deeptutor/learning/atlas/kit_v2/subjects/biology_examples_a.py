"""Bilingual biology cases (units 1–2), keyed by the sub-KC suffix in unit order."""

CASES = {
    "u01.t01.s1": (
        (
            "显微镜下，倍数越大，看得越多吗？",
            ("目镜 × 物镜", "总放大倍数", "视野直径"),
            "换高倍物镜前，先把目标移到视野中央。同一目镜下，物镜放大倍数增加，视野直径会缩小。",
            (
                (
                    "10× 与 4×",
                    "40×",
                    "约 4 mm",
                    "假设此时视野直径为 4 毫米。总放大倍数是目镜和物镜放大倍数的乘积。",
                ),
                (
                    "10× 与 10×",
                    "100×",
                    "约 1.6 mm",
                    "放大倍数变为原来的 2.5 倍，能看见的直径就缩到 4 ÷ 2.5 毫米。",
                ),
                (
                    "10× 与 40×",
                    "400×",
                    "约 0.4 mm",
                    "从 40 倍换到 400 倍，同一细胞看起来更大，同时能看到的细胞通常更少。",
                ),
            ),
        ),
        (
            "How much fits in a microscope field?",
            ("Eye × objective", "Magnification", "Field diameter"),
            "Center the target before switching objectives. With a fixed eyepiece, increasing magnification narrows the field.",
            (
                (
                    "10× and 4×",
                    "40×",
                    "About 4 mm",
                    "Start with a field 4 mm across. Multiply the two lens magnifications.",
                ),
                (
                    "10× and 10×",
                    "100×",
                    "About 1.6 mm",
                    "Magnification rises by a factor of 2.5. Divide 4 mm by 2.5 to get the new diameter.",
                ),
                (
                    "10× and 40×",
                    "400×",
                    "About 0.4 mm",
                    "At ten times the original magnification, a cell looks larger and fewer cells fit.",
                ),
            ),
        ),
    ),
    "u01.t01.s2": (
        (
            "把偏离中心的物像移回来",
            ("物像位置", "玻片移动方向", "物像移动方向"),
            "普通复合光学显微镜的物像上下、左右都反向。先想象要让物像往哪走，再反向推玻片。",
            (
                ("视野左侧", "向左", "向右", "物像要向右靠近中心，所以玻片要向左推。"),
                (
                    "视野右上",
                    "向右上",
                    "向左下",
                    "同时看水平方向和竖直方向。两个分量都与玻片运动相反。",
                ),
                ("视野正下方", "向下", "向上", "物像与中心在同一竖线上，玻片只需沿竖直方向移动。"),
            ),
        ),
        (
            "Centering a microscope image",
            ("Image starts", "Slide moves", "Image moves"),
            "A compound microscope inverts both axes. Move the slide opposite to the desired image motion.",
            (
                (
                    "Left of center",
                    "Left",
                    "Right",
                    "The image needs to travel right. Push the slide left.",
                ),
                (
                    "Upper right",
                    "Up and right",
                    "Down and left",
                    "Reverse both the horizontal and vertical components.",
                ),
                (
                    "Below center",
                    "Down",
                    "Up",
                    "The image is already aligned horizontally. Only the vertical position needs to change.",
                ),
            ),
        ),
    ),
    "u01.t01.s3": (
        (
            "临时装片中，一滴液体起什么作用？",
            ("观察对象", "周围液体", "细胞的变化"),
            "细胞壁能限制植物细胞过度膨胀，动物细胞缺少这层支撑。",
            (
                (
                    "洋葱表皮",
                    "清水",
                    "细胞保持膨胀",
                    "水进入细胞，细胞壁产生的约束有助于维持形态。",
                ),
                (
                    "口腔上皮",
                    "生理盐水",
                    "形态较稳定",
                    "生理盐水与细胞内液的渗透压比较接近，能减少水分净移动。",
                ),
                ("口腔上皮", "清水", "吸水膨胀", "动物细胞没有细胞壁，吸水过多可能破裂。"),
            ),
        ),
        (
            "How does the liquid affect a cell?",
            ("Specimen", "Liquid", "Cell response"),
            "The plant cell wall limits swelling. Animal cells lack this support.",
            (
                (
                    "Onion epidermis",
                    "Water",
                    "Turgid",
                    "Water enters the cell. The wall helps it retain its shape.",
                ),
                (
                    "Cheek cells",
                    "Isotonic saline",
                    "Shape maintained",
                    "Similar osmotic pressures on both sides reduce net water movement.",
                ),
                (
                    "Cheek cells",
                    "Water",
                    "Swelling",
                    "Without a cell wall, excessive water uptake can rupture the cell.",
                ),
            ),
        ),
    ),
    "u01.t02.s1": (
        (
            "哪些结构能帮你认出植物细胞？",
            ("细胞", "支持与储存", "叶绿体"),
            "有没有细胞壁比有没有叶绿体更适合区分这里的动植物细胞。植物不见光的部位也有活细胞。",
            (
                (
                    "叶肉细胞",
                    "有壁、大液泡",
                    "通常有",
                    "绿色叶肉细胞内能看到许多叶绿体，它们参与光合作用。",
                ),
                (
                    "洋葱内表皮",
                    "有壁、大液泡",
                    "通常没有",
                    "洋葱鳞片叶内表皮通常不含叶绿体。看不见叶绿体也可能是植物细胞。",
                ),
                (
                    "口腔上皮细胞",
                    "无壁、无大液泡",
                    "没有",
                    "最外侧是细胞膜。细胞膜在动植物细胞中都存在。",
                ),
            ),
        ),
        (
            "Which structures identify a plant cell?",
            ("Cell", "Wall and vacuole", "Chloroplasts"),
            "A wall distinguishes these plant cells from animal cells even in tissues without chloroplasts.",
            (
                (
                    "Leaf mesophyll",
                    "Wall, large vacuole",
                    "Usually present",
                    "Many chloroplasts capture light in green leaf tissue.",
                ),
                (
                    "Inner onion skin",
                    "Wall, large vacuole",
                    "Usually absent",
                    "Inner bulb epidermis is plant tissue even though it usually lacks chloroplasts.",
                ),
                (
                    "Cheek cell",
                    "No wall or large vacuole",
                    "Absent",
                    "Both animal and plant cells have a plasma membrane.",
                ),
            ),
        ),
    ),
    "u01.t02.s2": (
        (
            "同一细胞里的三种分工",
            ("结构", "主要作用", "可观察的结果"),
            "叶绿体和线粒体在绿色植物细胞中可以同时存在。夜间没有光，细胞仍要消耗能量。",
            (
                (
                    "细胞膜",
                    "选择性通透",
                    "维持内部环境",
                    "细胞需要的物质可以通过相应途径进出，膜也限制部分物质通过。",
                ),
                ("叶绿体", "利用光能", "合成有机物", "光合作用把光能转化为有机物中储存的化学能。"),
                (
                    "线粒体",
                    "有氧呼吸",
                    "提供可利用的能量",
                    "线粒体是有氧呼吸的主要场所，细胞能用释放的能量进行生命活动。",
                ),
            ),
        ),
        (
            "Three jobs in a leaf cell",
            ("Structure", "Main role", "Outcome"),
            "A green cell can contain both chloroplasts and mitochondria. It still uses energy at night.",
            (
                (
                    "Cell membrane",
                    "Selective passage",
                    "Internal balance",
                    "Different substances cross through different routes. Some are restricted.",
                ),
                (
                    "Chloroplast",
                    "Captures light",
                    "Organic molecules",
                    "Photosynthesis stores energy in organic molecules.",
                ),
                (
                    "Mitochondrion",
                    "Aerobic respiration",
                    "Energy for cell work",
                    "Mitochondria provide much of the ATP used by the cell.",
                ),
            ),
        ),
    ),
    "u01.t02.s3": (
        (
            "多莉羊的三位“母亲”分别提供了什么？",
            ("来源", "关键贡献", "影响"),
            "区分细胞核遗传物质、细胞质遗传物质和发育环境，才能解释“像谁”这个问题。",
            (
                (
                    "供核羊",
                    "细胞核",
                    "主要遗传特征",
                    "多莉的核 DNA 来自供核羊。毛色等主要由核基因决定的性状与供核羊更接近。",
                ),
                (
                    "供卵羊",
                    "卵细胞质",
                    "线粒体遗传信息",
                    "卵细胞质含有线粒体。只比较核 DNA 会遗漏这一部分遗传信息。",
                ),
                (
                    "代孕羊",
                    "子宫内环境",
                    "胚胎发育条件",
                    "代孕羊支持胚胎发育。仅凭妊娠关系不能判断核基因来自谁。",
                ),
            ),
        ),
        (
            "What did each sheep contribute to Dolly?",
            ("Source", "Contribution", "Influence"),
            "Distinguish nuclear DNA, mitochondrial DNA and the developmental environment.",
            (
                (
                    "Nucleus donor",
                    "Cell nucleus",
                    "Most inherited traits",
                    "Nuclear DNA came from this sheep, including the genes that largely determine coat color.",
                ),
                (
                    "Egg donor",
                    "Cytoplasm",
                    "Mitochondrial DNA",
                    "Mitochondria in the egg cytoplasm carry their own DNA.",
                ),
                (
                    "Surrogate",
                    "Uterine environment",
                    "Fetal development",
                    "Carrying the pregnancy does not identify the source of the nuclear genome.",
                ),
            ),
        ),
    ),
    "u01.t03.s1": (
        (
            "一次有丝分裂中，什么变了，什么没变？",
            ("阶段", "细胞数", "每个细胞的核 DNA"),
            "以分裂前未复制时的核 DNA 量为 1 份。复制后着丝粒还未分开，染色体数与 DNA 量要分开计。",
            (
                ("复制前", "1", "1 份", "一个母细胞将来要分给两个子细胞，先准备遗传物质。"),
                ("复制完成", "1", "2 份", "每条染色体出现两条姐妹染色单体，核 DNA 量已加倍。"),
                (
                    "分裂完成",
                    "2",
                    "各 1 份",
                    "两份遗传物质均分后，每个子细胞恢复到母细胞复制前的染色体数。",
                ),
            ),
        ),
        (
            "What doubles during mitosis?",
            ("Stage", "Cell count", "DNA per cell"),
            "Use the DNA content before replication as one unit. Count chromosomes by their centromeres.",
            (
                ("Before replication", "1", "1 unit", "One cell will supply two daughter cells."),
                (
                    "After replication",
                    "1",
                    "2 units",
                    "Each chromosome has two sister chromatids. DNA content has doubled.",
                ),
                (
                    "After division",
                    "2",
                    "1 unit each",
                    "Equal separation restores the original chromosome count in each daughter cell.",
                ),
            ),
        ),
    ),
    "u01.t03.s2": (
        (
            "细胞分化以后怎样组成生物体？",
            ("起点", "相似细胞组成", "更高层次"),
            "多种组织按一定次序组成器官。人体有系统这一层次，常见绿色开花植物的结构层次通常直接从器官到个体。",
            (
                (
                    "肌细胞",
                    "肌肉组织",
                    "心脏",
                    "心脏还包含结缔组织等。器官比组织多了一层分工与配合。",
                ),
                (
                    "神经细胞",
                    "神经组织",
                    "脑",
                    "脑中的细胞承担不同任务，分化使细胞在结构和功能上产生差异。",
                ),
                ("叶表皮细胞", "保护组织", "叶", "一片叶还包括输导组织和营养组织，因而属于器官。"),
            ),
        ),
        (
            "How do specialized cells build an organism?",
            ("Cell type", "Tissue", "Organ"),
            "Several tissues form an organ. Humans have organ systems. A flowering plant is commonly described from organs directly to the organism.",
            (
                (
                    "Muscle cell",
                    "Muscle tissue",
                    "Heart",
                    "The heart contains other tissues, including connective tissue.",
                ),
                (
                    "Neuron",
                    "Nervous tissue",
                    "Brain",
                    "Differentiation produces cells with distinct structures and roles.",
                ),
                (
                    "Epidermal cell",
                    "Protective tissue",
                    "Leaf",
                    "A leaf also contains vascular and ground tissues, so it is an organ.",
                ),
            ),
        ),
    ),
    "u01.t03.s3": (
        (
            "细胞每轮都一分为二，三轮后有多少个？",
            ("完成轮数", "本轮变化", "细胞总数"),
            "初始有一个细胞，每个细胞每轮都分裂一次且没有损失。每轮乘 2，连续 n 轮后共有 2ⁿ 个。",
            (
                ("第 1 轮", "1 × 2", "2", "这一轮有一个细胞完成分裂。"),
                ("第 2 轮", "2 × 2", "4", "两个子细胞各分裂一次，所以总数再翻一倍。"),
                ("第 3 轮", "4 × 2", "8", "三轮一共发生了 1 + 2 + 4 次分裂，最后得到 8 个细胞。"),
            ),
        ),
        (
            "How many cells after repeated divisions?",
            ("Round", "This round", "Total cells"),
            "Start with one cell. If every cell divides once per round with no losses, the total after n rounds is 2ⁿ.",
            (
                ("Round 1", "1 × 2", "2", "One cell divides."),
                ("Round 2", "2 × 2", "4", "Both daughter cells divide. The total doubles again."),
                (
                    "Round 3",
                    "4 × 2",
                    "8",
                    "There were 1 + 2 + 4 individual divisions across the three rounds.",
                ),
            ),
        ),
    ),
    "u02.t01.s1": (
        (
            "从叶片横切面认结构",
            ("部位", "结构线索", "主要作用"),
            "看一片叶时，先认外面的表皮，再看内部的叶肉和贯穿其中的叶脉。",
            (
                (
                    "表皮",
                    "排列紧密",
                    "保护",
                    "表皮上的气孔为气体进出提供通道，开闭与保卫细胞有关。",
                ),
                ("叶肉", "含叶绿体", "光合作用", "叶肉细胞中的叶绿体吸收光能。"),
                (
                    "叶脉",
                    "导管与筛管",
                    "运输",
                    "导管运来水和无机盐，筛管可把叶片合成的糖运往其他部位。",
                ),
            ),
        ),
        (
            "Reading a leaf cross section",
            ("Location", "Visible feature", "Main role"),
            "Find the outer epidermis, then the mesophyll and its network of veins.",
            (
                (
                    "Epidermis",
                    "Closely packed",
                    "Protection",
                    "Guard cells regulate the pores through which gases move.",
                ),
                (
                    "Mesophyll",
                    "Chloroplasts",
                    "Photosynthesis",
                    "Chloroplasts in mesophyll cells capture light energy.",
                ),
                (
                    "Vein",
                    "Xylem and phloem",
                    "Transport",
                    "Xylem delivers water and minerals. Phloem can carry sugars away from the leaf.",
                ),
            ),
        ),
    ),
    "u02.t01.s2": (
        (
            "移栽后，水分收支发生了什么变化？",
            ("条件", "吸水或失水", "结果"),
            "移栽初期要比较根的吸水能力与叶的失水速度，不能孤立地看其中一项。",
            (
                (
                    "根系受损",
                    "吸水减少",
                    "容易萎蔫",
                    "根毛受到损伤时，原有叶面积对应的蒸腾量可能超过吸水量。",
                ),
                (
                    "适当减少叶片",
                    "蒸腾面积减小",
                    "失水放缓",
                    "叶面积减少能减轻短期失水，也会减少光合作用的面积。",
                ),
                (
                    "蒸腾持续",
                    "水向上移动",
                    "根到叶的水流",
                    "水从叶面散失产生拉力，有助于水和溶解的无机盐沿导管上升。",
                ),
            ),
        ),
        (
            "Water balance after transplanting",
            ("Condition", "Water balance", "Result"),
            "Compare water uptake at the roots with water loss from the leaves.",
            (
                (
                    "Damaged roots",
                    "Less uptake",
                    "Wilting more likely",
                    "Water loss from the original leaf area may exceed what damaged roots can replace.",
                ),
                (
                    "Fewer leaves",
                    "Less exposed area",
                    "Less water lost",
                    "Less leaf area also reduces the area available for photosynthesis.",
                ),
                (
                    "Transpiration",
                    "Water rises",
                    "Roots to leaves",
                    "Evaporation creates tension that helps draw water and dissolved minerals up the xylem.",
                ),
            ),
        ),
    ),
    "u02.t01.s3": (
        (
            "环剥后，为什么切口上方会膨大？",
            ("通道", "运输物质", "环剥后的变化"),
            "假设枝条上部有成熟叶，下部有储存器官，只移去一圈树皮，木质部仍完整。",
            (
                (
                    "木质部导管",
                    "水和无机盐",
                    "短期仍可上升",
                    "移去树皮没有直接切断内部木质部的导管。",
                ),
                (
                    "韧皮部筛管",
                    "叶片合成的糖",
                    "向下运输受阻",
                    "这一段筛管被切断，糖在上方积累，切口上方可能膨大。",
                ),
                (
                    "完整筛管",
                    "从源运往库",
                    "方向随部位改变",
                    "长出的新芽也需要糖，所以筛管中的运输并不总是向下。",
                ),
            ),
        ),
        (
            "Why can a stem swell above a girdle?",
            ("Tissue", "What it carries", "After girdling"),
            "Assume mature leaves above the gap, storage tissue below and intact inner wood.",
            (
                (
                    "Xylem",
                    "Water and minerals",
                    "Flow can continue",
                    "Removing bark leaves the water-conducting inner wood intact.",
                ),
                (
                    "Phloem",
                    "Sugars from leaves",
                    "Downward flow blocked",
                    "Sugar can accumulate above the break, causing swelling there.",
                ),
                (
                    "Intact phloem",
                    "Source to sink",
                    "Direction varies",
                    "A growing shoot also needs sugar. Phloem transport can therefore be upward.",
                ),
            ),
        ),
    ),
    "u02.t02.s1": (
        (
            "同一片叶，遮光区和见光区说明什么？",
            ("对照环节", "作用", "怎样解释"),
            "比较同一片叶的两个区域，可尽量控制叶龄等其他条件。碘液显色检测的是淀粉。",
            (
                (
                    "原有淀粉",
                    "会干扰判断",
                    "先排除已有积累",
                    "实验前的暗处理让叶片消耗原先积累的淀粉。",
                ),
                (
                    "见光部分",
                    "碘液显蓝色",
                    "检测到淀粉",
                    "除去叶绿素有助于看清显色。蓝色说明有淀粉。",
                ),
                (
                    "遮光部分",
                    "通常不变蓝",
                    "与见光区对比",
                    "两区主要差别是光照。对照结果支持绿叶在光下制造淀粉。",
                ),
            ),
        ),
        (
            "Light and starch in one leaf",
            ("Comparison", "Role", "Interpretation"),
            "Using two areas of the same leaf limits differences such as leaf age. The color test detects starch.",
            (
                (
                    "Existing starch",
                    "Can confound results",
                    "Reduce prior stores",
                    "A period in the dark reduces previously stored starch.",
                ),
                (
                    "Lit area",
                    "Blue with iodine",
                    "Starch detected",
                    "Removing the green pigment makes the color change easier to see.",
                ),
                (
                    "Shaded area",
                    "Usually no blue",
                    "Compare with lit area",
                    "The contrast supports a role for light in starch formation.",
                ),
            ),
        ),
    ),
    "u02.t02.s2": (
        (
            "光合作用中，物质和能量各从哪里来？",
            ("要追踪的量", "来源", "去向"),
            "物质有来源，能量有转化。光为合成有机物提供能量，不能当作组成糖的物质。",
            (
                (
                    "碳",
                    "二氧化碳",
                    "有机物中的碳",
                    "叶片从空气中取得二氧化碳，其中的碳可进入糖类。",
                ),
                ("释放的氧气", "水", "周围环境", "光合作用释放的氧气来自水分子。"),
                ("能量", "光能", "化学能", "叶绿体吸收光能，合成的有机物储存化学能。"),
            ),
        ),
        (
            "Tracing matter and energy in photosynthesis",
            ("What to trace", "Source", "Destination"),
            "Light supplies energy. The atoms in sugars come from matter.",
            (
                (
                    "Carbon",
                    "Carbon dioxide",
                    "Carbon in sugars",
                    "The leaf incorporates carbon from the air into organic molecules.",
                ),
                (
                    "Released oxygen",
                    "Water",
                    "Surroundings",
                    "The oxygen gas released in photosynthesis comes from water.",
                ),
                (
                    "Energy",
                    "Light",
                    "Chemical energy",
                    "Chloroplasts capture light energy to build energy-rich molecules.",
                ),
            ),
        ),
    ),
    "u02.t02.s3": (
        (
            "增加种植密度，产量就一定上升吗？",
            ("情境", "限制因素", "预期变化"),
            "同一种措施是否有效，要看当前最缺少的条件。",
            (
                (
                    "植株稀疏",
                    "光未充分利用",
                    "适当密植有利",
                    "空地多，部分光直接落在土壤上。增加叶面积有机会多利用光。",
                ),
                (
                    "植株过密",
                    "下层受遮阴",
                    "收益可能下降",
                    "上层叶片遮挡下层叶片，水和无机盐的竞争也会加剧。",
                ),
                (
                    "光照充足",
                    "二氧化碳不足",
                    "补充后可能提高",
                    "在其他条件适宜时，二氧化碳浓度才可能成为主要限制。",
                ),
            ),
        ),
        (
            "Does planting more always raise yield?",
            ("Situation", "Limiting factor", "Expected effect"),
            "An intervention works only if it addresses the current limitation.",
            (
                (
                    "Sparse plants",
                    "Unused light",
                    "More light captured",
                    "More leaf area can capture light that would otherwise reach bare soil.",
                ),
                (
                    "Crowded plants",
                    "Shading",
                    "Yield may fall",
                    "Leaves shade each other and plants compete for minerals and water.",
                ),
                (
                    "Bright light",
                    "Low CO₂",
                    "Possible increase",
                    "When other conditions are suitable, extra carbon dioxide can raise photosynthesis.",
                ),
            ),
        ),
    ),
    "u02.t03.s1": (
        (
            "夜里的植物还在呼吸吗？",
            ("光照", "光合作用", "呼吸作用"),
            "两种作用可以同时发生。只看净气体交换，无法直接知道各自的速率。",
            (
                ("充足光照", "较强", "持续", "白天即使净吸收二氧化碳，活细胞仍在呼吸。"),
                ("光补偿点", "与呼吸相抵", "持续", "吸收和释放的二氧化碳相等，净变化为零。"),
                ("黑暗", "停止", "持续", "没有光，光合作用停止。活细胞仍要利用有机物释放能量。"),
            ),
        ),
        (
            "Do plants respire at night?",
            ("Light", "Photosynthesis", "Respiration"),
            "Both processes may run at once. Net gas exchange alone cannot reveal their individual rates.",
            (
                (
                    "Bright",
                    "Strong",
                    "Continues",
                    "Respiration continues even while the plant takes up carbon dioxide overall.",
                ),
                (
                    "Compensation",
                    "Balances respiration",
                    "Continues",
                    "Carbon dioxide uptake and release balance. Net exchange is zero.",
                ),
                (
                    "Darkness",
                    "Stops",
                    "Continues",
                    "Photosynthesis stops in darkness. Living cells still use stored energy.",
                ),
            ),
        ),
    ),
    "u02.t03.s2": (
        (
            "怎样判断生活中的呼吸作用？",
            ("情境", "关键变化", "结果"),
            "保留粮食中的有机物和维持根系的正常生长，目标不同，对呼吸作用的要求也不同。",
            (
                ("干燥低温的种子", "呼吸减弱", "消耗变少", "种子的生命活动较弱，有机物消耗得慢。"),
                ("积水的土壤", "根部缺氧", "有氧呼吸受限", "土壤孔隙被水填满后，氧气难以到达根。"),
                (
                    "生物圈",
                    "合成和分解并存",
                    "碳在各处循环",
                    "光合作用固定碳，呼吸作用又把部分碳送回环境。",
                ),
            ),
        ),
        (
            "Respiration in everyday settings",
            ("Situation", "What changes", "Result"),
            "Preserving stored food and supporting growing roots call for different rates of respiration.",
            (
                (
                    "Cool, dry seeds",
                    "Slower respiration",
                    "Smaller losses",
                    "The seeds consume organic reserves more slowly.",
                ),
                (
                    "Flooded soil",
                    "Little oxygen",
                    "Less aerobic activity",
                    "Water fills soil pores and slows the supply of oxygen to roots.",
                ),
                (
                    "Biosphere",
                    "Growth and decay",
                    "Carbon cycles",
                    "Photosynthesis fixes carbon. Respiration returns some of it to the environment.",
                ),
            ),
        ),
    ),
    "u02.t03.s3": (
        (
            "看懂温室里二氧化碳曲线的升降",
            ("时段", "吸收与释放", "曲线方向"),
            "假设温室密闭且没有额外气体来源。曲线的斜率反映二氧化碳净变化速率。",
            (
                ("夜里", "只释放", "上升", "呼吸作用持续，消耗有机物并释放二氧化碳。"),
                (
                    "清晨某一刻",
                    "两者相等",
                    "斜率为零",
                    "如果前后从上升转为下降，这一刻对应局部最高点。",
                ),
                ("光照较强时", "吸收较多", "下降", "光合作用消耗的二氧化碳多于呼吸释放量。"),
            ),
        ),
        (
            "Reading a greenhouse CO₂ curve",
            ("Time", "Uptake vs release", "CO₂ level"),
            "Assume a sealed greenhouse with no extra sources. The slope measures the net rate of change.",
            (
                (
                    "Night",
                    "Release only",
                    "Rising",
                    "Respiration uses organic reserves and releases carbon dioxide.",
                ),
                (
                    "At balance",
                    "Rates equal",
                    "Zero slope",
                    "A change from rising to falling marks a local maximum.",
                ),
                (
                    "Bright period",
                    "More uptake",
                    "Falling",
                    "Photosynthesis removes more carbon dioxide than respiration releases.",
                ),
            ),
        ),
    ),
}
