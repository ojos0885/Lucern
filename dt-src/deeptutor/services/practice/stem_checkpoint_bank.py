"""Deterministic 9-Subject / 80-Module Parameterized STEM Checkpoint Bank.

Zero LLM calls, zero bare ``sqlite3.connect()`` calls, < 5ms per module.
Delegates all KC-level parameterized STEM question generation to the shared
``deeptutor.learning.atlas.kc_templates`` registry (zero duplicate question banks)
while retaining module/keyword resolution and SAQUET card auditing.
"""

from __future__ import annotations

import hashlib
import random
import re
from typing import Any, Callable

from deeptutor.learning.atlas.choice_sanitizer import (
    detect_option_spoiler_leak,
    normalize_spaced_inline_math,
    sanitize_student_choice_text,
)
from deeptutor.learning.atlas.kc_templates import (
    KC_TEMPLATE_REGISTRY,
    make_checkpoint_fn,
    render_checkpoint_mcq,
)
from deeptutor.services.practice.card_quality import (
    audit_card_candidate,
    has_unbalanced_math_or_markdown,
)

ATLAS_SUBJECTS: tuple[str, ...] = (
    "j_math",
    "j_phys",
    "j_chem",
    "h_math",
    "h_phys",
    "h_chem",
    "h_bio",
    "u_calc",
    "u_linalg",
    "u_prob",
)
STEM_SUBJECT_IDS: tuple[str, ...] = ATLAS_SUBJECTS
_GRADE_BAND_BY_SUBJECT: dict[str, str] = {
    "j_math": "junior_high",
    "j_phys": "junior_high",
    "j_chem": "junior_high",
    "h_math": "high_school",
    "h_phys": "high_school",
    "h_chem": "high_school",
    "h_bio": "high_school",
    "u_calc": "university",
    "u_linalg": "university",
    "u_prob": "university",
}

_ATLAS_MOD_RE = re.compile(r"^([a-z_]+)\.((?:m|u)\d+)$")
_ATLAS_KC_RE = re.compile(r"^([a-z_]+)\.((?:m|u)\d+)\.((?:k|t)\d+(?:\.s\d+)?)$")

_HARD_NON_STEM_EXCLUSION_KEYWORDS: tuple[str, ...] = (
    "民法",
    "刑法",
    "宪法",
    "行政法",
    "法学",
    "正当防卫",
    "善意取得",
    "物权",
    "侵权",
    "违约",
    "无因管理",
    "不当得利",
    "法定代理",
    "法律行为",
    "历史",
    "条约",
    "新民主主义",
    "政治",
    "外交政策",
    "社会主要矛盾",
    "哲学",
    "文学",
    "语文",
    "修辞",
    "古诗词",
    "心绞痛",
    "受体阻滞",
    "药理机制",
    "禁忌证",
    "禁忌症",
    "临床内科",
    "临床外科",
    "临床医学",
    "临床药学",
    "临床药理",
    "临床免疫",
    "临床肿瘤",
    "临床神经",
    "临床检验",
    "临床急诊",
    "临床诊疗",
    "临床治疗",
    "临床应用",
    "临床指南",
    "内科学",
    "外科学",
    "传染病学",
    "药理学",
    "急诊医学",
    "循证医学",
    "病理生理",
    "药代动力学",
    "治疗指南",
    "诊疗指南",
    "治疗方案",
    "治疗原则",
    "用药指南",
    "合理用药",
    "经验性治疗",
    "降阶梯治疗",
    "预防性应用",
    "围手术期",
    "毒性监测",
    "血药浓度监测",
    "监测血药浓度",
    "耳肾毒性",
    "不良反应",
    "免疫抑制治疗",
    "抗栓治疗",
    "抗病毒治疗",
    "抗感染治疗",
    "社区获得性肺炎",
    "医院获得性肺炎",
    "重症肺炎",
    "细菌性痢疾",
    "重症感染",
    "脓毒症",
    "切口感染",
    "心衰",
    "心肌缺血",
    "心肌梗死",
    "肾功能不全",
    "肝性脑病",
    "重症肌无力",
    "氨基糖苷",
    "β内酰胺",
    "糖皮质激素",
    "非甾体抗炎",
    "吗啡",
    "抗菌药物",
    "化疗耐药",
    "经济学",
    "信息不对称",
    "law",
    "legal",
    "tort",
    "contract",
    "criminal",
    "history",
    "politics",
    "philosophy",
    "literature",
    "pharmacology",
    "clinical medicine",
    "clinical pharmacy",
    "internal medicine",
    "empirical therapy",
    "antibiotic therapy",
    "treatment guideline",
    "treatment regimen",
    "toxicity monitoring",
    "therapeutic drug monitoring",
    "adverse reaction",
    "contraindication",
    "renal insufficiency",
    "community-acquired pneumonia",
    "angina",
    "sepsis",
    "pharmacokinetics",
    "economics",
)

_MEDICAL_EXCLUSION_KEYWORDS: tuple[str, ...] = (
    "medicine",
    "clinical",
    "pathology",
    "infectious disease",
    "医学",
    "临床",
    "病理",
    "内科",
    "外科",
    "药学",
    "药理",
    "诊疗",
)

_NON_STEM_EXCLUSION_KEYWORDS: tuple[str, ...] = (
    *_HARD_NON_STEM_EXCLUSION_KEYWORDS,
    *_MEDICAL_EXCLUSION_KEYWORDS,
)

# Ordered from most specific to broader STEM module topics (excluding svd/奇异值 to preserve mod_svd invariant)
_NON_ATLAS_KEYWORD_MAP: tuple[tuple[tuple[str, ...], str, str], ...] = (
    # h_math v2 solid geometry & space vector (keep generic 立体几何/二面角 on h_math.m7 for legacy invariant)
    (("立体几何初步",), "h_math", "h_math.u07"),
    (("空间向量与立体几何",), "h_math", "h_math.u09"),
    (("立体几何", "空间向量", "三垂线", "法向量", "二面角", "线面角", "异面直线", "solid geometry", "normal vector"), "h_math", "h_math.m7"),
    # h_math v2 high-school topics that share keywords with u_calc / u_prob (must precede university rules)
    (("一元函数的导数", "导数及其应用", "导数与单调性", "极值点偏移"), "h_math", "h_math.u13"),
    (("统计基础与概率初步", "分层随机抽样", "频率分布直方图", "百分位数", "样本空间、随机事件"), "h_math", "h_math.u08"),
    (("计数原理", "随机变量分布与", "成对数据统计分析", "超几何分布", "独立性检验"), "h_math", "h_math.u14"),
    # u_calc
    (("定积分", "反常积分", "换元积分", "definite integral", "improper integral"), "u_calc", "u_calc.m6"),
    (("不定积分", "分部积分", "原函数", "indefinite integral", "antiderivative"), "u_calc", "u_calc.m5"),
    (("微分方程", "通解", "特解", "differential equation", "ode"), "u_calc", "u_calc.m7"),
    (("偏导", "全微分", "梯度", "拉格朗日乘数", "partial derivative", "gradient"), "u_calc", "u_calc.m8"),
    (("重积分", "格林公式", "高斯公式", "曲面积分", "曲线积分", "multiple integral"), "u_calc", "u_calc.m9"),
    (("级数", "收敛半径", "taylor", "泰勒", "罗尔", "拉格朗日中值", "洛必达"), "u_calc", "u_calc.m10"),
    (("连续", "间断", "零点定理", "介值定理"), "u_calc", "u_calc.m2"),
    (("极限", "无穷小", "夹逼", "limit"), "u_calc", "u_calc.m1"),
    (("导数", "求导", "链式法则", "隐函数", "derivative", "chain rule"), "u_calc", "u_calc.m3"),
    # u_linalg
    (("特征值", "特征向量", "对角化", "eigenvalue", "diagonalization"), "u_linalg", "u_linalg.m7"),
    (("行列式", "余子式", "克拉默", "determinant", "cramer"), "u_linalg", "u_linalg.m1"),
    (("二次型", "正定", "惯性定理", "赫尔维茨", "quadratic form"), "u_linalg", "u_linalg.m9"),
    (("正交", "施密特", "最小二乘", "gram-schmidt", "orthogonal"), "u_linalg", "u_linalg.m8"),
    (("线性空间", "线性变换", "核空间", "值域", "不变子空间", "linear space", "linear transformation"), "u_linalg", "u_linalg.m6"),
    (("线性方程组", "基础解系", "齐次", "rank-nullity"), "u_linalg", "u_linalg.m5"),
    (("线性相关", "线性无关", "极大无关组", "向量组"), "u_linalg", "u_linalg.m4"),
    (("初等变换", "矩阵的秩", "高斯消元", "rref"), "u_linalg", "u_linalg.m3"),
    (("伴随矩阵", "逆矩阵", "矩阵乘法", "分块矩阵"), "u_linalg", "u_linalg.m2"),
    # u_prob
    (("贝叶斯", "全概率", "条件概率", "bayes", "conditional probability"), "u_prob", "u_prob.m1"),
    (("正态分布", "泊松分布", "二项分布", "指数分布", "概率密度", "normal distribution"), "u_prob", "u_prob.m2"),
    (("期望", "方差", "协方差", "相关系数", "切比雪夫", "expectation", "variance", "covariance"), "u_prob", "u_prob.m5"),
    (("中心极限定理", "大数定律", "central limit"), "u_prob", "u_prob.m6"),
    (("卡方", "t分布", "f分布", "抽样", "样本方差"), "u_prob", "u_prob.m7"),
    (("极大似然", "矩估计", "置信区间", "mle", "confidence interval"), "u_prob", "u_prob.m8"),
    (("假设检验", "p值", "线性回归", "最小二乘回归", "hypothesis test"), "u_prob", "u_prob.m9"),
    # h_math
    (("圆锥曲线", "椭圆", "双曲线", "抛物线", "解析几何", "conic", "ellipse"), "h_math", "h_math.m8"),
    (("三角函数", "诱导公式", "二倍角", "正弦定理", "余弦定理", "trigonometric"), "h_math", "h_math.m4"),
    (("平面向量", "数量积", "vector dot"), "h_math", "h_math.m5"),
    (("数列", "等差", "等比", "数学归纳", "sequence"), "h_math", "h_math.m6"),
    (("指数函数", "对数函数", "幂函数", "换底公式", "logarithm"), "h_math", "h_math.m3"),
    (("复数及其几何意义", "复数及其", "复平面", "共轭复数", "纯虚数", "复数的四则运算"), "h_math", "h_math.u06"),
    (("直线与圆的方程", "直线与圆的位置关系", "直线与圆中的", "圆的一般方程", "点到直线与平行线间距离"), "h_math", "h_math.u10"),
    (("二项式", "排列组合", "古典概型", "binomial"), "h_math", "h_math.m10"),
    (("集合", "充分必要", "基本不等式"), "h_math", "h_math.m1"),
    (("导数", "求导"), "h_math", "h_math.u13"),
    # j_math
    (("因式分解", "分式方程", "增根"), "j_math", "j_math.m2"),
    (("一元二次方程", "二次函数", "韦达定理"), "j_math", "j_math.m4"),
    (("勾股定理", "相似三角形", "全等三角形"), "j_math", "j_math.m5"),
    (("垂径定理", "切线长", "扇形面积"), "j_math", "j_math.m6"),
    (("锐角三角", "仰角", "俯角"), "j_math", "j_math.m7"),
    # h_phys / j_phys
    (("电磁感应", "法拉第", "楞次定律", "洛伦兹力", "安培力", "lorentz", "faraday"), "h_phys", "h_phys.m8"),
    (("交变电流", "理想变压器", "远距离输电", "电磁波与传感器"), "h_phys", "h_phys.u11"),
    (("静电场", "库仑定律", "电容器", "闭合电路", "电动势"), "h_phys", "h_phys.m7"),
    (("动量守恒", "动量定理", "弹性碰撞", "momentum"), "h_phys", "h_phys.m6"),
    (("动能定理", "机械能守恒", "功能关系"), "h_phys", "h_phys.m5"),
    (("万有引力", "开普勒", "圆周运动", "平抛", "抛体运动", "第一宇宙速度"), "h_phys", "h_phys.m4"),
    (("牛顿运动定律", "超重", "失重", "newton"), "h_phys", "h_phys.m3"),
    (("相互作用与共点力平衡", "共点力平衡", "三力动态平衡", "平行四边形定则"), "h_phys", "h_phys.u02"),
    (("受力分析", "摩擦力", "斜面", "胡克定律"), "h_phys", "h_phys.m2"),
    (("匀变速", "自由落体", "刹车", "竖直上抛"), "h_phys", "h_phys.m1"),
    (("机械振动", "机械波", "简谐运动", "几何光学", "光的折射定律", "光的全反射", "波动光学"), "h_phys", "h_phys.u09"),
    (("分子动理论、", "热力学定律", "理想气体状态方程", "气体实验定律", "热学"), "h_phys", "h_phys.u12"),
    (("光电效应", "玻尔", "热力学第一定律", "简谐振动", "双缝干涉", "近代物理", "波粒二象性"), "h_phys", "h_phys.m9"),
    (("浮力", "阿基米德", "液体压强", "托里拆利"), "j_phys", "j_phys.m4"),
    (("欧姆定律", "串并联", "电功率", "焦耳定律"), "j_phys", "j_phys.m6"),
    (("杠杆", "滑轮组", "机械效率"), "j_phys", "j_phys.m5"),
    (("比热容", "热值", "物态变化"), "j_phys", "j_phys.m2"),
    (("凸透镜", "平面镜", "光的反射", "参照物"), "j_phys", "j_phys.m1"),
    (("密度", "重力", "惯性"), "j_phys", "j_phys.m3"),
    # h_chem v2 units (u01..u13; precede legacy m1..m9 fallbacks)
    (("物质分类", "分散系", "丁达尔效应", "双线桥", "单线桥", "离子共存", "离子拆写"), "h_chem", "h_chem.u01"),
    (("过氧化钠", "氯水", "漂白粉", "物质的量浓度", "气体摩尔体积", "标况"), "h_chem", "h_chem.u02"),
    (("铁三角", "两性氢氧化物", "铝图像", "元素周期律", "共价键", "离子键"), "h_chem", "h_chem.u03"),
    (("浓硫酸", "浓稀硝酸", "二氧化硫", "氮氧化物", "喷泉实验", "硅酸盐"), "h_chem", "h_chem.u04"),
    (("原电池初步", "化学能与热能", "化石能源", "乙酸乙酯", "乙醇乙酸"), "h_chem", "h_chem.u05"),
    (("盖斯定律", "反应焓", "三段式", "化学平衡", "勒夏特列", "平衡常数", "反应速率"), "h_chem", "h_chem.u06"),
    (("分布分数", "三大守恒", "酸碱中和滴定", "溶度积", "ksp", "盐类水解", "电离平衡", "水的离子积"), "h_chem", "h_chem.u07"),
    (("盐桥", "燃料电池", "离子交换膜", "双极膜", "氯碱工业", "原电池", "电解池", "电化学腐蚀"), "h_chem", "h_chem.u08"),
    (("电子排布式", "第一电离能", "电负性", "杂化轨道", "vsepr", "价层电子对互斥", "分子间氢键"), "h_chem", "h_chem.u09"),
    (("晶胞", "均摊法", "配合物", "配位数", "分数坐标", "晶体类型"), "h_chem", "h_chem.u10"),
    (("手性碳", "顺反异构", "核磁共振氢谱", "卤代烃", "水取醇消", "苯酚", "同分异构体", "不饱和度"), "h_chem", "h_chem.u11"),
    (("银镜反应", "酚酯", "酰胺水解", "保护基", "有机逆合成", "加聚", "缩聚"), "h_chem", "h_chem.u12"),
    (("无机化工流程", "化工流程", "气体装置链", "热重分析", "返滴定", "气密性检验"), "h_chem", "h_chem.u13"),
    # h_chem legacy fallback
    (("氧化还原", "电子守恒", "氧化剂", "还原剂"), "h_chem", "h_chem.u01"),
    (("离子反应", "离子方程式", "电解质"), "h_chem", "h_chem.u01"),
    (("物质的量", "摩尔质量", "阿伏伽德罗"), "h_chem", "h_chem.u02"),
    (("两性",), "h_chem", "h_chem.u03"),
    (("同分异构", "官能团", "酯化"), "h_chem", "h_chem.u11"),
    (("气密性", "中和滴定", "萃取", "蒸馏"), "h_chem", "h_chem.u13"),
    # h_bio v2 units (u01..u12; precede legacy m1..m8 fallbacks and carry HB-B4 cues)
    (("细胞学说", "斐林试剂", "双缩脲试剂", "肽键", "二硫键", "脱水缩合", "原核生物"), "h_bio", "h_bio.u01"),
    (("流动镶嵌", "跨膜运输", "主动运输", "质壁分离", "酶活性", "最适ph", "atp", "活化能"), "h_bio", "h_bio.u02"),
    (("光合作用", "细胞呼吸", "有氧呼吸", "无氧呼吸", "呼吸商", "卡尔文循环", "光补偿点", "光饱和点", "总光合"), "h_bio", "h_bio.u03"),
    (("有丝分裂", "细胞周期", "细胞分化", "细胞衰老", "细胞凋亡", "细胞癌变", "诱导多能干细胞"), "h_bio", "h_bio.u04"),
    (("减数分裂", "同源染色体", "四分体", "交叉互换", "未分离配子"), "h_bio", "h_bio.u05"),
    (("孟德尔", "自由组合", "分离定律", "伴性遗传", "遗传系谱图", "hardy-weinberg", "哈迪-温伯格", "基因频率", "致死基因型", "庞氏方格"), "h_bio", "h_bio.u06"),
    (("半保留复制", "中心法则", "转录", "密码子", "单倍体育种", "多倍体育种", "表观遗传", "生殖隔离", "自然选择", "定向选择", "抗性突变", "现代生物进化", "肺炎链球菌", "噬菌体侵染"), "h_bio", "h_bio.u07"),
    (("静息电位", "动作电位", "突触传递", "电流表偏转", "分级调节", "负反馈调节", "血糖调节", "血糖平衡调节", "糖尿病病理", "临床化验单", "抗利尿激素", "水盐调节", "内环境稳态"), "h_bio", "h_bio.u08"),
    (("体液免疫", "细胞免疫", "辅助性t", "浆细胞", "生长素", "极性运输", "光敏色素"), "h_bio", "h_bio.u09"),
    (("标志重捕", "标记重捕", "样方法", "种群", "群落演替", "生态系统", "同化量", "传递效率", "食物网"), "h_bio", "h_bio.u10"),
    (("发酵工程", "稀释涂布平板", "涂布平板", "血细胞计数板", "植物组织培养", "单克隆抗体", "杂交瘤", "胚胎工程", "抑菌圈", "微生物培养", "培养基"), "h_bio", "h_bio.u11"),
    (("基因工程", "双抗筛选", "抗生素抗性", "抗生素筛选", "质粒", "限制酶", "双酶切", "pcr", "琼脂糖凝胶电泳", "凝胶电泳", "电泳条带"), "h_bio", "h_bio.u12"),
    # h_bio legacy fallback
    (("突触", "内环境"), "h_bio", "h_bio.u08"),
    (("氨基酸", "细胞器"), "h_bio", "h_bio.u01"),
    # j_chem (unit-accurate routing across j_chem.u01..u10)
    (("物理变化", "化学变化", "蜡烛燃烧", "酒精灯", "量筒读数", "气密性检验", "托盘天平"), "j_chem", "j_chem.u01"),
    (("空气成分", "红磷测定", "氧气性质", "过氧化氢制氧", "高锰酸钾制氧", "催化剂"), "j_chem", "j_chem.u02"),
    (("分子运动", "原子结构", "质子数", "相对原子质量", "离子符号", "元素周期表", "微粒观"), "j_chem", "j_chem.u03"),
    (("化学式与化合价", "化合价", "相对分子质量", "电解水", "硬水与软水", "元素质量分数"), "j_chem", "j_chem.u04"),
    (("质量守恒定律", "化学方程式", "方程式配平", "化学反应定量"), "j_chem", "j_chem.u05"),
    (("二氧化碳制取", "一氧化碳还原", "金刚石", "石墨", "干冰", "燃烧条件", "灭火原理"), "j_chem", "j_chem.u06"),
    (("金属活动性", "金属与酸", "优先置换", "铁生锈", "高炉炼铁", "滤渣滤液"), "j_chem", "j_chem.u07"),
    (("溶质质量分数", "溶解度曲线", "饱和溶液", "结晶", "溶液配制", "乳化作用"), "j_chem", "j_chem.u08"),
    (("复分解反应", "中和反应", "酸碱通性", "浓硫酸稀释", "氢氧化钠变质", "离子共存"), "j_chem", "j_chem.u09"),
    (("粗盐提纯", "物质除杂", "物质鉴别", "框图推断", "化肥鉴别", "合成材料"), "j_chem", "j_chem.u10"),
)

_SUBJ_DEFAULT_MOD: dict[str, str] = {
    "j_math": "j_math.m1",
    "j_phys": "j_phys.m1",
    "j_chem": "j_chem.u01",
    "h_math": "h_math.u01",
    "h_phys": "h_phys.u01",
    "h_chem": "h_chem.u01",
    "h_bio": "h_bio.u01",
    "u_calc": "u_calc.m1",
    "u_linalg": "u_linalg.m1",
    "u_prob": "u_prob.m1",
}


def _compile_kw_matcher(kw: str) -> str | re.Pattern[str]:
    if kw.isascii():
        return re.compile(rf"\b{re.escape(kw)}\b", re.IGNORECASE)
    return kw.casefold()


def _blob_has_any_kw(blob: str, matchers: tuple[str | re.Pattern[str], ...]) -> bool:
    for m in matchers:
        if isinstance(m, re.Pattern):
            if m.search(blob) is not None:
                return True
        elif m in blob:
            return True
    return False


_EXPLICIT_SUBJECT_PREFIX_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("j_phys", re.compile(r"(?:初中物理|中考物理|八年级物理|九年级物理|junior\s+high\s+physics)", re.I)),
    ("j_chem", re.compile(r"(?:初中化学|中考化学|九年级化学|junior\s+high\s+chemistry)", re.I)),
    ("j_math", re.compile(r"(?:初中数学|中考数学|七年级数学|八年级数学|九年级数学|junior\s+high\s+math)", re.I)),
    ("h_phys", re.compile(r"(?:高中物理|高考物理|高[一二三]物理|(?:(?<!选择性)必修|选择性必修|选必)[^\n]{0,12}?物理|物理[^\n]{0,12}?(?:(?<!选择性)必修|选择性必修|选必)|high\s+school\s+physics)", re.I)),
    ("h_chem", re.compile(r"(?:高中化学|高考化学|高[一二三]化学|(?:(?<!选择性)必修|选择性必修|选必)[^\n]{0,12}?化学|化学[^\n]{0,12}?(?:(?<!选择性)必修|选择性必修|选必)|high\s+school\s+chemistry)", re.I)),
    ("h_bio", re.compile(r"(?:高中生物|高考生物|高[一二三]生物|(?:(?<!选择性)必修|选择性必修|选必)[^\n]{0,12}?生物|生物[^\n]{0,12}?(?:(?<!选择性)必修|选择性必修|选必)|high\s+school\s+biology)", re.I)),
    ("h_math", re.compile(r"(?:高中数学|高考数学|高[一二三]数学|(?:(?<!选择性)必修|选择性必修|选必)[^\n]{0,12}?数学|数学[^\n]{0,12}?(?:(?<!选择性)必修|选择性必修|选必)|high\s+school\s+math)", re.I)),
    ("u_calc", re.compile(r"(?:高等数学|大学高数|多元微积分|微积分|multivariable\s+calculus|calculus\s+(?:i|ii|iii))", re.I)),
    ("u_linalg", re.compile(r"(?:线性代数|大学线代|linear\s+algebra)", re.I)),
    ("u_prob", re.compile(r"(?:概率论与数理统计|概率论|大学概统|probability\s+theory|mathematical\s+statistics)", re.I)),
)

_HARD_EXCLUSION_MATCHERS: tuple[str | re.Pattern[str], ...] = tuple(
    _compile_kw_matcher(k) for k in _HARD_NON_STEM_EXCLUSION_KEYWORDS
)
_MEDICAL_EXCLUSION_MATCHERS: tuple[str | re.Pattern[str], ...] = tuple(
    _compile_kw_matcher(k) for k in _MEDICAL_EXCLUSION_KEYWORDS
)
_EXCLUSION_MATCHERS: tuple[str | re.Pattern[str], ...] = (
    *_HARD_EXCLUSION_MATCHERS,
    *_MEDICAL_EXCLUSION_MATCHERS,
)
_STRONG_HS_BIO_MEDICAL_BYPASS_KEYWORDS: tuple[str, ...] = (
    "基因工程",
    "双抗筛选",
    "抗生素抗性",
    "抗生素筛选",
    "抑菌圈",
    "稀释涂布平板",
    "涂布平板",
    "血细胞计数板",
    "植物组织培养",
    "杂交瘤",
    "发酵工程",
    "胚胎工程",
    "限制酶",
    "双酶切",
    "琼脂糖凝胶电泳",
    "凝胶电泳",
    "电泳条带",
    "血糖调节",
    "血糖平衡调节",
    "临床化验单",
    "分级调节",
    "负反馈调节",
    "抗利尿激素",
    "水盐调节",
    "内环境稳态",
    "静息电位",
    "动作电位",
    "突触传递",
    "电流表偏转",
    "细胞学说",
    "斐林试剂",
    "双缩脲试剂",
    "质壁分离",
    "光合作用",
    "卡尔文循环",
    "光补偿点",
    "光饱和点",
    "总光合",
    "有丝分裂",
    "减数分裂",
    "同源染色体",
    "四分体",
    "交叉互换",
    "未分离配子",
    "诱导多能干细胞",
    "孟德尔",
    "自由组合",
    "分离定律",
    "伴性遗传",
    "遗传系谱图",
    "hardy-weinberg",
    "哈迪-温伯格",
    "基因频率",
    "致死基因型",
    "庞氏方格",
    "半保留复制",
    "中心法则",
    "单倍体育种",
    "多倍体育种",
    "肺炎链球菌",
    "噬菌体侵染",
    "辅助性t",
    "生长素",
    "极性运输",
    "光敏色素",
    "标志重捕",
    "标记重捕",
    "样方法",
    "群落演替",
    "生态系统",
    "同化量",
    "传递效率",
    "食物网",
)
_STRONG_HS_BIO_MEDICAL_BYPASS_MATCHERS: tuple[str | re.Pattern[str], ...] = tuple(
    _compile_kw_matcher(k) for k in _STRONG_HS_BIO_MEDICAL_BYPASS_KEYWORDS
)
_NON_ATLAS_KEYWORD_MATCHERS: tuple[
    tuple[tuple[str | re.Pattern[str], ...], str, str], ...
] = tuple(
    (tuple(_compile_kw_matcher(k) for k in kws), subj, mod)
    for kws, subj, mod in _NON_ATLAS_KEYWORD_MAP
)
_EXPLICIT_ONLY_KEYWORD_MATCHERS: tuple[
    tuple[tuple[str | re.Pattern[str], ...], str, str], ...
] = (
    ((_compile_kw_matcher("矩阵"),), "u_linalg", "u_linalg.m2"),
    ((_compile_kw_matcher("概率"),), "u_prob", "u_prob.m1"),
    ((_compile_kw_matcher("抗生素"),), "h_bio", "h_bio.u11"),
)


def _match_atlas_mod(raw_id: str) -> tuple[str | None, str | None]:
    m = _ATLAS_MOD_RE.match((raw_id or "").strip())
    if m and m.group(1) in ATLAS_SUBJECTS:
        subj = m.group(1)
        if m.group(2) != "m0":
            return subj, f"{subj}.{m.group(2)}"
        return subj, None
    return None, None


def _match_atlas_kc(raw_id: str) -> tuple[str | None, str | None, str | None]:
    m = _ATLAS_KC_RE.match((raw_id or "").strip())
    if m and m.group(1) in ATLAS_SUBJECTS:
        subj = m.group(1)
        mod = f"{subj}.{m.group(2)}"
        return subj, mod, m.group(3)
    return None, None, None


def resolve_stem_subject_and_module(
    prog: Any = None,
    target_mod: Any = None,
    kps: list[Any] | None = None,
    *,
    subject_id: str = "",
) -> tuple[str | None, str | None]:
    """Resolve ``(subject_id, module_id)`` for Atlas or recognized non-Atlas STEM modules.

    Strictly excludes humanities/law/politics/medicine/non-STEM modules and preserves
    the legacy ``mod_svd`` 1-KC ``ValueError`` invariant.
    """
    resolved_subj: str | None = None
    resolved_mod: str | None = None

    for cand in (subject_id, getattr(prog, "atlas_subject_id", "") if prog is not None else ""):
        clean = str(cand or "").strip()
        if clean in ATLAS_SUBJECTS:
            resolved_subj = clean
            break

    mod_id = str(getattr(target_mod, "id", "") or "").strip() if target_mod is not None else ""
    if mod_id:
        s_m, m_m = _match_atlas_mod(mod_id)
        if s_m:
            resolved_subj = resolved_subj or s_m
        if m_m:
            resolved_mod = m_m

    kps_list = list(kps or [])
    for kp in kps_list:
        kp_subj = str(getattr(kp, "subject_id", "") or "").strip()
        if kp_subj in ATLAS_SUBJECTS and resolved_subj is None:
            resolved_subj = kp_subj
        for kid_attr in (getattr(kp, "atlas_kc_id", ""), getattr(kp, "id", "")):
            s_k, m_k, _ = _match_atlas_kc(str(kid_attr or ""))
            if s_k:
                resolved_subj = resolved_subj or s_k
            if m_k and resolved_mod is None:
                resolved_mod = m_k

    if resolved_subj is not None and resolved_mod is not None:
        return resolved_subj, resolved_mod

    parts: list[str] = []
    if prog is not None:
        parts.append(str(getattr(prog, "name", "") or ""))
    if target_mod is not None:
        parts.append(str(getattr(target_mod, "name", "") or ""))
        parts.append(str(getattr(target_mod, "objective", "") or ""))
    for kp in kps_list:
        parts.append(str(getattr(kp, "name", "") or ""))
    blob = "\n".join(parts).casefold()

    if resolved_subj is not None:
        for matchers, kw_subj, kw_mod in _NON_ATLAS_KEYWORD_MATCHERS:
            if kw_subj == resolved_subj and _blob_has_any_kw(blob, matchers):
                return resolved_subj, kw_mod
        for matchers, kw_subj, kw_mod in _EXPLICIT_ONLY_KEYWORD_MATCHERS:
            if kw_subj == resolved_subj and _blob_has_any_kw(blob, matchers):
                return resolved_subj, kw_mod
        return resolved_subj, _SUBJ_DEFAULT_MOD[resolved_subj]

    if mod_id == "mod_svd" or any(getattr(kp, "id", "") == "kp_svd" for kp in kps_list):
        return None, None
    if _blob_has_any_kw(blob, _HARD_EXCLUSION_MATCHERS):
        return None, None

    explicit_subj: str | None = None
    best_explicit_span: tuple[int, int] | None = None
    for subj_id_cand, subj_pat in _EXPLICIT_SUBJECT_PREFIX_PATTERNS:
        m = subj_pat.search(blob)
        if m is not None:
            span = (m.start(), m.end())
            if best_explicit_span is None or span < best_explicit_span:
                best_explicit_span = span
                explicit_subj = subj_id_cand

    if _blob_has_any_kw(blob, _MEDICAL_EXCLUSION_MATCHERS):
        has_bio_cue = (explicit_subj == "h_bio") or _blob_has_any_kw(
            blob, _STRONG_HS_BIO_MEDICAL_BYPASS_MATCHERS
        )
        if not has_bio_cue:
            return None, None

    if explicit_subj is not None:
        for matchers, kw_subj, kw_mod in _NON_ATLAS_KEYWORD_MATCHERS:
            if kw_subj == explicit_subj and _blob_has_any_kw(blob, matchers):
                return kw_subj, kw_mod
        for matchers, kw_subj, kw_mod in _EXPLICIT_ONLY_KEYWORD_MATCHERS:
            if kw_subj == explicit_subj and _blob_has_any_kw(blob, matchers):
                return kw_subj, kw_mod
        return None, None

    for matchers, kw_subj, kw_mod in _NON_ATLAS_KEYWORD_MATCHERS:
        if _blob_has_any_kw(blob, matchers):
            return kw_subj, kw_mod

    return None, None


def is_stem_module(
    prog: Any = None,
    target_mod: Any = None,
    kps: list[Any] | None = None,
    *,
    subject_id: str = "",
) -> bool:
    subj, _ = resolve_stem_subject_and_module(prog, target_mod, kps, subject_id=subject_id)
    return subj is not None


TemplateFn = Callable[[random.Random, str, str, bool, bool], dict[str, Any]]

_PREFIX_TO_SUBJECT: dict[str, str] = {
    "jm": "j_math",
    "jp": "j_phys",
    "jc": "j_chem",
    "hm": "h_math",
    "hp": "h_phys",
    "hc": "h_chem",
    "hb": "h_bio",
    "uc": "u_calc",
    "ul": "u_linalg",
    "up": "u_prob",
}

_SPECIAL_FN_KC_MAP: dict[str, str] = {
    "_jm_m7_k3b": "j_math.m7.k5",
    "_hm_m3_k2_fixed": "h_math.m3.k2",
}

_MODULE_BANK_FN_NAMES: dict[str, tuple[str, ...]] = {
    "j_math.m1": ("_jm_m1_k1", "_jm_m1_k2", "_jm_m1_k4", "_jm_m1_k6", "_jm_m1_k7"),
    "j_math.m2": ("_jm_m2_k1", "_jm_m2_k2", "_jm_m2_k3", "_jm_m2_k5", "_jm_m2_k7"),
    "j_math.m3": ("_jm_m3_k2", "_jm_m3_k3", "_jm_m3_k4", "_jm_m3_k5", "_jm_m3_k6"),
    "j_math.m4": ("_jm_m4_k2", "_jm_m4_k3", "_jm_m4_k4", "_jm_m4_k5", "_jm_m4_k6"),
    "j_math.m5": ("_jm_m5_k1", "_jm_m5_k3", "_jm_m5_k4", "_jm_m5_k5", "_jm_m7_k6"),
    "j_math.m6": ("_jm_m6_k1", "_jm_m6_k2", "_jm_m6_k3", "_jm_m6_k4", "_jm_m6_k6"),
    "j_math.m7": ("_jm_m7_k1", "_jm_m7_k2", "_jm_m7_k3", "_jm_m7_k4", "_jm_m7_k3b", "_jm_m7_k6"),
    "j_math.m8": ("_jm_m8_k1", "_jm_m8_k2", "_jm_m8_k3", "_jm_m8_k4", "_jm_m8_k5"),
    # j_math v2 units (u01..u14)
    "j_math.u01": ("_jm_m1_k1", "_jm_m1_k2", "_jm_m1_k7", "_jm_m3_k2"),
    "j_math.u02": ("_jm_m5_k1", "_jm_m5_k3", "_jm_m3_k2", "_jm_m7_k6"),
    "j_math.u03": ("_jm_m5_k1", "_jm_m5_k3", "_jm_m5_k5", "_jm_m7_k6"),
    "j_math.u04": ("_jm_m8_k1", "_jm_m8_k2", "_jm_m1_k1", "_jm_m1_k2"),
    "j_math.u05": ("_jm_m3_k3", "_jm_m3_k5", "_jm_m3_k6", "_jm_m8_k5"),
    "j_math.u06": ("_jm_m5_k1", "_jm_m5_k3", "_jm_m8_k1", "_jm_m7_k6"),
    "j_math.u07": ("_jm_m1_k4", "_jm_m1_k6", "_jm_m2_k1", "_jm_m2_k2", "_jm_m2_k3", "_jm_m2_k5", "_jm_m2_k7"),
    "j_math.u08": ("_jm_m5_k4", "_jm_m8_k2", "_jm_m1_k6", "_jm_m7_k4"),
    "j_math.u09": ("_jm_m6_k1", "_jm_m6_k2", "_jm_m5_k3", "_jm_m5_k4"),
    "j_math.u10": ("_jm_m3_k4", "_jm_m8_k3", "_jm_m8_k5", "_jm_m8_k1"),
    "j_math.u11": ("_jm_m4_k2", "_jm_m4_k3", "_jm_m4_k4", "_jm_m4_k5", "_jm_m4_k6"),
    "j_math.u12": ("_jm_m6_k3", "_jm_m6_k4", "_jm_m6_k6", "_jm_m8_k4"),
    "j_math.u13": ("_jm_m5_k5", "_jm_m3_k4", "_jm_m5_k4", "_jm_m7_k6"),
    "j_math.u14": ("_jm_m7_k1", "_jm_m7_k2", "_jm_m7_k3", "_jm_m7_k4", "_jm_m7_k3b", "_jm_m7_k6"),
    "j_phys.m1": ("_jp_m1_k1", "_jp_m1_k2", "_jp_m1_k3", "_jp_m1_k4", "_jp_m1_k5", "_jp_m1_k6"),
    "j_phys.m2": ("_jp_m2_k1", "_jp_m2_k2", "_jp_m2_k3", "_jp_m2_k4", "_jp_m2_k5", "_jp_m2_k6"),
    "j_phys.m3": ("_jp_m3_k2", "_jp_m3_k4", "_jp_m3_k5", "_jp_m3_k6", "_jp_m3_k7"),
    "j_phys.m4": ("_jp_m4_k1", "_jp_m4_k3", "_jp_m4_k4", "_jp_m4_k5", "_jp_m4_k6"),
    "j_phys.m5": ("_jp_m5_k2", "_jp_m5_k3", "_jp_m5_k4", "_jp_m5_k5", "_jp_m5_k6"),
    "j_phys.m6": ("_jp_m6_k2", "_jp_m6_k4", "_jp_m6_k5", "_jp_m6_k6", "_hp_m7_k5"),
    "j_phys.m7": ("_jp_m7_k1", "_jp_m7_k3", "_jp_m7_k4", "_jp_m7_k5", "_jp_m7_k6"),
    "j_phys.m8": ("_jp_m8_k2", "_jp_m8_k3", "_jp_m8_k4", "_jp_m8_k5", "_hp_m8_k6"),
    # j_phys v2 units (u01..u12)
    "j_phys.u01": ("_jp_m1_k1", "_jp_m1_k2", "_jp_m1_k3"),
    "j_phys.u02": ("_jp_m1_k4", "_jp_m1_k1", "_jp_m1_k2"),
    "j_phys.u03": ("_jp_m2_k1", "_jp_m2_k2", "_jp_m2_k3"),
    "j_phys.u04": ("_jp_m1_k5", "_jp_m1_k6", "_jp_m1_k1"),
    "j_phys.u05": ("_jp_m3_k2", "_jp_m1_k1", "_jp_m3_k4"),
    "j_phys.u06": ("_jp_m3_k4", "_jp_m3_k5", "_jp_m3_k6", "_jp_m3_k7"),
    "j_phys.u07": ("_jp_m4_k1", "_jp_m4_k3", "_jp_m4_k4", "_jp_m4_k5", "_jp_m4_k6"),
    "j_phys.u08": ("_jp_m5_k2", "_jp_m5_k3", "_jp_m5_k4", "_jp_m5_k5", "_jp_m5_k6"),
    "j_phys.u09": ("_jp_m2_k4", "_jp_m2_k5", "_jp_m2_k6"),
    "j_phys.u10": ("_jp_m6_k2", "_jp_m6_k4", "_jp_m6_k5", "_jp_m6_k6"),
    "j_phys.u11": ("_jp_m7_k1", "_jp_m7_k3", "_jp_m7_k4", "_jp_m7_k5", "_jp_m7_k6"),
    "j_phys.u12": ("_jp_m8_k2", "_jp_m8_k3", "_jp_m8_k4", "_jp_m8_k5"),
    # j_chem v2 units (u01..u10; lazily resolved from KC_TEMPLATE_REGISTRY)
    "j_chem.u01": ("_jc_u01_t01_s1", "_jc_u01_t05_s3", "_jc_u01_t06_s2"),
    "j_chem.u02": ("_jc_u02_t01_s1", "_jc_u02_t04_s2", "_jc_u02_t06_s2"),
    "j_chem.u03": ("_jc_u03_t01_s2", "_jc_u03_t04_s2", "_jc_u03_t07_s1"),
    "j_chem.u04": ("_jc_u04_t03_s2", "_jc_u04_t06_s2", "_jc_u04_t07_s2"),
    "j_chem.u05": ("_jc_u05_t01_s2", "_jc_u05_t04_s2", "_jc_u05_t07_s2"),
    "j_chem.u06": ("_jc_u06_t03_s2", "_jc_u06_t04_s2", "_jc_u06_t07_s2"),
    "j_chem.u07": ("_jc_u07_t03_s2", "_jc_u07_t04_s2", "_jc_u07_t08_s2"),
    "j_chem.u08": ("_jc_u08_t04_s2", "_jc_u08_t05_s2", "_jc_u08_t06_s2"),
    "j_chem.u09": ("_jc_u09_t03_s2", "_jc_u09_t04_s2", "_jc_u09_t07_s2"),
    "j_chem.u10": ("_jc_u10_t01_s2", "_jc_u10_t03_s2"),
    "h_math.m1": ("_hm_m1_k2", "_hm_m1_k3", "_hm_m1_k4", "_hm_m1_k5", "_hm_m1_k6"),
    "h_math.m2": ("_hm_m2_k1", "_hm_m2_k4", "_hm_m2_k5", "_hm_m2_k6", "_hm_m2_k7"),
    "h_math.m3": ("_hm_m3_k1", "_hm_m3_k2_fixed", "_hm_m3_k3", "_hm_m3_k4", "_hm_m3_k5", "_hm_m3_k6"),
    "h_math.m4": ("_hm_m4_k1", "_hm_m4_k2", "_hm_m4_k4", "_hm_m4_k5", "_hm_m4_k6"),
    "h_math.m5": ("_hm_m5_k1", "_hm_m5_k3", "_hm_m5_k4", "_hm_m5_k5", "_jm_m7_k6"),
    "h_math.m6": ("_hm_m6_k2", "_hm_m6_k3", "_hm_m6_k4", "_hm_m6_k5", "_hm_m1_k5"),
    "h_math.m7": ("_hm_m7_k1", "_hm_m7_k2", "_hm_m7_k3", "_hm_m7_k4", "_hm_m7_k5", "_hm_m7_k6"),
    "h_math.m8": ("_hm_m8_k1", "_hm_m8_k3", "_hm_m8_k4", "_hm_m8_k5", "_hm_m8_k6"),
    "h_math.m9": ("_hm_m9_k1", "_hm_m9_k2", "_hm_m9_k3", "_hm_m9_k4", "_hm_m9_k5"),
    "h_math.m10": ("_hm_m10_k2", "_hm_m10_k3", "_hm_m10_k4", "_hm_m10_k5", "_hm_m10_k6"),
    # h_math v2 units (u01..u14)
    "h_math.u01": ("_hm_m1_k2", "_hm_m1_k3", "_hm_m1_k4", "_hm_m1_k5", "_hm_m1_k6"),
    "h_math.u02": ("_hm_m2_k1", "_hm_m2_k4", "_hm_m2_k5", "_hm_m2_k6", "_hm_m3_k5"),
    "h_math.u03": ("_hm_m3_k1", "_hm_m3_k2_fixed", "_hm_m3_k3", "_hm_m3_k4", "_hm_m3_k6", "_hm_m2_k7"),
    "h_math.u04": ("_hm_m4_k1", "_hm_m4_k2", "_hm_m4_k4", "_hm_m4_k5", "_hm_m4_k6"),
    "h_math.u05": ("_hm_m5_k1", "_hm_m5_k3", "_hm_m5_k4", "_hm_m5_k5"),
    "h_math.u06": ("_hm_m5_k1", "_hm_m5_k3", "_hm_m1_k3"),
    "h_math.u07": ("_hm_m7_k1", "_hm_m7_k2", "_hm_m7_k3", "_hm_m7_k4"),
    "h_math.u08": ("_hm_m10_k4", "_hm_m10_k5", "_jm_m8_k3", "_jm_m8_k4", "_jm_m8_k5"),
    "h_math.u09": ("_hm_m7_k5", "_hm_m7_k6", "_hm_m5_k3", "_hm_m7_k4"),
    "h_math.u10": ("_hm_m8_k1", "_hm_m8_k3", "_jm_m3_k4", "_jm_m6_k4"),
    "h_math.u11": ("_hm_m8_k4", "_hm_m8_k5", "_hm_m8_k6", "_hm_m8_k1", "_hm_m8_k3"),
    "h_math.u12": ("_hm_m6_k2", "_hm_m6_k3", "_hm_m6_k4", "_hm_m6_k5"),
    "h_math.u13": ("_hm_m9_k1", "_hm_m9_k2", "_hm_m9_k3", "_hm_m9_k4", "_hm_m9_k5"),
    "h_math.u14": ("_hm_m10_k2", "_hm_m10_k3", "_hm_m10_k6", "_hm_m10_k5"),
    "h_phys.m1": ("_hp_m1_k1", "_hp_m1_k3", "_hp_m1_k4", "_hp_m1_k5", "_hp_m1_k6"),
    "h_phys.m2": ("_hp_m2_k1", "_hp_m2_k2", "_hp_m2_k4", "_hp_m2_k5", "_hp_m2_k6"),
    "h_phys.m3": ("_hp_m3_k1", "_hp_m3_k2", "_hp_m3_k3", "_hp_m3_k4", "_hp_m3_k5"),
    "h_phys.m4": ("_hp_m4_k1", "_hp_m4_k2", "_hp_m4_k4", "_hp_m4_k5", "_hp_m4_k6"),
    "h_phys.m5": ("_hp_m5_k1", "_hp_m5_k2", "_hp_m5_k3", "_hp_m5_k4", "_hp_m5_k5"),
    "h_phys.m6": ("_hp_m6_k1", "_hp_m6_k2", "_hp_m6_k4", "_hp_m6_k5", "_hp_m6_k6"),
    "h_phys.m7": ("_hp_m7_k1", "_hp_m7_k3", "_hp_m7_k4", "_hp_m7_k5", "_hp_m7_k6"),
    "h_phys.m8": ("_hp_m8_k1", "_hp_m8_k2", "_hp_m8_k3", "_hp_m8_k5", "_hp_m8_k6"),
    "h_phys.m9": ("_hp_m9_k1", "_hp_m9_k3", "_hp_m9_k4", "_hp_m9_k5", "_hp_m9_k6"),
    # h_phys v2 units (u01..u13)
    "h_phys.u01": ("_hp_m1_k1", "_hp_m1_k3", "_hp_m1_k4", "_hp_m1_k5", "_hp_m1_k6"),
    "h_phys.u02": ("_hp_m2_k1", "_hp_m2_k2", "_hp_m2_k4", "_hp_m2_k5", "_hp_m2_k6"),
    "h_phys.u03": ("_hp_m3_k1", "_hp_m3_k2", "_hp_m3_k3", "_hp_m3_k4", "_hp_m3_k5"),
    "h_phys.u04": ("_hp_m4_k1", "_hp_m4_k2", "_hp_m4_k4", "_hp_m4_k5", "_hp_m4_k6"),
    "h_phys.u05": ("_hp_m5_k1", "_hp_m5_k2", "_hp_m5_k3", "_hp_m5_k4", "_hp_m5_k5"),
    "h_phys.u06": ("_hp_m7_k1", "_hp_m7_k3", "_hp_m7_k4", "_hp_m4_k2"),
    "h_phys.u07": ("_hp_m7_k5", "_hp_m7_k6", "_jp_m6_k4", "_jp_m6_k5"),
    "h_phys.u08": ("_hp_m6_k1", "_hp_m6_k2", "_hp_m6_k4", "_hp_m6_k5", "_hp_m6_k6"),
    "h_phys.u09": ("_hp_m9_k1", "_hp_m9_k3", "_jp_m1_k6"),
    "h_phys.u10": ("_hp_m8_k1", "_hp_m8_k2", "_hp_m8_k3", "_hp_m8_k5", "_hp_m8_k6"),
    "h_phys.u11": ("_hp_m8_k5", "_hp_m7_k5", "_hp_m7_k6", "_hp_m9_k1"),
    "h_phys.u12": ("_hp_m9_k4", "_jp_m2_k4", "_jp_m2_k5", "_jp_m4_k3"),
    "h_phys.u13": ("_hp_m9_k5", "_hp_m9_k6", "_hp_m6_k4"),
    "h_chem.m1": ("_hc_m1_k1", "_hc_m1_k2", "_hc_m1_k3", "_hc_m1_k5", "_hc_m1_k6"),
    "h_chem.m2": ("_hc_m2_k1", "_hc_m2_k3", "_hc_m2_k4", "_hc_m2_k5", "_hc_m2_k6"),
    "h_chem.m3": ("_hc_m3_k1", "_hc_m3_k2", "_hc_m3_k4", "_hc_m3_k5", "_hc_m3_k6"),
    "h_chem.m4": ("_hc_m4_k1", "_hc_m4_k2", "_hc_m4_k3", "_hc_m4_k4", "_hc_m4_k5"),
    "h_chem.m5": ("_hc_m5_k2", "_hc_m5_k3", "_hc_m5_k4", "_hc_m5_k5", "_hc_m5_k7"),
    "h_chem.m6": ("_hc_m6_k2", "_hc_m6_k3", "_hc_m6_k4", "_hc_m6_k5", "_hc_m6_k7"),
    "h_chem.m7": ("_hc_m7_k1", "_hc_m7_k2", "_hc_m7_k3", "_hc_m7_k5", "_hc_m7_k6"),
    "h_chem.m8": ("_hc_m8_k1", "_hc_m8_k2", "_hc_m8_k3", "_hc_m8_k4", "_hc_m8_k6"),
    "h_chem.m9": ("_hc_m9_k1", "_hc_m9_k2", "_hc_m9_k3", "_hc_m9_k4", "_hc_m9_k5"),
    # h_chem v2 units (u01..u13; map to clean verified _hc_m* bank callables to keep len(fns)==391)
    "h_chem.u01": ("_hc_m2_k1", "_hc_m2_k3", "_hc_m2_k4", "_hc_m2_k5", "_hc_m3_k1", "_hc_m3_k2"),
    "h_chem.u02": ("_hc_m1_k1", "_hc_m1_k2", "_hc_m1_k3", "_hc_m1_k5", "_hc_m7_k1"),
    "h_chem.u03": ("_hc_m4_k1", "_hc_m4_k2", "_hc_m4_k3", "_hc_m7_k2", "_hc_m7_k3"),
    "h_chem.u04": ("_hc_m3_k4", "_hc_m3_k5", "_hc_m7_k5", "_hc_m7_k6", "_hc_m9_k2"),
    "h_chem.u05": ("_hc_m5_k2", "_hc_m5_k3", "_hc_m8_k1", "_hc_m8_k2"),
    "h_chem.u06": ("_hc_m5_k2", "_hc_m5_k3", "_hc_m5_k4", "_hc_m5_k5", "_hc_m5_k7"),
    "h_chem.u07": ("_hc_m6_k2", "_hc_m6_k3", "_hc_m6_k4", "_hc_m6_k5", "_hc_m9_k3"),
    "h_chem.u08": ("_hc_m6_k5", "_hc_m6_k7", "_hc_m3_k1", "_hc_m3_k2"),
    "h_chem.u09": ("_hc_m4_k1", "_hc_m4_k2", "_hc_m4_k3", "_hc_m4_k4", "_hc_m4_k5"),
    "h_chem.u10": ("_hc_m4_k3", "_hc_m4_k4", "_hc_m4_k5", "_hc_m1_k1"),
    "h_chem.u11": ("_hc_m8_k1", "_hc_m8_k2", "_hc_m8_k3", "_hc_m8_k4"),
    "h_chem.u12": ("_hc_m8_k3", "_hc_m8_k4", "_hc_m8_k6", "_hc_m8_k1"),
    "h_chem.u13": ("_hc_m9_k1", "_hc_m9_k2", "_hc_m9_k3", "_hc_m9_k4", "_hc_m9_k5"),
    "h_bio.m1": ("_hb_m1_k1", "_hb_m1_k3", "_hb_m1_k4", "_hb_m1_k5", "_hb_m1_k6"),
    "h_bio.m2": ("_hb_m2_k1", "_hb_m2_k2", "_hb_m2_k4", "_hb_m2_k5", "_hb_m2_k6"),
    "h_bio.m3": ("_hb_m3_k1", "_hb_m3_k2", "_hb_m3_k4", "_hb_m3_k5", "_hb_m3_k6"),
    "h_bio.m4": ("_hb_m4_k1", "_hb_m4_k2", "_hb_m4_k3", "_hb_m4_k6", "_hb_m4_k7"),
    "h_bio.m5": ("_hb_m5_k2", "_hb_m5_k3", "_hb_m5_k4", "_hb_m5_k5", "_hb_m5_k6"),
    "h_bio.m6": ("_hb_m6_k1", "_hb_m6_k2", "_hb_m6_k3", "_hb_m6_k4", "_hb_m6_k6"),
    "h_bio.m7": ("_hb_m7_k1", "_hb_m7_k2", "_hb_m7_k3", "_hb_m7_k4", "_hb_m7_k6"),
    "h_bio.m8": ("_hb_m8_k1", "_hb_m8_k2", "_hb_m8_k3", "_hb_m8_k5", "_hb_m8_k6"),
    # h_bio v2 units (u01..u12; map to clean verified _hb_m* bank callables to keep len(fns)==391)
    "h_bio.u01": ("_hb_m1_k1", "_hb_m1_k3", "_hb_m1_k4", "_hb_m1_k5"),
    "h_bio.u02": ("_hb_m1_k6", "_hb_m2_k1", "_hb_m2_k2", "_hb_m2_k4", "_hb_m2_k5", "_hb_m2_k6"),
    "h_bio.u03": ("_hb_m3_k1", "_hb_m3_k2", "_hb_m3_k4", "_hb_m3_k5", "_hb_m3_k6"),
    "h_bio.u04": ("_hb_m4_k1", "_hb_m4_k2", "_hb_m4_k6", "_hb_m4_k7"),
    "h_bio.u05": ("_hb_m4_k2", "_hb_m4_k3", "_hb_m4_k6", "_hb_m4_k7"),
    "h_bio.u06": ("_hb_m5_k2", "_hb_m5_k3", "_hb_m5_k4", "_hb_m5_k5", "_hb_m5_k6"),
    "h_bio.u07": ("_hb_m6_k1", "_hb_m6_k2", "_hb_m6_k3", "_hb_m6_k4", "_hb_m6_k6"),
    "h_bio.u08": ("_hb_m7_k1", "_hb_m7_k2", "_hb_m7_k3", "_hb_m7_k4"),
    "h_bio.u09": ("_hb_m7_k3", "_hb_m7_k4", "_hb_m7_k6", "_hb_m7_k1"),
    "h_bio.u10": ("_hb_m8_k1", "_hb_m8_k2", "_hb_m8_k3", "_hb_m8_k5", "_hb_m8_k6"),
    "h_bio.u11": ("_hb_m3_k2", "_hb_m4_k1", "_hb_m1_k5", "_hb_m7_k6"),
    "h_bio.u12": ("_hb_m6_k1", "_hb_m6_k2", "_hb_m6_k3", "_hb_m6_k4"),
    "u_calc.m1": ("_uc_m1_k3", "_uc_m1_k4", "_uc_m1_k5", "_uc_m1_k6", "_uc_m1_k7"),
    "u_calc.m2": ("_uc_m2_k1", "_uc_m2_k2", "_uc_m2_k3", "_uc_m2_k4", "_uc_m2_k5"),
    "u_calc.m3": ("_uc_m3_k1", "_uc_m3_k2", "_uc_m3_k4", "_uc_m3_k5", "_uc_m3_k7"),
    "u_calc.m4": ("_uc_m4_k1", "_uc_m4_k2", "_uc_m4_k3", "_uc_m4_k5", "_uc_m4_k6"),
    "u_calc.m5": ("_uc_m5_k1", "_uc_m5_k2", "_uc_m5_k3", "_uc_m5_k4", "_uc_m5_k5"),
    "u_calc.m6": ("_uc_m6_k2", "_uc_m6_k3", "_uc_m6_k4", "_uc_m6_k5", "_uc_m6_k6"),
    "u_calc.m7": ("_uc_m7_k1", "_uc_m7_k2", "_uc_m7_k3", "_uc_m7_k4", "_uc_m7_k5"),
    "u_calc.m8": ("_uc_m8_k1", "_uc_m8_k2", "_uc_m8_k3", "_uc_m8_k5", "_uc_m8_k6"),
    "u_calc.m9": ("_uc_m9_k1", "_uc_m9_k2", "_uc_m9_k4", "_uc_m9_k5", "_uc_m9_k6"),
    "u_calc.m10": ("_uc_m10_k2", "_uc_m10_k3", "_uc_m10_k4", "_uc_m10_k5", "_uc_m4_k5"),
    "u_linalg.m1": ("_ul_m1_k2", "_ul_m1_k3", "_ul_m1_k4", "_ul_m1_k5", "_ul_m1_k6"),
    "u_linalg.m2": ("_ul_m2_k3", "_ul_m2_k4", "_ul_m2_k5", "_ul_m1_k4", "_ul_m1_k5"),
    "u_linalg.m3": ("_ul_m3_k3", "_ul_m3_k5", "_ul_m2_k4", "_ul_m5_k3", "_ul_m5_k4"),
    "u_linalg.m4": ("_ul_m4_k2", "_ul_m4_k5", "_ul_m3_k5", "_ul_m5_k3", "_ul_m6_k1"),
    "u_linalg.m5": ("_ul_m5_k3", "_ul_m5_k4", "_ul_m1_k6", "_ul_m3_k3", "_ul_m4_k2"),
    "u_linalg.m6": ("_ul_m6_k1", "_ul_m6_k5", "_ul_m4_k5", "_ul_m5_k3", "_ul_m7_k2"),
    "u_linalg.m7": ("_ul_m7_k2", "_ul_m7_k5", "_ul_m7_k6", "_ul_m6_k5", "_ul_m1_k4"),
    "u_linalg.m8": ("_ul_m8_k1", "_ul_m8_k4", "_ul_m8_k5", "_ul_m7_k6", "_ul_m4_k2"),
    "u_linalg.m9": ("_ul_m9_k1", "_ul_m9_k2", "_ul_m9_k5", "_ul_m7_k6"),
    "u_prob.m1": ("_up_m1_k2", "_up_m1_k6", "_up_m1_k7", "_hm_m10_k4", "_hm_m10_k6"),
    "u_prob.m2": ("_up_m2_k2", "_up_m2_k5", "_up_m2_k6", "_up_m4_k2", "_up_m5_k4"),
    "u_prob.m3": ("_up_m3_k1", "_up_m3_k3", "_up_m3_k6", "_up_m4_k5", "_up_m5_k6"),
    "u_prob.m4": ("_up_m4_k2", "_up_m4_k4", "_up_m4_k5", "_up_m3_k3", "_up_m5_k6"),
    "u_prob.m5": ("_up_m5_k4", "_up_m5_k6", "_up_m5_k7", "_up_m2_k2", "_up_m4_k2"),
    "u_prob.m6": ("_up_m6_k1", "_up_m6_k3", "_up_m5_k7", "_up_m2_k6", "_up_m2_k2"),
    "u_prob.m7": ("_up_m7_k2", "_up_m7_k3", "_up_m7_k5", "_up_m7_k6", "_up_m8_k4"),
    "u_prob.m8": ("_up_m8_k1", "_up_m8_k2", "_up_m8_k3", "_up_m8_k4", "_up_m7_k2"),
    "u_prob.m9": ("_up_m9_k2", "_up_m9_k3", "_up_m9_k5", "_up_m9_k6", "_up_m8_k4"),
    # u_calc v2 units (u01..u12; map to verified _uc_m*/_hm_m* callables to keep len(fns)==391)
    "u_calc.u01": ("_uc_m1_k3", "_uc_m1_k4", "_uc_m1_k5", "_uc_m1_k6", "_uc_m2_k1", "_uc_m2_k2"),
    "u_calc.u02": ("_uc_m3_k1", "_uc_m3_k2", "_uc_m3_k4", "_uc_m3_k5", "_uc_m3_k7"),
    "u_calc.u03": ("_uc_m4_k1", "_uc_m4_k2", "_uc_m4_k3", "_uc_m4_k5", "_uc_m4_k6"),
    "u_calc.u04": ("_uc_m5_k1", "_uc_m5_k2", "_uc_m5_k3", "_uc_m5_k4", "_uc_m5_k5"),
    "u_calc.u05": ("_uc_m6_k2", "_uc_m6_k3", "_uc_m6_k4", "_uc_m6_k5", "_uc_m6_k6"),
    "u_calc.u06": ("_uc_m6_k2", "_uc_m6_k4", "_uc_m6_k6", "_uc_m5_k1", "_uc_m5_k4"),
    "u_calc.u07": ("_uc_m7_k1", "_uc_m7_k2", "_uc_m7_k3", "_uc_m7_k4", "_uc_m7_k5"),
    "u_calc.u08": ("_hm_m7_k5", "_hm_m7_k6", "_uc_m8_k3", "_uc_m8_k5", "_uc_m9_k5"),
    "u_calc.u09": ("_uc_m8_k1", "_uc_m8_k2", "_uc_m8_k3", "_uc_m8_k5", "_uc_m8_k6"),
    "u_calc.u10": ("_uc_m9_k1", "_uc_m9_k2", "_uc_m8_k1", "_uc_m8_k5", "_uc_m6_k4"),
    "u_calc.u11": ("_uc_m9_k4", "_uc_m9_k5", "_uc_m9_k6", "_uc_m9_k1", "_uc_m9_k2"),
    "u_calc.u12": ("_uc_m10_k2", "_uc_m10_k3", "_uc_m10_k4", "_uc_m10_k5", "_uc_m4_k5"),
    # u_linalg v2 units (u01..u10)
    "u_linalg.u01": ("_ul_m1_k2", "_ul_m1_k3", "_ul_m1_k4", "_ul_m1_k5", "_ul_m1_k6"),
    "u_linalg.u02": ("_ul_m2_k3", "_ul_m2_k4", "_ul_m2_k5", "_ul_m1_k4", "_ul_m1_k5"),
    "u_linalg.u03": ("_ul_m3_k3", "_ul_m3_k5", "_ul_m2_k4", "_ul_m5_k3", "_ul_m5_k4"),
    "u_linalg.u04": ("_ul_m4_k2", "_ul_m4_k5", "_ul_m3_k5", "_ul_m5_k3", "_ul_m6_k1"),
    "u_linalg.u05": ("_ul_m5_k3", "_ul_m5_k4", "_ul_m1_k6", "_ul_m3_k3", "_ul_m4_k2"),
    "u_linalg.u06": ("_ul_m8_k1", "_ul_m8_k4", "_ul_m8_k5", "_ul_m7_k6", "_ul_m4_k2"),
    "u_linalg.u07": ("_ul_m7_k2", "_ul_m7_k5", "_ul_m7_k6", "_ul_m6_k5", "_ul_m1_k4"),
    "u_linalg.u08": ("_ul_m9_k1", "_ul_m9_k2", "_ul_m9_k5", "_ul_m7_k6", "_ul_m8_k4"),
    "u_linalg.u09": ("_ul_m6_k5", "_ul_m7_k5", "_ul_m7_k6", "_ul_m9_k2", "_ul_m9_k5"),
    "u_linalg.u10": ("_ul_m6_k1", "_ul_m6_k5", "_ul_m4_k5", "_ul_m5_k3", "_ul_m7_k2"),
    # u_prob v2 units (u01..u11)
    "u_prob.u01": ("_up_m1_k2", "_up_m1_k6", "_up_m1_k7", "_hm_m10_k4", "_hm_m10_k6"),
    "u_prob.u02": ("_up_m2_k2", "_up_m2_k5", "_up_m2_k6", "_up_m4_k2", "_up_m5_k4"),
    "u_prob.u03": ("_up_m3_k1", "_up_m3_k3", "_up_m3_k6", "_up_m4_k5", "_up_m5_k6"),
    "u_prob.u04": ("_up_m4_k2", "_up_m4_k4", "_up_m4_k5", "_up_m3_k3", "_up_m5_k6"),
    "u_prob.u05": ("_up_m5_k4", "_up_m5_k6", "_up_m5_k7", "_up_m2_k2", "_up_m4_k2"),
    "u_prob.u06": ("_up_m6_k1", "_up_m6_k3", "_up_m5_k7", "_up_m2_k6", "_up_m2_k2"),
    "u_prob.u07": ("_up_m7_k2", "_up_m7_k3", "_up_m7_k5", "_up_m7_k6", "_up_m8_k4"),
    "u_prob.u08": ("_up_m8_k1", "_up_m8_k2", "_up_m8_k3", "_up_m8_k4", "_up_m7_k2"),
    "u_prob.u09": ("_up_m8_k1", "_up_m8_k2", "_up_m8_k3", "_up_m8_k4", "_up_m7_k2"),
    "u_prob.u10": ("_up_m9_k2", "_up_m9_k3", "_up_m9_k5", "_up_m9_k6", "_up_m8_k4"),
    "u_prob.u11": ("_up_m9_k2", "_up_m9_k3", "_up_m9_k5", "_up_m9_k6", "_up_m8_k4"),
}


def _fn_name_to_kc_id(fn_name: str) -> str:
    if fn_name in _SPECIAL_FN_KC_MAP:
        return _SPECIAL_FN_KC_MAP[fn_name]
    m_v2 = re.match(r"^_([a-z]{2})_(u\d+)_(t\d+)_(s\d+)$", fn_name)
    if m_v2 and m_v2.group(1) in _PREFIX_TO_SUBJECT:
        return f"{_PREFIX_TO_SUBJECT[m_v2.group(1)]}.{m_v2.group(2)}.{m_v2.group(3)}.{m_v2.group(4)}"
    m = re.match(r"^_([a-z]{2})_(m\d+)_(k\d+)$", fn_name)
    if not m:
        raise ValueError(f"Unrecognized template function name: {fn_name}")
    return f"{_PREFIX_TO_SUBJECT[m.group(1)]}.{m.group(2)}.{m.group(3)}"


_BANK_FN_CACHE: dict[str, TemplateFn] = {}


def _get_bank_fn(fn_name: str) -> TemplateFn:
    fn = _BANK_FN_CACHE.get(fn_name)
    if fn is None:
        kc_id = _fn_name_to_kc_id(fn_name)
        fn = make_checkpoint_fn(fn_name, KC_TEMPLATE_REGISTRY[kc_id])
        _BANK_FN_CACHE[fn_name] = fn
    return fn


_MODULE_BANK: dict[str, list[TemplateFn]] = {
    mod_id: [
        _get_bank_fn(fn_name)
        for fn_name in fn_names
        if _fn_name_to_kc_id(fn_name) in KC_TEMPLATE_REGISTRY
    ]
    for mod_id, fn_names in _MODULE_BANK_FN_NAMES.items()
}


def _get_unit_templates(mod_id: str, subj_id: str) -> list[TemplateFn]:
    """Return checkpoint templates for ``mod_id``, lazily resolving newly registered v2 KCs."""
    unit_fns: list[TemplateFn] = []
    seen_ids: set[str] = set()
    if mod_id:
        for fn_name in _MODULE_BANK_FN_NAMES.get(mod_id, ()):
            kc_id = _fn_name_to_kc_id(fn_name)
            if kc_id in KC_TEMPLATE_REGISTRY and kc_id not in seen_ids:
                seen_ids.add(kc_id)
                unit_fns.append(_get_bank_fn(fn_name))
        prefix = f"{mod_id}."
        for kc_id in sorted(KC_TEMPLATE_REGISTRY):
            if kc_id.startswith(prefix) and kc_id not in seen_ids:
                seen_ids.add(kc_id)
                fn_name = f"_{kc_id.replace('.', '_')}"
                cached = _BANK_FN_CACHE.get(fn_name)
                if cached is None:
                    cached = make_checkpoint_fn(fn_name, KC_TEMPLATE_REGISTRY[kc_id])
                    _BANK_FN_CACHE[fn_name] = cached
                unit_fns.append(cached)
    if unit_fns:
        return unit_fns
    if mod_id in _MODULE_BANK and _MODULE_BANK[mod_id]:
        return _MODULE_BANK[mod_id]
    default_mod = _SUBJ_DEFAULT_MOD.get(subj_id, "")
    return _MODULE_BANK.get(default_mod, [])

_hp_m1_k3 = _get_bank_fn("_hp_m1_k3")
_hm_m2_k7 = _get_bank_fn("_hm_m2_k7")


def _sanitize_stem_candidate(item: dict[str, Any], *, lang: str) -> dict[str, Any]:
    out = dict(item)
    out["question"] = normalize_spaced_inline_math(str(out.get("question") or "")).strip()
    out["explanation"] = normalize_spaced_inline_math(str(out.get("explanation") or "")).strip()
    opts = out.get("options")
    if isinstance(opts, dict) and opts:
        orig_to_clean: dict[str, str] = {}
        clean_opts: dict[str, str] = {}
        for k, v in opts.items():
            k_str = str(k)
            v_str = str(v)
            v_clean = sanitize_student_choice_text(v_str, lang=lang)
            clean_opts[k_str] = v_clean
            orig_to_clean[v_str.strip()] = v_clean
        out["options"] = clean_opts
        exp_ans = str(out.get("expected_answer") or "").strip()
        if exp_ans and exp_ans not in clean_opts:
            out["expected_answer"] = orig_to_clean.get(
                exp_ans, sanitize_student_choice_text(exp_ans, lang=lang)
            )
        raw_dm = out.get("distractor_misconceptions")
        if isinstance(raw_dm, dict) and raw_dm:
            clean_dm: dict[str, str] = {}
            for dk, dv in raw_dm.items():
                dk_str = str(dk).strip()
                if dk_str in clean_opts:
                    new_dk = dk_str
                elif dk_str in orig_to_clean:
                    new_dk = orig_to_clean[dk_str]
                else:
                    new_dk = sanitize_student_choice_text(dk_str, lang=lang)
                if new_dk:
                    clean_dm[new_dk] = str(dv)
            out["distractor_misconceptions"] = clean_dm
    return out


def _is_valid_stem_item(item: dict[str, Any]) -> bool:
    q = normalize_spaced_inline_math(str(item.get("question") or "")).strip()
    ans = str(item.get("expected_answer") or "").strip().upper()
    exp = normalize_spaced_inline_math(str(item.get("explanation") or "")).strip()
    opts = item.get("options")
    if not q or not exp or not isinstance(opts, dict) or set(opts) != {"A", "B", "C", "D"}:
        return False
    if ans not in opts:
        return False
    if "离线自测练习" in q or "构成要件" in q or "离线自测练习" in exp or "构成要件" in exp:
        return False
    if has_unbalanced_math_or_markdown(q) or has_unbalanced_math_or_markdown(exp):
        return False
    if any(has_unbalanced_math_or_markdown(str(v)) for v in opts.values()):
        return False
    letters = sorted(opts.keys())
    choices = [str(opts[k]) for k in letters]
    lang = "zh" if any("\u4e00" <= ch <= "\u9fff" for ch in q) else "en"
    if detect_option_spoiler_leak(choices, letters.index(ans), lang=lang):
        return False
    audit = audit_card_candidate(
        question=q,
        correct_answer=ans,
        options=opts,
        unseen_transfer=bool(item.get("is_unseen_transfer")),
    )
    return bool(audit.get("passed"))


def _seeded_rng(seed_base: int, key: str) -> random.Random:
    digest = hashlib.sha256(f"{seed_base}::{key}".encode("utf-8")).digest()
    return random.Random(int.from_bytes(digest[:8], "big"))


def generate_module_stem_items(
    *,
    prog: Any = None,
    target_mod: Any = None,
    kps: list[Any],
    count: int = 5,
    zh: bool = True,
    seed_base: int | None = None,
    subject_id: str = "",
    require_unseen_transfer: bool = True,
    existing_questions: list[dict[str, Any]] | None = None,
) -> list[dict[str, Any]]:
    """Generate ``count`` verified, distinct, KaTeX-formatted STEM MCQs for a module."""
    if not kps or count <= 0:
        return []

    resolved_subj, resolved_mod = resolve_stem_subject_and_module(
        prog, target_mod, kps, subject_id=subject_id,
    )
    if not resolved_subj or not resolved_mod:
        return []

    seed = int(seed_base if seed_base is not None else 0)
    out: list[dict[str, Any]] = []
    seen_stems: set[str] = {
        str(q.get("question") or "").strip()
        for q in (existing_questions or [])
        if str(q.get("question") or "").strip()
    }
    needed = max(0, count - len(existing_questions or []))
    if needed == 0:
        return []

    has_existing_unseen = any(bool(q.get("is_unseen_transfer")) for q in (existing_questions or []))

    for slot in range(needed):
        kp = kps[slot % len(kps)]
        kp_id = str(getattr(kp, "id", "") or "")
        kp_name = str(getattr(kp, "name", "") or kp_id)
        atlas_kid = str(getattr(kp, "atlas_kc_id", "") or kp_id)

        _, kp_mod, kp_num = _match_atlas_kc(atlas_kid)
        mod_for_slot = kp_mod if (kp_mod and kp_mod in _MODULE_BANK_FN_NAMES) else resolved_mod
        tpls = _get_unit_templates(mod_for_slot, resolved_subj)
        if not tpls:
            return []

        if kp_num and kp_num[1:].isdigit():
            base_tpl_idx = (int(kp_num[1:]) - 1) % len(tpls)
        else:
            base_tpl_idx = slot % len(tpls)

        make_unseen = (
            require_unseen_transfer
            and not has_existing_unseen
            and (slot == needed - 1 or slot >= len(kps))
        )
        if make_unseen:
            has_existing_unseen = True

        generated: dict[str, Any] | None = None
        for attempt in range(len(tpls) * 4):
            tpl_idx = (base_tpl_idx + attempt) % len(tpls)
            tpl_fn = tpls[tpl_idx]
            rng = _seeded_rng(seed, f"{mod_for_slot}:{kp_id}:s{slot}:a{attempt}")

            cand: dict[str, Any] | None = None
            if attempt == 0 and atlas_kid in KC_TEMPLATE_REGISTRY:
                spec = KC_TEMPLATE_REGISTRY[atlas_kid](rng, unseen=make_unseen)
                cand = render_checkpoint_mcq(
                    rng,
                    kc_id=kp_id,
                    kc_name=kp_name,
                    spec=spec,
                    unseen_transfer=make_unseen,
                    zh=zh,
                )
            if cand is None:
                cand = tpl_fn(rng, kp_id, kp_name, make_unseen, zh)

            cand = _sanitize_stem_candidate(cand, lang="zh" if zh else "en")
            stem = str(cand.get("question") or "").strip()
            if not stem or stem in seen_stems:
                continue
            if not _is_valid_stem_item(cand):
                continue
            generated = cand
            break

        if generated is not None:
            seen_stems.add(str(generated["question"]).strip())
            out.append(generated)

    return out


__all__ = [
    "ATLAS_SUBJECTS",
    "STEM_SUBJECT_IDS",
    "generate_module_stem_items",
    "is_stem_module",
    "resolve_stem_subject_and_module",
]
