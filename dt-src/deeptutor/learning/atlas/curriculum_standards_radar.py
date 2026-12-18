"""Read-only EduGraph health check & National Curriculum Standards (`standard_items`) radar.

Performs a strictly read-only audit across all subject directories under
``deeptutor/learning/atlas/subjects/*`` without modifying any existing atlas files:

1. **EduGraph Health Check**:
   - **Isolated / Orphan KCs**: sub-KCs with zero degree in the prerequisite DAG
     (neither declaring prerequisites nor depended on by any other KC), plus plan/unit
     consistency mismatches (KCs declared in ``curriculum_plan.json`` vs ``units/*.json``).
   - **Cycle Detection**: 3-color DFS over the full prerequisite graph (both intra-subject
     and cross-subject) reporting exact cycle paths.
   - **Broken Prerequisite Links**: prerequisite IDs pointing to non-existent sub-KCs
     (distinguishing intra-subject broken links from cross-subject unresolved references).
   - **Empty Question-Bank / Template Probing**: detects sub-KCs and placement anchors
     lacking deterministic parameterized templates in ``kc_templates``.

2. **National Curriculum Standards (`standard_items`) Coverage Radar**:
   - Maps each subject's units, topics, sub-KCs, explicit ``standard_items`` tags, and
     ``official_standard_ref`` metadata against canonical Ministry of Education
     curriculum standard items (义务教育课标 2022 / 普通高中课标 2017(2020修订) /
     大学数学与计算机类国家标准).
   - Emits per-subject and global radar axes ready for dashboard visualization.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
import importlib
import json
from pathlib import Path
from typing import Any

_DEFAULT_SUBJECTS_DIR = Path(__file__).parent / "subjects"


@dataclass(frozen=True, slots=True)
class StandardItemSpec:
    standard_id: str
    subject_id: str
    domain_zh: str
    domain_en: str
    title_zh: str
    keywords_zh: tuple[str, ...]
    required_tier: str = "A"
    official_doc: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "standard_id": self.standard_id,
            "subject_id": self.subject_id,
            "domain_zh": self.domain_zh,
            "domain_en": self.domain_en,
            "title_zh": self.title_zh,
            "keywords_zh": list(self.keywords_zh),
            "required_tier": self.required_tier,
            "official_doc": self.official_doc,
        }


# Canonical national curriculum standard items catalog (Apache-2.0 clean-room taxonomy
# aligned with MOE compulsory/high-school/university curriculum standards).
NATIONAL_STANDARD_ITEMS: dict[str, tuple[StandardItemSpec, ...]] = {
    "j_math": (
        StandardItemSpec("MOE-JMATH-2022-01", "j_math", "数与代数", "Number & Algebra", "有理数、实数与代数式运算", ("有理数", "实数", "整式", "分式", "二次根式"), "A", "义务教育数学课程标准（2022年版）"),
        StandardItemSpec("MOE-JMATH-2022-02", "j_math", "数与代数", "Number & Algebra", "方程与不等式建模求解", ("方程", "不等式", "一元一次", "一元二次"), "A", "义务教育数学课程标准（2022年版）"),
        StandardItemSpec("MOE-JMATH-2022-03", "j_math", "数与代数", "Number & Algebra", "一次函数、反比例函数与二次函数", ("函数", "一次函数", "反比例", "二次函数"), "A", "义务教育数学课程标准（2022年版）"),
        StandardItemSpec("MOE-JMATH-2022-04", "j_math", "图形与几何", "Geometry", "三角形全等相似、四边形与圆", ("三角形", "全等", "相似", "四边形", "圆"), "A", "义务教育数学课程标准（2022年版）"),
        StandardItemSpec("MOE-JMATH-2022-05", "j_math", "统计与概率", "Statistics & Probability", "抽样数据分析与简单随机事件概率", ("统计", "概率", "方差", "平均数", "中位数"), "A", "义务教育数学课程标准（2022年版）"),
    ),
    "j_phys": (
        StandardItemSpec("MOE-JPHYS-2022-01", "j_phys", "物质", "Matter", "物态变化与质量密度测量", ("物态", "熔化", "密度", "质量", "温度"), "A", "义务教育物理课程标准（2022年版）"),
        StandardItemSpec("MOE-JPHYS-2022-02", "j_phys", "运动和相互作用", "Motion & Force", "机械运动、力、压强与浮力", ("运动", "速度", "压强", "浮力", "牛顿"), "A", "义务教育物理课程标准（2022年版）"),
        StandardItemSpec("MOE-JPHYS-2022-03", "j_phys", "运动和相互作用", "Optics & Sound", "声现象与光的反射折射凸透镜成像", ("声", "光", "反射", "折射", "透镜"), "A", "义务教育物理课程标准（2022年版）"),
        StandardItemSpec("MOE-JPHYS-2022-04", "j_phys", "能量", "Energy & Circuits", "功与机械能、欧姆定律与电功率", ("机械能", "功", "欧姆定律", "电功率", "电路"), "A", "义务教育物理课程标准（2022年版）"),
        StandardItemSpec("MOE-JPHYS-2022-05", "j_phys", "能量", "Electromagnetism", "磁现象、电磁感应与能量守恒", ("磁", "电磁感应", "内能", "热机"), "B", "义务教育物理课程标准（2022年版）"),
    ),
    "j_chem": (
        StandardItemSpec("MOE-JCHEM-2022-01", "j_chem", "科学探究与化学实验", "Lab Inquiry", "物理化学变化判别与实验安全规范", ("物理变化", "化学变化", "实验", "仪器", "气密性"), "A", "义务教育化学课程标准（2022年版）"),
        StandardItemSpec("MOE-JCHEM-2022-02", "j_chem", "物质的性质与应用", "Substances", "空气氧气、水、碳及常见金属与酸碱盐", ("氧气", "水", "碳", "金属", "酸", "碱", "盐"), "A", "义务教育化学课程标准（2022年版）"),
        StandardItemSpec("MOE-JCHEM-2022-03", "j_chem", "物质的组成与结构", "Micro Structure", "分子原子离子、元素与化学式化合价", ("分子", "原子", "离子", "元素", "化合价", "化学式"), "A", "义务教育化学课程标准（2022年版）"),
        StandardItemSpec("MOE-JCHEM-2022-04", "j_chem", "物质的化学变化", "Reactions", "质量守恒定律与化学方程式定量计算", ("质量守恒", "化学方程式", "配平", "反应"), "A", "义务教育化学课程标准（2022年版）"),
        StandardItemSpec("MOE-JCHEM-2022-05", "j_chem", "化学与社会发展", "Solutions & Society", "溶液溶解度与能源材料环境", ("溶液", "溶解度", "质量分数", "燃烧", "能源"), "A", "义务教育化学课程标准（2022年版）"),
    ),
    "j_bio": (
        StandardItemSpec("MOE-JBIO-2022-01", "j_bio", "生物体的结构层次", "Cellular Structure", "显微镜观察、动植物细胞结构与细胞分裂分化", ("显微镜", "细胞", "叶绿体", "线粒体", "细胞分裂", "细胞分化"), "A", "义务教育生物学课程标准（2022年版）"),
        StandardItemSpec("MOE-JBIO-2022-02", "j_bio", "植物的生活", "Plant Physiology", "叶片气孔蒸腾、绿色植物光合作用与呼吸作用", ("光合作用", "呼吸作用", "蒸腾", "气孔", "碳氧平衡"), "A", "义务教育生物学课程标准（2022年版）"),
        StandardItemSpec("MOE-JBIO-2022-03", "j_bio", "人体生理与健康", "Human Physiology", "消化吸收、血液循环与神经激素调节", ("消化", "小肠", "血液循环", "心脏", "反射弧", "激素"), "A", "义务教育生物学课程标准（2022年版）"),
        StandardItemSpec("MOE-JBIO-2022-04", "j_bio", "遗传与进化", "Genetics", "染色体DNA基因关系、显隐性遗传与性别决定", ("染色体", "DNA", "基因", "显性", "隐性", "遗传", "变异"), "A", "义务教育生物学课程标准（2022年版）"),
        StandardItemSpec("MOE-JBIO-2022-05", "j_bio", "生物与环境", "Ecosystems", "生态系统组成、食物链食物网与能量单向流动", ("生态系统", "食物链", "食物网", "能量流动", "分解者"), "A", "义务教育生物学课程标准（2022年版）"),
    ),
    "h_math": (
        StandardItemSpec("MOE-HMATH-2020-01", "h_math", "预备知识与函数", "Functions", "集合逻辑、指对幂三角函数与导数应用", ("集合", "函数", "三角", "导数", "指数", "对数"), "A", "普通高中数学课程标准（2017年版2020年修订）"),
        StandardItemSpec("MOE-HMATH-2020-02", "h_math", "几何与代数", "Vectors & Geometry", "平面与空间向量、立体几何与解析几何圆锥曲线", ("向量", "立体几何", "圆锥曲线", "椭圆", "双曲线", "抛物线"), "A", "普通高中数学课程标准（2017年版2020年修订）"),
        StandardItemSpec("MOE-HMATH-2020-03", "h_math", "概率与统计", "Probability & Stats", "计数原理、条件概率与随机变量分布", ("概率", "统计", "二项", "正态", "排列", "组合"), "A", "普通高中数学课程标准（2017年版2020年修订）"),
        StandardItemSpec("MOE-HMATH-2020-04", "h_math", "数列与推理", "Sequences", "等差等比数列、递推求和与数学归纳法", ("数列", "等差", "等比", "归纳"), "A", "普通高中数学课程标准（2017年版2020年修订）"),
    ),
    "h_phys": (
        StandardItemSpec("MOE-HPHYS-2020-01", "h_phys", "力学", "Mechanics", "匀变速直线运动、牛顿定律、曲线运动与万有引力", ("运动", "牛顿", "圆周", "抛体", "万有引力"), "A", "普通高中物理课程标准（2017年版2020年修订）"),
        StandardItemSpec("MOE-HPHYS-2020-02", "h_phys", "能量与动量", "Energy & Momentum", "机械能守恒、动能定理与动量守恒碰撞", ("机械能", "动能定理", "动量", "碰撞"), "A", "普通高中物理课程标准（2017年版2020年修订）"),
        StandardItemSpec("MOE-HPHYS-2020-03", "h_phys", "电磁学", "Electromagnetism", "静电场、恒定电路、磁场洛伦兹力与电磁感应", ("电场", "电路", "磁场", "洛伦兹", "电磁感应", "法拉第"), "A", "普通高中物理课程标准（2017年版2020年修订）"),
        StandardItemSpec("MOE-HPHYS-2020-04", "h_phys", "热光原", "Thermo Optics Modern", "热力学定律、波动光学与原子光电效应", ("热力学", "理想气体", "光", "波", "光电效应", "原子"), "B", "普通高中物理课程标准（2017年版2020年修订）"),
    ),
    "h_chem": (
        StandardItemSpec("MOE-HCHEM-2020-01", "h_chem", "化学基本概念与定量", "Stoichiometry", "物质的量、氧化还原与离子反应", ("物质的量", "摩尔", "氧化还原", "离子"), "A", "普通高中化学课程标准（2017年版2020年修订）"),
        StandardItemSpec("MOE-HCHEM-2020-02", "h_chem", "物质结构与元素周期律", "Structure", "原子结构、化学键、晶体与元素周期律", ("周期律", "化学键", "晶体", "杂化", "结构"), "A", "普通高中化学课程标准（2017年版2020年修订）"),
        StandardItemSpec("MOE-HCHEM-2020-03", "h_chem", "化学反应原理", "Reaction Principles", "反应热、化学平衡、电解质溶液与电化学", ("平衡", "电离", "水解", "原电池", "电解池", "反应热"), "A", "普通高中化学课程标准（2017年版2020年修订）"),
        StandardItemSpec("MOE-HCHEM-2020-04", "h_chem", "有机化学基础", "Organic Chemistry", "烃及烃的衍生物、官能团转化与有机合成", ("有机", "官能团", "烃", "醇", "羧酸", "酯", "同分异构"), "A", "普通高中化学课程标准（2017年版2020年修订）"),
    ),
    "h_bio": (
        StandardItemSpec("MOE-HBIO-2020-01", "h_bio", "分子与细胞", "Molecules & Cells", "细胞物质组成、跨膜运输、酶ATP与光合呼吸", ("细胞", "跨膜", "酶", "ATP", "光合", "呼吸"), "A", "普通高中生物学课程标准（2017年版2020年修订）"),
        StandardItemSpec("MOE-HBIO-2020-02", "h_bio", "遗传与进化", "Genetics & Evolution", "减数分裂、孟德尔定律、DNA复制表达与变异进化", ("减数分裂", "孟德尔", "DNA", "转录", "翻译", "基因突变"), "A", "普通高中生物学课程标准（2017年版2020年修订）"),
        StandardItemSpec("MOE-HBIO-2020-03", "h_bio", "稳态与调节", "Homeostasis", "内环境稳态、神经冲动传导、体液与免疫调节", ("稳态", "神经", "动作电位", "激素", "免疫"), "A", "普通高中生物学课程标准（2017年版2020年修订）"),
        StandardItemSpec("MOE-HBIO-2020-04", "h_bio", "生物与环境及生物技术", "Ecology & Biotech", "种群群落生态系统能量流动与基因工程", ("种群", "群落", "生态系统", "基因工程", "PCR"), "A", "普通高中生物学课程标准（2017年版2020年修订）"),
    ),
    "u_calc": (
        StandardItemSpec("MOE-UCALC-2020-01", "u_calc", "极限与连续", "Limits & Continuity", "数列与函数极限、无穷小等价与闭区间连续性", ("极限", "连续", "无穷小", "洛必达"), "A", "工科类本科数学基础课程教学基本要求（高等数学）"),
        StandardItemSpec("MOE-UCALC-2020-02", "u_calc", "一元微积分", "Single-Variable Calculus", "导数微分中值定理、泰勒展开与定积分微积分基本定理", ("导数", "中值定理", "泰勒", "积分", "微积分"), "A", "工科类本科数学基础课程教学基本要求（高等数学）"),
        StandardItemSpec("MOE-UCALC-2020-03", "u_calc", "多元微积分", "Multivariable Calculus", "偏导梯度极值、重积分与曲线曲面积分格林高斯公式", ("偏导", "梯度", "二重积分", "曲线积分", "格林", "高斯"), "A", "工科类本科数学基础课程教学基本要求（高等数学）"),
        StandardItemSpec("MOE-UCALC-2020-04", "u_calc", "级数与微分方程", "Series & ODEs", "常数项与幂级数收敛域及常微分方程求解", ("级数", "幂级数", "收敛", "微分方程"), "A", "工科类本科数学基础课程教学基本要求（高等数学）"),
    ),
    "u_linalg": (
        StandardItemSpec("MOE-ULINALG-2020-01", "u_linalg", "行列式与矩阵", "Determinants & Matrices", "行列式展开性质、矩阵运算、逆矩阵与初等变换秩", ("行列式", "矩阵", "逆矩阵", "初等变换", "秩"), "A", "工科类本科数学基础课程教学基本要求（线性代数）"),
        StandardItemSpec("MOE-ULINALG-2020-02", "u_linalg", "向量与线性方程组", "Vectors & Linear Systems", "向量组线性相关性、基础解系与通解结构", ("向量", "线性相关", "基础解系", "线性方程组", "子空间"), "A", "工科类本科数学基础课程教学基本要求（线性代数）"),
        StandardItemSpec("MOE-ULINALG-2020-03", "u_linalg", "特征值与正交化", "Eigenvalues & Orthogonality", "内积施密特正交、特征值特征向量与实对称相似对角化", ("特征值", "特征向量", "正交", "相似", "对角化"), "A", "工科类本科数学基础课程教学基本要求（线性代数）"),
        StandardItemSpec("MOE-ULINALG-2020-04", "u_linalg", "二次型", "Quadratic Forms", "二次型标准形、惯性定理与正定矩阵判别", ("二次型", "惯性", "正定", "合同"), "A", "工科类本科数学基础课程教学基本要求（线性代数）"),
    ),
    "u_prob": (
        StandardItemSpec("MOE-UPROB-2020-01", "u_prob", "随机事件与概率", "Probability Basics", "古典概型、条件概率、全概率与贝叶斯公式", ("条件概率", "贝叶斯", "独立", "随机事件"), "A", "工科类本科数学基础课程教学基本要求（概率论与数理统计）"),
        StandardItemSpec("MOE-UPROB-2020-02", "u_prob", "随机变量与数字特征", "Random Variables", "离散连续分布、多维联合边缘分布与期望方差协方差", ("随机变量", "分布", "期望", "方差", "协方差", "正态"), "A", "工科类本科数学基础课程教学基本要求（概率论与数理统计）"),
        StandardItemSpec("MOE-UPROB-2020-03", "u_prob", "极限定理", "Limit Theorems", "大数定律与中心极限定理近似计算", ("大数定律", "中心极限定理", "切比雪夫"), "A", "工科类本科数学基础课程教学基本要求（概率论与数理统计）"),
        StandardItemSpec("MOE-UPROB-2020-04", "u_prob", "数理统计推断", "Statistical Inference", "抽样分布、矩估计最大似然、置信区间与假设检验", ("最大似然", "点估计", "置信区间", "假设检验", "回归"), "A", "工科类本科数学基础课程教学基本要求（概率论与数理统计）"),
    ),
    "u_discrete": (
        StandardItemSpec("MOE-UDISCRETE-2020-01", "u_discrete", "数理逻辑", "Mathematical Logic", "命题联结词、等值演算范式、一阶谓词量词与自然推理", ("命题", "真值表", "德摩根", "范式", "谓词", "量词", "推理"), "A", "高等学校计算机类专业教学质量国家标准（离散数学核心课程要求）"),
        StandardItemSpec("MOE-UDISCRETE-2020-02", "u_discrete", "集合关系与函数", "Sets, Relations & Functions", "集合幂集运算、二元关系闭包、等价划分、偏序哈斯图与双射", ("集合", "幂集", "二元关系", "等价关系", "偏序", "哈斯图", "双射"), "A", "高等学校计算机类专业教学质量国家标准（离散数学核心课程要求）"),
        StandardItemSpec("MOE-UDISCRETE-2020-03", "u_discrete", "图论与树", "Graph Theory & Trees", "握手定理、欧拉哈密顿图、平面图欧拉公式与生成树霍夫曼树", ("图论", "握手定理", "欧拉", "哈密顿", "平面图", "生成树", "霍夫曼"), "A", "高等学校计算机类专业教学质量国家标准（离散数学核心课程要求）"),
        StandardItemSpec("MOE-UDISCRETE-2020-04", "u_discrete", "组合计数与递推", "Combinatorics & Recurrence", "加乘原理排列组合、容斥错排、鸽巢原理与线性递推方程", ("排列", "组合", "容斥", "错排", "鸽巢", "递推", "母函数"), "A", "高等学校计算机类专业教学质量国家标准（离散数学核心课程要求）"),
    ),
}


@dataclass(frozen=True, slots=True)
class SubjectHealthSummary:
    subject_id: str
    unit_count: int
    kc_count: int
    anchor_count: int
    isolated_kcs: tuple[str, ...]
    intra_cycles: tuple[tuple[str, ...], ...]
    broken_intra_prereqs: tuple[dict[str, str], ...]
    broken_cross_prereqs: tuple[dict[str, str], ...]
    plan_unit_mismatches: tuple[str, ...]
    template_covered_kcs: int
    empty_question_bank_anchors: tuple[str, ...]
    template_coverage_ratio: float
    health_score: float
    empty_question_bank_kc_count: int = 0

    def to_dict(self) -> dict[str, Any]:
        return {
            "subject_id": self.subject_id,
            "unit_count": self.unit_count,
            "kc_count": self.kc_count,
            "anchor_count": self.anchor_count,
            "isolated_kcs": list(self.isolated_kcs),
            "isolated_kc_count": len(self.isolated_kcs),
            "intra_cycles": [list(c) for c in self.intra_cycles],
            "broken_intra_prereqs": list(self.broken_intra_prereqs),
            "broken_cross_prereqs": list(self.broken_cross_prereqs),
            "plan_unit_mismatches": list(self.plan_unit_mismatches),
            "template_covered_kcs": self.template_covered_kcs,
            "empty_question_bank_anchors": list(self.empty_question_bank_anchors),
            "empty_question_bank_kc_count": self.empty_question_bank_kc_count,
            "template_coverage_ratio": round(self.template_coverage_ratio, 4),
            "health_score": round(self.health_score, 4),
        }


@dataclass(frozen=True, slots=True)
class EduGraphHealthReport:
    subjects_scanned: tuple[str, ...]
    total_kcs: int
    total_isolated_kcs: int
    global_cycles: tuple[tuple[str, ...], ...]
    total_broken_intra_prereqs: int
    total_broken_cross_prereqs: int
    total_empty_question_bank_anchors: int
    subjects: dict[str, SubjectHealthSummary] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "subjects_scanned": list(self.subjects_scanned),
            "total_kcs": self.total_kcs,
            "total_isolated_kcs": self.total_isolated_kcs,
            "global_cycles": [list(c) for c in self.global_cycles],
            "has_cycles": len(self.global_cycles) > 0,
            "total_broken_intra_prereqs": self.total_broken_intra_prereqs,
            "total_broken_cross_prereqs": self.total_broken_cross_prereqs,
            "total_empty_question_bank_anchors": self.total_empty_question_bank_anchors,
            "subjects": {sid: s.to_dict() for sid, s in self.subjects.items()},
        }


@dataclass(frozen=True, slots=True)
class StandardCoverageItem:
    standard_id: str
    domain_zh: str
    title_zh: str
    covered: bool
    matched_kc_ids: tuple[str, ...]
    matched_unit_ids: tuple[str, ...]
    match_source: str  # "explicit_tag" | "keyword_aligned" | "uncovered"

    def to_dict(self) -> dict[str, Any]:
        return {
            "standard_id": self.standard_id,
            "domain_zh": self.domain_zh,
            "title_zh": self.title_zh,
            "covered": self.covered,
            "matched_kc_count": len(self.matched_kc_ids),
            "matched_kc_ids": list(self.matched_kc_ids[:12]),
            "matched_unit_ids": list(self.matched_unit_ids),
            "match_source": self.match_source,
        }


@dataclass(frozen=True, slots=True)
class SubjectStandardsRadar:
    subject_id: str
    name_zh: str
    name_en: str
    official_standard_doc: str
    total_standard_items: int
    covered_standard_items: int
    coverage_ratio: float
    explicit_tagged_ratio: float
    standard_items: tuple[StandardCoverageItem, ...]
    uncovered_standard_ids: tuple[str, ...]
    radar_axes: dict[str, float]

    def to_dict(self) -> dict[str, Any]:
        return {
            "subject_id": self.subject_id,
            "name_zh": self.name_zh,
            "name_en": self.name_en,
            "official_standard_doc": self.official_standard_doc,
            "total_standard_items": self.total_standard_items,
            "covered_standard_items": self.covered_standard_items,
            "coverage_ratio": round(self.coverage_ratio, 4),
            "explicit_tagged_ratio": round(self.explicit_tagged_ratio, 4),
            "standard_items": [item.to_dict() for item in self.standard_items],
            "uncovered_standard_ids": list(self.uncovered_standard_ids),
            "radar_axes": {k: round(v, 4) for k, v in self.radar_axes.items()},
        }


@dataclass(frozen=True, slots=True)
class CurriculumStandardsRadarReport:
    subjects_scanned: tuple[str, ...]
    total_standard_items: int
    covered_standard_items: int
    overall_coverage_ratio: float
    subjects: dict[str, SubjectStandardsRadar] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "subjects_scanned": list(self.subjects_scanned),
            "total_standard_items": self.total_standard_items,
            "covered_standard_items": self.covered_standard_items,
            "overall_coverage_ratio": round(self.overall_coverage_ratio, 4),
            "subjects": {sid: s.to_dict() for sid, s in self.subjects.items()},
        }


@dataclass(slots=True)
class _LoadedSubjectSnapshot:
    subject_id: str
    plan: dict[str, Any]
    units: dict[str, list[dict[str, Any]]]
    kcs: dict[str, dict[str, Any]]
    plan_kc_ids: set[str]


def _load_subjects_readonly(
    subjects_dir: Path | None = None,
    include_subjects: Iterable[str] | None = None,
) -> dict[str, _LoadedSubjectSnapshot]:
    root = Path(subjects_dir) if subjects_dir is not None else _DEFAULT_SUBJECTS_DIR
    allow = {str(s).strip() for s in include_subjects} if include_subjects is not None else None
    loaded: dict[str, _LoadedSubjectSnapshot] = {}
    if not root.is_dir():
        return loaded

    for entry in sorted(root.iterdir(), key=lambda p: p.name):
        if not entry.is_dir() or entry.name.startswith((".", "_")):
            continue
        subject_id = entry.name
        if allow is not None and subject_id not in allow:
            continue
        plan_path = entry / "curriculum_plan.json"
        if not plan_path.is_file():
            continue
        plan = json.loads(plan_path.read_text(encoding="utf-8"))
        units_dir = entry / "units"
        units: dict[str, list[dict[str, Any]]] = {}
        kcs: dict[str, dict[str, Any]] = {}
        if units_dir.is_dir():
            for ufile in sorted(units_dir.glob("*.json"), key=lambda p: p.name):
                raw_unit = json.loads(ufile.read_text(encoding="utf-8"))
                unit_id = str(raw_unit.get("unit_id") or f"{subject_id}.{ufile.stem}")
                sub_kcs = [kc for kc in (raw_unit.get("sub_kcs") or []) if isinstance(kc, dict)]
                units[unit_id] = sub_kcs
                for kc in sub_kcs:
                    kid = str(kc.get("sub_kc_id") or "").strip()
                    if kid:
                        kcs[kid] = kc

        plan_kc_ids: set[str] = set()
        for unit in plan.get("units") or []:
            if not isinstance(unit, dict):
                continue
            for topic in unit.get("topics") or []:
                if isinstance(topic, dict):
                    for kid in topic.get("sub_kc_ids") or []:
                        if str(kid).strip():
                            plan_kc_ids.add(str(kid).strip())
            tiers = unit.get("kc_tiers") or {}
            if isinstance(tiers, dict):
                for tier_list in tiers.values():
                    if isinstance(tier_list, list):
                        for kid in tier_list:
                            if str(kid).strip():
                                plan_kc_ids.add(str(kid).strip())

        loaded[subject_id] = _LoadedSubjectSnapshot(
            subject_id=subject_id,
            plan=plan,
            units=units,
            kcs=kcs,
            plan_kc_ids=plan_kc_ids,
        )
    return loaded


def _discover_available_template_kc_ids(subject_ids: Iterable[str]) -> set[str]:
    """Read-only probe of ``KC_TEMPLATE_REGISTRY`` plus standalone ``kc_templates/<subject>.py`` modules."""
    covered: set[str] = set()
    try:
        from deeptutor.learning.atlas.kc_templates import KC_TEMPLATE_REGISTRY

        covered.update(KC_TEMPLATE_REGISTRY.keys())
    except Exception:
        pass

    for sid in subject_ids:
        mod_name = f"deeptutor.learning.atlas.kc_templates.{sid}"
        try:
            mod = importlib.import_module(mod_name)
            templates = getattr(mod, "TEMPLATES", None)
            if isinstance(templates, Mapping):
                covered.update(str(k) for k in templates.keys())
        except Exception:
            continue
    return covered


def _detect_cycles(adjacency: Mapping[str, Sequence[str]]) -> list[tuple[str, ...]]:
    """Deterministic 3-color DFS cycle detector over directed prerequisite edges."""
    color: dict[str, int] = {}  # 0=unvisited, 1=visiting, 2=done
    stack: list[str] = []
    pos_in_stack: dict[str, int] = {}
    cycles: list[tuple[str, ...]] = []
    seen_canonical: set[tuple[str, ...]] = set()

    def _dfs(node: str) -> None:
        color[node] = 1
        pos_in_stack[node] = len(stack)
        stack.append(node)
        for nxt in adjacency.get(node, ()):
            if nxt not in adjacency:
                continue
            st = color.get(nxt, 0)
            if st == 0:
                _dfs(nxt)
            elif st == 1:
                idx = pos_in_stack[nxt]
                raw_cycle = stack[idx:]
                if raw_cycle:
                    min_node = min(raw_cycle)
                    rot = raw_cycle.index(min_node)
                    canon = tuple(raw_cycle[rot:] + raw_cycle[:rot])
                    if canon not in seen_canonical:
                        seen_canonical.add(canon)
                        cycles.append(canon + (canon[0],))
        stack.pop()
        pos_in_stack.pop(node, None)
        color[node] = 2

    for node in sorted(adjacency.keys()):
        if color.get(node, 0) == 0:
            _dfs(node)
    return cycles


def run_edugraph_health_check(
    subjects_dir: str | Path | None = None,
    *,
    include_subjects: Iterable[str] | None = None,
) -> EduGraphHealthReport:
    """Execute one-shot read-only EduGraph health check over all subjects on disk."""
    root_path = Path(subjects_dir) if subjects_dir is not None else None
    all_loaded = _load_subjects_readonly(root_path, include_subjects=None)
    if include_subjects is not None:
        allow = {str(s).strip() for s in include_subjects}
        loaded = {sid: snap for sid, snap in all_loaded.items() if sid in allow}
    else:
        loaded = all_loaded

    # Resolve cross-subject references & incoming bridge edges against the full universe on disk
    # so single-subject checks (`include_subjects=["h_phys"]`) don't false-positive on valid bridges.
    all_kc_ids: set[str] = {kid for snap in all_loaded.values() for kid in snap.kcs}
    scoped_kc_ids: set[str] = {kid for snap in loaded.values() for kid in snap.kcs}
    template_kc_ids = _discover_available_template_kc_ids(loaded.keys())

    # Global directed graph: edge kc_id -> prereq_id (dependency direction)
    global_in_degree: dict[str, int] = defaultdict(int)
    for snap in all_loaded.values():
        for kid, kc in snap.kcs.items():
            prereqs = list(dict.fromkeys(str(p).strip() for p in (kc.get("prerequisite_ids") or []) if str(p).strip()))
            for pid in prereqs:
                if pid in all_kc_ids and pid != kid:
                    global_in_degree[pid] += 1

    global_adj: dict[str, list[str]] = {}
    for snap in loaded.values():
        for kid, kc in snap.kcs.items():
            prereqs = list(dict.fromkeys(str(p).strip() for p in (kc.get("prerequisite_ids") or []) if str(p).strip()))
            global_adj[kid] = prereqs

    global_cycles = tuple(_detect_cycles(global_adj))

    subject_summaries: dict[str, SubjectHealthSummary] = {}
    total_isolated = 0
    total_broken_intra = 0
    total_broken_cross = 0
    total_empty_anchors = 0

    for sid, snap in loaded.items():
        intra_adj: dict[str, list[str]] = {}
        broken_intra: list[dict[str, str]] = []
        broken_cross: list[dict[str, str]] = []
        isolated: list[str] = []
        empty_anchors: list[str] = []
        anchor_count = 0
        template_covered = 0

        for kid, kc in sorted(snap.kcs.items()):
            prereqs = list(dict.fromkeys(str(p).strip() for p in (kc.get("prerequisite_ids") or []) if str(p).strip()))
            intra_prereqs: list[str] = []
            valid_out_edges = 0
            for pid in prereqs:
                p_subj = pid.split(".", 1)[0] if "." in pid else sid
                if pid in snap.kcs:
                    intra_prereqs.append(pid)
                    if pid != kid:
                        valid_out_edges += 1
                elif pid in all_kc_ids:
                    valid_out_edges += 1
                elif p_subj == sid:
                    broken_intra.append({"kc_id": kid, "missing_prereq_id": pid})
                else:
                    broken_cross.append({"kc_id": kid, "missing_prereq_id": pid, "target_subject": p_subj})
            intra_adj[kid] = intra_prereqs

            # Isolated = neither valid outgoing prereq nor referenced as prereq by any other KC
            if valid_out_edges == 0 and global_in_degree.get(kid, 0) == 0:
                isolated.append(kid)

            # Template / question bank probe (matches sub_kc_id or any legacy_v1_kc_ids)
            legacy_ids = [str(x).strip() for x in (kc.get("legacy_v1_kc_ids") or []) if str(x).strip()]
            has_template = kid in template_kc_ids or any(lid in template_kc_ids for lid in legacy_ids)
            if has_template:
                template_covered += 1
            if bool(kc.get("is_placement_anchor", False)):
                anchor_count += 1
                if not has_template:
                    empty_anchors.append(kid)

        intra_cycles = tuple(_detect_cycles(intra_adj))
        only_in_plan = sorted(snap.plan_kc_ids - set(snap.kcs.keys()))
        only_in_units = sorted(set(snap.kcs.keys()) - snap.plan_kc_ids)
        mismatches = [f"plan_only:{k}" for k in only_in_plan] + [f"unit_only:{k}" for k in only_in_units]

        kc_total = len(snap.kcs)
        tmpl_ratio = (template_covered / kc_total) if kc_total else 0.0
        connected_ratio = (1.0 - len(isolated) / kc_total) if kc_total else 0.0
        prereq_integrity = 1.0 if not broken_intra else max(0.0, 1.0 - len(broken_intra) / max(1, kc_total))
        acyclic_factor = 1.0 if not intra_cycles else 0.0
        health_score = 0.35 * acyclic_factor + 0.35 * prereq_integrity + 0.20 * connected_ratio + 0.10 * min(1.0, tmpl_ratio * 4.0)

        total_isolated += len(isolated)
        total_broken_intra += len(broken_intra)
        total_broken_cross += len(broken_cross)
        total_empty_anchors += len(empty_anchors)

        subject_summaries[sid] = SubjectHealthSummary(
            subject_id=sid,
            unit_count=len(snap.units),
            kc_count=kc_total,
            anchor_count=anchor_count,
            isolated_kcs=tuple(isolated),
            intra_cycles=intra_cycles,
            broken_intra_prereqs=tuple(broken_intra),
            broken_cross_prereqs=tuple(broken_cross),
            plan_unit_mismatches=tuple(mismatches),
            template_covered_kcs=template_covered,
            empty_question_bank_anchors=tuple(empty_anchors),
            empty_question_bank_kc_count=max(0, kc_total - template_covered),
            template_coverage_ratio=tmpl_ratio,
            health_score=health_score,
        )

    return EduGraphHealthReport(
        subjects_scanned=tuple(sorted(loaded.keys())),
        total_kcs=len(scoped_kc_ids),
        total_isolated_kcs=total_isolated,
        global_cycles=global_cycles,
        total_broken_intra_prereqs=total_broken_intra,
        total_broken_cross_prereqs=total_broken_cross,
        total_empty_question_bank_anchors=total_empty_anchors,
        subjects=subject_summaries,
    )


def build_curriculum_standards_radar(
    subjects_dir: str | Path | None = None,
    *,
    include_subjects: Iterable[str] | None = None,
    health_report: EduGraphHealthReport | None = None,
) -> CurriculumStandardsRadarReport:
    """Compute National Curriculum Standards (`standard_items`) coverage radar across all subjects."""
    loaded = _load_subjects_readonly(
        Path(subjects_dir) if subjects_dir is not None else None,
        include_subjects=include_subjects,
    )
    health = health_report or run_edugraph_health_check(subjects_dir, include_subjects=include_subjects)

    radars: dict[str, SubjectStandardsRadar] = {}
    grand_total = 0
    grand_covered = 0

    for sid, snap in loaded.items():
        plan = snap.plan
        std_ref = plan.get("official_standard_ref") if isinstance(plan.get("official_standard_ref"), dict) else {}
        official_doc = str(std_ref.get("document") or "")

        # Collect baseline standard items from catalog plus any custom standard_items declared in plan
        catalog_items = list(NATIONAL_STANDARD_ITEMS.get(sid, ()))
        known_ids = {item.standard_id for item in catalog_items}
        for raw_si in plan.get("standard_items") or []:
            if isinstance(raw_si, dict) and str(raw_si.get("standard_id") or "").strip():
                stid = str(raw_si["standard_id"]).strip()
                if stid not in known_ids:
                    known_ids.add(stid)
                    catalog_items.append(
                        StandardItemSpec(
                            standard_id=stid,
                            subject_id=sid,
                            domain_zh=str(raw_si.get("domain_zh") or ""),
                            domain_en=str(raw_si.get("domain_en") or ""),
                            title_zh=str(raw_si.get("title_zh") or stid),
                            keywords_zh=tuple(str(k) for k in (raw_si.get("keywords_zh") or ())),
                            required_tier=str(raw_si.get("required_tier") or "A"),
                            official_doc=official_doc,
                        )
                    )

        # Build searchable text corpora per unit and per KC, plus explicit standard_item tags
        explicit_by_std_kcs: dict[str, list[str]] = defaultdict(list)
        explicit_by_std_units: dict[str, list[str]] = defaultdict(list)
        unit_texts: dict[str, str] = {}

        for unit in plan.get("units") or []:
            if not isinstance(unit, dict):
                continue
            uid = str(unit.get("unit_id") or "")
            parts = [
                str(unit.get("name_zh") or ""),
                " ".join(str(x) for x in (unit.get("core_literacy_goals_zh") or [])),
                " ".join(str(x) for x in (unit.get("core_problem_models_zh") or [])),
                " ".join(str(t.get("title_zh") or "") for t in (unit.get("topics") or []) if isinstance(t, dict)),
            ]
            unit_texts[uid] = " ".join(parts)
            for tag in unit.get("standard_items") or []:
                t_id = str(tag.get("standard_id") if isinstance(tag, dict) else tag).strip()
                if t_id:
                    explicit_by_std_units[t_id].append(uid)

        for kid, kc in snap.kcs.items():
            for tag in kc.get("standard_items") or []:
                t_id = str(tag.get("standard_id") if isinstance(tag, dict) else tag).strip()
                if t_id:
                    explicit_by_std_kcs[t_id].append(kid)
                    uid = str(kc.get("unit_id") or "")
                    if uid and uid not in explicit_by_std_units[t_id]:
                        explicit_by_std_units[t_id].append(uid)

        coverage_items: list[StandardCoverageItem] = []
        uncovered_ids: list[str] = []
        explicit_count = 0

        for spec in catalog_items:
            exp_kcs = sorted(set(explicit_by_std_kcs.get(spec.standard_id, ())))
            exp_units = sorted(set(explicit_by_std_units.get(spec.standard_id, ())))
            if exp_kcs or exp_units:
                explicit_count += 1
                coverage_items.append(
                    StandardCoverageItem(
                        standard_id=spec.standard_id,
                        domain_zh=spec.domain_zh,
                        title_zh=spec.title_zh,
                        covered=True,
                        matched_kc_ids=tuple(exp_kcs),
                        matched_unit_ids=tuple(exp_units),
                        match_source="explicit_tag",
                    )
                )
                continue

            # Keyword alignment across sub-KC names and unit descriptions
            matched_kcs: list[str] = []
            matched_units: set[str] = set()
            for kid, kc in snap.kcs.items():
                name_zh = str(kc.get("name_zh") or "")
                if any(kw in name_zh for kw in spec.keywords_zh):
                    matched_kcs.append(kid)
                    uid = str(kc.get("unit_id") or "")
                    if uid:
                        matched_units.add(uid)
            for uid, utext in unit_texts.items():
                if any(kw in utext for kw in spec.keywords_zh):
                    matched_units.add(uid)

            is_covered = bool(matched_kcs or matched_units)
            if not is_covered:
                uncovered_ids.append(spec.standard_id)
            coverage_items.append(
                StandardCoverageItem(
                    standard_id=spec.standard_id,
                    domain_zh=spec.domain_zh,
                    title_zh=spec.title_zh,
                    covered=is_covered,
                    matched_kc_ids=tuple(sorted(matched_kcs)),
                    matched_unit_ids=tuple(sorted(matched_units)),
                    match_source="keyword_aligned" if is_covered else "uncovered",
                )
            )

        total_items = len(coverage_items)
        covered_items = sum(1 for item in coverage_items if item.covered)
        cov_ratio = (covered_items / total_items) if total_items else 0.0
        exp_ratio = (explicit_count / total_items) if total_items else 0.0

        sh = health.subjects.get(sid)
        kc_cnt = sh.kc_count if sh else len(snap.kcs)
        connectivity = (1.0 - len(sh.isolated_kcs) / kc_cnt) if (sh and kc_cnt) else 0.0
        prereq_ok = (1.0 - len(sh.broken_intra_prereqs) / max(1, kc_cnt)) if sh else 1.0
        acyclic = 1.0 if (not sh or not sh.intra_cycles) else 0.0
        anchor_bank = (
            1.0 - len(sh.empty_question_bank_anchors) / max(1, sh.anchor_count)
            if (sh and sh.anchor_count > 0)
            else (sh.template_coverage_ratio if sh else 0.0)
        )

        radar_axes = {
            "standard_coverage": cov_ratio,
            "prereq_integrity": max(0.0, prereq_ok),
            "graph_connectivity": max(0.0, connectivity),
            "anchor_bank_coverage": max(0.0, anchor_bank),
            "acyclic_health": acyclic,
        }

        grand_total += total_items
        grand_covered += covered_items

        radars[sid] = SubjectStandardsRadar(
            subject_id=sid,
            name_zh=str(plan.get("name_zh") or sid),
            name_en=str(plan.get("name_en") or sid),
            official_standard_doc=official_doc or (catalog_items[0].official_doc if catalog_items else ""),
            total_standard_items=total_items,
            covered_standard_items=covered_items,
            coverage_ratio=cov_ratio,
            explicit_tagged_ratio=exp_ratio,
            standard_items=tuple(coverage_items),
            uncovered_standard_ids=tuple(uncovered_ids),
            radar_axes=radar_axes,
        )

    return CurriculumStandardsRadarReport(
        subjects_scanned=tuple(sorted(loaded.keys())),
        total_standard_items=grand_total,
        covered_standard_items=grand_covered,
        overall_coverage_ratio=(grand_covered / grand_total) if grand_total else 0.0,
        subjects=radars,
    )


def run_full_curriculum_audit(
    subjects_dir: str | Path | None = None,
    *,
    include_subjects: Iterable[str] | None = None,
) -> dict[str, Any]:
    """Run both EduGraph health check and National Curriculum Standards radar in one read-only pass."""
    health = run_edugraph_health_check(subjects_dir, include_subjects=include_subjects)
    radar = build_curriculum_standards_radar(
        subjects_dir,
        include_subjects=include_subjects,
        health_report=health,
    )
    return {
        "schema_version": "edugraph_curriculum_radar_v1",
        "health": health.to_dict(),
        "standards_radar": radar.to_dict(),
    }


__all__ = [
    "CurriculumStandardsRadarReport",
    "EduGraphHealthReport",
    "NATIONAL_STANDARD_ITEMS",
    "StandardCoverageItem",
    "StandardItemSpec",
    "SubjectHealthSummary",
    "SubjectStandardsRadar",
    "build_curriculum_standards_radar",
    "run_edugraph_health_check",
    "run_full_curriculum_audit",
]
