"""Bilingual discrete math cases (units 1–2), keyed by the sub-KC suffix in unit order."""

CASES = {
    "u01.t01.s1": (
        (
            "蕴含 p → q 在哪一行失效？",
            ("p 的值", "q 的值", "p → q"),
            "把 p → q 读成“只要 p 成立，q 就成立”。反例必须同时满足 p 和 ¬q。",
            (
                ("真", "真", "真", "前件成立，承诺的后件也成立。"),
                ("真", "假", "假", "这就是唯一的反例。它同时否定了等值式 ¬p ∨ q。"),
                ("假", "真", "真", "前件没有发生，因而没有违反这条蕴含。"),
                ("假", "假", "真", "前件为假时，后件为假也不构成反例。"),
            ),
        ),
        (
            "When does p → q fail?",
            ("Value of p", "Value of q", "p → q"),
            "Read the claim as “whenever p holds, q holds.” A counterexample requires both p and ¬q.",
            (
                ("True", "True", "True", "The premise holds and the promised conclusion holds."),
                (
                    "True",
                    "False",
                    "False",
                    "This is the only counterexample. It also falsifies ¬p ∨ q.",
                ),
                (
                    "False",
                    "True",
                    "True",
                    "The premise did not occur, so this row does not violate the implication.",
                ),
                (
                    "False",
                    "False",
                    "True",
                    "With a false premise, a false conclusion is no counterexample either.",
                ),
            ),
        ),
    ),
    "u01.t01.s2": (
        (
            "用同一个赋值核对等值式",
            ("原式", "等值改写", "p 真、q 假"),
            "一个赋值可推翻等值性。要用真值表证明两式等值，需要逐行比较全部赋值。",
            (
                ("¬(p ∧ q)", "¬p ∨ ¬q", "两式都真", "德摩根律把合取换成析取，并否定两个分量。"),
                ("p → q", "¬p ∨ q", "两式都假", "蕴含的前件变为否定形式，后件保留。"),
                (
                    "p → q",
                    "¬q → ¬p",
                    "两式都假",
                    "逆否命题交换前后件并同时取反。只交换就成了逆命题。",
                ),
            ),
        ),
        (
            "Testing logical identities",
            ("Expression", "Equivalent form", "p true, q false"),
            "One assignment can disprove equivalence. A truth-table proof checks every assignment.",
            (
                (
                    "¬(p ∧ q)",
                    "¬p ∨ ¬q",
                    "Both true",
                    "De Morgan exchanges conjunction and disjunction and negates both terms.",
                ),
                ("p → q", "¬p ∨ q", "Both false", "Negate the premise and keep the conclusion."),
                (
                    "p → q",
                    "¬q → ¬p",
                    "Both false",
                    "The contrapositive swaps and negates both terms. Swapping alone gives the converse.",
                ),
            ),
        ),
    ),
    "u01.t01.s3": (
        (
            "看最后一列判断公式类型",
            ("公式", "p 真、p 假时", "分类"),
            "至少一个赋值为真就是可满足。重言式也可满足，两者有包含关系。",
            (
                ("p ∨ ¬p", "真、真", "重言式", "无论 p 取什么值，两项中总有一项为真。"),
                ("p ∧ ¬p", "假、假", "矛盾式", "同一赋值不能让 p 和 ¬p 同时为真。"),
                ("p", "真、假", "可满足且非重言", "能找到真赋值，也能找到假赋值。"),
            ),
        ),
        (
            "Classifying a formula from its truth values",
            ("Formula", "p true, p false", "Class"),
            "A formula is satisfiable when at least one assignment makes it true. Tautologies are satisfiable too.",
            (
                ("p ∨ ¬p", "True, true", "Tautology", "One of the two terms is always true."),
                ("p ∧ ¬p", "False, false", "Contradiction", "No assignment makes both terms true."),
                (
                    "p",
                    "True, false",
                    "Contingent",
                    "Some assignments make it true and others make it false.",
                ),
            ),
        ),
    ),
    "u01.t02.s1": (
        (
            "怎样由真值表写出主析取范式？",
            ("赋值 pq", "唯一命中的极小项", "p ∨ q"),
            "固定 p 为高位，q 为低位。把结果为 1 的各行的极小项相或，得到 m₁ ∨ m₂ ∨ m₃。",
            (
                ("00", "¬p ∧ ¬q", "0，舍去", "两个变量都为假，析取为假，因此不选 m₀。"),
                ("01", "¬p ∧ q", "1，选 m₁", "0 对应否定文字，1 对应原文字。"),
                ("10", "p ∧ ¬q", "1，选 m₂", "二进制 10 的值是 2，故下标为 2。"),
                ("11", "p ∧ q", "1，选 m₃", "主析取范式里有三个不同的极小项，正好对应三个真赋值。"),
            ),
        ),
        (
            "From a truth table to canonical DNF",
            ("Bits pq", "Matching minterm", "p ∨ q"),
            "Use p as the high bit. Join the minterms of the true rows to get m₁ ∨ m₂ ∨ m₃.",
            (
                ("00", "¬p ∧ ¬q", "0, omit", "Both variables are false. Omit m₀."),
                (
                    "01",
                    "¬p ∧ q",
                    "1, use m₁",
                    "For a minterm, negate the zero bit and keep the one bit.",
                ),
                ("10", "p ∧ ¬q", "1, use m₂", "Binary 10 has value two."),
                (
                    "11",
                    "p ∧ q",
                    "1, use m₃",
                    "Three distinct minterms correspond to three true assignments.",
                ),
            ),
        ),
    ),
    "u01.t02.s2": (
        (
            "主析取和主合取的下标为什么互补？",
            ("公式", "主析取的下标", "主合取的下标"),
            "按 pq 排列赋值。极小项挑出真行，极大项排除假行。两组下标合起来正好覆盖 0、1、2、3。",
            (
                ("p ∧ q", "{3}", "{0, 1, 2}", "只有 11 为真，另外三个赋值要分别排除。"),
                ("p ∨ q", "{1, 2, 3}", "{0}", "唯一假行为 00，极大项 M₀ 就是 p ∨ q。"),
                ("p → q", "{0, 1, 3}", "{2}", "唯一假行为 10，M₂ 写成 ¬p ∨ q。"),
            ),
        ),
        (
            "Why are canonical DNF and CNF indices complementary?",
            ("Formula", "DNF indices", "CNF indices"),
            "Order bits as pq. Minterms select true rows. Maxterms exclude false rows. Together their indices cover 0 through 3.",
            (
                (
                    "p ∧ q",
                    "{3}",
                    "{0, 1, 2}",
                    "Only 11 is true. Exclude the other three assignments.",
                ),
                ("p ∨ q", "{1, 2, 3}", "{0}", "The only false row is 00. Its maxterm M₀ is p ∨ q."),
                ("p → q", "{0, 1, 3}", "{2}", "The false row is 10. Write M₂ as ¬p ∨ q."),
            ),
        ),
    ),
    "u01.t02.s3": (
        (
            "一类联结词能表达所有布尔函数吗？",
            ("现有运算", "要构造", "表达式"),
            "能构造出否定与合取，就可以再构造析取。利用范式，每个布尔函数都能写出来。↑ 表示与非。",
            (
                ("¬、∧", "p ∨ q", "¬(¬p ∧ ¬q)", "把“至少一个真”改写成“并非两个都假”。"),
                ("¬、→", "p ∧ q", "¬(p → ¬q)", "先用蕴含等值式展开，再用德摩根律。"),
                ("↑", "¬p", "p ↑ p", "把与非门的两个输入接成同一个命题，就能得到否定。"),
                (
                    "↑",
                    "p ∧ q",
                    "¬(p ↑ q)",
                    "这里的否定也能用上一行的与非门实现，所以只用 ↑ 就够了。",
                ),
            ),
        ),
        (
            "Can these connectives express every Boolean function?",
            ("Available", "Target", "Construction"),
            "Negation and conjunction generate disjunction, hence every Boolean function by normal forms. ↑ denotes NAND.",
            (
                (
                    "¬ and ∧",
                    "p ∨ q",
                    "¬(¬p ∧ ¬q)",
                    "At least one is true exactly when they are not both false.",
                ),
                ("¬ and →", "p ∧ q", "¬(p → ¬q)", "Expand the implication and apply De Morgan."),
                ("↑", "¬p", "p ↑ p", "Feed the same variable into both NAND inputs."),
                (
                    "↑",
                    "p ∧ q",
                    "¬(p ↑ q)",
                    "The previous row builds negation using NAND alone. This completes the construction.",
                ),
            ),
        ),
    ),
    "u01.t03.s1": (
        (
            "否定“所有人都通过”，需要找到几个人？",
            ("原命题", "否定命题", "见证或要求"),
            "P(x) 表示 x 通过，S(x) 表示 x 是学生。否定穿过量词时，量词也要互换。",
            (
                (
                    "∀x P(x)",
                    "∃x ¬P(x)",
                    "一人未通过",
                    "找到一个未通过的人就足以推翻“所有人都通过”。",
                ),
                ("∃x P(x)", "∀x ¬P(x)", "无人通过", "要推翻“有人通过”，就得排除每一个可能的人。"),
                (
                    "∀x(S(x)→P(x))",
                    "∃x(S(x)∧¬P(x))",
                    "有学生未通过",
                    "见证必须满足学生身份。一个没参加这门课的非学生不能充当反例。",
                ),
            ),
        ),
        (
            "Negating a quantified claim",
            ("Claim", "Negation", "Witness needed"),
            "Let P mean passes and S mean student. Moving negation across a quantifier exchanges ∀ and ∃.",
            (
                (
                    "∀x P(x)",
                    "∃x ¬P(x)",
                    "One failure",
                    "A single failure refutes universal success.",
                ),
                (
                    "∃x P(x)",
                    "∀x ¬P(x)",
                    "Nobody passes",
                    "To disprove existence, rule out every candidate.",
                ),
                (
                    "∀x(S(x)→P(x))",
                    "∃x(S(x)∧¬P(x))",
                    "A student fails",
                    "The witness must be a student. A nonstudent cannot refute this claim.",
                ),
            ),
        ),
    ),
    "u01.t03.s2": (
        (
            "同一个 y 必须适合所有 x 吗？",
            ("自然数域", "允许怎样选 y", "真假"),
            "比较 y 大于 x。量词顺序决定后面的选择能否依赖前面的取值。",
            (
                ("∀x ∃y (y > x)", "y = x + 1", "真", "先拿到 x，每次都能选一个更大的数。"),
                ("∃y ∀x (y > x)", "先固定 y", "假", "固定 y 后，选 x = y 就能让严格大于失效。"),
                ("∀x ∃y (y = x)", "y = x", "真", "允许 y 随 x 变化，等号也能对每个 x 成立。"),
            ),
        ),
        (
            "Can one y work for every x?",
            ("Natural numbers", "Choose y", "Truth"),
            "For y greater than x, quantifier order determines whether y may depend on x.",
            (
                ("∀x ∃y (y > x)", "y = x + 1", "True", "Given x first, choose its successor."),
                ("∃y ∀x (y > x)", "Fix y first", "False", "Once y is fixed, choose x equal to y."),
                ("∀x ∃y (y = x)", "y = x", "True", "The choice of y may depend on x."),
            ),
        ),
    ),
    "u01.t03.s3": (
        (
            "哪些结论真的能从前提推出？",
            ("前提", "补充条件", "能推出"),
            "从存在命题取见证时要引入新的临时名字。结论不能偷偷依赖这个名字。",
            (
                ("p → q", "p", "q", "假言推理肯定前件，再得到后件。"),
                ("p → q", "¬q", "¬p", "拒取式否定后件，由逆否命题得到 ¬p。"),
                ("∀x P(x)", "a 在论域内", "P(a)", "全称消去可以代入论域中的指定对象。"),
                (
                    "∃x P(x)",
                    "指定某个 a",
                    "不能断言 P(a)",
                    "已经知道有人通过，并不能断言名单里的某一个人通过。",
                ),
            ),
        ),
        (
            "Which conclusions follow?",
            ("Premise", "Additional fact", "Conclusion"),
            "An existential witness needs a fresh temporary name. A discharged conclusion must not depend on that name.",
            (
                ("p → q", "p", "q", "Modus ponens affirms the premise."),
                ("p → q", "¬q", "¬p", "Modus tollens uses the contrapositive."),
                (
                    "∀x P(x)",
                    "a in the domain",
                    "P(a)",
                    "Universal elimination applies to a specific member of the domain.",
                ),
                (
                    "∃x P(x)",
                    "A fixed a",
                    "P(a) not guaranteed",
                    "Knowing someone passed does not identify a particular person.",
                ),
            ),
        ),
    ),
    "u02.t01.s1": (
        (
            "集合里有没有空集？",
            ("集合 A", "∅ ∈ A？", "幂集的大小"),
            "空集是每个集合的子集。只有把 ∅ 作为一项列出时，它才是这里的元素。",
            (
                ("∅", "否", "1", "没有元素可选，只有一种选择，得到子集 ∅。"),
                ("{∅}", "是", "2", "唯一的元素可以选或不选。两个子集是 ∅ 和 {∅}。"),
                ("{a,b}", "否", "4", "每个元素有选与不选两种状态，共 2×2 种。"),
                ("{∅,a,b}", "是", "8", "∅ 与 a、b 一样算一个元素，三次独立选择得到 8 种。"),
            ),
        ),
        (
            "Is the empty set a member?",
            ("Set A", "Is ∅ in A?", "Power set size"),
            "The empty set is a subset of every set. To be a member of a set given by a list, ∅ must itself appear on the list.",
            (
                ("∅", "No", "1", "There are no elements to choose. The only subset is ∅."),
                ("{∅}", "Yes", "2", "Include or omit the one element. The subsets are ∅ and {∅}."),
                (
                    "{a,b}",
                    "No",
                    "4",
                    "Each element has two choices, in or out. That gives 2×2 subsets.",
                ),
                (
                    "{∅,a,b}",
                    "Yes",
                    "8",
                    "Here ∅ counts as one element alongside a and b. Three independent choices give eight subsets.",
                ),
            ),
        ),
    ),
    "u02.t01.s2": (
        (
            "两个元素能定义多少种关系？",
            ("对关系 R 的要求", "独立选择数", "关系个数"),
            "在 A={a,b} 上，关系是 A×A 的子集。把四个有序对当成四个开关。",
            (
                ("任意", "4", "16", "每个有序对都能单独决定是否放进关系，共 2×2×2×2 种。"),
                ("自反", "2", "4", "两个对角元必须都取 1，只剩两个非对角元可选。"),
                ("对称", "3", "8", "两条反向边要同时有或同时没有，对角元仍各自可选。"),
                ("自反且对称", "1", "2", "两个环固定，只剩是否把 a 和 b 双向连通。"),
            ),
        ),
        (
            "How many relations on {a,b}?",
            ("Condition on R", "Free choices", "Relations"),
            "A relation on A={a,b} is a subset of A×A. Think of the four ordered pairs as four switches.",
            (
                (
                    "Any",
                    "4",
                    "16",
                    "Each ordered pair has its own switch. There are 2×2×2×2 possibilities.",
                ),
                (
                    "Reflexive",
                    "2",
                    "4",
                    "Both diagonal entries must be 1. Only the two off-diagonal entries are free.",
                ),
                (
                    "Symmetric",
                    "3",
                    "8",
                    "The opposite arrows share a switch. The two loops remain independent.",
                ),
                (
                    "Both",
                    "1",
                    "2",
                    "The loops are fixed. The only choice is whether to join a and b in both directions.",
                ),
            ),
        ),
    ),
    "u02.t01.s3": (
        (
            "对称差留下哪些元素？",
            ("x 属于几个集合", "先算 A⊕B", "两种括号结果"),
            "对称差保留出现奇数次的元素。改变三项的分组不改变奇偶性。",
            (
                ("0 个", "不在", "都不含 x", "三个集合都不含 x，两种算法都无法加入 x。"),
                ("1 个，仅 A", "在", "都含 x", "只出现一次，先合并哪两个集合都不会抵消。"),
                (
                    "2 个，A 和 C",
                    "在",
                    "都不含 x",
                    "先算 A⊕B 得到 x，再与 C 中的 x 抵消。换种顺序也一样。",
                ),
                ("3 个", "不在", "都含 x", "先算的两项抵消，第三项又把 x 留下来。"),
            ),
        ),
        (
            "Which elements survive symmetric difference?",
            ("Sets with x", "x in A⊕B?", "Both groupings"),
            "Symmetric difference keeps elements that occur an odd number of times. Regrouping preserves that parity.",
            (
                ("None", "No", "Exclude x", "No set contains x. Neither order can introduce it."),
                (
                    "One, only A",
                    "Yes",
                    "Keep x",
                    "Only one set contains x, so there is nothing to cancel.",
                ),
                (
                    "Two, A and C",
                    "Yes",
                    "Exclude x",
                    "A⊕B includes x, which cancels against its occurrence in C. Reversing the grouping gives the same result.",
                ),
                (
                    "All three",
                    "No",
                    "Keep x",
                    "The first two occurrences cancel and the third survives.",
                ),
            ),
        ),
    ),
    "u02.t02.s1": (
        (
            "用箭头检验关系的四种性质",
            ("观察条件", "在 R 中看到", "结论"),
            "在 {1,2,3} 上取 R={(1,1),(2,2),(3,3),(1,2),(2,3)}。每个反例都要指出哪条边缺失或多出。",
            (
                (
                    "每点有环",
                    "对角线全为 1",
                    "自反",
                    "把三个顶点逐个检查，每个点都有指向自己的箭头。",
                ),
                (
                    "每边有反向边",
                    "有 1→2，缺 2→1",
                    "不对称",
                    "只需一条没有回程的边，就能否定对称性。",
                ),
                (
                    "异点不能双向",
                    "没有双向异点",
                    "反对称",
                    "自环不违反反对称性，检查时只看不同的两个点。",
                ),
                (
                    "两步能走一步",
                    "1→2→3，缺 1→3",
                    "不传递",
                    "从 1 经 2 到 3 可走通，却没有直接边。",
                ),
            ),
        ),
        (
            "Four tests on a directed relation",
            ("Test", "Observation in R", "Verdict"),
            "Let R={(1,1),(2,2),(3,3),(1,2),(2,3)} on {1,2,3}. To disprove a property, identify a specific missing or forbidden arrow.",
            (
                (
                    "Every vertex loops",
                    "All diagonal 1s",
                    "Reflexive",
                    "Each of the three vertices has an arrow to itself.",
                ),
                (
                    "Reverse every edge",
                    "1→2 but no 2→1",
                    "Not symmetric",
                    "One arrow without its reverse suffices to disprove symmetry.",
                ),
                (
                    "Distinct two-way pair",
                    "None",
                    "Antisymmetric",
                    "Loops are allowed. Check only pairs of distinct vertices.",
                ),
                (
                    "Shortcut required",
                    "1→2→3, no 1→3",
                    "Not transitive",
                    "A two-step walk from 1 to 3 has no direct shortcut.",
                ),
            ),
        ),
    ),
    "u02.t02.s2": (
        (
            "模 3 同余怎样把集合分组？",
            ("余数", "等价类", "代表元示例"),
            "把 {0,1,2,3,4,5} 按除以 3 的余数分组。三个互不相交的类合起来是全集，它们组成商集。",
            (
                ("0", "{0,3}", "0 或 3", "0 与 3 的差能被 3 整除，写 [0] 或 [3] 都指同一个类。"),
                ("1", "{1,4}", "1 或 4", "1 和 4 都只在这个类中。余数唯一保证类之间没有重叠。"),
                (
                    "2",
                    "{2,5}",
                    "2 或 5",
                    "同余满足自反、对称和传递。反过来，同在一个分组内也定义了等价关系。",
                ),
            ),
        ),
        (
            "Partition by remainders modulo 3",
            ("Remainder", "Equivalence class", "One representative"),
            "Group {0,1,2,3,4,5} by the remainder on division by 3. The quotient consists of three disjoint classes whose union is the original set.",
            (
                (
                    "0",
                    "{0,3}",
                    "0 or 3",
                    "The difference between 0 and 3 is divisible by 3. Both [0] and [3] name this class.",
                ),
                (
                    "1",
                    "{1,4}",
                    "1 or 4",
                    "Both elements occur only here. A unique remainder prevents overlap.",
                ),
                (
                    "2",
                    "{2,5}",
                    "2 or 5",
                    "Congruence is reflexive, symmetric and transitive. Conversely, membership in the same block defines an equivalence relation.",
                ),
            ),
        ),
    ),
    "u02.t02.s3": (
        (
            "同一个关系怎样补成三种闭包？",
            ("从原关系出发", "要补的边", "补完的边数"),
            "每行都从 R={1→2,2→3} 开始。闭包只增加满足指定性质所必需的边。",
            (
                ("自反闭包", "三个自环", "5", "分别补 1→1、2→2 和 3→3，已有的两条边保留。"),
                ("对称闭包", "2→1 和 3→2", "4", "为每条原有边补一条反向边，不需要增加自环。"),
                (
                    "传递闭包",
                    "1→3",
                    "3",
                    "Warshall 算法以 2 为中间点时发现 1 能到 3，填上这一格即可。",
                ),
            ),
        ),
        (
            "Three closures of the same relation",
            ("Start from R", "Add these arrows", "Final edge count"),
            "Begin each row with R={1→2,2→3} on {1,2,3}. A closure adds only the arrows required by its property.",
            (
                (
                    "Reflexive",
                    "Three loops",
                    "5",
                    "Add 1→1, 2→2 and 3→3. Keep both original arrows.",
                ),
                (
                    "Symmetric",
                    "2→1 and 3→2",
                    "4",
                    "Supply a reverse for each original arrow. No loops are required.",
                ),
                (
                    "Transitive",
                    "1→3",
                    "3",
                    "With 2 as the intermediate vertex, Warshall’s algorithm finds that 1 can reach 3. This is the sole missing entry.",
                ),
            ),
        ),
    ),
    "u02.t03.s1": (
        (
            "哈斯图为何省去 1 到 6 的边？",
            ("整除关系", "中间元素", "哈斯图"),
            "在 {1,2,3,6} 上按整除排序。下方元素整除上方元素，只画中间没有其他元素的覆盖边。",
            (
                ("1 到 2、3", "没有", "保留两边", "1 分别被 2 和 3 覆盖，画在最下方。"),
                ("2、3 到 6", "没有", "保留两边", "2 与 3 不可比，6 同时覆盖这两个点。"),
                (
                    "1 到 6",
                    "可经过 2 或 3",
                    "省去直连",
                    "已有向上的路径表示 1 整除 6，画直线会重复。",
                ),
                ("每个点到自身", "自反关系", "省去自环", "自反性由偏序的定义保证。"),
            ),
        ),
        (
            "Why omit the edge from 1 to 6?",
            ("Divisibility pair", "Intermediate", "Hasse diagram"),
            "Order {1,2,3,6} by divisibility. A lower element divides an upper one. Draw only pairs with no element strictly between them.",
            (
                (
                    "1 to 2 and 3",
                    "None",
                    "Draw both",
                    "Both 2 and 3 cover 1, which goes at the bottom.",
                ),
                (
                    "2 and 3 to 6",
                    "None",
                    "Draw both",
                    "The elements 2 and 3 are incomparable. Both are covered by 6.",
                ),
                (
                    "1 to 6",
                    "Via 2 or 3",
                    "Omit this edge",
                    "Upward paths already encode that 1 divides 6. A direct edge would be redundant.",
                ),
                (
                    "Each to itself",
                    "Reflexivity",
                    "Omit all loops",
                    "Reflexivity is part of the definition of a partial order.",
                ),
            ),
        ),
    ),
    "u02.t03.s2": (
        (
            "从两个元素映到几个位置？",
            ("定义域到陪域", "像的顺序示例", "函数性质"),
            "定义域是 {a,b}。两次独立选择给出 m×m 个函数，m 为陪域大小。交换输出通常得到另一个函数。",
            (
                ("2 到 1", "1，1", "仅满射", "唯一的输出被取到，但两个输入撞在同一点。"),
                ("2 到 2", "1，1", "都不是", "第 2 个输出没有被取到，同时发生了碰撞。"),
                (
                    "2 到 2",
                    "1，2",
                    "双射",
                    "每个输出都被恰好取到一次，交换 1、2 还得到另一个双射。",
                ),
                ("2 到 3", "1，2", "仅单射", "没有两个输入重合，但第 3 个输出没有原像。"),
            ),
        ),
        (
            "Where can two inputs go?",
            ("Domain to codomain", "Images of a,b", "Map property"),
            "On {a,b}, two independent choices give m×m functions when the codomain has size m. Swapping different outputs changes the function.",
            (
                (
                    "2 to 1",
                    "1, 1",
                    "Onto only",
                    "The only output is hit, but the two inputs collide.",
                ),
                (
                    "2 to 2",
                    "1, 1",
                    "Neither",
                    "The map misses 2 and sends both inputs to the same place.",
                ),
                (
                    "2 to 2",
                    "1, 2",
                    "Bijective",
                    "Every output is hit once. Exchanging 1 and 2 yields the other bijection.",
                ),
                (
                    "2 to 3",
                    "1, 2",
                    "One-to-one only",
                    "No two inputs collide, but the third element has no preimage.",
                ),
            ),
        ),
    ),
    "u02.t03.s3": (
        (
            "两个极大元能有最大元吗？",
            ("整除偏序的集合", "2、3 的下确界", "2、3 的上确界"),
            "最大元要在每个元素之上。极大元只要求没有更大的元素。格要求每一对元素都有上、下确界。",
            (
                (
                    "{1,2,3}",
                    "1",
                    "不存在",
                    "2 与 3 都是极大元，谁也不整除对方。没有最大元，因而这个例子不是格。",
                ),
                ("{2,3,6}", "不存在", "6", "2 与 3 都是极小元。1 不在集合内，不能充当下界。"),
                ("{1,2,3,6}", "1", "6", "每对元素的最大公因数和最小公倍数都在集合内，形成一个格。"),
            ),
        ),
        (
            "Can two maximal elements be greatest?",
            ("Divisibility set", "Meet of 2 and 3", "Join of 2 and 3"),
            "A greatest element is above all elements. A maximal element has none strictly above it. A lattice needs both bounds for every pair.",
            (
                (
                    "{1,2,3}",
                    "1",
                    "None",
                    "Both 2 and 3 are maximal. Neither divides the other. This pair has no common upper bound, so the set is not a lattice.",
                ),
                (
                    "{2,3,6}",
                    "None",
                    "6",
                    "Both 2 and 3 are minimal. The integer 1 is outside the set and cannot serve as a lower bound.",
                ),
                (
                    "{1,2,3,6}",
                    "1",
                    "6",
                    "The greatest common divisor and least common multiple of each pair belong to the set. It forms a lattice.",
                ),
            ),
        ),
    ),
}
