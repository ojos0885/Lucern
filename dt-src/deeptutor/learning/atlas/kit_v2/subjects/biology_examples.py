"""Bilingual biology cases, keyed by the sub-KC suffix in unit order."""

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
    "u03.t01.s1": (
        (
            "三类营养物质从哪里开始消化？",
            ("营养物质", "开始化学消化", "主要吸收形式"),
            "小肠是主要消化和吸收场所。区分最初发生化学消化的部位与完成消化的部位。",
            (
                (
                    "淀粉",
                    "口腔",
                    "葡萄糖",
                    "唾液淀粉酶能把淀粉分解为麦芽糖等。进一步消化才得到葡萄糖。",
                ),
                ("蛋白质", "胃", "氨基酸", "胃蛋白酶先切开蛋白质长链，后续消化主要在小肠中进行。"),
                (
                    "脂肪",
                    "主要在小肠",
                    "脂肪酸等",
                    "胆汁帮助乳化脂肪，脂肪酶才负责把脂肪分子分解成较小的分子。",
                ),
            ),
        ),
        (
            "Where does chemical digestion begin?",
            ("Nutrient", "First major site", "Absorbed forms"),
            "The small intestine handles most digestion and absorption. The first step can occur earlier.",
            (
                (
                    "Starch",
                    "Mouth",
                    "Glucose",
                    "Salivary amylase breaks starch into smaller sugars. Further digestion yields glucose.",
                ),
                (
                    "Protein",
                    "Stomach",
                    "Amino acids",
                    "Pepsin begins breaking protein chains. Further digestion occurs mainly in the small intestine.",
                ),
                (
                    "Fats",
                    "Small intestine",
                    "Fatty acids and more",
                    "Bile emulsifies fats. Lipase breaks fat molecules down.",
                ),
            ),
        ),
    ),
    "u03.t01.s2": (
        (
            "一段小肠怎样扩大吸收面积？",
            ("观察尺度", "结构", "吸收优势"),
            "把内表面想成折起来的长纸。外部长度相同，展开后接触面积可以差很多。",
            (
                ("肉眼", "内壁皱襞", "增加面积", "皱襞让有限长度的肠段拥有更大的内表面。"),
                (
                    "放大观察",
                    "密集绒毛",
                    "进一步增大面积",
                    "每条绒毛都伸向肠腔，与消化后的物质接触。",
                ),
                (
                    "细胞尺度",
                    "单层上皮",
                    "缩短运输距离",
                    "绒毛表面只有一层上皮细胞，内部还有丰富的毛细血管。",
                ),
            ),
        ),
        (
            "How does the intestine increase absorption?",
            ("Scale", "Structure", "Advantage"),
            "Imagine unfolding a pleated sheet. The same outer length can enclose much more surface.",
            (
                (
                    "Whole tissue",
                    "Folds",
                    "Larger area",
                    "Folds pack more lining into the same intestinal length.",
                ),
                (
                    "Magnified view",
                    "Many villi",
                    "More contact",
                    "Each villus projects into the intestinal lumen.",
                ),
                (
                    "Cellular view",
                    "One epithelial layer",
                    "Shorter path",
                    "A thin epithelial layer separates the contents from the capillaries in each villus.",
                ),
            ),
        ),
    ),
    "u03.t01.s3": (
        (
            "淀粉酶与胆汁，作用有何不同？",
            ("对象", "观察", "能作出的判断"),
            "前两行对照应保持温度、淀粉量等条件相同。检验淀粉剩余量，不能直接证明生成了哪一种糖。",
            (
                ("淀粉与清水", "遇碘变蓝", "仍有淀粉", "这一组提供没有淀粉酶时的参照。"),
                (
                    "淀粉与唾液",
                    "蓝色减弱",
                    "淀粉减少",
                    "在适合酶作用的条件下，显色变浅支持淀粉被分解的判断。",
                ),
                (
                    "脂肪与胆汁",
                    "油滴变小",
                    "接触面积变大",
                    "胆汁把大油滴分散成小油滴。油滴变小本身不能说明脂肪分子已经分解。",
                ),
            ),
        ),
        (
            "Amylase versus bile",
            ("Case", "Observation", "Inference"),
            "Compare equal quantities at the same temperature. Detecting starch loss alone does not identify the sugar produced.",
            (
                (
                    "Starch and water",
                    "Blue with iodine",
                    "Starch remains",
                    "This is a reference without amylase.",
                ),
                (
                    "Starch and saliva",
                    "Less blue",
                    "Less starch",
                    "Under suitable conditions, weaker color supports starch breakdown.",
                ),
                (
                    "Fat and bile",
                    "Smaller droplets",
                    "More surface area",
                    "Breaking droplets apart does not by itself break fat molecules apart.",
                ),
            ),
        ),
    ),
    "u03.t02.s1": (
        (
            "判断血管类型，先看血流去向",
            ("血管", "血流方向", "结构线索"),
            "动脉和静脉按血流相对心脏的方向命名。血液含氧量要结合具体循环判断。",
            (
                ("动脉", "离开心脏", "管壁较厚", "较厚且富有弹性的管壁有助于承受较高压力。"),
                ("静脉", "回到心脏", "管腔通常较大", "四肢静脉中的瓣膜有助于防止血液倒流。"),
                (
                    "毛细血管",
                    "连接小血管",
                    "管壁很薄",
                    "很薄的管壁有利于血液和周围组织进行物质交换。",
                ),
            ),
        ),
        (
            "Naming blood vessels by flow",
            ("Vessel", "Direction", "Structure"),
            "Arteries and veins are named by flow relative to the heart. Oxygen content depends on the circuit.",
            (
                (
                    "Artery",
                    "Away from heart",
                    "Thicker wall",
                    "A thick elastic wall helps withstand higher pressure.",
                ),
                (
                    "Vein",
                    "Toward heart",
                    "Often wider lumen",
                    "Valves in limb veins help prevent backflow.",
                ),
                (
                    "Capillary",
                    "Between vessels",
                    "Very thin wall",
                    "The thin wall supports exchange between blood and tissues.",
                ),
            ),
        ),
    ),
    "u03.t02.s2": (
        (
            "心脏的两台泵分别把血送到哪里？",
            ("血流起点", "经过的结构", "下一站"),
            "左心室把血送往全身，需要产生更高的压力，因此肌肉壁通常最厚。",
            (
                (
                    "右心房",
                    "房室瓣",
                    "右心室",
                    "房室瓣开放时，血液从心房进入心室，心室收缩时瓣膜关闭。",
                ),
                ("右心室", "肺动脉", "肺部", "右心室收缩，把血液经肺动脉送往肺部。"),
                (
                    "左心房",
                    "左心室和主动脉",
                    "全身组织",
                    "回到左心房的血液经房室瓣进入左心室，再泵入主动脉。",
                ),
            ),
        ),
        (
            "Two pumps in one heart",
            ("Starts at", "Passes through", "Next stop"),
            "The left ventricle needs greater pressure for the systemic circuit. It has the thickest muscular wall.",
            (
                (
                    "Right atrium",
                    "Tricuspid valve",
                    "Right ventricle",
                    "The valve allows filling and closes as ventricular pressure rises.",
                ),
                (
                    "Right ventricle",
                    "Pulmonary artery",
                    "Lungs",
                    "The right ventricle pumps blood into the pulmonary circuit.",
                ),
                (
                    "Left atrium",
                    "Left ventricle",
                    "Aorta and body",
                    "Blood crosses the mitral valve into the left ventricle and is pumped into the aorta.",
                ),
            ),
        ),
    ),
    "u03.t02.s3": (
        (
            "肺动脉中为什么流着含氧较少的血？",
            ("位置", "方向或过程", "含氧量"),
            "“肺动脉”说明这条血管从心脏通往肺。气体交换发生在肺部毛细血管。",
            (
                (
                    "肺动脉",
                    "右心室到肺",
                    "较低",
                    "这部分血刚从全身返回，还没有在肺部重新获得氧气。",
                ),
                (
                    "肺部毛细血管",
                    "进行气体交换",
                    "升高",
                    "氧气从肺泡扩散进入血液，二氧化碳向相反方向扩散。",
                ),
                ("肺静脉", "肺到左心房", "较高", "血液已完成肺部气体交换，经肺静脉回到心脏。"),
            ),
        ),
        (
            "Why does the pulmonary artery carry less oxygen?",
            ("Location", "Flow or process", "Oxygen level"),
            "The pulmonary artery leads from the heart toward the lungs. Gas exchange occurs in the pulmonary capillaries.",
            (
                (
                    "Pulmonary artery",
                    "Heart to lungs",
                    "Lower",
                    "This blood has returned from the body and has yet to take up oxygen in the lungs.",
                ),
                (
                    "Lung capillaries",
                    "Gas exchange",
                    "Rising",
                    "Oxygen enters blood from the alveoli as carbon dioxide moves the other way.",
                ),
                (
                    "Pulmonary vein",
                    "Lungs to heart",
                    "Higher",
                    "Oxygenated blood returns to the left atrium.",
                ),
            ),
        ),
    ),
    "u03.t03.s1": (
        (
            "缩手反射的信号经过哪些地方？",
            ("阶段", "结构", "功能"),
            "完整通路有感受器、传入神经、神经中枢、传出神经和效应器。简单的缩手反射可在意识到疼痛前发生。",
            (
                (
                    "感受刺激",
                    "皮肤感受器",
                    "产生神经信号",
                    "感受器把刺激转化为神经系统能传递的信号。",
                ),
                (
                    "传入与整合",
                    "传入神经和脊髓",
                    "联系运动通路",
                    "传入信号到达脊髓，脊髓内的神经元把信号传给运动通路。",
                ),
                (
                    "传出与反应",
                    "传出神经和肌肉",
                    "肌肉收缩",
                    "肌肉是这里的效应器。非条件反射不需要先学习这种反应。",
                ),
            ),
        ),
        (
            "Following a withdrawal reflex",
            ("Stage", "Structure", "Function"),
            "The reflex arc includes a receptor, sensory neuron, central integration, motor neuron and effector. Withdrawal can precede conscious pain.",
            (
                (
                    "Detection",
                    "Skin receptor",
                    "Signal begins",
                    "A receptor converts the stimulus into a neural signal.",
                ),
                (
                    "Integration",
                    "Sensory pathway",
                    "Spinal processing",
                    "Sensory input reaches the spinal cord and activates a motor pathway.",
                ),
                (
                    "Response",
                    "Motor pathway",
                    "Muscle contracts",
                    "The muscle acts as an effector in this unlearned response.",
                ),
            ),
        ),
    ),
    "u03.t03.s2": (
        (
            "三种激素分别参与什么调节？",
            ("激素", "主要来源", "主要作用"),
            "这些是帮助区分激素的典型作用。真实的生长、代谢与血糖调节都涉及多个器官和信号。",
            (
                ("生长激素", "垂体", "促进生长", "生长激素参与骨和其他组织的生长调节。"),
                (
                    "甲状腺激素",
                    "甲状腺",
                    "调节代谢",
                    "甲状腺激素也参与生长发育，包括神经系统的发育。",
                ),
                ("胰岛素", "胰岛", "降低血糖", "餐后血糖升高，胰岛素可促进组织摄取或储存葡萄糖。"),
            ),
        ),
        (
            "Comparing three hormones",
            ("Hormone", "Main source", "One key role"),
            "Growth, metabolism and blood glucose each depend on multiple organs and signals.",
            (
                (
                    "Growth hormone",
                    "Pituitary",
                    "Growth",
                    "It helps regulate growth of bones and other tissues.",
                ),
                (
                    "Thyroid hormones",
                    "Thyroid",
                    "Metabolism",
                    "They also contribute to growth and nervous system development.",
                ),
                (
                    "Insulin",
                    "Pancreatic islets",
                    "Lower blood glucose",
                    "It promotes glucose uptake or storage after a meal.",
                ),
            ),
        ),
    ),
    "u03.t03.s3": (
        (
            "感觉到刺激，就一定能完成反射吗？",
            ("通路条件", "感觉信号", "肌肉反应"),
            "在这个简化模型中，只改变指定的通路，其余环节正常。产生感觉与完成反射需要的通路有重叠但不完全相同。",
            (
                (
                    "通路完整",
                    "能到达大脑",
                    "能收缩",
                    "传入信号既可驱动脊髓反射，也可沿上行通路到达大脑。",
                ),
                (
                    "传入中断",
                    "不能传入",
                    "不能收缩",
                    "这条通路的刺激信号不能进入中枢，后续两条路线都缺少输入。",
                ),
                (
                    "传出中断",
                    "仍可到达大脑",
                    "不能收缩",
                    "刺激信号能到达大脑，运动指令却不能沿这条通路到达肌肉。",
                ),
            ),
        ),
        (
            "Can sensation occur without a reflex?",
            ("Pathway", "Sensory signal", "Reflex response"),
            "Assume the other pathways remain intact. Conscious sensation and the reflex use overlapping but distinct routes.",
            (
                (
                    "Intact arc",
                    "Reaches brain",
                    "Contraction",
                    "Input can activate a spinal reflex and travel to the brain.",
                ),
                (
                    "Sensory block",
                    "No input",
                    "No contraction",
                    "A break before the spinal cord removes input to both routes.",
                ),
                (
                    "Motor block",
                    "May reach brain",
                    "No contraction",
                    "The motor signal cannot reach the muscle even if the stimulus is perceived.",
                ),
            ),
        ),
    ),
    "u04.t01.s1": (
        (
            "细胞核、染色体、DNA 与基因怎样联系？",
            ("结构", "向里看", "关键联系"),
            "这里讨论的是细胞核内的遗传物质。基因是 DNA 上具有遗传效应的片段。",
            (
                ("细胞核", "染色体", "遗传物质的载体", "分裂时能看到凝缩成清晰形态的染色体。"),
                (
                    "染色体",
                    "DNA 和蛋白质",
                    "DNA 组织成结构",
                    "DNA 与蛋白质结合，能在细胞核中有序排列。",
                ),
                (
                    "一条 DNA",
                    "许多基因",
                    "不同片段有不同功能",
                    "把整条 DNA 看作一本书，基因可以类比书中的不同段落。",
                ),
            ),
        ),
        (
            "Nucleus, chromosome, DNA and gene",
            ("Structure", "Look inside", "Key link"),
            "This example concerns nuclear DNA. A gene is a functional region of DNA.",
            (
                (
                    "Nucleus",
                    "Chromosomes",
                    "Carry genetic material",
                    "Chromosomes become easier to see as they condense during cell division.",
                ),
                (
                    "Chromosome",
                    "DNA and proteins",
                    "Organized DNA",
                    "Proteins help package and organize DNA.",
                ),
                (
                    "DNA molecule",
                    "Many genes",
                    "Different functions",
                    "Think of a DNA molecule as a book and genes as different passages.",
                ),
            ),
        ),
    ),
    "u04.t01.s2": (
        (
            "两份遗传信息怎样在受精时相遇？",
            ("细胞", "染色体组成", "总条数"),
            "以正常人体细胞为例，计数时先分清单位是“对”还是“条”。",
            (
                ("普通体细胞", "23 对", "46 条", "每对中的两条通常分别来自父母双方。"),
                ("精子或卵细胞", "每对取一条", "23 条", "减数分裂使每个生殖细胞的染色体数减半。"),
                ("受精卵", "23 条加 23 条", "46 条", "两套染色体在受精时结合，恢复为两套。"),
            ),
        ),
        (
            "Chromosome numbers at fertilization",
            ("Human cell", "Chromosomes", "Count"),
            "In this typical human example, distinguish individual chromosomes from pairs.",
            (
                (
                    "Somatic cell",
                    "23 pairs",
                    "46",
                    "A typical pair has one chromosome from each parent.",
                ),
                (
                    "Sperm or egg",
                    "One set",
                    "23",
                    "Meiosis halves the chromosome number in each gamete.",
                ),
                ("Fertilized egg", "23 plus 23", "46", "Fertilization restores the two sets."),
            ),
        ),
    ),
    "u04.t01.s3": (
        (
            "外表变了，变化会传给下一代吗？",
            ("观察", "原因线索", "判断依据"),
            "区分遗传因素和环境因素。即使体细胞的 DNA 改变，也不能据此断定变化能传给子代。",
            (
                (
                    "皮肤晒黑",
                    "光照改变",
                    "环境影响",
                    "仅由日晒引起的肤色变化通常不会作为遗传改变传给下一代。",
                ),
                (
                    "豌豆种子形状不同",
                    "等位基因不同",
                    "可遗传差异",
                    "若差异来自可经生殖细胞传递的基因，就有遗传基础。",
                ),
                (
                    "植株高度不同",
                    "基因与环境",
                    "还要做对照",
                    "光照、营养和遗传因素都可能影响高度，只看照片不足以下结论。",
                ),
            ),
        ),
        (
            "Does a visible change pass to offspring?",
            ("Observation", "Possible cause", "What to check"),
            "A change in a body cell alone does not establish inheritance.",
            (
                (
                    "Tanning",
                    "Sun exposure",
                    "Environment",
                    "The acquired tan itself is generally not inherited.",
                ),
                (
                    "Pea seed shape",
                    "Different alleles",
                    "Heritable variation",
                    "Alleles that pass through gametes can underlie an inherited difference.",
                ),
                (
                    "Plant height",
                    "Genes and conditions",
                    "Compare controls",
                    "A photo alone cannot separate genetic effects from light or nutrition.",
                ),
            ),
        ),
    ),
    "u04.t02.s1": (
        (
            "怎样从家系现象判断显性和隐性？",
            ("条件", "可能的基因型", "能得出的结论"),
            "限于单基因、常染色体且完全显性的简化模型，忽略新突变与外显率变化。",
            (
                ("子代有隐性性状", "aa", "双亲各给一个 a", "出现隐性性状时，两个等位基因均为 a。"),
                (
                    "双亲均显性",
                    "AA 或 Aa",
                    "单看外表不能区分",
                    "显性性状可能由纯合子或杂合子表现出来。",
                ),
                (
                    "显性双亲生出 aa",
                    "Aa × Aa",
                    "双亲均携带 a",
                    "子代的 aa 把双亲各自的可能性缩小到了 Aa。",
                ),
            ),
        ),
        (
            "Reading dominance in a family",
            ("Observation", "Possible genotypes", "Inference"),
            "Assume one autosomal gene, complete dominance and penetrance, and no new mutations.",
            (
                (
                    "Recessive child",
                    "aa",
                    "One a per parent",
                    "The recessive trait requires two copies of a.",
                ),
                (
                    "Dominant parents",
                    "AA or Aa",
                    "Not uniquely known",
                    "The same dominant phenotype can come from either genotype.",
                ),
                (
                    "Dominant pair, aa child",
                    "Aa × Aa",
                    "Both carry a",
                    "Each dominant parent must have contributed an a.",
                ),
            ),
        ),
    ),
    "u04.t02.s2": (
        (
            "同一组亲本，怎样算子代性状概率？",
            ("配对", "子代基因型", "隐性性状概率"),
            "假设完全显性且两种配子等可能。概率描述每次独立受精的机会，不能保证四个子代一定有一个表现隐性性状。",
            (
                ("AA × aa", "全为 Aa", "0", "每个子代都一定从 AA 亲本得到 A。"),
                ("Aa × aa", "Aa、aa", "1/2", "aa 亲本只能给 a，另一方给 a 的机会是一半。"),
                ("Aa × Aa", "AA、Aa、aa", "1/4", "双亲都给 a 的概率为 1/2 × 1/2。"),
            ),
        ),
        (
            "Predicting offspring in a single-gene model",
            ("Cross", "Possible offspring", "Recessive chance"),
            "Assume complete dominance and equally likely gametes. Four births need not include exactly one recessive child.",
            (
                ("AA × aa", "All Aa", "0", "Every offspring receives A from the AA parent."),
                (
                    "Aa × aa",
                    "Aa or aa",
                    "1/2",
                    "The aa parent gives a. The other parent gives a half of the time.",
                ),
                (
                    "Aa × Aa",
                    "AA, Aa or aa",
                    "1/4",
                    "Both parents must give a. Multiply the two halves.",
                ),
            ),
        ),
    ),
    "u04.t02.s3": (
        (
            "典型 XX 与 XY 组合怎样形成？",
            ("来源", "常染色体", "性染色体"),
            "这是课本中的常见染色体组合模型。其他染色体组合和性发育情况也存在。",
            (
                ("卵细胞", "22 条", "X", "典型 XX 个体产生的正常卵细胞含一条 X 染色体。"),
                ("精子", "22 条", "X 或 Y", "典型 XY 个体的精子携带 X 或 Y，比例通常接近相等。"),
                (
                    "受精卵",
                    "44 条",
                    "XX 或 XY",
                    "把两份各含 22 条常染色体的组合相加，再看性染色体的组合。",
                ),
            ),
        ),
        (
            "How typical XX and XY combinations form",
            ("Source", "Autosomes", "Sex chromosomes"),
            "This is a common textbook model. Other chromosome patterns and developmental variations occur.",
            (
                ("Egg", "22", "X", "In this model an egg carries one X chromosome."),
                (
                    "Sperm",
                    "22",
                    "X or Y",
                    "Sperm carry either X or Y in roughly equal proportions.",
                ),
                (
                    "Fertilized egg",
                    "44",
                    "XX or XY",
                    "Add the two sets of 22 autosomes and combine the sex chromosomes.",
                ),
            ),
        ),
    ),
    "u04.t03.s1": (
        (
            "池塘里，谁在生产、利用和分解有机物？",
            ("对象", "获得物质的方式", "生态角色"),
            "水、光等非生物因素也是生态系统的一部分。分解者参与物质循环，能量不会被完整地循环利用。",
            (
                ("绿色水草", "光合作用", "生产者", "水草能利用光能合成有机物。"),
                ("植食性鱼", "摄食水草", "消费者", "鱼从已有的有机物中获取物质和能量。"),
                (
                    "部分真菌",
                    "分解遗体",
                    "分解者",
                    "分解者使部分元素重新进入环境，供其他生物利用。",
                ),
            ),
        ),
        (
            "Roles in a pond ecosystem",
            ("Organism", "Main process", "Role"),
            "Water and light are also part of the ecosystem. Matter cycles, while energy flows through it.",
            (
                (
                    "Water plant",
                    "Photosynthesis",
                    "Producer",
                    "Light energy supports the formation of organic matter.",
                ),
                (
                    "Plant-eating fish",
                    "Feeding",
                    "Consumer",
                    "Food supplies the fish with both matter and energy.",
                ),
                (
                    "Some fungi",
                    "Breakdown of remains",
                    "Decomposer",
                    "Decomposition returns nutrients to the environment.",
                ),
            ),
        ),
    ),
    "u04.t03.s2": (
        (
            "食物链的箭头指向谁？",
            ("食物", "取食者", "箭头方向"),
            "从生产者开始，沿物质和能量传递的方向连接。每个箭头都应能读成“被后者吃”。",
            (
                ("草", "蝗虫", "草 → 蝗虫", "草是生产者，箭头从草指向吃草的蝗虫。"),
                ("蝗虫", "青蛙", "蝗虫 → 青蛙", "青蛙处在这条链的第三个营养级。"),
                ("青蛙", "蛇", "青蛙 → 蛇", "把三段接起来，得到草、蝗虫、青蛙、蛇组成的食物链。"),
            ),
        ),
        (
            "Which way does a food-chain arrow point?",
            ("Food", "Consumer", "Arrow"),
            "Start with a producer. Each arrow follows the transfer of matter and energy to the consumer.",
            (
                (
                    "Grass",
                    "Grasshopper",
                    "Grass → grasshopper",
                    "The producer supplies food to the grasshopper.",
                ),
                (
                    "Grasshopper",
                    "Frog",
                    "Grasshopper → frog",
                    "The frog occupies the third trophic level in this chain.",
                ),
                (
                    "Frog",
                    "Snake",
                    "Frog → snake",
                    "Link the three arrows to form the whole food chain.",
                ),
            ),
        ),
    ),
    "u04.t03.s3": (
        (
            "营养级每升一级，能量怎样变化？",
            ("营养级", "计算", "同化能量"),
            "以每级传递效率都为 15% 作演示，单位为千焦。实际效率可变。比较同一时间和面积内的能量。",
            (
                ("生产者", "初始值", "10 000 kJ", "从生产者固定的这部分能量开始追踪。"),
                (
                    "初级消费者",
                    "10 000 × 15%",
                    "1 500 kJ",
                    "只有一部分能量进入下一个营养级，呼吸散失的热量不能继续传给捕食者。",
                ),
                (
                    "次级消费者",
                    "1 500 × 15%",
                    "225 kJ",
                    "第二次应乘以上一级的 1 500 千焦。两次过后只剩初始值的 2.25%。",
                ),
            ),
        ),
        (
            "Energy transfer through trophic levels",
            ("Level", "Calculation", "Energy assimilated"),
            "This example uses 15% transfer efficiency at each step. Actual efficiencies vary. Use the same area and time period.",
            (
                (
                    "Producers",
                    "Starting value",
                    "10,000 kJ",
                    "Begin with energy captured by producers.",
                ),
                (
                    "Primary consumers",
                    "10,000 × 15%",
                    "1,500 kJ",
                    "Only a fraction passes on. Heat released in respiration is unavailable to the predator.",
                ),
                (
                    "Secondary consumers",
                    "1,500 × 15%",
                    "225 kJ",
                    "Apply the fraction to the previous level. Two transfers leave 2.25% of the original energy.",
                ),
            ),
        ),
    ),
}
