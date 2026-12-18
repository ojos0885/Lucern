"""University Discrete Mathematics (`u_discrete`) deterministic parameterized KC templates.

Covers all 20 placement anchors across propositional/predicate logic, sets/relations/
posets/functions, graph theory & trees, and combinatorics/recurrences.
"""

from __future__ import annotations

from collections.abc import Sequence
import math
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


def _ud_u01_t01_s1(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        return _q(
            (
                "设命题 $p$ 为假（$0$），命题 $q$ 为假（$0$），则蕴含式 $(p \\to q) \\land (q \\to \\neg p)$ 的真值为：",
                "If propositions $p = F$ and $q = F$, what is the truth value of $(p \\to q) \\land (q \\to \\neg p)$?",
            ),
            [
                ("真（$1$）", "True ($1$)"),
                ("假（$0$）", "False ($0$)"),
                ("无法确定，取决于具体语义", "Undetermined without semantics"),
                ("与 $p \\land q$ 真值相同", "Same truth value as $p \\land q$"),
            ],
            (
                "蕴含式前件为假时恒为真：$p\\to q$ 前件 $p=0$ 故为真；$q\\to \\neg p$ 前件 $q=0$ 故也为真；两者合取为真。",
                "An implication with a false antecedent is always true: both $p\\to q$ and $q\\to\\neg p$ evaluate to True, so their conjunction is True.",
            ),
            ("converse_confusion", "domain_boundary_omitted", "sign_inversion"),
            ("检查每个蕴含式的前件真值。", "前件为假时蕴含恒为真（善意推定）。"),
        )
    return _q(
        (
            "对于蕴含命题 $p \\to q$，在以下哪一种真值指派下其结果为**假（$0$）**？",
            "Under which truth assignment is the implication $p \\to q$ **False ($0$)**?",
        ),
        [
            ("$p = 1,\\; q = 0$", "$p = T,\\; q = F$"),
            ("$p = 0,\\; q = 1$", "$p = F,\\; q = T$"),
            ("$p = 0,\\; q = 0$", "$p = F,\\; q = F$"),
            ("$p = 1,\\; q = 1$", "$p = T,\\; q = T$"),
        ],
        (
            "蕴含联结词 $p \\to q$ 等值于 $\\neg p \\lor q$，仅在前件为真、后件为假（$p=1, q=0$）时为假。",
            "By definition $p \\to q \\equiv \\neg p \\lor q$, which is False solely when $p = T$ and $q = F$.",
        ),
        ("converse_confusion", "domain_boundary_omitted", "sign_inversion"),
        ("将 $p\\to q$ 改写为 $\\neg p \\lor q$。", "仅当 $\\neg p=0$ 且 $q=0$ 时为假。"),
    )


def _ud_u01_t01_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        return _q(
            (
                "利用等值演算化简命题公式 $\\neg(p \\to q)$，其逻辑等价式为：",
                "Using logical equivalences, which formula is logically equivalent to $\\neg(p \\to q)$?",
            ),
            [
                "$p \\land \\neg q$",
                "$\\neg p \\land q$",
                "$\\neg p \\to \\neg q$",
                "$q \\to p$",
            ],
            (
                "由蕴含等值式 $p\\to q \\equiv \\neg p \\lor q$，再应用德摩根律得 $\\neg(\\neg p \\lor q) \\equiv p \\land \\neg q$。",
                "Rewrite $p\\to q \\equiv \\neg p \\lor q$ and apply De Morgan's law to obtain $p \\land \\neg q$.",
            ),
            ("sign_inversion", "converse_confusion", "formula_misapplied"),
            ("先消去蕴含：$p\\to q \\equiv \\neg p \\lor q$。", "再对析取式施加德摩根律。"),
        )
    return _q(
        (
            "与蕴含命题 $p \\to q$ 逻辑等价（具有完全相同真值表）的命题是：",
            "Which proposition is logically equivalent to the implication $p \\to q$?",
        ),
        [
            ("逆否命题 $\\neg q \\to \\neg p$", "Contrapositive $\\neg q \\to \\neg p$"),
            ("逆命题 $q \\to p$", "Converse $q \\to p$"),
            ("否命题 $\\neg p \\to \\neg q$", "Inverse $\\neg p \\to \\neg q$"),
            ("合取式 $p \\land q$", "Conjunction $p \\land q$"),
        ],
        (
            "原命题与逆否命题恒等值：$\\neg q \\to \\neg p \\equiv q \\lor \\neg p \\equiv p \\to q$；逆命题与否命题互为逆否但不等价于原命题。",
            "An implication is logically equivalent to its contrapositive $\\neg q \\to \\neg p$, not its converse or inverse.",
        ),
        ("converse_confusion", "sign_inversion", "formula_misapplied"),
        ("检验 $p=0, q=1$ 时原命题为真而逆命题 $q\\to p$ 为假。",),
    )


def _ud_u01_t02_s1(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    k = rng.choice([2, 3, 5])
    n_vars = 3
    total = 2 ** n_vars
    cnf_count = total - k
    return _q(
        (
            f"设含 ${n_vars}$ 个命题变元的公式 $A$ 的主析取范式恰好包含 ${k}$ 个极小项，则其主合取范式包含多少个极大项？",
            f"A propositional formula $A$ on ${n_vars}$ variables has exactly ${k}$ minterms in its principal DNF. How many maxterms appear in its principal CNF?",
        ),
        [
            f"${cnf_count}$",
            f"${k}$",
            f"${total}$",
            f"${total - 1}$",
        ],
        (
            f"${n_vars}$ 个变元共有 $2^{{{n_vars}}} = {total}$ 个真值指派。主析取范式对应成真赋值（${k}$ 个），主合取范式对应互补的成假赋值，共 ${total} - {k} = {cnf_count}$ 个极大项。",
            f"With ${n_vars}$ variables there are $2^{{{n_vars}}} = {total}$ assignments; maxterms correspond to the complement of the ${k}$ minterms, giving ${total} - {k} = {cnf_count}$.",
        ),
        ("sign_inversion", "formula_misapplied", "domain_boundary_omitted"),
        (f"总赋值数为 $2^{n_vars} = {total}$。", "主析取范式极小项下标与主合取范式极大项下标互补。"),
    )


def _ud_u01_t03_s1(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        return _q(
            (
                "将命题“并非所有学生都选修了离散数学”进行一阶谓词量词否定等值变换（$S(x)$ 表示 $x$ 是学生，$D(x)$ 表示 $x$ 选修了离散数学），等价结果为：",
                "Negate 'Every student took discrete math': $\\neg(\\forall x\\,(S(x) \\to D(x)))$. Which formula is logically equivalent?",
            ),
            [
                "$\\exists x\\,(S(x) \\land \\neg D(x))$",
                "$\\exists x\\,(S(x) \\to \\neg D(x))$",
                "$\\forall x\\,(S(x) \\land \\neg D(x))$",
                "$\\exists x\\,(\\neg S(x) \\land \\neg D(x))$",
            ],
            (
                "先由量词否定律得 $\\exists x\\,\\neg(S(x)\\to D(x))$，再利用 $\\neg(A\\to B)\\equiv A\\land\\neg B$ 得 $\\exists x\\,(S(x)\\land\\neg D(x))$。",
                "Push negation through $\\forall$ to $\\exists$, then negate the implication: $\\neg(S(x)\\to D(x)) \\equiv S(x) \\land \\neg D(x)$.",
            ),
            ("converse_confusion", "sign_inversion", "domain_boundary_omitted"),
            ("量词否定变号：$\\neg\\forall \\equiv \\exists\\neg$。", "蕴含的否定是“前件真且后件假”。"),
        )
    return _q(
        (
            "关于一阶谓词逻辑中的量词否定等值式，以下恒成立的是：",
            "Which quantifier negation equivalence holds universally in first-order predicate logic?",
        ),
        [
            "$\\neg(\\forall x\\, P(x)) \\equiv \\exists x\\, \\neg P(x)$",
            "$\\neg(\\forall x\\, P(x)) \\equiv \\forall x\\, \\neg P(x)$",
            "$\\neg(\\exists x\\, P(x)) \\equiv \\exists x\\, \\neg P(x)$",
            "$\\forall x\\,(P(x) \\lor Q(x)) \\equiv (\\forall x\\, P(x)) \\lor (\\forall x\\, Q(x))$",
        ],
        (
            "否定词穿越量词时全称与存在互换：$\\neg(\\forall x\\, P(x)) \\equiv \\exists x\\, \\neg P(x)$；全称量词对析取不满足分配律。",
            "Negation flips $\\forall$ to $\\exists$ (and vice versa); $\\forall$ does not distribute over disjunction.",
        ),
        ("converse_confusion", "domain_boundary_omitted", "sign_inversion"),
        ("“不是所有都满足”等价于“至少存在一个不满足”。",),
    )


def _ud_u02_t01_s1(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    n = rng.choice([3, 4, 5])
    ans = 2 ** n
    if unseen:
        return _q(
            (
                "设集合 $A = \\{\\emptyset, \\{\\emptyset\\}\\}$，则其幂集 $\\mathcal{P}(A)$ 的基数 $|\\mathcal{P}(A)|$ 等于：",
                "Let $A = \\{\\emptyset, \\{\\emptyset\\}\\}$. What is the cardinality $|\\mathcal{P}(A)|$ of its power set?",
            ),
            [
                "$4$",
                "$2$",
                "$1$",
                "$3$",
            ],
            (
                "集合 $A$ 包含两个不同元素 $\\emptyset$ 和 $\\{\\emptyset\\}$，故 $|A|=2$，幂集基数 $|\\mathcal{P}(A)| = 2^2 = 4$。",
                "$A$ has two distinct elements ($\\emptyset$ and $\\{\\emptyset\\}$), so $|\\mathcal{P}(A)| = 2^2 = 4$.",
            ),
            ("hm_empty_set_omitted", "formula_misapplied", "domain_boundary_omitted"),
            ("先数清 $A$ 中顶层元素个数（$\\emptyset \\neq \\{\\emptyset\\}$）。", "再套用 $|\\mathcal{P}(A)| = 2^{|A|}$。"),
        )
    return _q(
        (
            f"已知有限集合 $A$ 含有 ${n}$ 个元素，则 $A$ 的幂集 $\\mathcal{{P}}(A)$ 的元素个数（包含空集和 $A$ 本身）为：",
            f"A finite set $A$ has ${n}$ elements. How many subsets are in its power set $\\mathcal{{P}}(A)$?",
        ),
        [
            f"${ans}$",
            f"${ans - 1}$",
            f"${n * (n - 1)}$",
            f"${n + 1}$",
        ],
        (
            f"$A$ 的每个元素在子集中都有“入选/不入选”两种独立选择，故 $|\\mathcal{{P}}(A)| = 2^{{{n}}} = {ans}$（切勿遗漏空集 $\\emptyset$）。",
            f"Each of the ${n}$ elements is either in or out of a subset, giving $2^{{{n}}} = {ans}$ subsets including $\\emptyset$.",
        ),
        ("hm_empty_set_omitted", "formula_misapplied", "domain_boundary_omitted"),
        (f"幂集基数公式 $|\\mathcal{{P}}(A)| = 2^{{{n}}} = {ans}$。", "空集始终是任意集合的子集。"),
    )


def _ud_u02_t01_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        n = rng.choice([3, 4])
        total_rel = 2 ** (n * n)
        refl_rel = 2 ** (n * n - n)
        return _q(
            (
                f"设集合 $A$ 含有 ${n}$ 个元素，则 $A$ 上**自反二元关系**的总数为：",
                f"Let $|A| = {n}$. How many **reflexive** binary relations exist on $A$?",
            ),
            [
                f"${refl_rel}$",
                f"${total_rel}$",
                f"${2 ** n}$",
                f"${n * (n - 1)}$",
            ],
            (
                f"自反关系要求关系矩阵主对角线的 ${n}$ 个位置全为 $1$，其余 $n^2 - n = {n * n - n}$ 个位置任取 $0$ 或 $1$，共 $2^{{{n * n - n}}} = {refl_rel}$ 个。",
                f"All ${n}$ diagonal entries are fixed to $1$, leaving $n^2 - n = {n * n - n}$ free binary entries: $2^{{{n * n - n}}} = {refl_rel}$.",
            ),
            ("formula_misapplied", "hm_empty_set_omitted", "coefficient_dropped"),
            ("用 $n\\times n$ 关系矩阵计数：主对角线 $n$ 位固定为 $1$。",),
        )
    n = rng.choice([2, 3])
    total_rel = 2 ** (n * n)
    return _q(
        (
            f"设有限集合 $|A| = {n}$，则 $A$ 上所有可能的二元关系（即 $A \\times A$ 的子集）总数为：",
            f"For a set $A$ with $|A| = {n}$, how many total binary relations on $A$ exist?",
        ),
        [
            f"${total_rel}$",
            f"${2 ** n}$",
            f"${n * (n + 1)}$",
            f"${2 * n * n}$",
        ],
        (
            f"笛卡尔积 $|A\\times A| = {n}^2 = {n * n}$，二元关系是 $A\\times A$ 的任意子集，故共有 $2^{{{n * n}}} = {total_rel}$ 个。",
            f"$|A \\times A| = {n}^2 = {n * n}$, so there are $2^{{{n * n}}} = {total_rel}$ subsets (binary relations).",
        ),
        ("formula_misapplied", "hm_empty_set_omitted", "coefficient_dropped"),
        (f"先求 $|A\\times A| = {n * n}$，再取幂集基数 $2^{{{n * n}}} = {total_rel}$。",),
    )


def _ud_u02_t02_s1(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    return _q(
        (
            "设 $A = \\{1, 2, 3\\}$，二元关系 $R = \\{(1,1), (2,2), (3,3), (1,2), (2,3)\\}$。关于 $R$ 的性质判定，正确的是：",
            "Let $A = \\{1, 2, 3\\}$ and $R = \\{(1,1), (2,2), (3,3), (1,2), (2,3)\\}$. Which property classification is correct?",
        ),
        [
            ("自反、反对称，但不对称、不传递", "Reflexive and antisymmetric, but neither symmetric nor transitive"),
            ("自反、反对称且传递（构成偏序关系）", "Reflexive, antisymmetric, and transitive (a partial order)"),
            ("自反、对称且传递（构成等价关系）", "Reflexive, symmetric, and transitive (an equivalence relation)"),
            ("既不自反也不反对称", "Neither reflexive nor antisymmetric"),
        ],
        (
            "包含全部 $(x,x)$ 故自反；无 $(x,y)$ 与 $(y,x)$（$x\\neq y$）同时出现故反对称且不对称；因 $(1,2),(2,3)\\in R$ 但 $(1,3)\\notin R$ 故不传递。",
            "$R$ contains all $(x,x)$ (reflexive) and no opposing distinct pairs (antisymmetric), but $(1,2),(2,3)\\in R$ while $(1,3)\\notin R$ breaks transitivity.",
        ),
        ("converse_confusion", "domain_boundary_omitted", "hm_empty_set_omitted"),
        ("逐项检查：自反看对角线、反对称看双向边、传递看长度 2 的路径是否闭合。",),
    )


def _ud_u02_t02_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    m = rng.choice([3, 4, 5])
    return _q(
        (
            f"在整数集 $\\mathbb{{Z}}$ 上定义模 ${m}$ 同余关系 $a \\equiv b \\pmod{{{m}}}$，该关系是等价关系，其商集 $\\mathbb{{Z}}/R$ 所诱导的等价类个数为：",
            f"Congruence modulo ${m}$ on $\\mathbb{{Z}}$ is an equivalence relation. How many equivalence classes are in the quotient set $\\mathbb{{Z}}/\\equiv_{{{m}}}$?",
        ),
        [
            f"${m}$",
            f"${m - 1}$",
            f"${m + 1}$",
            ("无穷多个", "Infinitely many"),
        ],
        (
            f"任意整数除以 ${m}$ 的余数只能取 $0, 1, \\dots, {m - 1}$ 共 ${m}$ 种，对应 ${m}$ 个互不相交的等价类构成 $\\mathbb{{Z}}$ 的一个划分。",
            f"Remainders modulo ${m}$ are $0, 1, \\dots, {m - 1}$, partitioning $\\mathbb{{Z}}$ into exactly ${m}$ equivalence classes.",
        ),
        ("domain_boundary_omitted", "converse_confusion", "hm_empty_set_omitted"),
        ("等价关系的商集即对应所有可能余数构成的集合划分。",),
    )


def _ud_u02_t03_s1(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    return _q(
        (
            "设偏序集 $\\langle A, \\mid \\rangle$ 中 $A = \\{2, 3, 4, 6, 12\\}$，“$\\mid$”表示整除关系。该偏序集的**极小元**与**最小元**分别是：",
            "Consider the poset $(A, \\mid)$ with $A = \\{2, 3, 4, 6, 12\\}$ under divisibility. What are its **minimal** elements and **least** element?",
        ),
        [
            ("极小元为 $2, 3$；不存在最小元", "Minimal elements: $2, 3$; no least element exists"),
            ("极小元为 $2$；最小元为 $2$", "Minimal element: $2$; least element: $2$"),
            ("极小元为 $2, 3$；最小元为 $2$", "Minimal elements: $2, 3$; least element: $2$"),
            ("极小元为 $12$；最小元为 $12$", "Minimal element: $12$; least element: $12$"),
        ],
        (
            "$2$ 与 $3$ 在 $A$ 中都没有更小的真因子，故均为极小元；因 $2 \\nmid 3$ 且 $3 \\nmid 2$，没有任何元素能整除 $A$ 中所有元素，故无最小元。",
            "Neither $2$ nor $3$ is divisible by another element of $A$ (both minimal), and since $2 \\nmid 3$, no single least element exists.",
        ),
        ("domain_boundary_omitted", "converse_confusion", "formula_misapplied"),
        ("极小元可以有多个；最小元若存在则必唯一且必须与所有元素可比。",),
    )


def _ud_u02_t03_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    a, b = rng.choice([(2, 3), (2, 5), (3, 4)])
    total_fn = b ** a
    return _q(
        (
            f"设有限集合 $|A| = {a},\\; |B| = {b}$，则从 $A$ 到 $B$ 的所有不同函数 $f: A \\to B$ 的个数为：",
            f"Let $|A| = {a}$ and $|B| = {b}$. How many distinct functions $f: A \\to B$ exist?",
        ),
        [
            f"${total_fn}$",
            f"${a ** b}$",
            f"${a * b}$",
            f"${a + b}$",
        ],
        (
            f"定义域 $A$ 中的每个元素都独立映射到 $B$ 中的任意一个元素（共 ${b}$ 种选择），故总函数数为 $|B|^{{|A|}} = {b}^{{{a}}} = {total_fn}$。",
            f"Each of the ${a}$ inputs in $A$ independently picks any of ${b}$ outputs in $B$, giving $|B|^{{|A|}} = {b}^{{{a}}} = {total_fn}$.",
        ),
        ("converse_confusion", "formula_misapplied", "up_sampling_replace_mix"),
        ("切记底数是陪域 $|B|$，指数是定义域 $|A|$：$|B|^{|A|}$。",),
    )


def _ud_u03_t01_s1(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    edges = rng.choice([9, 12, 15, 18])
    deg_sum = 2 * edges
    if unseen:
        return _q(
            (
                "已知某无向图共有 $7$ 个顶点，以下四个度数序列中**不可能**作为该无向图度数序列的是：",
                "An undirected graph has $7$ vertices. Which degree sequence is **impossible** by the Handshaking Lemma?",
            ),
            [
                "$(3, 3, 2, 2, 2, 2, 1)$",
                "$(4, 3, 3, 2, 2, 1, 1)$",
                "$(2, 2, 2, 2, 2, 2, 2)$",
                "$(4, 2, 2, 2, 2, 2, 0)$",
            ],
            (
                "由握手定理，所有顶点度数之和必为偶数（等价于奇度顶点个数必为偶数）。$(3,3,2,2,2,2,1)$ 的度数和为 $15$（含 $3$ 个奇度顶点），不可能成图。",
                "By the Handshaking Lemma, the sum of all degrees must be even; $(3,3,2,2,2,2,1)$ sums to $15$ (odd), which is impossible.",
            ),
            ("coefficient_dropped", "formula_misapplied", "domain_boundary_omitted"),
            ("计算每个序列的总度数，或数奇数度顶点的个数。",),
        )
    return _q(
        (
            f"某无向图 $G = (V, E)$ 共有 $|E| = {edges}$ 条边，根据握手定理，该图所有顶点的度数之和 $\\sum_{{v \\in V}} \\deg(v)$ 等于：",
            f"An undirected graph $G = (V, E)$ has $|E| = {edges}$ edges. By the Handshaking Lemma, what is $\\sum_{{v \\in V}} \\deg(v)$?",
        ),
        [
            f"${deg_sum}$",
            f"${edges}$",
            f"${edges + 2}$",
            f"${edges * edges}$",
        ],
        (
            f"每条无向边贡献两个端点度数（自环亦计 $2$），故 $\\sum_{{v\\in V}}\\deg(v) = 2|E| = 2\\times {edges} = {deg_sum}$。",
            f"Each edge contributes $2$ to the total degree sum: $\\sum \\deg(v) = 2|E| = {deg_sum}$.",
        ),
        ("coefficient_dropped", "formula_misapplied", "domain_boundary_omitted"),
        (f"直接套用握手定理 $\\sum \\deg(v) = 2|E| = {deg_sum}$。",),
    )


def _ud_u03_t02_s1(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    return _q(
        (
            "一个连通无向图 $G$ 存在**欧拉回路**（经过每条边恰好一次并回到起点）的充要条件是：",
            "A connected undirected graph $G$ has an **Euler circuit** (traversing every edge once and returning to the start) if and only if:",
        ),
        [
            ("图 $G$ 中所有顶点的度数都是偶数", "Every vertex in $G$ has even degree"),
            ("图 $G$ 中恰有 $2$ 个奇度顶点", "$G$ has exactly $2$ vertices of odd degree"),
            ("图 $G$ 中所有顶点的度数都不小于 $2$", "Every vertex has degree at least $2$"),
            ("图 $G$ 是一棵无向树", "$G$ is an undirected tree"),
        ],
        (
            "欧拉定理：连通无向图含欧拉回路 $\\iff$ 奇度顶点数为 $0$（全为偶度）；若奇度顶点数为 $2$，则仅存在开欧拉通路而无欧拉回路。",
            "Euler's theorem states a connected graph has an Euler circuit iff every vertex has even degree (0 odd-degree vertices).",
        ),
        ("converse_confusion", "domain_boundary_omitted", "formula_misapplied"),
        ("区分欧拉回路（0 个奇度顶点）与非闭合欧拉通路（2 个奇度顶点）。",),
    )


def _ud_u03_t02_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    v = rng.choice([6, 8, 10])
    e = v + rng.choice([4, 5, 6])
    faces = 2 - v + e
    return _q(
        (
            f"已知一个连通平面图有 $V = {v}$ 个顶点和 $E = {e}$ 条边，由欧拉平面图公式，该图把平面划分成的区域（面，含外部无限面）数 $F$ 为：",
            f"A connected planar graph has $V = {v}$ vertices and $E = {e}$ edges. By Euler's formula, how many regions/faces $F$ (including the outer face) does it form?",
        ),
        [
            f"${faces}$",
            f"${faces - 1}$",
            f"${v + e - 2}$",
            f"${e - v}$",
        ],
        (
            f"连通平面图满足欧拉公式 $V - E + F = 2$，代入得 $F = 2 - V + E = 2 - {v} + {e} = {faces}$。",
            f"From $V - E + F = 2$, we get $F = 2 - {v} + {e} = {faces}$ (counting the unbounded exterior face).",
        ),
        ("sign_inversion", "formula_misapplied", "domain_boundary_omitted"),
        ("牢记欧拉公式符号：$V - E + F = 2$（不是 $V+E-F=2$）。",),
    )


def _ud_u03_t03_s1(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    n = rng.choice([9, 12, 15])
    if unseen:
        k = rng.choice([3, 4])
        edges = n - k
        return _q(
            (
                f"一个包含 $V = {n}$ 个顶点、由 $k = {k}$ 棵互不连通的树组成的无向森林，其总边数 $|E|$ 等于：",
                f"A forest with $V = {n}$ vertices consists of $k = {k}$ connected tree components. How many edges $|E|$ does it have?",
            ),
            [
                f"${edges}$",
                f"${n - 1}$",
                f"${n + k}$",
                f"${n - k + 1}$",
            ],
            (
                f"每棵树满足 $E_i = V_i - 1$，对 ${k}$ 棵树求和得森林边数 $|E| = \\sum V_i - k = {n} - {k} = {edges}$。",
                f"Summing $E_i = V_i - 1$ across $k = {k}$ trees yields $|E| = V - k = {n} - {k} = {edges}$.",
            ),
            ("formula_misapplied", "domain_boundary_omitted", "coefficient_dropped"),
            ("森林边数公式 $|E| = |V| - k$（单棵树是 $k=1$ 的特例）。",),
        )
    return _q(
        (
            f"一棵具有 $n = {n}$ 个顶点的无向树，其边数 $|E|$ 必定等于：",
            f"How many edges $|E|$ must an undirected tree with $n = {n}$ vertices have?",
        ),
        [
            f"${n - 1}$",
            f"${n}$",
            f"${n + 1}$",
            f"${2 * n - 2}$",
        ],
        (
            f"树的等价刻画之一为连通且无回路，$n$ 阶无向树恰好有 $n - 1 = {n - 1}$ 条边。",
            f"Every tree on $n$ vertices has exactly $n - 1 = {n - 1}$ edges.",
        ),
        ("formula_misapplied", "coefficient_dropped", "domain_boundary_omitted"),
        (f"树边数公式 $|E| = |V| - 1 = {n - 1}$。",),
    )


def _ud_u03_t03_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    # Deterministic small weight sets with exact hand-verifiable WPL
    cases = [
        ((2, 3, 5, 7), 32),  # 2+3=5(5), 5+5=10(10), 10+7=17(17) => WPL=5+10+17=32
        ((1, 2, 4, 8), 25),  # 1+2=3(3), 3+4=7(7), 7+8=15(15) => WPL=3+7+15=25
        ((2, 4, 5, 9), 37),  # 2+4=6(6), 6+5=11(11), 11+9=20(20) => WPL=6+11+20=37
    ]
    weights, wpl = rng.choice(cases[1:] if unseen else cases[:2])
    w_str = ", ".join(str(w) for w in weights)
    return _q(
        (
            f"以权值集合 $\\{{{w_str}\\}}$ 为叶结点构造霍夫曼最优二叉树，该树的最小带权路径长度（WPL）为：",
            f"Build a Huffman binary tree for leaf weights $\\{{{w_str}\\}}$. What is its minimum weighted path length (WPL)?",
        ),
        [
            f"${wpl}$",
            f"${sum(weights) * 2}$",
            f"${wpl - weights[0]}$",
            f"${wpl + weights[-1]}$",
        ],
        (
            f"按贪心法每次合并最小的两个权值，全部非叶内部结点权值之和即等于最优 WPL，计算得 $\\mathrm{{WPL}} = {wpl}$。",
            f"Repeatedly merging the two smallest weights yields internal-node sum equal to the optimal $\\mathrm{{WPL}} = {wpl}$.",
        ),
        ("formula_misapplied", "coefficient_dropped", "domain_boundary_omitted"),
        ("每次选取当前最小的两个权值合并为新结点。", "将所有合并生成的内部结点权值相加即得 WPL。"),
    )


def _ud_u04_t01_s1(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    n = rng.choice([5, 6, 7])
    r = 2
    comb = math.comb(n, r)
    perm = math.perm(n, r)
    return _q(
        (
            f"从 ${n}$ 名不同候选人中选出 ${r}$ 人组成无职务区分的评审小组，共有多少种不同选法？",
            f"How many unordered committees of ${r}$ members can be chosen from ${n}$ distinct candidates?",
        ),
        [
            f"${comb}$",
            f"${perm}$",
            f"${n ** r}$",
            f"${n * (n + 1) // 2}$",
        ],
        (
            f"无顺序区分属于组合计数：$\\binom{{{n}}}{{{r}}} = \\frac{{{n}\\times {n - 1}}}{{2}} = {comb}$（排列数 $P({n},{r})={perm}$ 多算了组内顺序）。",
            f"Order does not matter, so use combinations: $\\binom{{{n}}}{{{r}}} = {comb}$ (not permutation $P({n},{r}) = {perm}$).",
        ),
        ("up_sampling_replace_mix", "up_indep_vs_mut_excl", "formula_misapplied"),
        ("先判断选取结果是否与顺序有关：无顺序用组合 $C(n,r)$。",),
    )


def _ud_u04_t01_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    n = rng.choice([4, 5, 6])
    k = 3
    ans = math.comb(n + k - 1, k - 1)
    return _q(
        (
            f"不定方程 $x_1 + x_2 + x_3 = {n}$ 的**非负整数解**（允许 $x_i = 0$）共有多少组？",
            f"How many **non-negative integer** solutions ($x_i \\ge 0$) does $x_1 + x_2 + x_3 = {n}$ have?",
        ),
        [
            f"${ans}$",
            f"${math.comb(n - 1, k - 1)}$",
            f"${k ** n}$",
            f"${math.comb(n + k, k)}$",
        ],
        (
            f"由可重复组合（隔板法）：$x_1+\\dots+x_k=n$ 的非负整数解数为 $\\binom{{n+k-1}}{{k-1}} = \\binom{{{n + k - 1}}}{{{k - 1}}} = {ans}$。",
            f"By stars-and-bars, non-negative integer solutions number $\\binom{{n+k-1}}{{k-1}} = \\binom{{{n + k - 1}}}{{{k - 1}}} = {ans}$.",
        ),
        ("up_sampling_replace_mix", "domain_boundary_omitted", "formula_misapplied"),
        ("区分非负整数解 $\\binom{n+k-1}{k-1}$ 与正整数解 $\\binom{n-1}{k-1}$。",),
    )


def _ud_u04_t02_s1(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    n = rng.choice([30, 60, 120])
    d2 = n // 2
    d3 = n // 3
    d6 = n // 6
    ans = d2 + d3 - d6
    return _q(
        (
            f"在 $1$ 到 ${n}$ 的正整数中，能被 $2$ **或**被 $3$ 整除的整数共有多少个？",
            f"Among integers from $1$ to ${n}$, how many are divisible by $2$ **or** $3$?",
        ),
        [
            f"${ans}$",
            f"${d2 + d3}$",
            f"${d2 + d3 + d6}$",
            f"${n - ans}$",
        ],
        (
            f"由容斥原理 $|A\\cup B| = |A| + |B| - |A\\cap B| = {d2} + {d3} - {d6} = {ans}$（$6$ 的倍数被重复计数一次须减去）。",
            f"By inclusion-exclusion, $|A\\cup B| = \\lfloor {n}/2 \\rfloor + \\lfloor {n}/3 \\rfloor - \\lfloor {n}/6 \\rfloor = {d2} + {d3} - {d6} = {ans}$.",
        ),
        ("sign_inversion", "up_indep_vs_mut_excl", "formula_misapplied"),
        ("分别计算 $2$、$3$、$\\mathrm{lcm}(2,3)=6$ 的倍数个数。", "按容斥公式相加再减去交集。"),
    )


def _ud_u04_t02_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    k = rng.choice([4, 5, 7])
    m = rng.choice([3, 4])
    ans = k * (m - 1) + 1
    return _q(
        (
            f"抽屉里有 ${k}$ 种不同颜色的袜子若干只。在不看颜色的情况下，至少要随机取出多少只，才能**绝对保证**其中至少有 ${m}$ 只颜色相同？",
            f"A drawer holds socks of ${k}$ distinct colors. What is the minimum number of socks you must draw blindly to **guarantee** at least ${m}$ socks of the same color?",
        ),
        [
            f"${ans}$",
            f"${k * m}$",
            f"${k * (m - 1)}$",
            f"${k + m - 1}$",
        ],
        (
            f"最坏情形下每种颜色恰好先取出 ${m - 1}$ 只共 ${k}\\times({m - 1}) = {k * (m - 1)}$ 只，再取 $1$ 只必凑齐 ${m}$ 只同色，故至少需 ${ans}$ 只。",
            f"Worst case draws ${m - 1}$ of each of the ${k}$ colors ($={k * (m - 1)}$); one additional sock guarantees ${m}$ of one color, so ${ans}$.",
        ),
        ("domain_boundary_omitted", "formula_misapplied", "sign_inversion"),
        ("按广义鸽巢原理构造最坏情形：$k(m-1) + 1$。",),
    )


def _ud_u04_t03_s1(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    # a_n = (r1 + r2) a_{n-1} - (r1 * r2) a_{n-2} with distinct integer roots r1, r2
    r1, r2 = rng.choice([(1, 2), (1, 3), (2, 3)])
    c1 = r1 + r2
    return _q(
        (
            f"二阶常系数线性齐次递推方程 $a_n = {c1} a_{{n-1}} - {r1 * r2} a_{{n-2}}$ 的特征方程与一般通解形式为：",
            f"What are the characteristic roots and general solution of the linear recurrence $a_n = {c1} a_{{n-1}} - {r1 * r2} a_{{n-2}}$?",
        ),
        [
            (
                f"$r_1 = {r1},\\; r_2 = {r2}$；$a_n = C_1\\cdot {r1}^n + C_2\\cdot {r2}^n$",
                f"$r_1 = {r1},\\; r_2 = {r2}$; $a_n = C_1\\cdot {r1}^n + C_2\\cdot {r2}^n$",
            ),
            (
                f"$r_1 = {-r1},\\; r_2 = {-r2}$；$a_n = C_1({-r1})^n + C_2({-r2})^n$",
                f"$r_1 = {-r1},\\; r_2 = {-r2}$; $a_n = C_1({-r1})^n + C_2({-r2})^n$",
            ),
            (
                f"$r_1 = {r1},\\; r_2 = {r2}$；$a_n = (C_1 + C_2 n){r2}^n$",
                f"$r_1 = {r1},\\; r_2 = {r2}$; $a_n = (C_1 + C_2 n){r2}^n$",
            ),
            (
                f"$r_1 = {c1},\\; r_2 = {r1 * r2}$；$a_n = C_1\\cdot {c1}^n + C_2\\cdot {r1 * r2}^n$",
                f"$r_1 = {c1},\\; r_2 = {r1 * r2}$; $a_n = C_1\\cdot {c1}^n + C_2\\cdot {r1 * r2}^n$",
            ),
        ],
        (
            f"移项得 $a_n - {c1} a_{{n-1}} + {r1 * r2} a_{{n-2}} = 0$，特征方程 $r^2 - {c1}r + {r1 * r2} = (r-{r1})(r-{r2}) = 0$，两相异实根对应 $a_n = C_1\\cdot {r1}^n + C_2\\cdot {r2}^n$。",
            f"Characteristic equation $r^2 - {c1}r + {r1 * r2} = (r-{r1})(r-{r2}) = 0$ gives distinct roots ${r1}, {r2}$ and $a_n = C_1\\cdot {r1}^n + C_2\\cdot {r2}^n$.",
        ),
        ("sign_inversion", "hm_seq_n1_not_checked", "formula_misapplied"),
        (f"写出特征方程 $r^2 - {c1}r + {r1 * r2} = 0$ 并因式分解。", "相异根通解为 $C_1 r_1^n + C_2 r_2^n$。"),
    )


TEMPLATES: dict[str, KcSpecFn] = {
    "u_discrete.u01.t01.s1": _ud_u01_t01_s1,
    "u_discrete.u01.t01.s2": _ud_u01_t01_s2,
    "u_discrete.u01.t02.s1": _ud_u01_t02_s1,
    "u_discrete.u01.t03.s1": _ud_u01_t03_s1,
    "u_discrete.u02.t01.s1": _ud_u02_t01_s1,
    "u_discrete.u02.t01.s2": _ud_u02_t01_s2,
    "u_discrete.u02.t02.s1": _ud_u02_t02_s1,
    "u_discrete.u02.t02.s2": _ud_u02_t02_s2,
    "u_discrete.u02.t03.s1": _ud_u02_t03_s1,
    "u_discrete.u02.t03.s2": _ud_u02_t03_s2,
    "u_discrete.u03.t01.s1": _ud_u03_t01_s1,
    "u_discrete.u03.t02.s1": _ud_u03_t02_s1,
    "u_discrete.u03.t02.s2": _ud_u03_t02_s2,
    "u_discrete.u03.t03.s1": _ud_u03_t03_s1,
    "u_discrete.u03.t03.s2": _ud_u03_t03_s2,
    "u_discrete.u04.t01.s1": _ud_u04_t01_s1,
    "u_discrete.u04.t01.s2": _ud_u04_t01_s2,
    "u_discrete.u04.t02.s1": _ud_u04_t02_s1,
    "u_discrete.u04.t02.s2": _ud_u04_t02_s2,
    "u_discrete.u04.t03.s1": _ud_u04_t03_s1,
}

__all__ = ["TEMPLATES"]
