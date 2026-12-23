"""Bilingual biology cases (units 3–4), keyed by the sub-KC suffix in unit order."""

CASES = {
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
