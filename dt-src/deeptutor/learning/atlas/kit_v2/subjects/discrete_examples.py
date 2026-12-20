"""Bilingual discrete cases, keyed by the sub-KC suffix in unit order."""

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
    "u03.t01.s1": (
        (
            "每添一条边会改变几个度？",
            ("从孤立点开始", "各点的度", "度数和"),
            "取四个顶点 a、b、c、d。每条无向边贡献两个端点，所以度数和是边数的两倍，奇度点必成偶数个。",
            (
                ("加入 ab", "1, 1, 0, 0", "2", "a 和 b 各多一个端点，出现两个奇度点。"),
                ("再加 bc", "1, 2, 1, 0", "4", "b 的度由奇变偶，c 由偶变奇，奇度点仍有两个。"),
                ("再加 ca", "2, 2, 2, 0", "6", "闭合三角形后各点的度都是偶数，孤立点 d 的度为 0。"),
                ("再加 bd", "2, 3, 2, 1", "8", "现在 b 和 d 是仅有的奇度点。四条边对应八个端点。"),
            ),
        ),
        (
            "What changes when you add an edge?",
            ("Add in order", "Degrees a,b,c,d", "Degree sum"),
            "Start with four isolated vertices. Each undirected edge contributes two ends, so the degree sum is twice the edge count. An even number of vertices have odd degree.",
            (
                (
                    "Add ab",
                    "1, 1, 0, 0",
                    "2",
                    "Both a and b gain an end. There are two odd-degree vertices.",
                ),
                (
                    "Then bc",
                    "1, 2, 1, 0",
                    "4",
                    "Vertex b becomes even and c becomes odd. The count of odd vertices stays at two.",
                ),
                (
                    "Then ca",
                    "2, 2, 2, 0",
                    "6",
                    "Closing the triangle leaves all degrees even, including degree zero at d.",
                ),
                (
                    "Then bd",
                    "2, 3, 2, 1",
                    "8",
                    "Now only b and d have odd degree. The four edges account for eight ends.",
                ),
            ),
        ),
    ),
    "u03.t01.s2": (
        (
            "怎样快速排除不可能的图？",
            ("候选数据", "先检查", "能否实现"),
            "有向边各贡献一次出度、一次入度。无向简单图须满足度数和为偶数，每点的度至多为顶点数减一。",
            (
                (
                    "有向，总出度 4",
                    "总入度 3",
                    "不能",
                    "把一条箭头记到出度总和时，也必须记到入度总和。",
                ),
                (
                    "四点完全图",
                    "4×3÷2 = 6",
                    "六条边",
                    "每点与另外三点相连。按端点数边时，每条无向边被数了两次。",
                ),
                (
                    "3, 3, 1, 1",
                    "两个点度为 3",
                    "不能",
                    "在四点简单图中，两个度为 3 的点都要连到其余两点，后两点的度至少是 2。",
                ),
                (
                    "2, 2, 1, 1",
                    "排成四点路径",
                    "能",
                    "把四点依次连成一条链，内部两点度为 2，端点度为 1。",
                ),
            ),
        ),
        (
            "Can these degree data describe a graph?",
            ("Proposed data", "Check first", "Possible?"),
            "Every directed arrow has one tail and one head. In a simple undirected graph the sum of degrees is even and no degree exceeds the number of other vertices.",
            (
                (
                    "Directed, 4 tails",
                    "3 heads",
                    "No",
                    "Each directed edge must be counted once at its tail and once at its head.",
                ),
                (
                    "Complete on 4",
                    "4×3÷2 = 6",
                    "Yes, six edges",
                    "Each vertex has three neighbors. Summing over endpoints counts every undirected edge twice.",
                ),
                (
                    "3, 3, 1, 1",
                    "Two full degrees",
                    "No",
                    "Each degree-three vertex must touch both other vertices, forcing their degrees to be at least two.",
                ),
                (
                    "2, 2, 1, 1",
                    "Path of four",
                    "Yes",
                    "In a path on four vertices, the two internal vertices have degree two and the ends have degree one.",
                ),
            ),
        ),
    ),
    "u03.t01.s3": (
        (
            "邻接矩阵平方在数什么？",
            ("路径 a—b—c", "两步走法", "矩阵平方的值"),
            "矩阵幂计算指定长度的游走，可以重复顶点或边。图同构要保留连边关系，度序列相同还不足以证明同构。",
            (
                (
                    "从 a 到 c",
                    "a→b→c",
                    "1",
                    "可能的中间点只有 b，所以 A² 在第 a 行第 c 列的值为 1。",
                ),
                ("从 a 回 a", "a→b→a", "1", "原路返回也要计入，这正是游走与简单路径的区别。"),
                (
                    "从 b 回 b",
                    "经 a 或经 c",
                    "2",
                    "中间点有两个，各贡献一次。无向简单图中 A² 的对角元就是顶点的度。",
                ),
                (
                    "从 a 到 b",
                    "没有两步走法",
                    "0",
                    "a 与 b 有直接边，却不能恰好走两步到达。比较同构时要比较相应长度的游走。",
                ),
            ),
        ),
        (
            "What does a squared adjacency matrix count?",
            ("Path a—b—c", "Two-step walks", "Entry of A²"),
            "Matrix powers count walks of a given length, allowing repeated vertices and edges. An isomorphism preserves adjacency. Equal degree lists alone cannot prove one.",
            (
                (
                    "a to c",
                    "a→b→c",
                    "1",
                    "Only b can serve as the intermediate vertex, so row a, column c of A² equals one.",
                ),
                (
                    "a to a",
                    "a→b→a",
                    "1",
                    "Returning along the same edge counts as a walk, even though it repeats a vertex.",
                ),
                (
                    "b to b",
                    "Via a or c",
                    "2",
                    "There are two intermediate vertices. In a simple undirected graph the diagonal of A² gives the degrees.",
                ),
                (
                    "a to b",
                    "No walk",
                    "0",
                    "There is a direct edge, but no walk of exactly two steps. Corresponding walk counts agree under relabeling.",
                ),
            ),
        ),
    ),
    "u03.t02.s1": (
        (
            "能否一笔走完所有边？",
            ("无向图", "非孤立部分", "欧拉走法"),
            "先查所有有边的顶点是否连通。连通时，零个奇度点可闭合，两个奇度点只可由一个走到另一个。",
            (
                ("三角形", "连通，0 个奇点", "闭合", "沿三条边走一圈，恰好回到起点。"),
                ("四点链", "连通，2 个奇点", "开放", "必须从一个端点出发，在另一个端点结束。"),
                (
                    "三叶星形",
                    "连通，4 个奇点",
                    "没有",
                    "中心度为 3，三片叶子的度各为 1，奇点太多。",
                ),
                (
                    "两个分离三角形",
                    "不连通，0 个奇点",
                    "没有",
                    "走完一个三角形之后，无法沿边进入另一个。",
                ),
            ),
        ),
        (
            "Can one trail use every edge?",
            ("Undirected graph", "Nonisolated part", "Euler trail"),
            "First check connectivity among vertices incident to an edge. With connectivity, zero odd degrees allow a circuit and two force the endpoints of an open trail.",
            (
                (
                    "Triangle",
                    "Connected, 0 odd",
                    "Circuit",
                    "Walk around the three edges to return to the starting point.",
                ),
                (
                    "Four-vertex path",
                    "Connected, 2 odd",
                    "Open trail",
                    "The two end vertices must be the start and finish.",
                ),
                (
                    "Three-leaf star",
                    "Connected, 4 odd",
                    "None",
                    "The center has degree three. Each leaf has degree one. A single trail cannot supply all four endpoints.",
                ),
                (
                    "Two disjoint cycles",
                    "Disconnected, 0 odd",
                    "None",
                    "Finishing one cycle leaves no edge by which to reach the other.",
                ),
            ),
        ),
    ),
    "u03.t02.s2": (
        (
            "平面图要把外面也算作一个面吗？",
            ("连通平面画法", "顶点 V 与边 E", "面数 F"),
            "外面也是一个面。对连通平面图，V−E+F=2。简单连通平面图有至少三点时，还满足 E≤3V−6。",
            (
                ("四点树", "V=4，E=3", "1", "没有闭合回路，整张纸剩下一个连通区域。"),
                ("四边形", "V=4，E=4", "2", "补一条边闭合后，分出了内部和外部。"),
                ("再画一条对角线", "V=4，E=5", "3", "新边把内部大面分成两个小面，加上外面共三个。"),
                (
                    "另一条画在外面",
                    "V=4，E=6",
                    "4",
                    "把另一对顶点沿外侧连接可避免交叉。得到四点完全图，恰好达到边数上界。",
                ),
            ),
        ),
        (
            "Does the outside count as a face?",
            ("Connected drawing", "Vertices and edges", "Faces"),
            "The outside is a face. In a connected plane graph V−E+F=2. A simple connected planar graph with at least three vertices satisfies E≤3V−6.",
            (
                (
                    "Tree on four",
                    "V=4, E=3",
                    "1",
                    "With no cycle, the drawing leaves one connected region.",
                ),
                (
                    "Quadrilateral",
                    "V=4, E=4",
                    "2",
                    "Closing a cycle separates an inside from an outside.",
                ),
                (
                    "Add one diagonal",
                    "V=4, E=5",
                    "3",
                    "The new edge divides the inside into two faces. Together with the outside that makes three.",
                ),
                (
                    "Other edge outside",
                    "V=4, E=6",
                    "4",
                    "Route the remaining edge outside to avoid a crossing. The complete graph on four vertices attains the edge bound.",
                ),
            ),
        ),
    ),
    "u03.t02.s3": (
        (
            "经过每个顶点一次能否回到起点？",
            ("候选图", "检验线索", "哈密顿回路"),
            "对 n≥3 的简单图，最小度≥n/2 是 Dirac 充分条件。每对不相邻点的度数和≥n 是 Ore 充分条件。它们都不能用来否定。",
            (
                (
                    "六点环",
                    "最小度 2 小于 3",
                    "有",
                    "沿环走就是回路。达不到充分条件时，还要继续判断。",
                ),
                (
                    "五点完全图",
                    "最小度 4",
                    "有",
                    "满足 Dirac 条件。它本身又是非平面图，可见这两个性质可以同时成立。",
                ),
                (
                    "完全二部图 K₃,₃",
                    "同侧度数和 6",
                    "有",
                    "满足 Ore 条件。它与五点完全图是库拉托夫斯基判据中的两个基本禁图，含其细分图的图非平面。",
                ),
                (
                    "两三角形共一点",
                    "删共点成两块",
                    "无",
                    "若存在这样的回路，删去任一点后还会留下一条连通全部剩余顶点的路径。",
                ),
            ),
        ),
        (
            "Can a cycle visit every vertex once?",
            ("Graph", "Test", "Hamiltonian cycle"),
            "For a simple graph on n≥3 vertices, Dirac requires minimum degree at least n/2. Ore requires every nonadjacent pair to have degree sum at least n. Each condition suffices.",
            (
                (
                    "Cycle on six",
                    "Min degree 2 < 3",
                    "Yes",
                    "Follow the cycle itself. Missing a sufficient condition leaves the question open.",
                ),
                (
                    "Complete on five",
                    "Min degree 4",
                    "Yes",
                    "Dirac applies. This graph is also nonplanar, so the two properties can coexist.",
                ),
                (
                    "K₃,₃",
                    "Same-side sum 6",
                    "Yes",
                    "Ore applies. K₃,₃ and K₅ are the two graphs in Kuratowski’s criterion. A graph containing a subdivision of either is nonplanar.",
                ),
                (
                    "Two triangles meet",
                    "Cut vertex",
                    "No",
                    "Deleting any vertex of a Hamiltonian cycle leaves a path through all other vertices. The shared vertex violates that condition.",
                ),
            ),
        ),
    ),
    "u03.t03.s1": (
        (
            "七个点的森林有几条边？",
            ("连通分量数 k", "每块的点数", "总边数"),
            "一个有 n 个顶点的树有 n−1 条边。对森林的 k 棵树分开相加，每一块都减 1，共得到 n−k。",
            (
                ("1", "7", "6", "连通又无环，这七个点构成一棵树。"),
                ("2", "4 和 3", "5", "第一棵树有 3 条边，第二棵有 2 条。"),
                ("3", "4、2、1", "4", "孤立点也算一棵树，贡献 0 条边。"),
                ("7", "全是孤立点", "0", "没有边时每个点单独构成一个连通分量。"),
            ),
        ),
        (
            "How many edges can a forest on seven vertices have?",
            ("Components k", "Sizes", "Total edges"),
            "Each tree with n vertices has n−1 edges. Summing over the k trees in a forest subtracts one per component, leaving n−k edges.",
            (
                ("1", "7", "6", "Connected and acyclic, the seven vertices form one tree."),
                (
                    "2",
                    "4 and 3",
                    "5",
                    "The first tree contributes three edges and the second contributes two.",
                ),
                (
                    "3",
                    "4, 2, 1",
                    "4",
                    "The isolated vertex is a one-vertex tree contributing zero edges.",
                ),
                (
                    "7",
                    "All singletons",
                    "0",
                    "With no edges, each vertex forms its own connected component.",
                ),
            ),
        ),
    ),
    "u03.t03.s2": (
        (
            "怎样给常用符号分配短编码？",
            ("当前权重", "合并最小两项", "累计合并代价"),
            "权重为 2、3、6、9。每次合并都让对应的叶子多走一层，合并代价之和就是带权路径长度。",
            (
                ("2, 3, 6, 9", "2+3=5", "5", "先把最轻的两个叶子变成同一子树。"),
                ("5, 6, 9", "5+6=11", "16", "权重 2 和 3 的叶子又深了一层，6 的叶子也加入。"),
                (
                    "9, 11",
                    "9+11=20",
                    "36",
                    "依权重 9、6、2、3 可赋码 0、10、110、111。没有一个码是另一个的前缀，代价为 9+12+6+9=36。",
                ),
            ),
        ),
        (
            "Which symbols get shorter codes?",
            ("Current weights", "Merge smallest", "Cumulative cost"),
            "Start with weights 2, 3, 6 and 9. Every merge puts its leaves one level deeper. The sum of the merge costs is the weighted path length.",
            (
                (
                    "2, 3, 6, 9",
                    "2+3=5",
                    "5",
                    "Combine the two lightest leaves into a single subtree.",
                ),
                (
                    "5, 6, 9",
                    "5+6=11",
                    "16",
                    "The leaves of weights 2 and 3 gain another level and join the leaf of weight 6.",
                ),
                (
                    "9, 11",
                    "9+11=20",
                    "36",
                    "Assign 0, 10, 110, 111 to weights 9, 6, 2, 3. No code is a prefix of another. The cost is 9+12+6+9=36.",
                ),
            ),
        ),
    ),
    "u03.t03.s3": (
        (
            "最轻的边一定要选吗？",
            ("按权重检查边", "加入后的情况", "生成树代价"),
            "四点图只有 AB、BC、AC、CD 四条边，权重依次为 1、2、3、4。Kruskal 只接纳连接不同分量的边。Prim 则从已连点集选最轻的跨割边。",
            (
                ("AB，权重 1", "连接 A、B", "1", "两个点原本分开，选入这条边。"),
                (
                    "BC，权重 2",
                    "接入 C",
                    "3",
                    "从 A 开始做 Prim，此时也会选 BC，跨割的另一条 AC 较重。",
                ),
                (
                    "AC，权重 3",
                    "形成环，跳过",
                    "3",
                    "A 和 C 已由 A—B—C 连通，加入这条边会构成一个环。",
                ),
                (
                    "CD，权重 4",
                    "接入 D，完成",
                    "7",
                    "得到链 A—B—C—D。度数和是 6，内部两点各占 2，剩下两个度为 1 的叶子。",
                ),
            ),
        ),
        (
            "Do we always take the next lightest edge?",
            ("Edge in order", "Effect", "Tree cost so far"),
            "The only edges are AB, BC, AC and CD with weights 1, 2, 3 and 4. Kruskal joins different components. Prim adds a lightest edge crossing from the growing tree to an outside vertex.",
            (
                (
                    "AB, weight 1",
                    "Join A and B",
                    "1",
                    "The two vertices are separate, so accept the edge.",
                ),
                (
                    "BC, weight 2",
                    "Bring in C",
                    "3",
                    "Prim starting at A also chooses BC here. The alternative crossing edge AC is heavier.",
                ),
                (
                    "AC, weight 3",
                    "Cycle, skip",
                    "3",
                    "The path A—B—C already connects A and C. Adding AC would create a cycle.",
                ),
                (
                    "CD, weight 4",
                    "Add D, done",
                    "7",
                    "The result is the path A—B—C—D. Its degrees sum to six. Two internal vertices contribute four, leaving two leaves.",
                ),
            ),
        ),
    ),
    "u04.t01.s1": (
        (
            "四本书怎么选？",
            ("任务", "计算", "结果"),
            "先分清两个问题。做完一件事需要几步？把选出的两个对象交换位置，是否算新结果？",
            (
                (
                    "四本书中选一本",
                    "2+2",
                    "4",
                    "这里指从两本小说和两本诗集共四本中选一本。两类互斥，把种数相加。",
                ),
                ("每类各一本", "2×2", "4", "选了小说还要选诗集，每个第一步选择都有两种延续。"),
                (
                    "选两本排先后",
                    "4×3",
                    "12",
                    "第一本有四选，第二本有三选。同一对书可以排成两种顺序。",
                ),
                ("任选两本带走", "4×3÷2", "6", "同一对书放入书包的顺序不重要，除以重复计算的 2。"),
            ),
        ),
        (
            "How can we choose from four books?",
            ("Task", "Calculation", "Count"),
            "First identify the required stages. Then ask whether reversing the two chosen books creates a different outcome.",
            (
                (
                    "One of either kind",
                    "2+2",
                    "4",
                    "Choose one book from two novels and two poetry books. The disjoint categories add.",
                ),
                (
                    "One of each",
                    "2×2",
                    "4",
                    "Every choice of a novel is followed by two choices of a poetry book.",
                ),
                (
                    "Two in order",
                    "4×3",
                    "12",
                    "There are four first choices and three second choices. Each pair occurs in two orders.",
                ),
                (
                    "Take any two",
                    "4×3÷2",
                    "6",
                    "Order in a bag makes no difference, so divide by the two orders counted for each pair.",
                ),
            ),
        ),
    ),
    "u04.t01.s2": (
        (
            "五颗糖分给三个孩子",
            ("每人限制", "可自由分的糖", "分法数"),
            "糖相同，三个孩子不同。两块隔板把糖分成三段，相邻的隔板代表中间那段没有糖。",
            (
                (
                    "都能分到零颗",
                    "5",
                    "C(7,2)=21",
                    "把五颗糖与两块隔板排成七个位置，任选两个放隔板。",
                ),
                ("每人至少一颗", "2", "C(4,2)=6", "先给每人一颗，再把剩下两颗任意分配。"),
                (
                    "第一人至少三颗",
                    "2",
                    "C(4,2)=6",
                    "第一人预留三颗，其余两人没有下限。剩下的问题与上一行相同。",
                ),
                ("每人至少两颗", "不够分", "0", "先满足最低数量就需要六颗，所以不能直接套组合数。"),
            ),
        ),
        (
            "Five identical sweets for three children",
            ("Minimums", "Sweets left", "Distributions"),
            "The sweets are identical and the children distinct. Two dividers separate three shares. Adjacent dividers represent an empty middle share.",
            (
                (
                    "Zero allowed",
                    "5",
                    "C(7,2)=21",
                    "Five sweets and two dividers occupy seven positions. Choose two positions for the dividers.",
                ),
                (
                    "At least one each",
                    "2",
                    "C(4,2)=6",
                    "Give each child one sweet first. Distribute the remaining two without restrictions.",
                ),
                (
                    "First gets ≥3",
                    "2",
                    "C(4,2)=6",
                    "Reserve three for the first child. The remaining two give exactly the same counting problem as the previous row.",
                ),
                (
                    "At least two each",
                    "Short by one",
                    "0",
                    "The minimum allocation alone would need six sweets, so no distribution is possible.",
                ),
            ),
        ),
    ),
    "u04.t01.s3": (
        (
            "AABBC 有多少种排法？",
            ("按最后一个字母分", "前四位的排法", "种数"),
            "相同字母交换不产生新排列。三行相加得 30，与 5!÷(2!×2!) 一致。按是否包含某个指定对象分类，同样能得到帕斯卡恒等式。",
            (
                ("最后是 A", "ABBC", "4!÷2!=12", "这里只剩下两个相同的 B，要除以 2!。"),
                ("最后是 B", "AABC", "4!÷2!=12", "交换两个 A 不产生新排法，另外两个字母不同。"),
                (
                    "最后是 C",
                    "AABB",
                    "4!÷(2!×2!)=6",
                    "在四个位置中选两个放 A。若第一位为 A 有 3 种，否则也有 3 种，即 C(4,2)=C(3,1)+C(3,2)。",
                ),
            ),
        ),
        (
            "How many arrangements of AABBC?",
            ("Last letter", "First four places", "Count"),
            "Swapping identical letters does not change an arrangement. The three counts sum to 30, equal to 5!÷(2!×2!). Splitting by inclusion of a chosen item gives Pascal’s identity.",
            (
                (
                    "Ends in A",
                    "ABBC",
                    "4!÷2!=12",
                    "Only B repeats in the remaining letters, so divide by 2!.",
                ),
                (
                    "Ends in B",
                    "AABC",
                    "4!÷2!=12",
                    "Swapping the two copies of A changes nothing. The other two letters are distinct.",
                ),
                (
                    "Ends in C",
                    "AABB",
                    "4!÷(2!×2!)=6",
                    "Choose two of four positions for A. Including or excluding the first position gives C(4,2)=C(3,1)+C(3,2).",
                ),
            ),
        ),
    ),
    "u04.t02.s1": (
        (
            "1 到 30 中，有几个数能被 2、3 或 5 整除？",
            ("容斥步骤", "这一步的数量", "累计数"),
            "一个数若同时属于三个集合，就会经历计入 3 次、减掉 3 次、再补回 1 次，最后只算一次。",
            (
                (
                    "先加三个集合",
                    "15+10+6",
                    "31",
                    "30 既是 2 的倍数，也是 3 和 5 的倍数，现在被数了三次。",
                ),
                (
                    "减去两两交集",
                    "−5−3−2",
                    "21",
                    "分别数 6、10、15 的倍数。此时 30 恰好被全部扣除。",
                ),
                ("加回三重交集", "+1", "22", "三者的最小公倍数是 30，在范围内只有它自己。"),
            ),
        ),
        (
            "How many numbers from 1 to 30 are divisible by 2, 3 or 5?",
            ("Inclusion–exclusion", "Change", "Running count"),
            "A number in all three sets is counted three times, removed three times and restored once, so it contributes exactly one.",
            (
                (
                    "Add single sets",
                    "15+10+6",
                    "31",
                    "The number 30 is a multiple of all three divisors and has been counted three times.",
                ),
                (
                    "Remove pair overlaps",
                    "−5−3−2",
                    "21",
                    "Subtract the multiples of 6, 10 and 15. This removes every copy of 30.",
                ),
                (
                    "Add triple overlap",
                    "+1",
                    "22",
                    "The least common multiple is 30. The only positive multiple in the range is 30 itself.",
                ),
            ),
        ),
    ),
    "u04.t02.s2": (
        (
            "三个抽屉中至少有一个装了多少颗球？",
            ("总球数 N", "最均匀的摆法", "必能保证的下界"),
            "若每个抽屉都至多装 m 颗，一共至多 3m 颗。最均匀的摆法同时说明，这个保证不能再提高。",
            (
                ("6", "2, 2, 2", "2", "如果每个抽屉只装一颗，最多放三颗。均分说明无法保证有三颗。"),
                ("7", "3, 2, 2", "3", "每个抽屉放两颗之后还多一颗，必有一个抽屉达到三颗。"),
                ("9", "3, 3, 3", "3", "正好整除时，平均值就是最好的保证。"),
                (
                    "10",
                    "4, 3, 3",
                    "4",
                    "10÷3 向上取整是 4。要保证至少一个抽屉达到四颗，十颗刚好够。",
                ),
            ),
        ),
        (
            "How full must the fullest of three drawers be?",
            ("Total balls", "Balanced example", "Guaranteed at least"),
            "With at most m balls per drawer, the total cannot exceed 3m. A balanced placement shows the strongest possible guarantee.",
            (
                (
                    "6",
                    "2, 2, 2",
                    "2",
                    "One per drawer would fit only three balls. The balanced example shows that three in one drawer cannot be guaranteed.",
                ),
                (
                    "7",
                    "3, 2, 2",
                    "3",
                    "Two in each leaves one ball over. Some drawer must contain at least three.",
                ),
                (
                    "9",
                    "3, 3, 3",
                    "3",
                    "With exact division, the average is the strongest guaranteed lower bound.",
                ),
                (
                    "10",
                    "4, 3, 3",
                    "4",
                    "Rounding 10÷3 upward gives four. Ten is the minimum total that forces a drawer of four.",
                ),
            ),
        ),
    ),
    "u04.t02.s3": (
        (
            "信封全装错有几种可能？",
            ("信件数", "递推计算", "错排数"),
            "先选第 1 封信误入的信封 j。若信 j 与它互换，余下 n−2 封错排，否则把两者连成一步，归约为 n−1 封错排。",
            (
                (
                    "1",
                    "无处放错",
                    "0",
                    "只有一个信封，唯一的信必然放对。约定没有信时有一种空排法。",
                ),
                ("2", "1×(0+1)", "1", "只能把两封信互换。"),
                ("3", "2×(1+0)", "2", "第 1 封信有两个错误位置，剩下的去向随之确定。"),
                ("4", "3×(2+1)", "9", "用容斥复核，24−24+12−4+1=9。"),
            ),
        ),
        (
            "How many ways can every letter miss its envelope?",
            ("Letters", "Recurrence", "Derangements"),
            "Choose envelope j for letter 1. A swap with letter j leaves n−2 letters. Otherwise contracting the link leaves a derangement of n−1 items.",
            (
                (
                    "1",
                    "No wrong envelope",
                    "0",
                    "The only letter must be placed correctly. For the recurrence, the empty arrangement counts as one.",
                ),
                ("2", "1×(0+1)", "1", "The only option is to swap the two letters."),
                (
                    "3",
                    "2×(1+0)",
                    "2",
                    "There are two wrong destinations for the first letter. Each determines the rest.",
                ),
                ("4", "3×(2+1)", "9", "Inclusion–exclusion confirms the count, 24−24+12−4+1=9."),
            ),
        ),
    ),
    "u04.t03.s1": (
        (
            "两个不同特征根如何组合？",
            ("代入位置", "得到的方程", "得到什么"),
            "取 a₀=2，a₁=5，aₙ=5aₙ₋₁−6aₙ₋₂。先找根，再用两个初值分别约束两个待定系数。",
            (
                ("求根", "r²−5r+6=0", "2 和 3", "特征多项式分解为 (r−2)(r−3)。通解是 A·2ⁿ+B·3ⁿ。"),
                ("取 n=0", "A+B=2", "B=2−A", "两个零次幂都等于 1，这一步只得到系数的和。"),
                ("取 n=1", "2A+3B=5", "A=B=1", "代入 B=2−A 后，2A+6−3A=5，所以 A=1，B=1。"),
                ("核对 n=2", "4+9=13", "递推也得 13", "由初值直接算，5×5−6×2=13，与通项相符。"),
            ),
        ),
        (
            "How do two distinct roots combine?",
            ("Substitute", "Equation", "Result"),
            "Take a₀=2, a₁=5 and aₙ=5aₙ₋₁−6aₙ₋₂. Find the roots first, then use both initial values to determine the coefficients.",
            (
                (
                    "Find the roots",
                    "r²−5r+6=0",
                    "2 and 3",
                    "The characteristic polynomial factors as (r−2)(r−3). Write the solution as A·2ⁿ+B·3ⁿ.",
                ),
                (
                    "Set n=0",
                    "A+B=2",
                    "B=2−A",
                    "Both zeroth powers equal one, so this determines only the sum of the coefficients.",
                ),
                (
                    "Set n=1",
                    "2A+3B=5",
                    "A=B=1",
                    "Substituting B=2−A gives 2A+6−3A=5, hence A=1 and B=1.",
                ),
                (
                    "Check n=2",
                    "4+9=13",
                    "Recursion gives 13",
                    "From the data, 5×5−6×2=13, agreeing with the formula.",
                ),
            ),
        ),
    ),
    "u04.t03.s2": (
        (
            "重根时为什么要再乘 n？",
            ("观察步骤", "等式", "结论"),
            "取 a₀=1，a₁=6，aₙ=4aₙ₋₁−4aₙ₋₂。把同一个指数项写两遍仍然只有一个自由系数。",
            (
                (
                    "特征方程",
                    "(r−2)²=0",
                    "重根 2",
                    "第二个独立的解取 n·2ⁿ，因此通项写成 (A+Bn)·2ⁿ。",
                ),
                ("取 n=0", "A=1", "常数项确定", "n=0 时第二项消失，初值直接给出 A。"),
                ("取 n=1", "2(1+B)=6", "B=2", "若只有 A·2ⁿ，这里只能得到 2，无法满足初值 6。"),
                ("核对 n=2", "(1+4)×4=20", "递推也得 20", "由递推得到 4×6−4×1=20。"),
            ),
        ),
        (
            "Why does a repeated root need the factor n?",
            ("Step", "Equation", "Conclusion"),
            "Take a₀=1, a₁=6 and aₙ=4aₙ₋₁−4aₙ₋₂. Writing the same exponential twice still leaves only one independent coefficient.",
            (
                (
                    "Characteristic eq.",
                    "(r−2)²=0",
                    "Double root 2",
                    "The second independent solution is n·2ⁿ. Write aₙ=(A+Bn)·2ⁿ.",
                ),
                (
                    "Set n=0",
                    "A=1",
                    "Constant fixed",
                    "The term containing n vanishes here, so the initial value gives A directly.",
                ),
                (
                    "Set n=1",
                    "2(1+B)=6",
                    "B=2",
                    "Using A·2ⁿ alone would give 2 here, missing the required value 6.",
                ),
                (
                    "Check n=2",
                    "(1+4)×4=20",
                    "Recursion gives 20",
                    "The recurrence gives 4×6−4×1=20.",
                ),
            ),
        ),
    ),
    "u04.t03.s3": (
        (
            "母函数里哪个系数是答案？",
            ("两类物品共取 3 件", "相应项", "贡献"),
            "甲只能取 0、1、2 件，乙可取任意非负件数。把 (1+x+x²) 与 1/(1−x) 相乘，看 x³ 的系数。",
            (
                ("甲 0 件，乙 3 件", "1×x³", "1", "甲取零件对应常数项，乙贡献全部次数。"),
                ("甲 1 件，乙 2 件", "x×x²", "1", "相乘时指数相加，1+2=3。"),
                ("甲 2 件，乙 1 件", "x²×x", "1", "甲已经达到上限，不能再取第 3 件。"),
                (
                    "三项相加",
                    "x³ 的系数",
                    "3 种",
                    "更一般地，取 n 件的系数是 min(n,2)+1。展开式从常数项开始为 1、2、3、3、3……",
                ),
            ),
        ),
        (
            "Which coefficient counts selections?",
            ("Three items total", "Product term", "Contribution"),
            "Take 0, 1 or 2 items of type A and any nonnegative number of type B. Multiply (1+x+x²) by 1/(1−x) and read the coefficient of x³.",
            (
                (
                    "0 of A, 3 of B",
                    "1×x³",
                    "1",
                    "Choosing zero of A selects the constant term. B supplies the entire exponent.",
                ),
                ("1 of A, 2 of B", "x×x²", "1", "Exponents add when multiplying, and 1+2=3."),
                (
                    "2 of A, 1 of B",
                    "x²×x",
                    "1",
                    "A has reached its upper limit. Selecting a third item of type A is impossible.",
                ),
                (
                    "Sum the terms",
                    "Coefficient of x³",
                    "3 ways",
                    "For n total items the coefficient is min(n,2)+1. Starting at degree zero, the coefficients are 1, 2, 3, 3, 3 and so on.",
                ),
            ),
        ),
    ),
}
