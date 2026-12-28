"""Round 65 P1.1: Unified Canonical KC Learner Model (BKT + Forgetting) & Single Today Queue.

Replaces fragmented per-surface schedules (PracticeStore vs LearningStore vs SprintStore)
and brittle runtime fuzzy matching with:
1. Creation-time Canonical KC ID Resolution (`kc_registry` + exact Mastery Path `kp.id`).
2. Single-source pyBKT-with-Forgetting mastery estimator grounded strictly in machine-verified,
   unhinted, unrevealed attempts (plus unseen transfer verifications).
3. Sprint -> Practice FSRS ingestion bridge so exam-sprint recall never leaks outside FSRS.
4. One unified "Today's Learning" queue merging due Practice cards, Mastery Path KPs, and
   Sprint tasks under the learner's single daily budget.
"""

from __future__ import annotations

from contextlib import closing
import hashlib
import inspect
import json
import logging
import math
from pathlib import Path
import re
import sqlite3
import time
from typing import Any, Sequence

from .scheduler import DAY, compute_card_retrievability, compute_retrievability, load_study_target

logger = logging.getLogger(__name__)

# BKT-with-Forgetting defaults (inspired by CAHLR/pyBKT)
BKT_P_INIT = 0.25
BKT_P_LEARN = 0.28
BKT_P_SLIP = 0.10
BKT_P_GUESS_MCQ = 0.20
BKT_P_GUESS_GEN = 0.05

_STRUCTURED_KC_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.:-]{0,63}$")
_BARE_PAGE_RE = re.compile(r"^(?:p\.?\s*\d+|第\s*\d+\s*页|\d+)$", re.IGNORECASE)

# Round 68 P0.1 (Q2): Contrasting domain concept pairs that must NEVER be auto-merged.
_CONTRAST_CONCEPT_PAIRS: tuple[tuple[str, str], ...] = (
    ("互斥", "独立"),
    ("条件概率", "全概率"),
    ("充分", "必要"),
    ("微分", "积分"),
    ("导数", "积分"),
    ("原子性", "隔离性"),
    ("正当防卫", "紧急避险"),
    ("有效", "无效"),
    ("连续", "可导"),
    ("栈", "队列"),
    ("同步", "异步"),
    ("正相关", "负相关"),
    ("削弱", "加强"),
    ("同比", "环比"),
    ("充分条件", "必要条件"),
    ("正态分布", "二项分布"),
    ("收敛", "发散"),
    ("极大", "极小"),
    ("线性", "非线性"),
    ("有界", "无界"),
    ("mutually exclusive", "independent"),
    ("atomicity", "isolation"),
    ("continuous", "differentiable"),
    ("necessary", "sufficient"),
)

# Round 68 P0.1 (Q1) + Round 69 P0.1 (Q4): Portable fine-grained sub-skill taxonomy across STEM, CS, Accounting/Law/Med, and Logical/Verbal/Quantitative reasoning
_RULE_TAXONOMY_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    # Logical / Verbal / Quantitative Sub-Skills
    (
        "图形推理与空间重构",
        re.compile(
            r"(?:从所给的四个选项中|选择最合适的一个填入问号处|立体图形|截面图|三视图|折纸盒|对称轴|笔画数|一笔画)"
        ),
    ),
    (
        "定义判断",
        re.compile(
            r"(?:根据上述定义|下列(?:哪项)?(?:符合|属于|不属于).*定义|是指.{4,80}(?:根据|下列))"
        ),
    ),
    (
        "类比推理",
        re.compile(r"(?:[:：].{1,12}相当于|之于.{1,12}相当于|与.{1,10}在逻辑关系上最贴近)"),
    ),
    (
        "逻辑判断与削弱加强",
        re.compile(
            r"(?:以下哪项如果为真.{0,12}最能(?:削弱|加强|质疑|支持|反驳)|前提假设|隐含假设|最能支持上述)"
        ),
    ),
    (
        "翻译推理与真假分析",
        re.compile(
            r"(?:由此可以推出|一定为真|一定为假|只有.{1,18}才|除非.{1,18}否则|至多有一人|只有一人说真话|真假推理)"
        ),
    ),
    (
        "逻辑填空与成语辨析",
        re.compile(
            r"(?:填入画横线部分最恰当|依次填入.{0,12}最恰当|成语使用(?:恰当|不恰当)|词语填入)"
        ),
    ),
    (
        "语句排序与下文推断",
        re.compile(
            r"(?:将以上\d*个句子重新排列|语序正确的一项|填入横线处最恰当的一句|接下来最可能讲述|下文最可能)"
        ),
    ),
    (
        "主旨概括与意图判断",
        re.compile(
            r"(?:这段文字主要(?:说明|阐述|讨论)|意在(?:说明|强调)|主旨概括|中心思想|最适合做这段文字标题)"
        ),
    ),
    (
        "细节理解与词句理解",
        re.compile(
            r"(?:下列说法与原文(?:相符|不相符)|符合文意的一项|不符合文意的一项|对画线词.{0,8}理解正确)"
        ),
    ),
    (
        "增长率与基期现期计算",
        re.compile(r"(?:同比增长率?|环比增长率?|基期量|现期量|年均增长|拉动增长|增长贡献率)"),
    ),
    (
        "比重平均数与倍数分析",
        re.compile(r"(?:占.{1,16}的比重|比重较上年|平均每个|人均|百分点|是.{1,12}的多少倍)"),
    ),
    (
        "工程行程与利润问题",
        re.compile(
            r"(?:工程问题|甲乙合作.{0,16}天|行程问题|相遇|追及|顺水|逆水|利润率|打折销售|定价)"
        ),
    ),
    (
        "排列组合与古典概率",
        re.compile(r"(?:排列组合|多少种不同.{0,8}(?:选法|排法|方案)|抽屉原理|最不利原则|容斥原理)"),
    ),
    # Accounting / Finance / Law / Medicine Sub-Skills
    (
        "增值税与进项税额抵扣",
        re.compile(r"(?:增值税|销项税额|进项税额|视同销售|价外税|留抵退税|小规模纳税人)"),
    ),
    (
        "企业所得税与递延所得税",
        re.compile(r"(?:企业所得税|应纳税所得额|递延所得税|计税基础|暂时性差异)"),
    ),
    (
        "长期股权投资与合并报表",
        re.compile(r"(?:长期股权投资|权益法|成本法|企业合并|合并财务报表|商誉|抵销分录)"),
    ),
    (
        "收入确认与金融资产计量",
        re.compile(r"(?:履约义务|收入确认|摊余成本|以公允价值计量|交易性金融资产|合同负债|折旧)"),
    ),
    (
        "刑法正当防卫与犯罪构成",
        re.compile(r"(?:刑法|正当防卫|紧急避险|犯罪中止|犯罪未遂|犯罪预备|共同犯罪|刑事责任)"),
    ),
    (
        "民法物权与合同效力",
        re.compile(
            r"(?:民法典|善意取得|不当得利|无因管理|缔约过失|要约|承诺|合同效力|可撤销|诉讼时效)"
        ),
    ),
    (
        "宪法与行政法适用",
        re.compile(r"(?:宪法|行政处罚|行政许可|行政复议|行政诉讼|行政强制|国家赔偿)"),
    ),
    (
        "宏观经济与货币财政政策",
        re.compile(
            r"(?:货币政策|财政政策|恩格尔系数|基尼系数|GDP|通货膨胀|逆回购|存款准备金率|马克思主义|辩证法)"
        ),
    ),
    (
        "临床诊断与药理机制",
        re.compile(r"(?:心衰|禁忌证|药理机制|血压|抗生素|休克|心电图|病理|解剖|临床表现|首选药物)"),
    ),
    # STEM: Calculus / Linear Algebra / Probability / Physics Sub-Skills
    (
        "重积分与曲线曲面积分",
        re.compile(
            r"(?:二重积分|三重积分|曲线积分|曲面积分|格林公式|高斯公式|斯托克斯|\\iint|\\iiint|\\oint)",
            re.I,
        ),
    ),
    (
        "常微分方程",
        re.compile(
            r"(?:微分方程|通解|特解|分离变量|齐次线性方程|特征方程.*通解|differential equation)",
            re.I,
        ),
    ),
    (
        "无穷级数与幂级数",
        re.compile(
            r"(?:无穷级数|幂级数|收敛半径|傅里叶级数|泰勒级数|绝对收敛|条件收敛|power series)", re.I
        ),
    ),
    ("定积分与换元积分", re.compile(r"(?:定积分|换元积分|分部积分|不定积分|\\int|∫|原函数)")),
    (
        "中值定理与导数应用",
        re.compile(
            r"(?:罗尔定理|拉格朗日中值定理|柯西中值定理|泰勒公式|单调区间|极值点|拐点|凹凸性|Mean Value Theorem)",
            re.I,
        ),
    ),
    (
        "复合函数与导数计算",
        re.compile(
            r"(?:链式法则|复合函数求导|一阶导数|偏导数|全微分|隐函数求导|洛必达|derivative|chain rule)",
            re.I,
        ),
    ),
    (
        "极限与连续性",
        re.compile(
            r"(?:\\lim|等价无穷小|重要极限|连续性|间断点|夹逼准则|一致连续|limit.*continuity)", re.I
        ),
    ),
    (
        "二次型与正定矩阵",
        re.compile(
            r"(?:二次型|正定矩阵|惯性指数|合同变换|标准形|quadratic form|positive definite)", re.I
        ),
    ),
    (
        "特征值与相似对角化",
        re.compile(
            r"(?:特征值|特征向量|实对称矩阵|相似对角化|正交对角化|奇异值|SVD|相似矩阵|eigenvalue)",
            re.I,
        ),
    ),
    (
        "向量组线性相关性与秩",
        re.compile(
            r"(?:线性相关|线性无关|极大线性无关组|矩阵的秩|向量空间|基与维数|linearly independent|rank)",
            re.I,
        ),
    ),
    (
        "行列式与线性方程组",
        re.compile(
            r"(?:行列式|\\det|可逆矩阵|逆矩阵|伴随矩阵|线性方程组|基础解系|克莱姆|determinant)",
            re.I,
        ),
    ),
    (
        "条件概率与贝叶斯推断",
        re.compile(
            r"(?:条件概率|全概率|贝叶斯|相互独立|独立事件|P\s*\(\s*[A-Za-z]\s*\||Bayes|conditional probability)",
            re.I,
        ),
    ),
    (
        "随机变量分布与数字特征",
        re.compile(
            r"(?:期望|方差|协方差|相关系数|正态分布|二项分布|泊松分布|指数分布|概率密度|分布函数|covariance|variance)",
            re.I,
        ),
    ),
    (
        "大数定律与参数估计",
        re.compile(
            r"(?:大数定律|中心极限定理|最大似然估计|矩估计|无偏估计|置信区间|假设检验|maximum likelihood)",
            re.I,
        ),
    ),
    (
        "物理力学与电磁学",
        re.compile(
            r"(?:牛顿|动量守恒|动能定理|角动量|简谐振动|洛伦兹力|麦克斯韦|电场|磁场|电磁感应|热力学)"
        ),
    ),
    # CS & Software Engineering Sub-Skills
    (
        "动态规划与贪心算法",
        re.compile(
            r"(?:动态规划|状态转移方程|最长公共子序列|背包问题|最大连续子数组|贪心算法|dynamic programming)",
            re.I,
        ),
    ),
    (
        "树与图论搜索算法",
        re.compile(
            r"(?:二叉树|红黑树|平衡树|最短路径|Dijkstra|拓扑排序|深度优先|广度优先|DFS|BFS|回溯)",
            re.I,
        ),
    ),
    (
        "线性结构与二分查找",
        re.compile(
            r"(?:^\s*def\s+\w+|```python|链表|栈与队列|单调栈|哈希表|二分查找|双指针|滑动窗口|时间复杂度|leetcode)",
            re.I | re.M,
        ),
    ),
    (
        "进程调度与虚拟内存",
        re.compile(
            r"(?:进程|线程|死锁|银行家算法|信号量|页面置换|LRU|虚拟内存|缺页中断|文件系统|操作系统)",
            re.I,
        ),
    ),
    (
        "事务隔离与数据库索引",
        re.compile(r"(?:ACID|事务隔离|脏读|幻读|MVCC|B\+树|聚簇索引|联合索引|SQL优化)", re.I),
    ),
    (
        "TCP/IP 与 HTTP 网络协议",
        re.compile(r"(?:TCP|UDP|三次握手|拥塞控制|HTTP|HTTPS|TLS|DNS|子网掩码|路由协议)", re.I),
    ),
)

_NOISE_TAG_EXACT: frozenset[str] = frozenset(
    {
        "import",
        "bank",
        "practice",
        "quiz",
        "questions",
        "question",
        "default",
        "untitled",
        "misc",
        "general",
        "题库",
        "综合",
        "综合考点",
        "默认",
        "默认分类",
        "未分类",
        "导入",
        "错题",
        "复习",
        "练习",
        "真题",
        "模拟题",
        "测试",
    }
)

_KNOWN_TECH_ASCII_TAGS: frozenset[str] = frozenset(
    {
        "python",
        "javascript",
        "typescript",
        "golang",
        "rust",
        "java",
        "c++",
        "sql",
        "sqlite",
        "postgres",
        "mysql",
        "redis",
        "mongodb",
        "docker",
        "kubernetes",
        "linux",
        "git",
        "react",
        "nextjs",
        "pytorch",
        "tensorflow",
        "numpy",
        "sympy",
        "tcp",
        "udp",
        "http",
        "https",
        "dns",
        "acid",
        "mvcc",
        "svd",
        "pca",
        "bfs",
        "dfs",
        "dp",
    }
)

_GENERIC_SECTION_RE = re.compile(
    r"^(?:第\s*[零一二三四五六七八九十百\d]+\s*[章节篇讲单元部分课回]|"
    r"(?:chapter|section|unit|part|lecture|lesson|module|week)\s*\d+|"
    r"§\s*\d+(?:\.\d+)*|"
    r"(?:课后|本章|随堂|阶段|综合|同步|强化)?(?:习题|练习题?|复习题|思考题|自测题?|测验|真题|模拟题))$",
    re.I,
)

_COARSE_UMBRELLA_TAGS: frozenset[str] = frozenset(
    {
        "数学",
        "高等数学",
        "微积分",
        "线性代数",
        "概率论",
        "概率论与数理统计",
        "数理统计",
        "大学物理",
        "物理",
        "化学",
        "生物",
        "计算机",
        "计算机基础",
        "操作系统",
        "计算机网络",
        "数据库",
        "数据结构",
        "数据结构与算法",
        "算法",
        "会计",
        "会计学",
        "注册会计师",
        "税法",
        "经济法",
        "审计",
        "财务管理",
        "法律",
        "法学",
        "法考",
        "民法",
        "刑法",
        "行政法",
        "医学",
        "临床医学",
        "西医综合",
        "判断推理",
        "言语理解与表达",
        "言语理解",
        "数量关系",
        "资料分析",
        "常识判断",
        "常识",
        "行测",
        "行政职业能力测验",
        "申论",
        "公考",
        "考研数学",
        "考研英语",
        "考研政治",
        "mathematics",
        "calculus",
        "linear algebra",
        "probability",
        "statistics",
        "physics",
        "computer science",
        "operating systems",
        "databases",
        "algorithms",
    }
)


def _strip_file_ext(text: str) -> str:
    cleaned = re.sub(
        r"\.(?:json|jsonl|csv|tsv|xlsx?|pdf|md|markdown|txt|docx?|apkg)$",
        "",
        str(text or "").strip(),
        flags=re.I,
    )
    return " ".join(cleaned.split())


def _is_noise_or_filename_tag(tag: str, material_title: str = "") -> bool:
    """Return True when `tag` is a filename stem, bare page/chapter index, or generic deck bucket."""
    ct = _strip_file_ext(tag)
    if len(ct) < 2 or _BARE_PAGE_RE.match(ct):
        return True
    low = ct.casefold()
    if low in _NOISE_TAG_EXACT:
        return True
    mat_stem = _strip_file_ext(material_title)
    if (
        mat_stem
        and _normalize_alias_key(ct)
        and _normalize_alias_key(ct) == _normalize_alias_key(mat_stem)
    ):
        return True
    # Pure ASCII filename/deck slugs like `GongkaoNaoku`, `kaogong-shuati`, `chapter_03_bank`
    if re.fullmatch(r"[A-Za-z0-9_.\-]+", ct) and low not in _KNOWN_TECH_ASCII_TAGS:
        has_camel = bool(re.search(r"[a-z][A-Z]", ct))
        has_slug_sep = "_" in ct or "-" in ct or bool(re.search(r"\d", ct))
        if has_camel or has_slug_sep or len(ct) >= 9:
            return True
    return False


def _match_fine_grained_subskill(
    *,
    section_title: str = "",
    question: str = "",
    explanation: str = "",
) -> str:
    probe = f"{section_title or ''}\n{question or ''}\n{(explanation or '')[:320]}"
    for label, pat in _RULE_TAXONOMY_PATTERNS:
        if pat.search(probe):
            return label
    return ""


def _normalize_alias_key(text: str) -> str:
    cleaned = re.sub(
        r"[\s`~*_#\[\](){}<>.,;:!?，。；：！？、\"'“”‘’\-—–/\\]+",
        "",
        (text or "").strip().casefold(),
    )
    return cleaned[:96]


def _kc_tokens(text: str) -> set[str]:
    cleaned = re.sub(
        r"[\$`~*_#\[\](){}<>.,;:!?，。；：！？、\"'“”‘’\-—–/\\]", " ", (text or "").casefold()
    )
    toks: set[str] = set()
    for w in re.findall(r"[a-z0-9]{2,}|[\u4e00-\u9fff]{2,}", cleaned):
        if re.fullmatch(r"[\u4e00-\u9fff]+", w):
            if len(w) == 2:
                toks.add(w)
            else:
                for i in range(len(w) - 1):
                    toks.add(w[i : i + 2])
        else:
            toks.add(w)
    return toks


def _has_contrast_conflict(a: str, b: str) -> bool:
    # 凑微分 is the standard Chinese name for integration by substitution.
    al, bl = (value.casefold().replace("凑微分", "换元积分") for value in (a, b))
    for left, right in _CONTRAST_CONCEPT_PAIRS:
        if (left in al and right in bl and right not in al and left not in bl) or (
            right in al and left in bl and left not in al and right not in bl
        ):
            return True
    return False


_CJK_STOP_CHARS = frozenset("的与和及中在之类问题法点型性")


def _cjk_content_chars(text: str) -> set[str]:
    return {ch for ch in re.findall(r"[\u4e00-\u9fff]", text or "") if ch not in _CJK_STOP_CHARS}


def _lexical_kc_similarity(a: str, b: str) -> float:
    if not a or not b or _has_contrast_conflict(a, b):
        return 0.0
    na, nb = _normalize_alias_key(a), _normalize_alias_key(b)
    if not na or not nb:
        return 0.0
    if na == nb:
        return 1.0
    ta, tb = _kc_tokens(a), _kc_tokens(b)
    if not ta or not tb:
        return 0.0
    inter = len(ta & tb)
    if inter == 0:
        return 0.0
    jaccard = inter / len(ta | tb)
    overlap_coef = inter / min(len(ta), len(tb))
    token_score = 0.55 * jaccard + 0.45 * overlap_coef

    ca, cb = _cjk_content_chars(a), _cjk_content_chars(b)
    if ca and cb:
        c_inter = len(ca & cb)
        c_dice = (2.0 * c_inter) / (len(ca) + len(cb))
        if inter >= 2 and c_inter >= 4 and overlap_coef >= 0.35:
            return round(max(token_score, c_dice), 4)
    return round(token_score, 4)


def classify_rule_based_kc(
    *,
    question: str = "",
    explanation: str = "",
    section_title: str = "",
    material_title: str = "",
    tags: list[str] | None = None,
) -> tuple[str, str]:
    """Round 68 P0.1 (Q1) + Round 69 P0.1 (Q4): Portable fine-grained sub-skill classifier.

    - Specific user/source sub-skill tags win first.
    - Filename stems / deck slugs (`GongkaoNaoku`, `chapter_03`) are discarded.
    - Coarse umbrella tags (`高等数学`, `判断推理`, `线性代数`) drill down through
      `_RULE_TAXONOMY_PATTERNS` so Reading Quizzes, AI Chat micro-cards, and imported
      exercise banks fuse onto one portable BKT sub-skill node.
    - Book/material prefix is ONLY attached when `section_title` is generic (`第一节`, `课后习题`)
      and no portable sub-skill matched (`Q4`).
    """
    clean_sec = " ".join(str(section_title or "").strip().split())
    clean_mat = _strip_file_ext(material_title)

    specific_tags: list[str] = []
    umbrella_tags: list[str] = []
    if tags:
        for t in tags:
            ct = " ".join(str(t or "").strip().split())
            if not ct or _is_noise_or_filename_tag(ct, clean_mat) or _GENERIC_SECTION_RE.match(ct):
                continue
            if ct.casefold() in _COARSE_UMBRELLA_TAGS:
                umbrella_tags.append(ct)
            else:
                specific_tags.append(ct)

    if specific_tags:
        return (specific_tags[0][:56], "rule")

    subskill = _match_fine_grained_subskill(
        section_title=clean_sec,
        question=question,
        explanation=explanation,
    )
    if subskill:
        return (subskill, "rule")

    if clean_sec and not _BARE_PAGE_RE.match(clean_sec):
        if _GENERIC_SECTION_RE.match(clean_sec):
            if clean_mat and not _is_noise_or_filename_tag(clean_mat):
                return (f"{clean_mat[:24]} › {clean_sec[:28]}", "file")
        elif not _is_noise_or_filename_tag(clean_sec, clean_mat):
            if clean_sec.casefold() in _COARSE_UMBRELLA_TAGS:
                umbrella_tags.append(clean_sec)
            else:
                return (clean_sec[:56], "rule")

    if umbrella_tags:
        return (umbrella_tags[0][:48], "coarse")

    if clean_mat and not _is_noise_or_filename_tag(clean_mat):
        return (clean_mat[:48], "file")

    # Last-resort extract concise subject phrase from question
    first_chunk = (
        re.sub(r"[\$`~*_#\[\](){}<>]", "", (question or "").strip()).splitlines()[0]
        if (question or "").strip()
        else ""
    )
    first_chunk = " ".join(first_chunk.split())[:28]
    return (first_chunk or "综合考点", "file")


def ensure_kc_registry_table(conn: sqlite3.Connection) -> None:
    # This runs inside notebook and review write transactions. executescript
    # would implicitly commit the caller's pending changes.
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS kc_registry (
            kc_id TEXT PRIMARY KEY,
            label TEXT NOT NULL,
            source_path_id TEXT NOT NULL DEFAULT '',
            updated_at REAL NOT NULL,
            initial_prior REAL,
            refinement_tier TEXT NOT NULL DEFAULT 'rule'
        )
        """
    )
    conn.execute("CREATE INDEX IF NOT EXISTS idx_kc_registry_label ON kc_registry(label)")
    from deeptutor.services.cognition.schema import ensure_cognition_schema

    ensure_cognition_schema(conn)
    cols = {row[1] for row in conn.execute("PRAGMA table_info(kc_registry)").fetchall()}
    for column, ddl in (
        ("initial_prior", "ALTER TABLE kc_registry ADD COLUMN initial_prior REAL"),
        (
            "refinement_tier",
            "ALTER TABLE kc_registry ADD COLUMN refinement_tier TEXT NOT NULL DEFAULT 'rule'",
        ),
    ):
        if column in cols:
            continue
        try:
            conn.execute(ddl)
        except sqlite3.OperationalError:
            # Another connection may have completed the same migration.
            if column not in {row[1] for row in conn.execute("PRAGMA table_info(kc_registry)")}:
                raise


def _match_mastery_kp_exact(raw_tag: str) -> tuple[str, str, str] | None:
    """Return `(kp_id, kp_name, book_id)` on exact ID or exact normalized name match."""
    clean = " ".join(str(raw_tag or "").strip().split())
    if not clean:
        return None
    norm = clean.casefold()
    try:
        from deeptutor.learning.storage import LearningStore
        from deeptutor.multi_user.learning_access import is_learning_path_allowed

        lstore = LearningStore()
        for tid in lstore.list_all()[:30]:
            if not tid or not lstore.exists(tid):
                continue
            if not is_learning_path_allowed(tid, lstore=lstore):
                continue
            prog = lstore.load(tid)
            if prog is None:
                continue
            for mod in prog.modules:
                for kp in mod.knowledge_points:
                    if kp.id.strip().casefold() == norm or kp.name.strip().casefold() == norm:
                        return (kp.id.strip(), kp.name.strip(), tid)
    except Exception:  # noqa: BLE001
        return None
    return None


_MACHINE_PAPER_KC_RE = re.compile(r"^paper:([^:\s]+):([A-Za-z0-9_.-]+)$", re.I)
_MACHINE_MEDIA_KC_RE = re.compile(r"^(?:video|reading|material):([^:\s]+):([A-Za-z0-9_.-]+)$", re.I)
_MACHINE_LECTURE_KC_RE = re.compile(r"^lecture\.llm\.(\d+)$", re.I)
_ARXIV_TAIL_RE = re.compile(r"(?:^|[\s_-])\d{4}\.\d{4,5}(?:v\d+)?$")
_AUTHOR_YEAR_TAIL_RE = re.compile(r"(?:^|\s)[A-Z][a-z]{1,18}(?:19|20)\d{2}$")
_COURSE_PREFIX_RE = re.compile(r"^[A-Za-z]\d{1,2}\s+(?=.{4,})")

PAPER_DIGEST_QUESTION_PREFIXES: tuple[str, ...] = (
    "【论文精读】",
    "【论文批判】",
    "【脉络定位】",
    "【图表证据",
    "【⚠️ 已撤稿】",
    "[Paper Recall]",
    "[Paper Critique]",
    "[Paper Context]",
    "[Paper Evidence",
    "[⚠️ RETRACTED]",
)


def is_paper_digest_question(question: str) -> bool:
    """Return True when a card stem is an auto-generated paper digest pseudo-QA card."""
    text = str(question or "").lstrip()
    return any(text.startswith(prefix) for prefix in PAPER_DIGEST_QUESTION_PREFIXES)


def paper_digest_entry_sql(conn: sqlite3.Connection, *, alias: str = "n") -> str:
    """Return a SQLite boolean expression matching auto-generated paper digest entries.

    Explicit user opt-in atomic concept cards created from highlighted theorems/formulas
    (e.g., ``source_kind='reading'`` with a genuine concept KC) do NOT match this predicate
    and continue flowing into FSRS review normally.
    """
    nb_cols = {
        str(row[1]) for row in conn.execute("PRAGMA table_info(notebook_entries)").fetchall()
    }
    clauses: list[str] = []
    if "knowledge_point_id" in nb_cols:
        clauses.append(f"lower(COALESCE({alias}.knowledge_point_id, '')) LIKE 'paper:%'")
    if "question" in nb_cols:
        clauses.extend(
            f"{alias}.question LIKE '{prefix}%'" for prefix in PAPER_DIGEST_QUESTION_PREFIXES
        )
    tables = {
        str(row[0])
        for row in conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table' "
            "AND name IN ('practice_staged_cards', 'kc_aliases', 'cognitive_kcs')"
        ).fetchall()
    }
    if "origin_ref" in nb_cols:
        clauses.append(f"lower(COALESCE({alias}.origin_ref, '')) = 'paper_closed_loop'")
    # The queue can read an older database before the first staged-card writer
    # migrates it. Keep notebook, origin and KC exclusions active independently.
    if (
        "practice_staged_cards" in tables
        and "id" in nb_cols
        and {"committed_entry_id", "source_kind"}
        <= {row[1] for row in conn.execute("PRAGMA table_info(practice_staged_cards)")}
    ):
        clauses.append(
            f"EXISTS (SELECT 1 FROM practice_staged_cards psc "
            f"WHERE psc.committed_entry_id = {alias}.id AND lower(COALESCE(psc.source_kind, '')) = 'paper')"
        )
    if "kc_aliases" in tables and "knowledge_point_id" in nb_cols:
        clauses.append(
            f"EXISTS (SELECT 1 FROM kc_aliases ka "
            f"WHERE ka.kc_id = {alias}.knowledge_point_id AND lower(COALESCE(ka.alias_norm, '')) LIKE 'paper:%')"
        )
    if "cognitive_kcs" in tables and "knowledge_point_id" in nb_cols:
        clauses.append(
            f"EXISTS (SELECT 1 FROM cognitive_kcs ck "
            f"WHERE ck.kc_id = {alias}.knowledge_point_id AND lower(COALESCE(ck.canonical_slug, '')) LIKE 'paper:%')"
        )
    if not clauses:
        return "(0)"
    return "(" + " OR ".join(clauses) + ")"


def exclude_paper_fsrs_entry_sql(conn: sqlite3.Connection, *, alias: str = "n") -> str:
    """Authoritative FSRS/Review exclusion predicate: blocks suppress_fsrs=1 and paper digest pseudo-QA."""
    nb_cols = {
        str(row[1]) for row in conn.execute("PRAGMA table_info(notebook_entries)").fetchall()
    }
    parts: list[str] = []
    if "suppress_fsrs" in nb_cols:
        parts.append(f"COALESCE({alias}.suppress_fsrs, 0) = 0")
    parts.append(f"NOT ({paper_digest_entry_sql(conn, alias=alias)})")
    return "(" + " AND ".join(parts) + ")"


def get_single_kc_p_mastery(
    conn: sqlite3.Connection,
    kc_id: str,
    *,
    now: float | None = None,
) -> float | None:
    """O(1) single-KC mastery lookup avoiding full-workspace compute_kc_mastery_states()."""
    clean_kc = str(kc_id or "").strip()
    if not clean_kc:
        return None
    moment = time.time() if now is None else float(now)
    try:
        from deeptutor.services.cognition.identity import follow_kc, scope_keys
        from deeptutor.services.cognition.store import _weights, retention_and_mastery

        tables = {
            str(r[0])
            for r in conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table' "
                "AND name IN ('learner_kc_state', 'cognitive_kcs')"
            ).fetchall()
        }
        if "cognitive_kcs" not in tables:
            return None
        user, workspace = scope_keys(None, None)
        canon_kc = follow_kc(conn, user, workspace, clean_kc) or clean_kc
        if "learner_kc_state" in tables:
            prev_factory = conn.row_factory
            conn.row_factory = sqlite3.Row
            try:
                row = conn.execute(
                    """SELECT s.*, k.display_name, k.initial_prior
                    FROM learner_kc_state s
                    JOIN cognitive_kcs k ON s.kc_id = k.kc_id
                    WHERE s.user_id = ? AND s.workspace_id = ? AND s.kc_id = ? AND k.deleted_at IS NULL
                    LIMIT 1""",
                    (user, workspace, canon_kc),
                ).fetchone()
            finally:
                conn.row_factory = prev_factory
            if row is not None:
                weights = _weights(conn)
                _, m_live = retention_and_mastery(dict(row), moment, weights)
                return round(float(m_live), 3)
        prior_row = conn.execute(
            "SELECT initial_prior FROM cognitive_kcs WHERE user_id = ? AND workspace_id = ? AND kc_id = ? AND deleted_at IS NULL LIMIT 1",
            (user, workspace, canon_kc),
        ).fetchone()
        if prior_row is not None and prior_row[0] is not None:
            return round(float(prior_row[0]), 3)
    except Exception as exc:  # noqa: BLE001
        logger.debug("Single-KC mastery lookup fallback: %s", exc)
    return None


def list_paper_digest_kc_ids(
    conn: sqlite3.Connection,
    *,
    user_id: str | None = None,
    workspace_id: str | None = None,
) -> set[str]:
    """Identify KC IDs belonging to auto-generated paper digest cards (`paper:*`)."""
    paper_kcs: set[str] = set()
    tables = {
        str(row[0])
        for row in conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table' "
            "AND name IN ('kc_aliases', 'cognitive_kcs', 'notebook_entries', 'practice_review_state', 'practice_staged_cards')"
        ).fetchall()
    }
    if "kc_aliases" in tables:
        if user_id and workspace_id:
            rows = conn.execute(
                "SELECT DISTINCT kc_id FROM kc_aliases WHERE user_id=? AND workspace_id=? AND lower(COALESCE(alias_norm, '')) LIKE 'paper:%'",
                (user_id, workspace_id),
            ).fetchall()
        else:
            rows = conn.execute(
                "SELECT DISTINCT kc_id FROM kc_aliases WHERE lower(COALESCE(alias_norm, '')) LIKE 'paper:%'"
            ).fetchall()
        for row in rows:
            if row[0]:
                paper_kcs.add(str(row[0]))
    if "cognitive_kcs" in tables:
        rows = conn.execute(
            "SELECT kc_id FROM cognitive_kcs WHERE lower(kc_id) LIKE 'paper:%' OR lower(COALESCE(display_name, '')) LIKE 'paper:%'"
        ).fetchall()
        for row in rows:
            if row[0]:
                paper_kcs.add(str(row[0]))
    if "notebook_entries" in tables:
        nb_cols = {
            str(row[1]) for row in conn.execute("PRAGMA table_info(notebook_entries)").fetchall()
        }
        if "knowledge_point_id" in nb_cols:
            digest_expr = paper_digest_entry_sql(conn, alias="n")
            if "practice_review_state" in tables:
                rows = conn.execute(
                    f"""
                    SELECT n.knowledge_point_id,
                           SUM(CASE WHEN NOT ({digest_expr}) AND COALESCE(r.suspended, 0) = 0 THEN 1 ELSE 0 END) AS non_digest_cnt,
                           SUM(CASE WHEN ({digest_expr}) THEN 1 ELSE 0 END) AS digest_cnt
                    FROM notebook_entries n
                    LEFT JOIN practice_review_state r ON r.entry_id = n.id
                    WHERE COALESCE(n.knowledge_point_id, '') != ''
                    GROUP BY n.knowledge_point_id
                    """  # nosec B608 - fixed static expressions
                ).fetchall()
            else:
                rows = conn.execute(
                    f"""
                    SELECT n.knowledge_point_id,
                           SUM(CASE WHEN NOT ({digest_expr}) THEN 1 ELSE 0 END) AS non_digest_cnt,
                           SUM(CASE WHEN ({digest_expr}) THEN 1 ELSE 0 END) AS digest_cnt
                    FROM notebook_entries n
                    WHERE COALESCE(n.knowledge_point_id, '') != ''
                    GROUP BY n.knowledge_point_id
                    """  # nosec B608 - fixed static expressions
                ).fetchall()
            for row in rows:
                kid = str(row[0] or "").strip()
                non_digest_cnt = int(row[1] or 0)
                digest_cnt = int(row[2] or 0)
                if kid and digest_cnt > 0 and non_digest_cnt == 0:
                    paper_kcs.add(kid)
    return paper_kcs


_PAPER_ASPECT_ZH: dict[str, str] = {
    "contribution": "核心贡献",
    "critique": "假设与局限",
    "context": "研究脉络",
    "figure": "图表证据",
    "method": "核心方法",
    "methods": "核心方法",
    "experiment": "实验结论",
    "results": "实验结论",
}
_PAPER_ASPECT_EN: dict[str, str] = {
    "contribution": "Core Contribution",
    "critique": "Assumptions & Critique",
    "context": "Research Context",
    "figure": "Figure Evidence",
    "method": "Core Method",
    "methods": "Core Method",
    "experiment": "Empirical Results",
    "results": "Empirical Results",
}


def _clean_kc_material_title(title: str, max_len: int = 24) -> str:
    """Turn a raw PDF/material filename like 'C1_FlashAttention2_Dao2023_2307.08691' into 'FlashAttention2'."""
    text = _strip_file_ext(" ".join(str(title or "").split()))
    if not text:
        return ""
    if "_" in text and " " not in text:
        text = text.replace("_", " ")
    text = re.sub(r"\s+", " ", text).strip()
    cleaned = _ARXIV_TAIL_RE.sub("", text).strip(" -_·:")
    if cleaned:
        text = cleaned
    cleaned = _AUTHOR_YEAR_TAIL_RE.sub("", text).strip(" -_·:")
    if cleaned:
        text = cleaned
    cleaned = _COURSE_PREFIX_RE.sub("", text).strip()
    if cleaned:
        text = cleaned
    if len(text) > max_len:
        text = text[: max_len - 1].rstrip(" -_·:,") + "…"
    return text


def is_machine_kc_label(label: str) -> bool:
    """Return True when a KC label is an internal machine key that should never render verbatim."""
    s = " ".join(str(label or "").split())
    if not s:
        return False
    return bool(
        _MACHINE_PAPER_KC_RE.match(s)
        or _MACHINE_MEDIA_KC_RE.match(s)
        or _MACHINE_LECTURE_KC_RE.match(s)
    )


def outline_topic_tag(heading: str, material_title: str) -> str:
    """Supply a human topic for the normal staged-card resolver, never a stored KC id."""
    label = " ".join(heading.split())
    # Staging accepts up to 120 characters. Avoid accidentally joining two long headings
    # by a clipped common prefix, or using a bare page, filename or machine identifier.
    if (
        not label
        or len(label) > 120
        or label.casefold().startswith(("kc_", "kc:", "kp_", "kp-", "sample."))
        or is_machine_kc_label(label)
        or _GENERIC_SECTION_RE.fullmatch(label)
        or _is_noise_or_filename_tag(label, material_title)
    ):
        return ""
    return label


def humanize_machine_kc_label(
    raw_label: str,
    *,
    material_title: str = "",
    section_title: str = "",
    language: str = "zh",
) -> str:
    """Convert internal machine keys (`paper:<id>:figure`, `lecture.llm.0`) into concise human labels."""
    s = " ".join(str(raw_label or "").split())
    if not s:
        return ""
    zh = str(language or "zh").lower().startswith("zh")
    short_title = _clean_kc_material_title(material_title)

    pm = _MACHINE_PAPER_KC_RE.match(s)
    if pm:
        aspect_raw = pm.group(2).strip().lower()
        aspect_map = _PAPER_ASPECT_ZH if zh else _PAPER_ASPECT_EN
        aspect = (
            aspect_map.get(aspect_raw) or aspect_raw.replace("_", " ").replace("-", " ").title()
        )
        prefix = short_title or ("论文精读" if zh else "Paper")
        return f"{prefix} · {aspect}"

    mm = _MACHINE_MEDIA_KC_RE.match(s)
    if mm:
        aspect_raw = mm.group(2).strip().lower()
        aspect_map = _PAPER_ASPECT_ZH if zh else _PAPER_ASPECT_EN
        aspect = (
            aspect_map.get(aspect_raw) or aspect_raw.replace("_", " ").replace("-", " ").title()
        )
        prefix = (
            short_title
            or _clean_kc_material_title(section_title)
            or ("资料精读" if zh else "Study")
        )
        return f"{prefix} · {aspect}"

    lm = _MACHINE_LECTURE_KC_RE.match(s)
    if lm:
        idx = int(lm.group(1)) + 1
        sec = _clean_kc_material_title(section_title, max_len=20)
        if sec:
            return sec
        prefix = short_title or ("视频精读" if zh else "Lecture")
        return f"{prefix} · {'要点' if zh else 'Key Point'} {idx}"

    return s


def assign_canonical_kc_in_conn(
    conn: sqlite3.Connection,
    *,
    raw_tag: str = "",
    question: str = "",
    explanation: str = "",
    section_title: str = "",
    material_title: str = "",
    tags: list[str] | None = None,
    mastery_path_id: str = "",
    refinement_tier: str = "",
    allow_mastery_lookup: bool = True,
) -> tuple[str, str]:
    """Assign a scoped immutable concept in the transaction that owns the entry."""
    from deeptutor.services.cognition.identity import resolve_or_mint_kc, scope_keys

    ensure_kc_registry_table(conn)
    user, workspace = scope_keys(None, None)
    raw = " ".join(str(raw_tag or "").split())
    from deeptutor.services.cognition.identity import follow_kc

    if raw and (known := follow_kc(conn, user, workspace, raw)):
        display = conn.execute(
            "SELECT display_name FROM cognitive_kcs WHERE kc_id=?", (known,)
        ).fetchone()[0]
        if is_machine_kc_label(display):
            healed = humanize_machine_kc_label(
                display,
                material_title=material_title,
                section_title=section_title,
            )
            if healed and healed != display:
                conn.execute(
                    "UPDATE cognitive_kcs SET display_name=?, updated_at=? WHERE kc_id=?",
                    (healed, time.time(), known),
                )
                conn.execute(
                    "UPDATE kc_registry SET label=?, updated_at=? WHERE kc_id=?",
                    (healed, time.time(), known),
                )
                display = healed
        return known, display
    local_objective = bool(re.fullmatch(r"kp[-_]\d+(?:[-_]\d+)*", raw, re.I))
    # Determine candidate label (explicit free-text tag -> noise/umbrella drill-down -> rule classifier)
    inferred_tier = refinement_tier
    candidate = "" if local_objective else raw
    if candidate and is_machine_kc_label(candidate):
        candidate = humanize_machine_kc_label(
            candidate,
            material_title=material_title,
            section_title=section_title,
        )
        if not inferred_tier:
            inferred_tier = "structured"
    if candidate and not candidate.casefold().startswith(("kc_", "kp_", "kp-", "sample.")):
        # Structured external taxonomy tags remain portable Anki tags and vault links.
        external_tag = (
            bool(re.fullmatch(r"[A-Za-z][A-Za-z0-9_-]*(?:\.[A-Za-z0-9_-]+)+", candidate))
            and _strip_file_ext(candidate) == candidate
            and candidate.casefold() != _strip_file_ext(material_title).casefold()
        )
        if not external_tag and _is_noise_or_filename_tag(candidate, material_title):
            candidate = ""
        elif candidate.casefold() in _COARSE_UMBRELLA_TAGS:
            drilled = _match_fine_grained_subskill(
                section_title=section_title,
                question=question,
                explanation=explanation,
            )
            if drilled:
                candidate = drilled
                if not inferred_tier:
                    inferred_tier = "rule"
            elif not inferred_tier:
                inferred_tier = "coarse"
    if not candidate:
        candidate, rule_tier = classify_rule_based_kc(
            question=question,
            explanation=explanation,
            section_title=section_title,
            material_title=material_title,
            tags=tags,
        )
        if not inferred_tier:
            inferred_tier = rule_tier
    if not candidate:
        return ("", "")
    if not inferred_tier:
        inferred_tier = "structured"

    label, tier = candidate, inferred_tier
    if tier not in {"user", "mastery", "structured", "llm", "rule", "coarse"}:
        tier = "rule"
    if local_objective and mastery_path_id and not label:
        label = raw
    kc = resolve_or_mint_kc(
        conn,
        user_id=user,
        workspace_id=workspace,
        label=label,
        path_id=mastery_path_id,
        objective_id=raw if mastery_path_id else "",
        refinement_tier=tier,
    )
    label = conn.execute("SELECT display_name FROM cognitive_kcs WHERE kc_id=?", (kc,)).fetchone()[
        0
    ]
    conn.execute(
        """INSERT INTO kc_registry(kc_id,label,source_path_id,updated_at,refinement_tier)
                 VALUES(?,?,?,?,?) ON CONFLICT(kc_id) DO UPDATE SET label=excluded.label""",
        (kc, label, mastery_path_id, time.time(), tier),
    )
    return kc, label


def resolve_canonical_kc_id(
    db_path: Path,
    *,
    raw_tag: str = "",
    question: str = "",
    explanation: str = "",
    section_title: str = "",
    material_title: str = "",
    tags: list[str] | None = None,
    mastery_path_id: str = "",
) -> tuple[str, str]:
    """Resolve a canonical `(kc_id, label)` ONCE at creation time and persist in `kc_registry`."""
    try:
        with closing(sqlite3.connect(db_path, timeout=6)) as conn, conn:
            kc_id, label = assign_canonical_kc_in_conn(
                conn,
                raw_tag=raw_tag,
                question=question,
                explanation=explanation,
                section_title=section_title,
                material_title=material_title,
                tags=tags,
                mastery_path_id=mastery_path_id,
            )
            conn.commit()
            return (kc_id, label)
    except sqlite3.Error as exc:
        logger.warning("Could not assign a knowledge component: %s", exc)
        return "", ""


def backfill_missing_kcs(
    db_path: Path,
    *,
    limit: int = 500,
    reclassify_coarse: bool = True,
    allowed_material_ids: set[str] | None = None,
) -> dict[str, Any]:
    """Round 68 P0.1 + Round 69 P0.1 (Q4): Instant Tier-1 backfill for untagged & noise/coarse-tagged entries."""
    if not db_path.exists():
        return {
            "updated": 0,
            "total_entries": 0,
            "tagged_entries": 0,
            "untagged_entries": 0,
            "coverage_pct": 100.0,
            "distinct_kcs": 0,
        }
    from deeptutor.multi_user.learning_access import notebook_entry_acl_sql

    acl_sql, acl_params = notebook_entry_acl_sql(allowed_material_ids, alias="n")
    updated = 0
    with closing(sqlite3.connect(db_path, timeout=6)) as conn, conn:
        conn.row_factory = sqlite3.Row
        conn.execute("BEGIN IMMEDIATE")
        ensure_kc_registry_table(conn)
        from deeptutor.services.cognition.identity import scope_keys
        from deeptutor.services.cognition.migration import migrate_workspace_cognition

        user, workspace = scope_keys(None, None)
        updated = migrate_workspace_cognition(conn, user_id=user, workspace_id=workspace)
        has_nb = conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='notebook_entries'"
        ).fetchone()
        if not has_nb:
            return {
                "updated": 0,
                "total_entries": 0,
                "tagged_entries": 0,
                "untagged_entries": 0,
                "coverage_pct": 100.0,
                "distinct_kcs": 0,
            }

        has_cat = conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='notebook_entry_categories'"
        ).fetchone()
        if reclassify_coarse:
            batch_limit = max(1, min(int(limit), 5000))
            cand_rows = conn.execute(
                f"""
                SELECT n.id, n.question, n.explanation, n.section_title, n.material_title,
                       n.mastery_path_id, n.knowledge_point_id,
                       r.label AS reg_label, r.refinement_tier AS reg_tier
                FROM notebook_entries n
                LEFT JOIN sessions s ON s.id = n.session_id
                LEFT JOIN kc_registry r ON r.kc_id = n.knowledge_point_id
                WHERE (n.session_id IS NULL OR s.deleted_at IS NULL)
                  AND (
                      TRIM(COALESCE(n.knowledge_point_id, '')) = ''
                      OR COALESCE(r.refinement_tier, '') IN ('file', 'coarse', 'rule')
                  )
                  {acl_sql}
                ORDER BY n.id ASC
                """,  # nosec B608 - fixed scope SQL; values bound
                acl_params,
            )
            rows = []
            for cr in cand_rows:
                cur_kp = str(cr["knowledge_point_id"] or "").strip()
                tier = str(cr["reg_tier"] or "")
                lbl = str(cr["reg_label"] or "").strip()
                mat = str(cr["material_title"] or "")
                if (
                    not cur_kp
                    or tier in ("file", "coarse")
                    or _is_noise_or_filename_tag(lbl, mat)
                    or lbl.casefold() in _COARSE_UMBRELLA_TAGS
                ):
                    rows.append(cr)
                    if len(rows) >= batch_limit:
                        break
            cand_rows.close()
        else:
            rows = conn.execute(
                f"""
                SELECT n.id, n.question, n.explanation, n.section_title, n.material_title,
                       n.mastery_path_id, n.knowledge_point_id
                FROM notebook_entries n
                LEFT JOIN sessions s ON s.id = n.session_id
                WHERE (n.session_id IS NULL OR s.deleted_at IS NULL)
                  AND TRIM(COALESCE(n.knowledge_point_id, '')) = ''
                  {acl_sql}
                ORDER BY n.id ASC
                LIMIT ?
                """,  # nosec B608 - fixed scope SQL; values bound
                (*acl_params, max(1, min(int(limit), 5000))),
            ).fetchall()

        tags_by_entry: dict[int, list[str]] = {}
        if rows and has_cat:
            eids = [int(r["id"]) for r in rows]
            placeholders = ",".join("?" for _ in eids)
            for cr in conn.execute(
                f"""SELECT ec.entry_id, c.name
                    FROM notebook_entry_categories ec
                    JOIN notebook_categories c ON c.id = ec.category_id
                    WHERE ec.entry_id IN ({placeholders})""",  # nosec B608
                tuple(eids),
            ).fetchall():
                tags_by_entry.setdefault(int(cr["entry_id"]), []).append(str(cr["name"]))

        for r in rows:
            eid = int(r["id"])
            old_kp = str(r["knowledge_point_id"] or "").strip()
            kc_id, _ = assign_canonical_kc_in_conn(
                conn,
                raw_tag="",
                question=str(r["question"] or ""),
                explanation=str(r["explanation"] or ""),
                section_title=str(r["section_title"] or ""),
                material_title=str(r["material_title"] or ""),
                tags=tags_by_entry.get(eid) or [],
                mastery_path_id=str(r["mastery_path_id"] or ""),
                allow_mastery_lookup=True,
            )
            if kc_id and kc_id != old_kp:
                conn.execute(
                    "UPDATE notebook_entries SET knowledge_point_id = ? WHERE id = ?",
                    (kc_id, eid),
                )
                updated += 1

        stats = conn.execute(
            f"""
            SELECT
                COUNT(*) AS total,
                SUM(CASE WHEN TRIM(COALESCE(n.knowledge_point_id, '')) != '' THEN 1 ELSE 0 END) AS tagged,
                COUNT(DISTINCT CASE WHEN TRIM(COALESCE(n.knowledge_point_id, '')) != '' THEN n.knowledge_point_id END) AS distinct_kcs
            FROM notebook_entries n
            LEFT JOIN sessions s ON s.id = n.session_id
            WHERE (n.session_id IS NULL OR s.deleted_at IS NULL)
              {acl_sql}
            """,  # nosec B608 - fixed scope SQL; values bound
            acl_params,
        ).fetchone()
        conn.commit()

    total = int(stats["total"] or 0) if stats else 0
    tagged = int(stats["tagged"] or 0) if stats else 0
    distinct_kcs = int(stats["distinct_kcs"] or 0) if stats else 0
    untagged = max(0, total - tagged)
    cov = round((tagged / total) * 100.0, 1) if total > 0 else 100.0
    return {
        "updated": updated,
        "total_entries": total,
        "tagged_entries": tagged,
        "untagged_entries": untagged,
        "coverage_pct": cov,
        "distinct_kcs": distinct_kcs,
    }


async def refine_kcs_with_llm(
    db_path: Path,
    *,
    batch_size: int = 20,
    language: str = "zh",
    allowed_material_ids: set[str] | None = None,
) -> dict[str, Any]:
    """Round 68 P0.1 (Q1): Background Tier-2 LLM clustering refinement (KCluster / Moore L@S 2024).

    Refines coarse `'rule'` / `'file'` tagged entries against existing canonical `kc_registry` labels
    in one JSON batch call when a model is configured, preserving reversible `kc_aliases`.
    """
    from .closed_loop_engine import _call_llm_json

    if not db_path.exists():
        return {"refined": 0, "skipped_reason": "db_missing"}

    from deeptutor.multi_user.learning_access import notebook_entry_acl_sql

    acl_sql, acl_params = notebook_entry_acl_sql(allowed_material_ids, alias="n")

    with closing(sqlite3.connect(db_path, timeout=6)) as conn, conn:
        conn.row_factory = sqlite3.Row
        ensure_kc_registry_table(conn)
        candidates = conn.execute(
            f"""
            SELECT n.id, n.question, n.knowledge_point_id, n.updated_at, r.label AS current_label
            FROM notebook_entries n
            LEFT JOIN sessions s ON s.id = n.session_id
            LEFT JOIN kc_registry r ON r.kc_id = n.knowledge_point_id
            WHERE (n.session_id IS NULL OR s.deleted_at IS NULL)
              AND (r.refinement_tier IN ('rule', 'file') OR r.kc_id IS NULL)
              {acl_sql}
            ORDER BY n.updated_at DESC, n.id DESC
            LIMIT ?
            """,  # nosec B608 - fixed scope SQL; values bound
            (*acl_params, max(1, min(int(batch_size), 40))),
        ).fetchall()
        existing_labels = [
            str(r["label"])
            for r in conn.execute(
                "SELECT label FROM kc_registry WHERE length(label) >= 2 ORDER BY updated_at DESC LIMIT 40"
            ).fetchall()
        ]
    if not candidates:
        return {"refined": 0, "skipped_reason": "nothing_to_refine"}

    is_zh = str(language or "zh").lower().startswith("zh")
    sys_prompt = (
        "你是教育知识图谱标注专家（参考 KCluster 知识点聚类）。"
        "请为每道题分配最精准的细粒度知识点标签（4-14字），优先复用已有标准标签列表中的同义概念，"
        "严格区分易混概念对（如互斥≠独立、条件概率≠全概率、正当防卫≠紧急避险）。"
        '仅输出 JSON: {"assignments":[{"entry_id":123,"kc_label":"..."}]}'
        if is_zh
        else (
            "You are an educational Knowledge Component (KC) tagging specialist (KCluster). "
            "Assign each item a concise fine-grained KC label (2-6 words), reusing existing canonical labels "
            "when semantically identical while never merging contrasting concepts. "
            'Output ONLY JSON: {"assignments":[{"entry_id":123,"kc_label":"..."}]}'
        )
    )
    items_payload = [
        {
            "entry_id": int(r["id"]),
            "current_kc": str(r["current_label"] or r["knowledge_point_id"] or ""),
            "question": str(r["question"] or "")[:240],
        }
        for r in candidates
    ]
    user_prompt = json.dumps(
        {"existing_canonical_kcs": existing_labels, "items": items_payload},
        ensure_ascii=False,
    )
    parsed = await _call_llm_json(
        sys_prompt,
        user_prompt,
        timeout_sec=14.0,
    )
    if not isinstance(parsed, dict) or not isinstance(parsed.get("assignments"), list):
        return {"refined": 0, "skipped_reason": "llm_unavailable_or_invalid"}

    snapshots = {int(row["id"]): row for row in candidates}
    refined = 0
    with closing(sqlite3.connect(db_path, timeout=6)) as conn, conn:
        conn.execute("BEGIN IMMEDIATE")
        ensure_kc_registry_table(conn)
        for item in parsed["assignments"]:
            if not isinstance(item, dict):
                continue
            try:
                eid = int(item.get("entry_id"))
            except (TypeError, ValueError):
                continue
            previous = snapshots.get(eid)
            if previous is None:
                continue
            new_label = " ".join(str(item.get("kc_label") or "").strip().split())[:56]
            if len(new_label) < 2:
                continue
            current = conn.execute(
                """SELECT 1 FROM notebook_entries n LEFT JOIN sessions s ON s.id = n.session_id
                   WHERE n.id = ? AND n.updated_at = ? AND n.knowledge_point_id IS ?
                     AND (n.session_id IS NULL OR s.deleted_at IS NULL)""",
                (eid, previous["updated_at"], previous["knowledge_point_id"]),
            ).fetchone()
            if current is None:
                continue
            kc_id, _ = assign_canonical_kc_in_conn(
                conn,
                raw_tag=new_label,
                refinement_tier="llm",
                allow_mastery_lookup=True,
            )
            if kc_id and kc_id != previous["knowledge_point_id"]:
                conn.execute(
                    "UPDATE notebook_entries SET knowledge_point_id = ?, updated_at = ? WHERE id = ?",
                    (kc_id, time.time(), eid),
                )
                refined += 1
        conn.commit()
    return {"refined": refined, "attempted": len(candidates)}


def retag_entry_kc(
    db_path: Path,
    *,
    entry_id: int,
    kc_label: str = "",
    kc_id: str = "",
    grade_band: str | None = None,
    subject_id: str | None = None,
    module_id: str | None = None,
    merge_old_alias: bool = False,
    merge_old_kc: bool = False,
    allowed_material_ids: set[str] | None = None,
) -> dict[str, Any]:
    from deeptutor.learning.atlas.loader import get_atlas_registry
    from deeptutor.multi_user.learning_access import (
        assigned_reading_material_ids,
        notebook_entry_acl_sql,
    )
    from deeptutor.services.cognition.identity import (
        follow_kc,
        normalize_label,
        resolve_or_mint_kc,
        scope_keys,
    )
    from deeptutor.services.cognition.practice import assert_entry_accessible
    from deeptutor.services.cognition.schema import project_stem_atlas_to_cognition
    from deeptutor.services.cognition.store import rebuild_kc_projections
    from deeptutor.services.practice.taxonomy import (
        STEM_SUBJECT_GRADE_BAND,
        resolve_entry_taxonomy_in_conn,
    )
    from deeptutor.services.storage.sqlite_conn import open_sqlite

    allowed = (
        allowed_material_ids
        if allowed_material_ids is not None
        else assigned_reading_material_ids()
    )
    acl_sql, acl_params = notebook_entry_acl_sql(allowed, alias="n")
    user, workspace = scope_keys(None, None)
    with open_sqlite(db_path) as conn:
        conn.execute("BEGIN IMMEDIATE")
        entry = assert_entry_accessible(conn, entry_id)
        if (
            allowed is not None
            and conn.execute(
                # Only the notebook grant predicate varies. Material and entry IDs are bound parameters.
                f"SELECT 1 FROM notebook_entries n WHERE n.id = ?{acl_sql}",  # nosec B608
                (entry_id, *acl_params),
            ).fetchone()
            is None
        ):
            raise PermissionError("This card's source material is no longer assigned.")
        ensure_kc_registry_table(conn)
        old = entry.get("knowledge_point_id") or ""
        clean_kc_arg = str(kc_id or "").strip()
        new = follow_kc(conn, user, workspace, clean_kc_arg) if clean_kc_arg else None
        if clean_kc_arg and not new:
            legacy = conn.execute(
                """SELECT kc_id FROM kc_aliases WHERE user_id=? AND workspace_id=? AND alias_norm=?
                AND alias_kind='legacy_kc_id'""",
                (user, workspace, normalize_label(clean_kc_arg)),
            ).fetchone()
            new = follow_kc(conn, user, workspace, legacy[0]) if legacy else None
        registry = get_atlas_registry()
        atlas_kc_map = {kc.atlas_kc_id.casefold(): kc for kc in registry.iter_all_kcs()}
        if clean_kc_arg and not new:
            atlas_spec = atlas_kc_map.get(clean_kc_arg.casefold())
            if atlas_spec is not None:
                project_stem_atlas_to_cognition(
                    conn,
                    user_id=user,
                    workspace_id=workspace,
                    registry=registry,
                    kc_ids=None if workspace == "default" else [atlas_spec.atlas_kc_id],
                )
                new = follow_kc(conn, user, workspace, atlas_spec.atlas_kc_id.casefold())
        if clean_kc_arg and not new:
            raise LookupError("Unknown knowledge component in this workspace")
        clean = " ".join(str(kc_label).split())[:64]
        now = time.time()
        label = ""
        if new or clean:
            new = new or resolve_or_mint_kc(
                conn, user_id=user, workspace_id=workspace, label=clean, refinement_tier="user"
            )
            lbl_row = conn.execute(
                "SELECT display_name FROM cognitive_kcs WHERE kc_id=?", (new,)
            ).fetchone()
            label = lbl_row[0] if lbl_row else (clean or new)
        else:
            new = old
            if new:
                lbl_row = conn.execute(
                    "SELECT display_name FROM cognitive_kcs WHERE kc_id=?", (new,)
                ).fetchone()
                label = lbl_row[0] if lbl_row else new

        nb_cols = {
            str(r[1]) for r in conn.execute("PRAGMA table_info(notebook_entries)").fetchall()
        }
        atlas_spec = atlas_kc_map.get(new.casefold()) if new else None
        if atlas_spec is not None:
            inferred_gb = atlas_spec.grade_band
            inferred_subj = atlas_spec.subject_id
            inferred_mod = atlas_spec.module_id
        else:
            res_gb, res_subj, res_mod, _, _ = resolve_entry_taxonomy_in_conn(
                conn, {**entry, "knowledge_point_id": new}
            )
            inferred_gb, inferred_subj, inferred_mod = res_gb, res_subj, res_mod

        resolved_subj = str(subject_id).strip()[:128] if subject_id is not None else inferred_subj
        if grade_band is not None:
            resolved_gb = str(grade_band).strip()[:32]
        elif subject_id is not None and resolved_subj in STEM_SUBJECT_GRADE_BAND:
            resolved_gb = STEM_SUBJECT_GRADE_BAND[resolved_subj]
        elif subject_id is not None and (
            resolved_subj.startswith(("course:", "material:", "category:")) or resolved_subj == ""
        ):
            resolved_gb = "custom"
        else:
            resolved_gb = inferred_gb
        resolved_mod = (
            str(module_id).strip()[:128]
            if module_id is not None
            else (inferred_mod if (subject_id is None or resolved_subj == inferred_subj) else "")
        )

        if {
            "grade_band",
            "subject_id",
            "module_id",
            "taxonomy_source",
            "taxonomy_updated_at",
        }.issubset(nb_cols):
            conn.execute(
                """UPDATE notebook_entries
                   SET knowledge_point_id=?, grade_band=?, subject_id=?, module_id=?,
                       taxonomy_source='manual', taxonomy_updated_at=?, updated_at=?
                   WHERE id=?""",
                (new, resolved_gb, resolved_subj, resolved_mod, now, now, entry_id),
            )
        else:
            conn.execute(
                "UPDATE notebook_entries SET knowledge_point_id=?,updated_at=? WHERE id=?",
                (new, now, entry_id),
            )
        if new:
            conn.execute(
                """INSERT INTO kc_registry(kc_id,label,updated_at,refinement_tier) VALUES(?,?,?,'user')
                            ON CONFLICT(kc_id) DO UPDATE SET label=excluded.label, refinement_tier='user'""",
                (new, label or new, now),
            )
        merged = 0
        if old and old != new and (merge_old_alias or merge_old_kc):
            if allowed is not None:
                raise PermissionError("Merging a concept requires the full workspace grant")
            prior = follow_kc(conn, user, workspace, old)
            if prior:
                if conn.execute(
                    """SELECT 1 FROM kc_graph_edges WHERE user_id=? AND workspace_id=? AND
                    edge_type='contrast_confused_with' AND deleted_at IS NULL AND
                    ((src_kc_id=? AND dst_kc_id=?) OR (src_kc_id=? AND dst_kc_id=?))""",
                    (user, workspace, prior, new, new, prior),
                ).fetchone():
                    raise ValueError("Contrasting concepts cannot be merged")
                old_label = conn.execute(
                    "SELECT display_name FROM cognitive_kcs WHERE kc_id=?", (prior,)
                ).fetchone()[0]
                if _has_contrast_conflict(old_label, label):
                    raise ValueError("Contrasting concepts cannot be merged")
                conn.execute(
                    "UPDATE cognitive_kcs SET status='merged',merged_into_kc_id=?,updated_at=? WHERE kc_id=?",
                    (new, now, prior),
                )
                domain = conn.execute(
                    "SELECT domain_tag FROM cognitive_kcs WHERE kc_id=?", (prior,)
                ).fetchone()[0]
                conn.execute(
                    """INSERT INTO kc_aliases(user_id,workspace_id,domain_tag,alias_norm,kc_id,alias_kind,created_at,updated_at)
                    VALUES(?,?,?,?,?,'user_correction',?,?) ON CONFLICT(user_id,workspace_id,domain_tag,alias_norm,alias_kind)
                    DO UPDATE SET kc_id=excluded.kc_id,updated_at=excluded.updated_at""",
                    (user, workspace, domain, normalize_label(old_label), new, now, now),
                )
                # The immutable ledger retains its original KC; its historical identity redirects during replay.
                conn.execute(
                    """INSERT OR IGNORE INTO kc_objective_links(user_id,workspace_id,path_id,objective_id,kc_id,created_at,updated_at)
                      SELECT user_id,workspace_id,path_id,objective_id,?,created_at,? FROM kc_objective_links WHERE kc_id=?""",
                    (new, now, prior),
                )
                state = rebuild_kc_projections(
                    conn, user_id=user, workspace_id=workspace, kc_id=new
                )
                if state["last_event_id"]:
                    for path, objective in conn.execute(
                        "SELECT path_id,objective_id FROM kc_objective_links WHERE kc_id=?", (new,)
                    ):
                        conn.execute(
                            """INSERT OR REPLACE INTO cognitive_projection_outbox(user_id,workspace_id,target_store,target_id,event_id,payload_json,created_at)
                            VALUES(?,?,'mastery_sqlite',?,?,?,?)""",
                            (
                                user,
                                workspace,
                                json.dumps([path, objective]),
                                state["last_event_id"],
                                json.dumps(
                                    {"kc_id": new, "path_id": path, "objective_id": objective}
                                ),
                                now,
                            ),
                        )
                merged = conn.execute(
                    "UPDATE notebook_entries SET knowledge_point_id=?,updated_at=? WHERE knowledge_point_id=?",
                    (new, now, old),
                ).rowcount
    if old and old != new and (merge_old_alias or merge_old_kc):
        from deeptutor.services.cognition.outbox import drain_cognitive_outbox

        drain_cognitive_outbox(db_path, user_id=user, workspace_id=workspace)
    return {
        "entry_id": entry_id,
        "kc_id": new,
        "kc_label": label,
        "previous_kc_id": old,
        "grade_band": resolved_gb,
        "subject_id": resolved_subj,
        "module_id": resolved_mod,
        "taxonomy_source": "manual",
        "alias_recorded": bool(merged or (old != new and (merge_old_alias or merge_old_kc))),
        "merged_siblings": merged,
    }


def list_canonical_kcs(
    db_path: Path,
    *,
    limit: int = 200,
    allowed_material_ids: set[str] | None = None,
) -> dict[str, Any]:
    """Round 68 P0.1: Return canonical KC registry with live entry counts and coverage telemetry."""
    if not db_path.exists():
        return {
            "kcs": [],
            "coverage": {
                "total_entries": 0,
                "tagged_entries": 0,
                "untagged_entries": 0,
                "coverage_pct": 100.0,
            },
        }
    from deeptutor.multi_user.learning_access import notebook_entry_acl_sql

    with closing(sqlite3.connect(db_path, timeout=6)) as conn, conn:
        conn.row_factory = sqlite3.Row
        ensure_kc_registry_table(conn)
        has_nb = conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='notebook_entries'"
        ).fetchone()
        if not has_nb:
            return {
                "kcs": [],
                "coverage": {
                    "total_entries": 0,
                    "tagged_entries": 0,
                    "untagged_entries": 0,
                    "coverage_pct": 100.0,
                },
            }
        from deeptutor.multi_user.learning_access import assigned_reading_material_ids
        from deeptutor.services.cognition.identity import scope_keys

        allowed = (
            allowed_material_ids
            if allowed_material_ids is not None
            else assigned_reading_material_ids()
        )
        acl_sql, acl_params = notebook_entry_acl_sql(allowed, alias="n")
        user, workspace = scope_keys(None, None)
        permitted = None if allowed is None else json.dumps(sorted(allowed))
        counts = {
            str(r["kc_id"]): int(r["cnt"])
            for r in conn.execute(
                # Only the notebook grant predicate varies. Material and entry IDs are bound parameters.
                f"""
                SELECT n.knowledge_point_id AS kc_id, COUNT(*) AS cnt
                FROM notebook_entries n
                LEFT JOIN sessions s ON s.id = n.session_id
                WHERE (n.session_id IS NULL OR s.deleted_at IS NULL)
                  AND TRIM(COALESCE(n.knowledge_point_id, '')) != ''
                  {acl_sql}
                GROUP BY n.knowledge_point_id
                """,  # nosec B608
                acl_params,
            ).fetchall()
        }
        reg_rows = conn.execute(
            """SELECT k.kc_id,k.display_name AS label,COALESCE(r.source_path_id,'') AS source_path_id,k.refinement_tier,k.updated_at
                FROM cognitive_kcs k LEFT JOIN kc_registry r USING(kc_id) WHERE k.user_id=? AND k.workspace_id=? AND k.status='active'
                 AND (? IS NULL OR k.kc_id IN (SELECT value FROM json_each(?))) ORDER BY k.updated_at DESC LIMIT ?""",
            (user, workspace, permitted, json.dumps(list(counts)), max(1, min(int(limit), 500))),
        ).fetchall()
        kcs = []
        seen: set[str] = set()
        for r in reg_rows:
            kid = str(r["kc_id"])
            if allowed is not None and kid not in counts:
                continue
            seen.add(kid)
            raw_lbl = str(r["label"])
            if is_machine_kc_label(raw_lbl):
                m_row = conn.execute(
                    "SELECT material_title, section_title FROM notebook_entries WHERE knowledge_point_id=? AND (material_title != '' OR section_title != '') LIMIT 1",
                    (kid,),
                ).fetchone()
                raw_lbl = humanize_machine_kc_label(
                    raw_lbl,
                    material_title=str(m_row["material_title"] or "") if m_row else "",
                    section_title=str(m_row["section_title"] or "") if m_row else "",
                )
            kcs.append(
                {
                    "kc_id": kid,
                    "label": raw_lbl,
                    "source_path_id": str(r["source_path_id"] or ""),
                    "refinement_tier": str(r["refinement_tier"] or "rule"),
                    "entry_count": counts.get(kid, 0),
                }
            )
        for kid, cnt in counts.items():
            if kid not in seen:
                kcs.append(
                    {
                        "kc_id": kid,
                        "label": humanize_machine_kc_label(kid),
                        "source_path_id": "",
                        "refinement_tier": "legacy",
                        "entry_count": cnt,
                    }
                )
        kcs.sort(key=lambda item: (-int(item["entry_count"]), item["label"]))

        tot_row = conn.execute(
            # Only the notebook grant predicate varies. Material and entry IDs are bound parameters.
            f"""
            SELECT
                COUNT(*) AS total,
                SUM(CASE WHEN TRIM(COALESCE(n.knowledge_point_id, '')) != '' THEN 1 ELSE 0 END) AS tagged
            FROM notebook_entries n
            LEFT JOIN sessions s ON s.id = n.session_id
            WHERE (n.session_id IS NULL OR s.deleted_at IS NULL)
                  {acl_sql}
            """,  # nosec B608
            acl_params,
        ).fetchone()
    total = int(tot_row["total"] or 0) if tot_row else 0
    tagged = int(tot_row["tagged"] or 0) if tot_row else 0
    return {
        "kcs": kcs,
        "coverage": {
            "total_entries": total,
            "tagged_entries": tagged,
            "untagged_entries": max(0, total - tagged),
            "coverage_pct": round((tagged / total) * 100.0, 1) if total > 0 else 100.0,
        },
    }


def fit_kc_bkt_params_em(
    obs: list[tuple[float, bool, float, bool]],
    *,
    prior_init: float = BKT_P_INIT,
) -> tuple[float, float, float]:
    """Round 66 P1.1: Fit `(p_init, p_learn, p_slip)` per KC via Baum-Welch EM when `>= 15`
    verified observations exist, shrunk toward hierarchical priors `(prior_init, BKT_P_LEARN, BKT_P_SLIP)`."""
    n = len(obs)
    base_init = min(0.80, max(0.05, float(prior_init)))
    if n < 15:
        return (base_init, BKT_P_LEARN, BKT_P_SLIP)

    p_i = base_init
    p_l = BKT_P_LEARN
    p_s = BKT_P_SLIP

    for _ in range(12):
        # Forward pass over hidden binary state K_t in {0, 1}
        alpha: list[tuple[float, float]] = []
        scales: list[float] = []
        for idx, (_, corr, _, is_gen) in enumerate(obs):
            p_g = BKT_P_GUESS_GEN if is_gen else BKT_P_GUESS_MCQ
            e0 = p_g if corr else (1.0 - p_g)
            e1 = (1.0 - p_s) if corr else p_s
            if idx == 0:
                u0 = (1.0 - p_i) * e0
                u1 = p_i * e1
            else:
                a0_prev, a1_prev = alpha[-1]
                pred0 = a0_prev * (1.0 - p_l)
                pred1 = a0_prev * p_l + a1_prev
                u0 = pred0 * e0
                u1 = pred1 * e1
            sc = max(1e-12, u0 + u1)
            alpha.append((u0 / sc, u1 / sc))
            scales.append(sc)

        # Backward pass
        beta: list[tuple[float, float]] = [(1.0, 1.0)] * n
        for idx in range(n - 2, -1, -1):
            _, corr_next, _, is_gen_next = obs[idx + 1]
            p_g = BKT_P_GUESS_GEN if is_gen_next else BKT_P_GUESS_MCQ
            e0 = p_g if corr_next else (1.0 - p_g)
            e1 = (1.0 - p_s) if corr_next else p_s
            b0_next, b1_next = beta[idx + 1]
            sc_next = scales[idx + 1]
            b0 = ((1.0 - p_l) * e0 * b0_next + p_l * e1 * b1_next) / sc_next
            b1 = (e1 * b1_next) / sc_next
            beta[idx] = (b0, b1)

        gamma1: list[float] = []
        for idx in range(n):
            g0 = alpha[idx][0] * beta[idx][0]
            g1 = alpha[idx][1] * beta[idx][1]
            denom = max(1e-12, g0 + g1)
            gamma1.append(g1 / denom)

        # M-step updates
        p_i_mle = min(0.85, max(0.05, gamma1[0]))
        trans_num = 0.0
        trans_den = 0.0
        for idx in range(n - 1):
            a0 = alpha[idx][0]
            _, corr_next, _, is_gen_next = obs[idx + 1]
            e1 = (1.0 - p_s) if corr_next else p_s
            xi_01 = (a0 * p_l * e1 * beta[idx + 1][1]) / scales[idx + 1]
            trans_num += xi_01
            trans_den += max(0.0, 1.0 - gamma1[idx])
        p_l_mle = min(0.65, max(0.04, trans_num / trans_den)) if trans_den > 1e-6 else BKT_P_LEARN

        slip_num = sum(gamma1[idx] * (0.0 if obs[idx][1] else 1.0) for idx in range(n))
        slip_den = sum(gamma1)
        p_s_mle = min(0.30, max(0.02, slip_num / slip_den)) if slip_den > 1e-6 else BKT_P_SLIP

        # Empirical-Bayes hierarchical shrinkage toward population prior
        w = n / (n + 15.0)
        p_i = w * p_i_mle + (1.0 - w) * base_init
        p_l = w * p_l_mle + (1.0 - w) * BKT_P_LEARN
        p_s = w * p_s_mle + (1.0 - w) * BKT_P_SLIP

    return (round(p_i, 4), round(p_l, 4), round(p_s, 4))


def _sigmoid(x: float) -> float:
    clamped = max(-30.0, min(30.0, float(x)))
    return 1.0 / (1.0 + math.exp(-clamped))


def _logit(p: float) -> float:
    clamped = min(1.0 - 1e-6, max(1e-6, float(p)))
    return math.log(clamped / (1.0 - clamped))


def _compute_kc_confidence_safe(
    *,
    p_known: float = 0.0,
    elapsed_days: float | None = None,
    stability_days: float | None = None,
    verified_attempts: int = 0,
    assisted_attempts: int = 0,
    delayed_verified: bool = False,
    pending_confirmation: bool = False,
    cbm_brier: float | None = None,
    overconfident_rate: float = 0.0,
    recent_lapses: int = 0,
) -> dict[str, Any]:
    """Delegate to `deeptutor.learning.confidence.compute_kc_confidence` with a 4D continuous fallback."""
    try:
        from deeptutor.learning.confidence import compute_kc_confidence

        return compute_kc_confidence(
            p_known=p_known,
            elapsed_days=elapsed_days,
            stability_days=stability_days,
            verified_attempts=verified_attempts,
            assisted_attempts=assisted_attempts,
            delayed_verified=delayed_verified,
            pending_confirmation=pending_confirmation,
            cbm_brier=cbm_brier,
            overconfident_rate=overconfident_rate,
            recent_lapses=recent_lapses,
        )
    except ImportError:
        pass

    f_mastery = min(1.0, max(0.0, float(p_known or 0.0)))
    if stability_days is not None and float(stability_days) > 0.0:
        eff_elapsed = max(0.0, float(elapsed_days or 0.0))
        f_fresh = float(compute_retrievability(eff_elapsed, float(stability_days)))
    elif elapsed_days is not None and float(elapsed_days) > 0.0:
        f_fresh = math.exp(-max(0.0, float(elapsed_days)) / 14.0)
    else:
        f_fresh = 0.85 if (verified_attempts > 0 or assisted_attempts > 0) else 0.50

    eff_n = (
        max(0.0, float(verified_attempts))
        + (0.75 if delayed_verified else 0.0)
        + 0.15 * min(3, max(0, int(assisted_attempts)))
    )
    f_evidence = 1.0 - math.exp(-0.55 * eff_n)
    if pending_confirmation:
        f_evidence *= 0.72
    if assisted_attempts > 0 and verified_attempts == 0:
        f_evidence = min(f_evidence, 0.45)

    f_calib = 1.0
    if cbm_brier is not None:
        f_calib *= max(0.15, 1.0 - 0.65 * max(0.0, float(cbm_brier)))
    f_calib *= max(0.20, 1.0 - 0.50 * max(0.0, min(1.0, float(overconfident_rate or 0.0))))
    f_calib *= math.exp(-0.25 * max(0, int(recent_lapses or 0)))

    score = round(
        min(1.0, max(0.0, 0.35 * f_mastery + 0.25 * f_fresh + 0.25 * f_evidence + 0.15 * f_calib)),
        4,
    )
    tier = "high" if score >= 0.78 else ("medium" if score >= 0.48 else "low")
    return {
        "confidence": score,
        "confidence_tier": tier,
        "factors": {
            "f_mastery": round(f_mastery, 4),
            "f_fresh": round(f_fresh, 4),
            "f_evidence": round(f_evidence, 4),
            "f_calib": round(f_calib, 4),
        },
    }


def _classify_mastery_tier(
    *,
    p_mastery: float,
    verified_attempts: int,
    assisted_attempts: int,
    elapsed_days: float,
    stability_days: float,
    pending_confirmation: bool = False,
    closed_book_blocked: bool = False,
    decaying: bool = False,
    placement_provisional: bool = False,
) -> str:
    """Classify into the honest 5-state `MasteryTier`."""
    if (
        not pending_confirmation
        and not closed_book_blocked
        and not decaying
        and verified_attempts >= 2
        and p_mastery >= 0.85
        and elapsed_days >= 7.0
        and stability_days >= 14.0
    ):
        return "verified_mastered"
    if (
        not closed_book_blocked
        and not decaying
        and ((verified_attempts >= 2 and p_mastery >= 0.85) or pending_confirmation)
    ):
        return "provisional_mastered"
    if assisted_attempts > 0 or verified_attempts > 0:
        return "practiced_assisted"
    if placement_provisional:
        return "placement_provisional"
    return "unseen"


def _is_kp_folded_safe(
    progress: Any,
    kp_id: str,
    *,
    kp_tier: str | None = None,
    atlas_kc_id: str = "",
    ext_kcs: set[str] | frozenset[str] | None = None,
) -> bool:
    """Check folded-tier / explicit-fold membership using `learning.policy.is_kp_folded` when present."""
    try:
        from deeptutor.learning import policy as learning_policy

        fn = getattr(learning_policy, "is_kp_folded", None)
        if callable(fn):
            sig = inspect.signature(fn)
            kwargs: dict[str, Any] = {}
            if "kp_tier" in sig.parameters:
                kwargs["kp_tier"] = kp_tier
            if "atlas_kc_id" in sig.parameters:
                kwargs["atlas_kc_id"] = atlas_kc_id
            if "ext_kcs" in sig.parameters:
                kwargs["ext_kcs"] = ext_kcs
            return bool(fn(progress, kp_id, **kwargs))
    except Exception:  # noqa: BLE001
        pass

    folded_ids = {
        str(x).strip() for x in (getattr(progress, "folded_kc_ids", None) or []) if str(x).strip()
    }
    clean_kp = str(kp_id or "").strip()
    clean_akc = str(atlas_kc_id or "").strip()
    if clean_kp in folded_ids or (clean_akc and clean_akc in folded_ids):
        return True
    ext_set = set(ext_kcs or ())
    if clean_kp in ext_set or (clean_akc and clean_akc in ext_set):
        return False
    active_tiers = {
        str(t).strip().upper()
        for t in (getattr(progress, "active_unfolded_tiers", None) or ["A", "B", "C"])
        if str(t).strip()
    } or {"A", "B", "C"}
    eff_tier = str(kp_tier or "A").strip().upper() or "A"
    return eff_tier not in active_tiers


def _bkt_step(
    p_known: float,
    *,
    correct: bool,
    elapsed_days: float,
    stability_days: float,
    is_generative: bool,
    p_init: float = BKT_P_INIT,
    p_learn: float = BKT_P_LEARN,
    p_slip: float = BKT_P_SLIP,
    learn_scale: float = 1.0,
    difficulty_b: float = 0.0,
) -> float:
    """Single pyBKT-with-Forgetting Bayesian posterior + 1PL difficulty shift + learning step."""
    # 1. Forgetting decay toward prior over elapsed time using FSRS power forgetting curve
    if elapsed_days > 0.0:
        r = compute_retrievability(elapsed_days, max(0.5, stability_days))
        p_prior = p_init + (p_known - p_init) * r
    else:
        p_prior = p_known
    p_prior = min(0.995, max(0.01, p_prior))

    # 2. Bayesian observation update with monotonic 1PL item-difficulty shift
    base_guess = BKT_P_GUESS_GEN if is_generative else BKT_P_GUESS_MCQ
    b_i = max(-3.0, min(3.0, float(difficulty_b or 0.0)))
    if b_i != 0.0:
        p_guess = min(0.45, max(0.005, _sigmoid(_logit(base_guess) - 0.9 * b_i)))
        eff_slip = min(0.45, max(0.005, _sigmoid(_logit(p_slip) + 0.35 * b_i)))
    else:
        p_guess = base_guess
        eff_slip = p_slip

    if correct:
        num = p_prior * (1.0 - eff_slip)
        den = num + (1.0 - p_prior) * p_guess
    else:
        num = p_prior * eff_slip
        den = num + (1.0 - p_prior) * (1.0 - p_guess)
    p_post = num / den if den > 1e-9 else p_prior

    # 3. Learning transition (discounted on slow_correct labored retrieval per Round 69 Q6)
    eff_learn = p_learn * max(0.25, min(1.0, float(learn_scale)))
    p_next = p_post + (1.0 - p_post) * (eff_learn if correct else p_learn * 0.35)
    return min(0.995, max(0.02, p_next))


def compute_kc_mastery_states(
    db_path: Path,
    *,
    now: float | None = None,
    allowed_material_ids: set[str] | None = None,
    include_paper_digests: bool = False,
) -> dict[str, dict[str, Any]]:
    """Single-source-of-truth KC mastery states via BKT-with-Forgetting + FSRS retrievability.

    By default (``include_paper_digests=False``), auto-generated research paper digest cards
    (``paper:*``) are excluded from the mastery probability strip so textbook/exam mastery is
    never mixed with paper summaries. Explicit user opt-in atomic concept cards remain included.
    """
    moment = time.time() if now is None else float(now)
    if not db_path.exists():
        return {}

    from deeptutor.multi_user.learning_access import notebook_entry_acl_sql

    kc_labels: dict[str, str] = {}
    kc_priors: dict[str, float] = {}
    kc_cards: dict[str, dict[str, Any]] = {}
    kc_obs: dict[str, list[tuple[float, bool, float, bool, float]]] = {}
    kc_timeline: dict[str, list[tuple[float, bool, float, bool, float, float, bool]]] = {}
    kc_assisted: dict[str, int] = {}
    kc_cbm: dict[str, dict[str, float]] = {}
    kc_lapses: dict[str, int] = {}
    cog_meta: dict[str, dict[str, Any]] = {}
    pending_by_entry: dict[int, tuple[str, float]] = {}

    from deeptutor.multi_user.learning_access import assigned_reading_material_ids
    from deeptutor.services.cognition.identity import scope_keys
    from deeptutor.services.cognition.store import list_kc_snapshot

    user, workspace = scope_keys(None, None)
    allowed = (
        allowed_material_ids
        if allowed_material_ids is not None
        else assigned_reading_material_ids()
    )
    acl_sql, acl_params = notebook_entry_acl_sql(allowed, alias="n")
    excluded_paper_kcs: set[str] = set()
    with closing(sqlite3.connect(db_path, timeout=6)) as conn, conn:
        conn.row_factory = sqlite3.Row
        ensure_kc_registry_table(conn)
        if not include_paper_digests:
            excluded_paper_kcs = list_paper_digest_kc_ids(
                conn, user_id=user, workspace_id=workspace
            )
        snapshots = list_kc_snapshot(
            conn,
            user_id=user,
            workspace_id=workspace,
            allowed_material_ids=allowed,
            now=moment,
            limit=2000,
            include_paper_digests=include_paper_digests,
        )
        if conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='cognitive_evidence_log'"
        ).fetchone():
            for crow in conn.execute(
                """
                SELECT kc_id,
                       MIN(CASE WHEN hint_level = 0 AND answer_revealed = 0 AND is_correct IS NOT NULL
                                     AND evidence_weight > 0 AND grading_tier IN ('deterministic', 'sympy', 'rubric_verified')
                                THEN observed_at END) AS first_verified_at,
                       SUM(CASE WHEN (hint_level > 0 AND answer_revealed = 0)
                                    OR (source_brain = 'mastery_path' AND event_id LIKE 'step:%'
                                        AND evidence_weight = 0)
                                THEN 1 ELSE 0 END) AS assisted_n,
                       SUM(CASE WHEN source_ref_id LIKE 'placement%' THEN 1 ELSE 0 END) AS placement_n
                FROM cognitive_evidence_log
                WHERE user_id = ? AND workspace_id = ? AND voided_at IS NULL AND event_kind != 'undo_reversal'
                GROUP BY kc_id
                """,
                (user, workspace),
            ).fetchall():
                ckid = str(crow["kc_id"] or "")
                if ckid:
                    cog_meta[ckid] = {
                        "first_verified_at": crow["first_verified_at"],
                        "assisted_n": int(crow["assisted_n"] or 0),
                        "placement_n": int(crow["placement_n"] or 0),
                    }
            for cbm_r in conn.execute(
                """
                SELECT kc_id, is_correct, confidence
                FROM cognitive_evidence_log
                WHERE user_id = ? AND workspace_id = ? AND voided_at IS NULL
                  AND event_kind != 'undo_reversal'
                  AND answer_revealed = 0 AND is_correct IN (0, 1) AND confidence != ''
                """,
                (user, workspace),
            ).fetchall():
                ckid = str(cbm_r["kc_id"] or "")
                conf_s = str(cbm_r["confidence"] or "").strip().lower()
                prob = {"certain": 0.95, "unsure": 0.70, "guess": 0.35}.get(conf_s)
                if ckid and prob is not None:
                    actual = 1.0 if int(cbm_r["is_correct"]) == 1 else 0.0
                    cslot = kc_cbm.setdefault(ckid, {"brier_sum": 0.0, "n": 0.0, "trap_n": 0.0})
                    cslot["brier_sum"] += (prob - actual) ** 2
                    cslot["n"] += 1.0
                    if actual == 0.0 and prob >= 0.70:
                        cslot["trap_n"] += 1.0
        objective_links = {}
        for kid, path_id, objective_id in conn.execute(
            "SELECT kc_id,path_id,objective_id FROM kc_objective_links WHERE user_id=? AND workspace_id=?",
            (user, workspace),
        ):
            objective_links.setdefault(kid, []).append((path_id, objective_id))
        alias_map = {
            row[0]: row[1]
            for row in conn.execute(
                "SELECT alias_norm,kc_id FROM kc_aliases WHERE user_id=? AND workspace_id=? ORDER BY alias_kind='user_correction'",
                (user, workspace),
            )
        }
        for row in conn.execute(
            "SELECT kc_id, display_name, initial_prior FROM cognitive_kcs WHERE user_id=? AND workspace_id=? AND status='active'",
            (user, workspace),
        ):
            if not include_paper_digests and row[0] in excluded_paper_kcs:
                continue
            kc_labels[row[0]] = row[1]
            kc_priors[row[0]] = row[2]

        def _canon(raw_kid: str, raw_sec: str) -> str:
            cand = str(raw_kid or "").strip() or str(raw_sec or "").strip()
            if not cand:
                return ""
            if cand in kc_labels:
                return cand
            return alias_map.get(_normalize_alias_key(cand), cand)

        has_nb = conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='notebook_entries'"
        ).fetchone()
        if not has_nb:
            return {}

        paper_filter_sql = (
            "" if include_paper_digests else f" AND {exclude_paper_fsrs_entry_sql(conn, alias='n')}"
        )
        kc_context: dict[str, tuple[str, str]] = {}
        has_rs = conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='practice_review_state'"
        ).fetchone()
        if has_rs:
            rs_cols = {
                str(r[1])
                for r in conn.execute("PRAGMA table_info(practice_review_state)").fetchall()
            }
            from .fsrs_optimizer_local import get_active_fsrs_weights

            weights = get_active_fsrs_weights(db_path)
            anchor_expr = (
                "r.effective_anchor_at"
                if "effective_anchor_at" in rs_cols
                else "NULL AS effective_anchor_at"
            )
            stab_expr = "r.stability" if "stability" in rs_cols else "NULL AS stability"
            lapses_expr = "r.lapses" if "lapses" in rs_cols else "0 AS lapses"
            card_rows = conn.execute(
                f"""
                SELECT n.id, n.knowledge_point_id, n.section_title, n.material_title, n.question_type,
                       r.due_at, r.interval_days, {stab_expr}, {lapses_expr}, {anchor_expr},
                       r.last_review_at, r.is_mistake, r.review_count
                FROM notebook_entries n
                LEFT JOIN sessions s ON s.id = n.session_id
                LEFT JOIN practice_review_state r ON r.entry_id = n.id
                WHERE (n.session_id IS NULL OR s.deleted_at IS NULL)
                  AND COALESCE(r.suspended, 0) = 0
                  {paper_filter_sql}
                  {acl_sql}
                """,  # nosec B608 - fixed scope SQL; values bound
                acl_params,
            ).fetchall()
            for row in card_rows:
                kc_id = _canon(row["knowledge_point_id"], row["section_title"])
                if not kc_id or (not include_paper_digests and kc_id in excluded_paper_kcs):
                    continue
                if kc_id not in kc_context and (row["material_title"] or row["section_title"]):
                    kc_context[kc_id] = (
                        str(row["material_title"] or ""),
                        str(row["section_title"] or ""),
                    )
                slot = kc_cards.setdefault(
                    kc_id,
                    {
                        "card_count": 0,
                        "due_count": 0,
                        "r_sum": 0.0,
                        "r_n": 0,
                        "next_review_at": None,
                        "max_stability": 0.0,
                    },
                )
                slot["card_count"] += 1
                try:
                    cand_stab = float(row["stability"] or row["interval_days"] or 0.0)
                except (TypeError, ValueError):
                    cand_stab = 0.0
                slot["max_stability"] = max(float(slot["max_stability"]), cand_stab)
                kc_lapses[kc_id] = kc_lapses.get(kc_id, 0) + int(row["lapses"] or 0)
                due_at = row["due_at"]
                if due_at is not None:
                    due_f = float(due_at)
                    if due_f <= moment:
                        slot["due_count"] += 1
                    if slot["next_review_at"] is None or due_f < slot["next_review_at"]:
                        slot["next_review_at"] = due_f
                if row["last_review_at"] is not None:
                    slot["r_sum"] += compute_card_retrievability(dict(row), moment, weights=weights)
                    slot["r_n"] += 1

        # Chronological verified & assisted review observations (exclude self-report, revealed, undone, cram)
        has_ev = conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='practice_review_events'"
        ).fetchone()
        if has_ev:
            ev_cols = {
                str(r[1])
                for r in conn.execute("PRAGMA table_info(practice_review_events)").fetchall()
            }
            cram_filter = "AND COALESCE(e.is_cram, 0) = 0" if "is_cram" in ev_cols else ""
            ev_rows = conn.execute(
                f"""
                SELECT e.entry_id, e.reviewed_at, e.outcome_json, e.prev_state_json,
                       e.hint_level_used, e.answer_revealed,
                       n.knowledge_point_id, n.section_title, n.question_type
                FROM practice_review_events e
                JOIN notebook_entries n ON n.id = e.entry_id
                LEFT JOIN sessions s ON s.id = n.session_id
                WHERE (n.session_id IS NULL OR s.deleted_at IS NULL)
                  AND e.undone_at IS NULL
                  {cram_filter}
                  {paper_filter_sql}
                  {acl_sql}
                ORDER BY e.reviewed_at ASC, e.rowid ASC
                """,  # nosec B608 - fixed scope SQL; values bound
                acl_params,
            ).fetchall()
            for er in ev_rows:
                kc_id = _canon(er["knowledge_point_id"], er["section_title"])
                if not kc_id or (not include_paper_digests and kc_id in excluded_paper_kcs):
                    continue
                try:
                    out = json.loads(er["outcome_json"] or "{}")
                except (TypeError, ValueError):
                    out = {}
                if (
                    bool(out.get("cram_only"))
                    or bool(out.get("self_report"))
                    or bool(er["answer_revealed"])
                    or out.get("correct") not in (True, False)
                ):
                    continue
                # Track CBM calibration statistics when not already captured via cognitive_evidence_log
                if kc_id not in kc_cbm and (
                    out.get("confidence") or out.get("confidence_prob") is not None
                ):
                    conf_raw = str(out.get("confidence") or "").strip().lower()
                    raw_prob = out.get("confidence_prob")
                    try:
                        prob = (
                            float(raw_prob)
                            if raw_prob is not None
                            else {"certain": 0.95, "unsure": 0.70, "guess": 0.35}.get(conf_raw)
                        )
                    except (TypeError, ValueError):
                        prob = None
                    if prob is not None:
                        actual = 1.0 if out.get("correct") is True else 0.0
                        cslot = kc_cbm.setdefault(
                            kc_id, {"brier_sum": 0.0, "n": 0.0, "trap_n": 0.0}
                        )
                        cslot["brier_sum"] += (prob - actual) ** 2
                        cslot["n"] += 1.0
                        if str(out.get("cbm_quadrant") or "") == "hypercorrection_trap" or (
                            actual == 0.0 and prob >= 0.70
                        ):
                            cslot["trap_n"] += 1.0

                ev_ts = float(er["reviewed_at"] or moment)
                hint_lvl = int(er["hint_level_used"] or 0)
                try:
                    prev_st = json.loads(er["prev_state_json"] or "{}")
                    stab = max(
                        1.0, float(prev_st.get("interval_days") or out.get("interval_days") or 2.0)
                    )
                except (TypeError, ValueError):
                    stab = 2.0
                qtype = str(er["question_type"] or "").lower()
                is_gen = bool(out.get("generative_recall")) or qtype not in {
                    "single_choice",
                    "multiple_choice",
                    "true_false",
                    "choice",
                }
                try:
                    diff_b = float(out.get("difficulty_b") or 0.0)
                except (TypeError, ValueError):
                    diff_b = 0.0

                if hint_lvl > 0:
                    # Hinted attempts are first-class assisted/negative evidence:
                    # track assisted_attempts, never increment verified_attempts, block positive jump.
                    kc_assisted[kc_id] = kc_assisted.get(kc_id, 0) + 1
                    kc_timeline.setdefault(kc_id, []).append(
                        (ev_ts, bool(out["correct"]), stab, is_gen, 0.0, diff_b, True)
                    )
                    continue

                entry_id = int(er["entry_id"])
                if bool(out.get("pending_confirmation")) and out.get("correct") is True:
                    # Round 66 Q1 + Round 67 Q1: LLM-only passes stay out of verified BKT mastery
                    # until confirmed by delayed re-checks, while tracking pending_confirmation state.
                    pending_by_entry[entry_id] = (kc_id, ev_ts)
                    continue
                pending_by_entry.pop(entry_id, None)
                is_slow_correct = bool(
                    out.get("fluency_state") == "slow_correct" and not out.get("fluency_overridden")
                )
                learn_sc = 0.65 if is_slow_correct else 1.0
                kc_obs.setdefault(kc_id, []).append(
                    (ev_ts, bool(out["correct"]), stab, is_gen, learn_sc)
                )
                kc_timeline.setdefault(kc_id, []).append(
                    (ev_ts, bool(out["correct"]), stab, is_gen, learn_sc, diff_b, False)
                )

        # Also fold verified unseen transfer attempts into the same KC evidence stream!
        # The queue may be read before the first writer has migrated the workspace.
        # Transfers predating generative questions were all choice questions.
        tc_columns = {
            row[1] for row in conn.execute("PRAGMA table_info(practice_transfer_challenges)")
        }
        if {"entry_id", "verified", "verified_at", "created_at", "passed"} <= tc_columns:
            mode_sql = "tc.question_mode" if "question_mode" in tc_columns else "'choice'"
            tc_rows = conn.execute(
                f"""
                SELECT tc.verified_at, tc.created_at, tc.passed, {mode_sql} AS question_mode,
                       n.knowledge_point_id, n.section_title
                FROM practice_transfer_challenges tc
                JOIN notebook_entries n ON n.id = tc.entry_id
                LEFT JOIN sessions s ON s.id = n.session_id
                WHERE tc.verified = 1
                  AND (n.session_id IS NULL OR s.deleted_at IS NULL)
                  {paper_filter_sql}
                  {acl_sql}
                """,  # nosec B608 - fixed scope SQL; values bound
                acl_params,
            ).fetchall()
            for tr in tc_rows:
                kc_id = _canon(tr["knowledge_point_id"], tr["section_title"])
                if not kc_id or (not include_paper_digests and kc_id in excluded_paper_kcs):
                    continue
                ts = float(tr["verified_at"] or tr["created_at"] or moment)
                is_gen = str(tr["question_mode"] or "") == "generative"
                kc_obs.setdefault(kc_id, []).append((ts, bool(tr["passed"]), 5.0, is_gen, 1.0))
                kc_timeline.setdefault(kc_id, []).append(
                    (ts, bool(tr["passed"]), 5.0, is_gen, 1.0, 0.0, False)
                )

        # Self-heal legacy machine-key KC labels (e.g. `paper:<hex>:contribution`)
        # using their material_title so existing desktop databases stop showing raw IDs.
        for kid, raw_lbl in list(kc_labels.items()):
            if not is_machine_kc_label(raw_lbl):
                continue
            mat_title, sec_title = kc_context.get(kid, ("", ""))
            pretty = humanize_machine_kc_label(
                raw_lbl,
                material_title=mat_title,
                section_title=sec_title,
            )
            if pretty and pretty != raw_lbl:
                kc_labels[kid] = pretty
                try:
                    conn.execute(
                        "UPDATE cognitive_kcs SET display_name=?, updated_at=? WHERE kc_id=? AND display_name=?",
                        (pretty, moment, kid, raw_lbl),
                    )
                    conn.execute(
                        "UPDATE kc_registry SET label=?, updated_at=? WHERE kc_id=? AND label=?",
                        (pretty, moment, kid, raw_lbl),
                    )
                except sqlite3.Error:
                    pass

    kc_pending_ts: dict[str, float] = {}
    for kc_id, ev_ts in pending_by_entry.values():
        kc_pending_ts[kc_id] = max(kc_pending_ts.get(kc_id, 0.0), ev_ts)
    all_kcs = (
        set(kc_cards.keys())
        | set(kc_obs.keys())
        | set(kc_timeline.keys())
        | set(kc_assisted.keys())
        | set(kc_pending_ts.keys())
    )
    if allowed is None:
        all_kcs |= set(kc_priors.keys())
    results: dict[str, dict[str, Any]] = {}
    for kc_id in all_kcs:
        obs = sorted(kc_obs.get(kc_id) or [], key=lambda tup: tup[0])
        timeline = sorted(kc_timeline.get(kc_id) or [], key=lambda tup: tup[0])
        seed_prior = kc_priors.get(kc_id, BKT_P_INIT)
        p_init_kc, p_learn_kc, p_slip_kc = fit_kc_bkt_params_em(
            [tup[:4] for tup in obs],
            prior_init=seed_prior,
        )
        p = p_init_kc
        p_peak = p
        last_ts: float | None = None
        last_verified_ts: float | None = None
        first_verified_ts: float | None = None
        last_stab = 2.0
        max_stab = float((kc_cards.get(kc_id) or {}).get("max_stability") or 0.0)
        max_step_elapsed = 0.0
        for ts, corr, stab, is_gen, learn_sc, diff_b, is_hinted in timeline:
            elapsed = max(0.0, (ts - last_ts) / DAY) if last_ts is not None else 0.0
            if is_hinted:
                if elapsed > 0.0 and last_ts is not None:
                    r_dec = compute_retrievability(elapsed, max(0.5, last_stab))
                    p_decayed = min(0.995, max(0.02, p_init_kc + (p - p_init_kc) * r_dec))
                else:
                    p_decayed = p
                if not corr:
                    p_step = _bkt_step(
                        p_decayed,
                        correct=False,
                        elapsed_days=0.0,
                        stability_days=last_stab,
                        is_generative=is_gen,
                        p_init=p_init_kc,
                        p_learn=p_learn_kc,
                        p_slip=p_slip_kc,
                        learn_scale=0.25,
                        difficulty_b=diff_b,
                    )
                    p = min(p_decayed, p_step)
                else:
                    # Hint-assisted success blocks any positive p_mastery jump
                    p = min(p, p_decayed)
                last_ts = ts
                continue

            if last_verified_ts is not None:
                max_step_elapsed = max(max_step_elapsed, max(0.0, (ts - last_verified_ts) / DAY))
            if first_verified_ts is None:
                first_verified_ts = ts
            last_verified_ts = ts
            p = _bkt_step(
                p,
                correct=corr,
                elapsed_days=elapsed,
                stability_days=last_stab,
                is_generative=is_gen,
                p_init=p_init_kc,
                p_learn=p_learn_kc,
                p_slip=p_slip_kc,
                learn_scale=learn_sc,
                difficulty_b=diff_b,
            )
            p_peak = max(p_peak, p)
            last_ts = ts
            last_stab = max(1.0, stab)
            max_stab = max(max_stab, stab)

        # Apply forgetting decay from last verified observation up to `moment`
        if last_ts is not None and moment > last_ts:
            tail_elapsed = (moment - last_ts) / DAY
            r_tail = compute_retrievability(tail_elapsed, last_stab)
            p_live = p_init_kc + (p - p_init_kc) * r_tail
        else:
            p_live = p
        p_live = round(min(0.995, max(0.02, p_live)), 3)

        assisted_n = int(kc_assisted.get(kc_id, 0) or 0)
        verified_n = len(obs)
        if verified_n == 0 and assisted_n > 0:
            p_live = round(min(p_live, 0.65), 3)

        # Round 67 Q1: Check whether an unconfirmed LLM-only pass is still awaiting delayed confirmation
        pend_ts = kc_pending_ts.get(kc_id)
        confirmed_after_pend = False
        if pend_ts is not None:
            later_passes = [ts for ts, corr, _, _, _ in obs if corr and ts >= pend_ts + 0.5 * DAY]
            confirmed_after_pend = len(later_passes) >= 2
        pending_conf = bool(
            pend_ts is not None
            and not confirmed_after_pend
            and not (len(obs) >= 2 and p_live >= 0.85)
        )
        if pending_conf:
            p_live = round(min(0.78, max(0.58, p_live)), 3)

        card_meta = kc_cards.get(kc_id) or {
            "card_count": 0,
            "due_count": 0,
            "r_sum": 0.0,
            "r_n": 0,
            "next_review_at": None,
        }
        avg_r = round(card_meta["r_sum"] / card_meta["r_n"], 3) if card_meta["r_n"] > 0 else None
        decaying = bool((p_peak >= 0.78 or verified_n >= 2) and p_live < 0.72 and not pending_conf)

        if pending_conf:
            status = "pending_confirmation"
        elif verified_n >= 2 and p_live >= 0.85:
            status = "mastered"
        elif (verified_n >= 1 and p_live >= 0.45) or (verified_n == 0 and p_live >= 0.50):
            status = "in_progress"
        else:
            status = "weak"

        span_days = (
            max(max_step_elapsed, (last_verified_ts - first_verified_ts) / DAY)
            if (first_verified_ts is not None and last_verified_ts is not None)
            else 0.0
        )
        fresh_elapsed = (
            max(0.0, (moment - last_verified_ts) / DAY) if last_verified_ts is not None else None
        )
        eff_stab = max_stab if max_stab > 0.0 else (last_stab if verified_n > 0 else 0.0)
        delayed_ok = bool(verified_n >= 2 and span_days >= 7.0 and eff_stab >= 14.0)
        cbm_stat = kc_cbm.get(kc_id)
        cbm_brier = (
            (cbm_stat["brier_sum"] / cbm_stat["n"]) if (cbm_stat and cbm_stat["n"] > 0) else None
        )
        overconf_rate = (
            (cbm_stat["trap_n"] / cbm_stat["n"]) if (cbm_stat and cbm_stat["n"] > 0) else 0.0
        )
        conf_res = _compute_kc_confidence_safe(
            p_known=p_live,
            elapsed_days=fresh_elapsed,
            stability_days=eff_stab if eff_stab > 0.0 else None,
            verified_attempts=verified_n,
            assisted_attempts=assisted_n,
            delayed_verified=delayed_ok,
            pending_confirmation=pending_conf,
            cbm_brier=cbm_brier,
            overconfident_rate=overconf_rate,
            recent_lapses=kc_lapses.get(kc_id, 0),
        )
        mastery_tier = _classify_mastery_tier(
            p_mastery=p_live,
            verified_attempts=verified_n,
            assisted_attempts=assisted_n,
            elapsed_days=span_days,
            stability_days=eff_stab,
            pending_confirmation=pending_conf,
            closed_book_blocked=False,
            decaying=decaying,
            placement_provisional=bool((cog_meta.get(kc_id) or {}).get("placement_n")),
        )

        results[kc_id] = {
            "kc_id": kc_id,
            "label": humanize_machine_kc_label(
                kc_labels.get(kc_id, kc_id),
                material_title=kc_context.get(kc_id, ("", ""))[0],
                section_title=kc_context.get(kc_id, ("", ""))[1],
            ),
            "p_mastery": p_live,
            "verified_attempts": verified_n,
            "assisted_attempts": assisted_n,
            "card_count": card_meta["card_count"],
            "due_count": card_meta["due_count"],
            "avg_retrievability": avg_r,
            "next_review_at": card_meta["next_review_at"],
            "status": status,
            "mastery_tier": mastery_tier,
            "confidence": conf_res["confidence"],
            "confidence_tier": conf_res["confidence_tier"],
            "confidence_factors": conf_res.get("factors") or {},
            "pending_confirmation": pending_conf,
            "decaying": decaying,
            "bkt_personalized": verified_n >= 15,
            "bkt_params": {
                "p_init": p_init_kc,
                "p_learn": p_learn_kc,
                "p_slip": p_slip_kc,
            },
        }

    # WP-P2.2 / SYN-34: Enforce 24h anti-illusion closed-book mastery ceiling across learner_knowledge_state
    try:
        if results:
            capped_list = apply_closed_book_mastery_cap(
                db_path,
                [{**v, "mastery_prob": v["p_mastery"]} for v in results.values()],
            )
            for item in capped_list:
                kid = str(item.get("kc_id") or "")
                if kid in results:
                    results[kid]["p_mastery"] = round(float(item["mastery_prob"]), 3)
                    results[kid]["status"] = item["status"]
                    results[kid]["closed_book_blocked"] = bool(
                        item.get("closed_book_blocked", False)
                    )
                    if results[kid]["closed_book_blocked"] and results[kid]["mastery_tier"] in {
                        "provisional_mastered",
                        "verified_mastered",
                    }:
                        results[kid]["mastery_tier"] = "practiced_assisted"
    except Exception as exc:  # noqa: BLE001
        logger.debug("learner_model: closed_book cap skipped: %s", exc)

    if allowed is not None:
        # The historical card counters aggregate the whole content database.
        # Managed learners receive only fields replayed from eligible evidence.
        results = {}
    for item in snapshots:
        kid = item["kc_id"]
        status = {
            "mastered_fresh": "mastered",
            "mastered_decaying": "mastered",
            "provisional_mastered": "pending_confirmation",
            "misconception_active": "weak",
            "unseen": "in_progress" if item["m_live"] >= 0.5 else "weak",
        }.get(item["epistemic_tier"], "in_progress")
        data = results.setdefault(kid, {"card_count": 0, "due_count": 0})
        cm = cog_meta.get(kid) or {}
        assisted_snap = max(int(data.get("assisted_attempts") or 0), int(cm.get("assisted_n") or 0))
        verified_snap = int(item["verified_attempts"] or 0)
        stab_snap = float(item.get("fsrs_stability_days") or 0.0)
        last_ver_snap = item.get("last_verified_at")
        first_ver_snap = cm.get("first_verified_at")
        span_snap = (
            max(0.0, (float(last_ver_snap) - float(first_ver_snap)) / DAY)
            if (last_ver_snap is not None and first_ver_snap is not None)
            else 0.0
        )
        fresh_elapsed_snap = (
            max(0.0, (moment - float(last_ver_snap)) / DAY) if last_ver_snap is not None else None
        )
        pending_snap = bool(item["pending_confirmation"])
        cb_blocked_snap = bool(item["closed_book_pending"])
        decaying_snap = item["epistemic_tier"] == "mastered_decaying"
        delayed_snap = bool(
            (verified_snap >= 2 and span_snap >= 7.0 and stab_snap >= 14.0)
            or bool(item.get("transfer_verified"))
            and stab_snap >= 14.0
            and span_snap >= 7.0
        )
        cbm_stat = kc_cbm.get(kid)
        cbm_brier = (
            (cbm_stat["brier_sum"] / cbm_stat["n"]) if (cbm_stat and cbm_stat["n"] > 0) else None
        )
        overconf_rate = (
            (cbm_stat["trap_n"] / cbm_stat["n"]) if (cbm_stat and cbm_stat["n"] > 0) else 0.0
        )
        conf_snap = _compute_kc_confidence_safe(
            p_known=float(item["m_live"]),
            elapsed_days=fresh_elapsed_snap,
            stability_days=stab_snap if stab_snap > 0.0 else None,
            verified_attempts=verified_snap,
            assisted_attempts=assisted_snap,
            delayed_verified=delayed_snap,
            pending_confirmation=pending_snap,
            cbm_brier=cbm_brier,
            overconfident_rate=overconf_rate,
            recent_lapses=int(item.get("fsrs_consecutive_lapses") or 0),
        )
        tier_snap = _classify_mastery_tier(
            p_mastery=float(item["m_live"]),
            verified_attempts=verified_snap,
            assisted_attempts=assisted_snap,
            elapsed_days=span_snap,
            stability_days=stab_snap,
            pending_confirmation=pending_snap,
            closed_book_blocked=cb_blocked_snap,
            decaying=decaying_snap,
            placement_provisional=bool(cm.get("placement_n")),
        )
        data.update(
            kc_id=kid,
            label=item["display_name"],
            p_mastery=item["m_live"],
            acquisition_score=item["acquisition_score"],
            verified_attempts=verified_snap,
            assisted_attempts=assisted_snap,
            card_count=item["card_count"],
            due_count=item["due_count"],
            avg_retrievability=item["retrievability"],
            next_review_at=item["fsrs_due_at"],
            status=status,
            mastery_tier=tier_snap,
            confidence=conf_snap["confidence"],
            confidence_tier=conf_snap["confidence_tier"],
            confidence_factors=conf_snap.get("factors") or {},
            pending_confirmation=pending_snap,
            decaying=decaying_snap,
            closed_book_blocked=cb_blocked_snap,
            epistemic_tier=item["epistemic_tier"],
        )
    for kid, data in results.items():
        data["objective_links"] = objective_links.get(kid, [])
    return results


def objective_kc_index(kc_states):
    return {
        (path_id, objective_id): kid
        for kid, data in kc_states.items()
        for path_id, objective_id in data.get("objective_links", [])
    }


def ingest_sprint_attempt_to_practice(
    *,
    plan: dict[str, Any],
    job: dict[str, Any],
    attempt_row: dict[str, Any],
    now: float | None = None,
) -> int:
    """Bridge Exam Sprint recall attempts into the unified FSRS Practice pool (Round 65 P1.1)."""
    from deeptutor.services.practice.storage import initialize_practice
    from deeptutor.services.session import get_sqlite_session_store

    rating = str(attempt_row.get("rating") or "good")
    questions = list((job.get("result") or {}).get("questions") or [])
    answers = list(attempt_row.get("answers") or [])
    if not questions:
        return 0

    topic_id = str(job.get("topic_id") or "").strip()
    topic_title = topic_id
    for t_obj in plan.get("topics") or []:
        if isinstance(t_obj, dict) and str(t_obj.get("id") or "") == topic_id:
            topic_title = str(t_obj.get("title") or topic_id)
            break

    store = get_sqlite_session_store()
    db_path = Path(store.db_path)
    kc_id, kc_label = resolve_canonical_kc_id(
        db_path,
        raw_tag=topic_title,
        material_title=str(plan.get("title") or ""),
    )

    now = time.time() if now is None else float(now)
    is_miss = rating in {"again", "hard"}
    due_offset = 0.0 if rating == "again" else (1.0 * DAY if rating == "hard" else 4.0 * DAY)
    sess_id = f"sprint_{plan.get('id', 'default')}"

    ingested = 0
    with closing(sqlite3.connect(db_path, timeout=6)) as conn, conn:
        conn.row_factory = sqlite3.Row
        initialize_practice(conn)
        conn.execute(
            """INSERT OR IGNORE INTO sessions(id, title, created_at, updated_at)
            VALUES (?, ?, ?, ?)""",
            (sess_id, f"考前冲刺 · {plan.get('title') or topic_label_safe(kc_label)}", now, now),
        )
        for idx, q_item in enumerate(questions[:5]):
            q_text = (
                str(q_item.get("prompt") or q_item.get("question") or "").strip()
                if isinstance(q_item, dict)
                else str(q_item).strip()
            )
            if not q_text:
                continue
            expected = (
                str(q_item.get("answer") or q_item.get("expected_answer") or "").strip()
                if isinstance(q_item, dict)
                else ""
            )
            topic_key = f"sprint_{plan.get('id', 'p')}_{topic_id}"
            content = json.dumps([q_text, expected], ensure_ascii=False).encode("utf-8")
            qid = f"{topic_key}_{hashlib.sha256(content).hexdigest()}"
            existing = conn.execute(
                """SELECT id FROM notebook_entries
                WHERE session_id=? AND origin_type IN ('external_import', 'sprint') AND
                    (question_id=? OR (question_id=? AND question=? AND correct_answer=?))
                ORDER BY question_id=? DESC LIMIT 1""",
                (sess_id, qid, f"{topic_key}_{idx}", q_text, expected, qid),
            ).fetchone()
            if existing is not None:
                entry_id = int(existing["id"])
            else:
                cur = conn.execute(
                    """INSERT INTO notebook_entries(
                        session_id, origin_type, origin_ref, question_id, question, question_type, options_json,
                        correct_answer, user_answer, explanation, is_correct, result, source,
                        material_title, section_title, knowledge_point_id, created_at, updated_at
                    ) VALUES (?, 'external_import', ?, ?, ?, 'short_answer', '{}', ?, ?, '', NULL, 'ungraded', 'mastery_path', ?, ?, ?, ?, ?)""",
                    (
                        sess_id,
                        sess_id,
                        qid,
                        q_text,
                        expected,
                        str(answers[idx] if idx < len(answers) else ""),
                        str(plan.get("title") or "")[:120],
                        topic_title[:120],
                        kc_id,
                        now,
                        now,
                    ),
                )
                entry_id = int(cur.lastrowid)

            conn.execute(
                """INSERT INTO practice_review_state(
                    entry_id, is_mistake, first_wrong_at, due_at, interval_days,
                    ease, streak, lapses, review_count, last_review_at, version
                ) VALUES (?, ?, ?, ?, ?, 2.4, 0, ?, 1, ?, 1)
                ON CONFLICT(entry_id) DO UPDATE SET
                    is_mistake = MAX(practice_review_state.is_mistake, excluded.is_mistake),
                    due_at = MIN(practice_review_state.due_at, excluded.due_at),
                    version = practice_review_state.version + 1""",
                (
                    entry_id,
                    1 if is_miss else 0,
                    now,
                    now + due_offset,
                    1.0 if is_miss else 4.0,
                    1 if rating == "again" else 0,
                    now,
                ),
            )
            ingested += 1
        conn.commit()
    return ingested


def topic_label_safe(label: str) -> str:
    return (label or "冲刺计划")[:48]


def get_unified_today_queue(
    db_path: Path,
    *,
    timezone: str = "UTC",
    now: float | None = None,
    allowed_material_ids: set[str] | None = None,
    scope_filter: Any | None = None,
) -> dict[str, Any]:
    """Single canonical 'Today's Learning' queue merging Practice + Mastery Path + Exam Sprints."""
    moment = time.time() if now is None else float(now)
    target = load_study_target(timezone=timezone, now=moment)
    budget = int(target.get("daily_budget") or 20)
    kc_states = compute_kc_mastery_states(
        db_path,
        now=moment,
        allowed_material_ids=allowed_material_ids,
    )

    objective_kcs = objective_kc_index(kc_states)
    items: list[dict[str, Any]] = []
    covered_kcs: set[str] = set()
    covered_labels: set[str] = set()
    practice_due = 0
    mastery_due = 0
    sprint_due = 0

    # 1. Practice due cards strictly (Q3: never count unseen bank imports as urgent due badges)
    new_available = 0
    unseen_bank_total = 0
    try:
        from .storage import PracticeStore

        repo = PracticeStore(db_path)
        ov_meta = repo.overview(
            timezone,
            now=moment,
            allowed_material_ids=allowed_material_ids,
            scope_filter=scope_filter,
        )
        new_available = int(ov_meta.get("new_available") or 0)
        unseen_bank_total = int(ov_meta.get("unseen_bank_total") or 0)
        due_ids = repo.queue(
            timezone,
            limit=budget,
            now=moment,
            due_only=True,
            allowed_material_ids=allowed_material_ids,
            scope_filter=scope_filter,
        )
        if due_ids:
            from deeptutor.services.workspace.context import current_workspace_id

            from .fsrs_optimizer_local import get_active_fsrs_weights

            source_workspace = current_workspace_id()
            weights = get_active_fsrs_weights(db_path)
            placeholders = ",".join("?" * len(due_ids))
            with closing(sqlite3.connect(db_path, timeout=6)) as conn, conn:
                conn.row_factory = sqlite3.Row
                rows_by_id = {
                    int(r["id"]): dict(r)
                    for r in conn.execute(
                        f"""SELECT n.id, n.question, n.knowledge_point_id, n.section_title,
                                   n.material_title, r.interval_days, r.last_review_at, r.due_at,
                                   r.stability, r.effective_anchor_at, COALESCE(r.review_count, 0) AS review_count
                            FROM notebook_entries n
                            LEFT JOIN practice_review_state r ON r.entry_id = n.id
                            WHERE n.id IN ({placeholders})""",
                        due_ids,
                    ).fetchall()
                }
            for eid in due_ids:
                row = rows_by_id.get(eid)
                if row is None:
                    continue
                practice_due += 1
                kc_id = (
                    str(row.get("knowledge_point_id") or "").strip()
                    or str(row.get("section_title") or "").strip()
                )
                if kc_id:
                    covered_kcs.add(kc_id.casefold())
                kc_info = kc_states.get(kc_id) or {}
                if kc_info.get("label"):
                    covered_labels.add(str(kc_info["label"]).casefold())
                r_now = compute_card_retrievability(row, moment, weights=weights)
                items.append(
                    {
                        "kind": "practice",
                        "content_workspace_id": source_workspace or None,
                        "id": str(eid),
                        "kc_id": kc_id,
                        "kc_label": kc_info.get("label") or kc_id,
                        "title": str(row.get("question") or "")[:90],
                        "subtitle": str(
                            row.get("material_title") or row.get("section_title") or ""
                        ),
                        "retrievability": round(r_now, 3),
                        "p_mastery": kc_info.get("p_mastery"),
                        "href": f"/learning/practice?question={eid}",
                    }
                )
    except Exception as exc:  # noqa: BLE001
        logger.debug("Unified queue practice load skipped: %s", exc)

    # 2. Mastery Path due KPs not already represented by a due practice card
    try:
        from deeptutor.learning.storage import LearningStore
        from deeptutor.multi_user.learning_access import is_learning_path_allowed

        lstore = LearningStore()
        scope_norm = scope_filter.normalized() if scope_filter is not None else None
        for tid in lstore.list_all():
            if not tid or not lstore.exists(tid):
                continue
            if not is_learning_path_allowed(tid, allowed_material_ids, lstore=lstore):
                continue
            prog = lstore.load(tid)
            if prog is None:
                continue
            if scope_norm is not None and not scope_norm.is_empty():
                prog_subj = str(getattr(prog, "atlas_subject_id", "") or "").strip()
                if scope_norm.subject_id:
                    if scope_norm.subject_id.startswith("course:"):
                        if scope_norm.subject_id != f"course:{tid}":
                            continue
                    elif prog_subj != scope_norm.subject_id:
                        continue
                if scope_norm.course_id and scope_norm.course_id != tid:
                    continue
            kp_names = {kp.id: kp.name for mod in prog.modules for kp in mod.knowledge_points}
            kp_atlas = {
                kp.id: str(getattr(kp, "atlas_kc_id", "") or "").strip()
                for mod in prog.modules
                for kp in mod.knowledge_points
            }
            kp_tiers = {
                kp.id: str(getattr(kp, "tier", "A") or "A").strip().upper()
                for mod in prog.modules
                for kp in mod.knowledge_points
            }
            kp_mods = {
                kp.id: str(getattr(mod, "id", "") or "").strip()
                for mod in prog.modules
                for kp in mod.knowledge_points
            }
            prog_subj = str(getattr(prog, "atlas_subject_id", "") or "").strip()
            ext_kcs = {
                kp.id
                for mod in prog.modules
                for kp in mod.knowledge_points
                if str(getattr(mod, "id", "") or "").endswith(".m0")
                or (
                    prog_subj
                    and str(getattr(kp, "subject_id", "") or "").strip()
                    and str(getattr(kp, "subject_id", "") or "").strip() != prog_subj
                )
            }
            for task in prog.review_queue or []:
                if float(getattr(task, "due_at", moment + 1)) > moment:
                    continue
                kp_id = str(getattr(task, "knowledge_point_id", "") or "").strip()
                akc = kp_atlas.get(kp_id, "")
                if _is_kp_folded_safe(
                    prog,
                    kp_id,
                    kp_tier=kp_tiers.get(kp_id, "A"),
                    atlas_kc_id=akc,
                    ext_kcs=ext_kcs,
                ):
                    continue
                canonical = objective_kcs.get((tid, kp_id), kp_id)
                if scope_norm is not None and not scope_norm.is_empty():
                    akc = kp_atlas.get(kp_id, "")
                    if scope_norm.kc_id and scope_norm.kc_id.casefold() not in {
                        kp_id.casefold(),
                        canonical.casefold(),
                        akc.casefold(),
                    }:
                        continue
                    if (
                        scope_norm.module_id
                        and kp_mods.get(kp_id, "") != scope_norm.module_id
                        and not akc.casefold().startswith(f"{scope_norm.module_id.casefold()}.")
                    ):
                        continue
                if not kp_id or canonical.casefold() in covered_kcs:
                    continue
                covered_kcs.add(canonical.casefold())
                if kp_id in kp_names:
                    covered_labels.add(kp_names[kp_id].casefold())
                mastery_due += 1
                kc_info = kc_states.get(canonical) or {}
                items.append(
                    {
                        "kind": "mastery",
                        "id": f"{tid}:{kp_id}",
                        "kc_id": canonical,
                        "kc_label": kp_names.get(kp_id, kp_id),
                        "title": kp_names.get(kp_id, kp_id),
                        "subtitle": prog.name,
                        "retrievability": kc_info.get("avg_retrievability"),
                        "p_mastery": kc_info.get("p_mastery"),
                        "href": f"/learning/mastery/{tid}",
                    }
                )
    except Exception as exc:  # noqa: BLE001
        logger.debug("Unified queue mastery load skipped: %s", exc)

    # 3. Course Study due past-exam tasks (read-only, ACL-checked, fail-closed)
    course_study_due = 0
    try:
        from deeptutor.services.course_study.progress import summarize_due_course_study_tasks

        scope_course_id = ""
        if scope_filter is not None:
            sn = scope_filter.normalized()
            if sn.course_id:
                scope_course_id = sn.course_id
            elif sn.subject_id and sn.subject_id.startswith("course:"):
                scope_course_id = sn.subject_id[len("course:") :]
        cs_summary = summarize_due_course_study_tasks(
            course_id=scope_course_id,
            now=moment,
            allowed_material_ids=allowed_material_ids,
        )
        for cs_item in cs_summary.get("items") or []:
            course_study_due += 1
            items.append(
                {
                    "kind": "course_study",
                    "id": str(cs_item["id"]),
                    "kc_id": str(cs_item["kc_id"]),
                    "kc_label": str(cs_item["kc_label"]),
                    "title": str(cs_item["title"]),
                    "subtitle": str(cs_item["subtitle"]),
                    "retrievability": None,
                    "p_mastery": None,
                    "href": str(cs_item["href"]),
                }
            )
    except Exception as exc:  # noqa: BLE001
        logger.debug("Unified queue course_study load skipped: %s", exc)

    total_due = practice_due + mastery_due + sprint_due + course_study_due
    capped_items = items[:budget]
    engaged_kcs = [
        row
        for row in kc_states.values()
        if (
            int(row.get("verified_attempts") or 0) > 0
            or int(row.get("assisted_attempts") or 0) > 0
            or int(row.get("due_count") or 0) > 0
            or bool(row.get("pending_confirmation"))
            or str(row.get("epistemic_tier") or "unseen") not in {"", "unseen"}
        )
    ]
    if scope_filter is not None:
        scope_norm = scope_filter.normalized()
        if not scope_norm.is_empty():
            scoped_kcs = []
            for row in engaged_kcs:
                kid = str(row.get("kc_id") or "").strip()
                if scope_norm.kc_id and kid.casefold() != scope_norm.kc_id.casefold():
                    continue
                if scope_norm.subject_id and not scope_norm.subject_id.startswith("course:"):
                    if not (
                        kid == scope_norm.subject_id or kid.startswith(f"{scope_norm.subject_id}.")
                    ):
                        continue
                if scope_norm.module_id and not kid.casefold().startswith(
                    f"{scope_norm.module_id.casefold()}."
                ):
                    continue
                scoped_kcs.append(row)
            engaged_kcs = scoped_kcs
    kc_summary = sorted(
        engaged_kcs,
        key=lambda row: (row["p_mastery"], -row["due_count"]),
    )[:8]

    return {
        "total_due": total_due,
        "daily_budget": budget,
        "new_available": new_available,
        "unseen_bank_total": unseen_bank_total,
        "estimated_minutes": max(1, min(60, len(capped_items) * 2)) if capped_items else 0,
        "breakdown": {
            "practice": practice_due,
            "mastery": mastery_due,
            "sprint": sprint_due,
            "course_study": course_study_due,
        },
        "items": capped_items,
        "kc_mastery_summary": kc_summary,
    }


CLOSED_BOOK_MASTERY_CAP = 0.65


def apply_closed_book_mastery_cap(
    db_path: Path,
    kc_states: Sequence[dict[str, Any]],
) -> list[dict[str, Any]]:
    """Cap mastery probability & block 'mastered' status for any KC with pending/failed closed-book retest."""
    blocked_kcs: set[tuple[str, str]] = set()
    if db_path.exists():
        with closing(sqlite3.connect(db_path, timeout=6)) as conn:
            if not conn.execute(
                "SELECT 1 FROM sqlite_master WHERE name='practice_closed_book_retests'"
            ).fetchone():
                return [dict(item, closed_book_blocked=False) for item in kc_states]
            rows = conn.execute(
                """SELECT DISTINCT kc_id,material_id FROM practice_closed_book_retests
                   WHERE status IN ('pending', 'failed') AND kc_id != ''"""
            ).fetchall()
            blocked_kcs = {(str(r[0]), str(r[1])) for r in rows}

    capped: list[dict[str, Any]] = []
    for raw in kc_states:
        item = dict(raw)
        kc = str(item.get("kc_id") or item.get("id") or "")
        material = item.get("material_id")
        blocked = (
            (kc, material) in blocked_kcs
            if material is not None
            else any(key == kc for key, _ in blocked_kcs)
        )
        if kc and blocked:
            prob = item.get("mastery_prob", item.get("mastery"))
            raw_prob = 0.5 if prob is None else float(prob)
            item["mastery_prob"] = round(min(raw_prob, CLOSED_BOOK_MASTERY_CAP), 4)
            if "mastery" in item:
                item["mastery"] = item["mastery_prob"]
            if str(item.get("status") or "").lower() == "mastered":
                item["status"] = "provisional_hinted"
            item["closed_book_blocked"] = True
        else:
            item["closed_book_blocked"] = False
        capped.append(item)
    return capped
