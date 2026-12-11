"""STEM deterministic verification plugin registry & router (Track 0C, 10 subjects).

Exports:
- `StemVerifyResult`
- `normalize_colloquial_math`
- `normalize_checker_name`
- `dispatch_stem_answer`
- `dispatch_stem_steps`
- `check_domain_equivalence`
- `solve_offline_reference`

Supports all 10 subjects:
`j_chem`, `h_chem`, `j_math`, `h_math`, `j_phys`, `h_phys`, `h_bio`,
`u_calc`, `u_linalg`, `u_prob`.
"""

from __future__ import annotations

import json
import re
from typing import Any, Literal

from . import biology, chemistry, math_school, physics, univ_stem
from .colloquial_normalizer import normalize_colloquial_math
from .protocol import StemVerifyResult, make_misconception_result

StrictnessProfile = Literal["junior", "senior", "university"]

__all__ = [
    "StemVerifyResult",
    "StrictnessProfile",
    "check_domain_equivalence",
    "dispatch_stem_answer",
    "dispatch_stem_steps",
    "normalize_checker_name",
    "normalize_colloquial_math",
    "register_subject_verifier",
    "solve_offline_reference",
]

_SUBJECT_TO_PLUGIN: dict[str, str] = {
    "j_phys": "physics",
    "h_phys": "physics",
    "j_chem": "chemistry",
    "h_chem": "chemistry",
    "j_math": "math_school",
    "h_math": "math_school",
    "h_bio": "biology",
    "u_linalg": "u_linalg",
    "u_prob": "u_prob",
    "u_calc": "u_calc",
}
_SUBJECT_STRICTNESS: dict[str, StrictnessProfile] = {}
_VALID_PLUGINS: frozenset[str] = frozenset(
    {
        "physics",
        "chemistry",
        "math_school",
        "biology",
        "u_linalg",
        "u_prob",
        "u_calc",
        "univ_stem",
        "rubric",
    }
)
_VALID_STRICTNESS_PROFILES: frozenset[str] = frozenset({"junior", "senior", "university"})


def register_subject_verifier(
    subject_id: str,
    plugin: str,
    *,
    strictness_profile: StrictnessProfile = "senior",
    override: bool = False,
) -> None:
    """Register a custom curriculum subject's verifier plugin and strictness profile."""
    sid = str(subject_id or "").strip()
    plug = str(plugin or "").strip()
    if not sid:
        raise ValueError("subject_id must be non-empty")
    if plug not in _VALID_PLUGINS:
        raise ValueError(f"Unsupported verifier plugin {plug!r}; expected one of {sorted(_VALID_PLUGINS)}")
    if strictness_profile not in _VALID_STRICTNESS_PROFILES:
        raise ValueError(
            f"Unsupported strictness_profile {strictness_profile!r}; expected one of {sorted(_VALID_STRICTNESS_PROFILES)}"
        )
    if sid in _SUBJECT_TO_PLUGIN and not override:
        raise ValueError(f"Subject verifier already registered for {sid!r}")
    _SUBJECT_TO_PLUGIN[sid] = plug
    _SUBJECT_STRICTNESS[sid] = strictness_profile

CHECKER_TO_PLUGIN: dict[str, str] = {}
for _c in physics.PHYSICS_CHECKER_NAMES:
    CHECKER_TO_PLUGIN[_c] = "physics"
for _c in getattr(physics, "_CHECKER_ALIASES", ()):
    CHECKER_TO_PLUGIN[_c] = "physics"
for _c in chemistry.CHEMISTRY_CHECKER_NAMES:
    CHECKER_TO_PLUGIN[_c] = "chemistry"
for _c in math_school.MATH_SCHOOL_CHECKER_NAMES:
    CHECKER_TO_PLUGIN[_c] = "math_school"
for _c in math_school._CHECKER_ALIASES:
    CHECKER_TO_PLUGIN[_c] = "math_school"
for _c in biology.BIOLOGY_CHECKER_NAMES:
    CHECKER_TO_PLUGIN[_c] = "biology"
for _c in univ_stem.UNIV_LINALG_CHECKER_NAMES:
    CHECKER_TO_PLUGIN[_c] = "u_linalg"
for _c in univ_stem.UNIV_PROB_CHECKER_NAMES:
    CHECKER_TO_PLUGIN[_c] = "u_prob"
for _c in univ_stem._PROB_ALIASES:
    CHECKER_TO_PLUGIN[_c] = "u_prob"
for _c in univ_stem.UNIV_CALC_CHECKER_NAMES:
    CHECKER_TO_PLUGIN[_c] = "u_calc"
for _c in univ_stem._CALC_ALIASES:
    CHECKER_TO_PLUGIN[_c] = "u_calc"

for _c in ("check_instrument_reading", "check_symbolic_formula", "check_kinematic_multi_stage"):
    CHECKER_TO_PLUGIN[_c] = "physics"
for _c in ("concept_3pt", "exp_design_3pt"):
    CHECKER_TO_PLUGIN[_c] = "rubric"


def normalize_checker_name(checker: str) -> tuple[str, str]:
    """Normalize `<plugin>.<checker>` or bare `<checker>` into `(plugin_prefix, bare_checker)`."""
    clean = str(checker or "").strip()
    if not clean:
        return ("", "")
    if "." in clean:
        prefix, bare = clean.split(".", 1)
        return (prefix.strip(), bare.strip())
    return (CHECKER_TO_PLUGIN.get(clean, ""), clean)


_U_PROB_COMPOUND_TERMS: tuple[str, ...] = (
    "协方差矩阵",
    "相关系数矩阵",
    "二维正态",
    "雅可比行列式",
    "置信区间",
    "假设检验",
    "拒绝原假设",
    "不拒绝原假设",
    "不能拒绝",
    "系统可靠度",
    "可靠度",
    "概率密度",
    "分布函数",
    "抽样分布",
    "方差分析",
    "最小二乘",
    "线性回归",
    "极大似然",
    "最大似然",
    "矩估计",
    "卡方检验",
    "拟合优度",
    "列联表",
    "大数定律",
    "中心极限定理",
    "切比雪夫",
    "泊松分布",
    "二项分布",
    "指数分布",
    "正态分布",
    "瑞利分布",
    "样本方差",
    "自由度",
    "var(",
    "cov(",
    "anova",
    "chi2",
    "χ²",
    "d(x)",
    "p-value",
    "p值",
    "p 值",
)

_ULINALG_JSON_KINDS: frozenset[str] = frozenset(
    {
        "matrix",
        "rref",
        "basis",
        "vector_set",
        "affine_subspace",
        "solution_set",
        "quad_form_matrix",
        "quad_congruence_signature",
        "inertia",
        "trace_det_pair",
        "rank_pair",
        "repeated_eigenvalue",
        "eigenvector_list",
        "diag_pair",
        "orthonormal_basis",
        "orthog_diag_pair",
        "matrix_bundle",
        "diag_reconstruct",
        "abstract_spectrum_bundle",
        "full_rank_decomp",
        "equiv_transform_pair",
        "affine_solution_set",
        "congruence_pair",
        "inertia_pair",
        "relation_quad",
        "counterexample_pair",
        "svd_triple",
    }
)


def _has_u_prob_compound_signal(text: str) -> bool:
    low = (text or "").lower()
    if any(k in low for k in _U_PROB_COMPOUND_TERMS):
        return True
    if re.search(r"\\?phi\s*\^\s*\{?\s*-1\s*\}?", low):
        return True
    if re.search(r"(?<![a-z])p\s*\((?:[^()]|\([^()]*\))+(?:\||\\mid)(?:[^()]|\([^()]*\))+\)", low):
        return True
    return False


def _has_strict_matrix_syntax(text: str) -> bool:
    """Detect strict linear algebra matrix environments or non-trig matrix inverse/transpose."""
    s = text or ""
    if re.search(r"\\begin\{(?:[bpvV]?matrix|smallmatrix)\}", s):
        return True
    if re.search(
        r"(?:(?:\\)?Lambda|(?<![a-zA-Z\\])[A-Z](?:_[0-9]+)?|\((?:[^()]|\([^()]*\))*[A-Z](?:[^()]|\([^()]*\))*\))\s*\^\s*"
        r"(?:\{\s*(?:-1|-T|-\\top|T|\\top|\*|\*-1|\*-T|\*T|T\*|-1\*)\s*\}|(?:-1|-T|T)(?![a-zA-Z0-9]))"
        r"(?!\s*\(\s*(?:[a-z0-9.\\-]|\\(?:alpha|beta|gamma|mu|sigma|theta|phi|psi|xi|eta|pi)))",
        s,
    ):
        return True
    s_no_prob_mat = re.sub(r"(?:协方差|相关系数|雅可比)矩阵", "", s)
    if "矩阵" in s_no_prob_mat or "行列式" in s or "特征值" in s or "特征向量" in s or "二次型" in s or "行最简" in s or "RREF" in s:
        return True
    return False


def _has_chem_formula_token(text: str) -> bool:
    """Detect chemical formula tokens without wrapping CJK in \\b."""
    return bool(
        re.search(
            r"(?<![A-Za-z])(?:H2O|CO2|CaCO3|NaCl|NaOH|HCl|H2SO4|CuSO4|KMnO4|KClO3|"
            r"MnO4|CH3COOH|NH3|Fe2O3|Fe3O4|Ca\(OH\)2|BaSO4|AgCl|Na2CO3|NaHCO3|H2O2|MnO2)(?![A-Za-z0-9])",
            text or "",
        )
    )


def _infer_univ_subplugin(
    text: str,
    expected: str,
    answer: str,
    subject_id: str,
    bare_checker: str,
) -> str:
    """Narrow `univ_stem` to `u_linalg`, `u_prob`, or `u_calc`."""
    if subject_id in ("u_linalg", "u_prob", "u_calc"):
        return subject_id
    if bare_checker in CHECKER_TO_PLUGIN and CHECKER_TO_PLUGIN[bare_checker] in ("u_linalg", "u_prob", "u_calc"):
        return CHECKER_TO_PLUGIN[bare_checker]

    combined = f"{text}\n{expected}\n{answer}"
    if _has_u_prob_compound_signal(combined):
        return "u_prob"
    if _has_strict_matrix_syntax(combined) or univ_stem.parse_matrix_literal(expected) is not None or univ_stem.parse_matrix_literal(answer) is not None:
        return "u_linalg"
    if any(k in combined for k in ("线性无关", "线性相关", "极大无关组", "正交基", "秩", "零空间", "施密特")):
        return "u_linalg"
    if any(k in combined for k in (
        "概率", "方差", "期望", "协方差", "置信区间", "假设检验", "拒绝原假设", "不拒绝",
        "正态分布", "二项分布", "泊松分布", "极大似然", "样本方差", "自由度", "卡方",
        "Var(", "Cov(", "P(", "p-value", "p值",
    )):
        return "u_prob"
    return "u_calc"


_EN_ENZYME_RE = re.compile(
    r"\b(?:"
    r"catalase|amylase|protease|trypsin|pepsin|urease|lipase|cellulase|"
    r"sucrase|maltase|lactase|hydrolase|peroxidase|dehydrogenase|"
    r"polymerase|ligase|endonuclease|exonuclease|helicase|isomerase|"
    r"kinase|phosphatase|rubisco|enzymes?|enzymatic"
    r")\b",
    re.IGNORECASE,
)


def _infer_plugin(
    question: str = "",
    expected: str = "",
    answer: str = "",
    *,
    subject_id: str = "",
    verifier_plugin: str = "",
    checker: str = "",
) -> str:
    """Infer exact domain plugin using priority:
    1) explicit `subject_id` (always respected for 10 subjects)
    2) explicit `checker` prefix / CHECKER_TO_PLUGIN whitelist
    3) explicit `verifier_plugin` (narrowing `univ_stem`)
    4) CJK-safe & collision-safe content heuristics
    """
    sid = (subject_id or "").strip()
    vp = (verifier_plugin or "").strip()
    prefix, bare = normalize_checker_name(checker)

    if prefix == "rubric" or vp == "rubric" or bare in ("concept_3pt", "exp_design_3pt"):
        return "rubric"

    if sid in _SUBJECT_TO_PLUGIN:
        mapped_plugin = _SUBJECT_TO_PLUGIN[sid]
        if mapped_plugin == "univ_stem":
            return _infer_univ_subplugin(question, expected, answer, sid, bare)
        return mapped_plugin

    if prefix in ("physics", "chemistry", "math_school", "biology", "u_linalg", "u_prob", "u_calc", "rubric"):
        return prefix
    if bare in CHECKER_TO_PLUGIN:
        return CHECKER_TO_PLUGIN[bare]

    combined = f"{question}\n{expected}\n{answer}"

    if vp == "univ_stem" or prefix == "univ_stem":
        return _infer_univ_subplugin(question, expected, answer, sid, bare)
    if vp in ("physics", "chemistry", "math_school", "biology", "u_linalg", "u_prob", "u_calc"):
        return vp

    if chemistry.parse_chemical_equation(expected) is not None or chemistry.parse_chemical_equation(answer) is not None:
        return "chemistry"
    chem_override_phys_terms = (
        "化学方程式", "离子方程式", "化学平衡", "勒夏特列", "可逆反应",
        "原电池", "电解池", "电化学", "溶度积", "Ksp", "滴定",
        "氧化还原", "化合价", "同分异构体", "官能团", "盖斯定律", "中和热", "反应热",
    )
    chem_terms = chem_override_phys_terms + (
        "化学", "溶解度", "溶质质量分数",
        "澄清石灰水", "高锰酸钾", "氯酸钾", "二氧化锰", "双氧水", "过氧化氢",
        "集气瓶", "酒精灯", "长颈漏斗", "浓硫酸", "石蕊", "酚酞", "复分解",
        "置换反应", "物质的量", "摩尔质量", "阿伏伽德罗", "标况",
        "杂化", "摩尔", "mol/L", "胶体", "丁达尔",
    )
    has_chem_override_phys = any(k in combined for k in chem_override_phys_terms)
    has_chem_signal = (
        _has_chem_formula_token(combined)
        or any(k in combined for k in chem_terms)
        or bool(re.search(r"(?<![A-Za-z\\])pH(?![A-Za-z])", combined))
    )
    phys_terms = (
        "牛顿", "加速度", "速度", "位移", "动能", "势能", "机械能", "动量", "冲量",
        "浮力", "压强", "杠杆", "滑轮", "电阻", "电压", "电流", "安培力", "洛伦兹力",
        "电磁感应", "法拉第", "楞次", "磁通量", "欧姆定律", "闭合电路", "感应电动势", "电动势",
        "透镜", "焦距", "比热容", "热机效率",
        "圆周运动", "万有引力", "简谐", "光电效应", "电容器", "m/s", "km/h",
    )
    has_phys_signal = any(k in combined for k in phys_terms)
    math_terms = (
        "方差", "因式分解", "一元二次", "二次函数", "反比例函数", "一次函数",
        "勾股定理", "相似三角形", "全等三角形", "分式方程", "不等式", "度分秒",
    )
    has_math_signal = any(k in combined for k in math_terms)

    bio_terms = (
        "基因型", "表型", "显性", "隐性", "杂交", "自交", "自由交配", "测交",
        "减数分裂", "有丝分裂", "染色体", "同源染色体", "交叉互换", "伴X", "伴Y", "伴性遗传",
        "杂合子", "携带者", "系谱", "四分体",
        "DNA", "mRNA", "tRNA", "碱基互补", "半保留复制", "密码子", "转录",
        "动作电位", "静息电位", "突触", "反射弧", "膜电位", "神经元", "神经纤维",
        "生长素", "极性运输", "体液免疫", "细胞免疫", "生物学",
        "光合作用", "呼吸作用", "细胞呼吸", "有氧呼吸", "无氧呼吸", "呼吸商",
        "液滴左移", "液滴右移", "萌发种子",
        "质壁分离", "环境容纳量", "营养级", "同化量", "传递效率",
        "标志重捕法", "标记重捕", "哈迪-温伯格", "Punnett",
        "酶活性", "最适pH", "最适 pH", "催化活性", "最适温度", "酶促",
        "过氧化氢酶", "淀粉酶", "蛋白酶", "蔗糖酶", "胰蛋白酶", "纤维素酶",
        "脲酶", "脂肪酶", "麦芽糖酶", "乳糖酶", "聚合酶", "连接酶",
        "肽键", "二硫键",
        "PCR", "pcr", "引物", "限制酶", "双酶切", "凝胶电泳", "琼脂糖凝胶电泳", "电泳条带",
        "稀释涂布", "菌落", "血细胞计数板",
    )
    has_bio_signal = (
        any(k in combined for k in bio_terms)
        or ("质粒" in combined and "质粒子" not in combined and "分散质" not in combined)
        or (
            "翻译" in combined
            and not has_math_signal
            and any(w in combined for w in ("RNA", "DNA", "密码子", "氨基酸", "多肽", "核糖体", "基因", "转录", "蛋白质", "生物"))
        )
        or (
            "K值" in combined
            and not has_chem_signal
            and any(w in combined for w in ("种群", "环境容纳", "最大数量", "增长", "生态", "S型", "J型", "捕捞", "生物"))
        )
        or ("电泳" in combined and "胶体" not in combined and not has_chem_signal)
        or (
            ("电流表" in combined or "电流计" in combined)
            and any(
                w in combined
                for w in (
                    "神经", "突触", "膜电位", "细胞膜", "动作电位", "静息电位",
                    "反射弧", "轴突", "树突", "兴奋", "肌细胞", "生物电",
                )
            )
        )
        or bool(_EN_ENZYME_RE.search(combined))
        or (
            "酶" in combined
            and any(
                w in combined
                for w in ("活性", "pH", "最适", "催化", "速率", "温度", "底物", "失活", "变性", "高效性", "专一性", "本质", "蛋白质", "RNA")
            )
        )
    )

    if has_chem_signal and not has_bio_signal and (not has_phys_signal or has_chem_override_phys):
        return "chemistry"

    if has_bio_signal:
        return "biology"
    if biology._parse_strand_with_dir(expected) is not None or biology._parse_strand_with_dir(answer) is not None:
        return "biology"
    if (
        not has_math_signal
        and not has_phys_signal
        and not has_chem_signal
        and biology._normalize_genotype(expected) is not None
        and biology._normalize_genotype(answer) is not None
    ):
        return "biology"

    if not has_bio_signal and not has_chem_signal and _has_u_prob_compound_signal(combined):
        return "u_prob"

    q_exp = physics.parse_quantity_with_unit_meta(expected)
    q_ans = physics.parse_quantity_with_unit_meta(answer)
    if ((q_exp and q_exp["has_unit"]) or (q_ans and q_ans["has_unit"])) and not (has_math_signal and not has_phys_signal):
        exp_unit = (q_exp or {}).get("unit", "")
        ans_unit = (q_ans or {}).get("unit", "")
        # Guard bare algebra tokens like "-2a" or "3c" when no physics unit context exists
        is_algebra_monomial = bool(
            re.fullmatch(r"\s*[+-]?\d+(?:\.\d+)?\s*[a-z]\s*", expected or "")
            and exp_unit in ("a", "c", "g", "m", "s", "t")
            and not has_phys_signal
            and not has_chem_signal
        )
        if not is_algebra_monomial:
            is_bare_mass = (
                (q_exp and q_exp["dim"] == (1, 0, 0, 0, 0, 0, 0))
                or (q_ans and q_ans["dim"] == (1, 0, 0, 0, 0, 0, 0))
            )
            if is_bare_mass and has_chem_signal:
                return "chemistry"
            return "physics"
    if has_phys_signal:
        return "physics"

    if _has_strict_matrix_syntax(combined) or univ_stem.parse_matrix_literal(expected) is not None:
        return "u_linalg"
    if any(k in combined for k in (
        "正态分布", "置信区间", "假设检验", "极大似然", "分布函数", "概率密度",
        "样本方差", "Var(", "Cov(", "拒绝原假设", "不拒绝原假设", "切比雪夫",
    )):
        return "u_prob"
    if any(k in combined for k in (
        r"\int", r"\lim", "泰勒", "麦克劳林", "洛必达", "偏导",
        "格林公式", "高斯公式", "斯托克斯", "二重积分", "三重积分", "微分方程",
        "不定积分", "收敛半径", "幂级数",
    )) or ("梯度" in combined and "浓度梯度" not in combined and "密度梯度" not in combined):
        return "u_calc"

    return "math_school"


def _verify_rubric_answer(
    expected: str,
    answer: str,
    *,
    bare_checker: str = "concept_3pt",
    subject_id: str = "",
    language: str = "zh",
    problem_context: dict[str, Any] | None = None,
) -> StemVerifyResult:
    """Deterministic 3-point rubric verifier for `rubric.concept_3pt` / `rubric.exp_design_3pt`."""
    zh = (language or "zh").startswith("zh")
    exp_s = str(expected or "").strip()
    ans_s = str(answer or "").strip()

    def _clean_text(s: str) -> str:
        return re.sub(r"[\s，。；、：！？,.!?;:\"'`~()（）\[\]{}$]+", "", s or "").lower()

    ans_clean = _clean_text(ans_s)
    if not ans_clean:
        return StemVerifyResult(
            passed=False,
            tier="stem_rubric",
            misconception_code="",
            zero_spoiler_hint="请围绕核心概念/实验变量与控制条件给出完整说明。" if zh else "Please provide complete rubric reasoning points.",
            details={"checker": bare_checker, "subject_id": subject_id, "reason": "empty_answer"},
        )

    ctx = problem_context if isinstance(problem_context, dict) else {}
    rubric_items: list[dict[str, Any]] = []
    target_text = exp_s
    if exp_s.startswith("{") and exp_s.endswith("}"):
        try:
            obj = json.loads(exp_s)
            if isinstance(obj, dict):
                target_text = str(obj.get("answer") or obj.get("expected") or "")
                raw_pts = obj.get("points") or obj.get("rubric") or obj.get("criteria") or obj.get("keywords") or []
                for pt in raw_pts if isinstance(raw_pts, list) else []:
                    if isinstance(pt, dict):
                        rubric_items.append(pt)
                    elif str(pt or "").strip():
                        rubric_items.append({"text": str(pt), "required": True})
        except Exception:
            pass

    if not rubric_items:
        ctx_pts = ctx.get("concept_rubric") or ctx.get("rubric") or ctx.get("points") or ctx.get("keywords") or []
        if isinstance(ctx_pts, list):
            for pt in ctx_pts:
                if isinstance(pt, dict):
                    rubric_items.append(pt)
                elif str(pt or "").strip():
                    rubric_items.append({"text": str(pt), "required": True})

    if target_text and _clean_text(target_text) == ans_clean:
        return StemVerifyResult(
            passed=True,
            tier="stem_rubric",
            details={"checker": bare_checker, "subject_id": subject_id, "matched": "exact"},
        )

    def _negation_conflict(ref_clause: str, student_text: str) -> bool:
        for pair_a, pair_b in (
            ("不适用", "也适用"),
            ("不适用", "都适用"),
            ("物理变化", "化学变化"),
            ("不一定守恒", "一定守恒"),
            ("不守恒", "也守恒"),
            ("不守恒", "同样守恒"),
            ("不漏气", "漏气"),
            ("不能", "能"),
        ):
            if pair_a in ref_clause and pair_b in student_text and pair_a not in student_text:
                return True
        return False

    def _point_covered(pt_text: str, kws: list[str] | None = None) -> bool:
        if kws:
            return any(str(k).lower() in ans_s.lower() for k in kws if str(k).strip())
        if _negation_conflict(pt_text, ans_s):
            return False
        # Extract CJK tokens & alphanumeric keywords (>=2 chars)
        tokens = re.findall(r"[\u4e00-\u9fff]{2,}|[A-Za-z0-9_]{2,}", pt_text)
        stop = {"必须", "指出", "明确", "解释", "说明", "提出", "结合", "是否", "因为", "所以", "而且", "如果", "由于", "属于", "包括", "required", "true", "false"}
        filtered = [t for t in tokens if t.lower() not in stop]
        if not filtered:
            return _clean_text(pt_text) in ans_clean
        hits = 0
        for tok in filtered:
            if tok.lower() in ans_s.lower():
                hits += 1
            elif len(tok) >= 4 and any(tok[i : i + 2] in ans_s for i in range(len(tok) - 1)):
                hits += 1
        return hits >= max(1, (len(filtered) + 1) // 2)

    if rubric_items:
        matched_cnt = 0
        req_total = 0
        req_matched = 0
        for item in rubric_items:
            pt_text = str(item.get("text") or item.get("criterion") or item.get("desc") or "")
            kws = item.get("keywords") if isinstance(item.get("keywords"), list) else None
            req = bool(item.get("required", True))
            ok = _point_covered(pt_text, kws)
            if ok:
                matched_cnt += 1
            if req:
                req_total += 1
                if ok:
                    req_matched += 1
        passed = (req_matched == req_total) if req_total > 0 else (matched_cnt >= max(1, (len(rubric_items) * 2 + 2) // 3))
        return StemVerifyResult(
            passed=passed,
            tier="stem_rubric",
            misconception_code="",
            zero_spoiler_hint="" if passed else ("关键得分点不完整，请补全必要条件、原理或改进措施。" if zh else "Missing required rubric criteria."),
            details={"checker": bare_checker, "subject_id": subject_id, "matched_points": matched_cnt, "total_points": len(rubric_items)},
        )

    clauses = [c.strip() for c in re.split(r"[；;。.\n]+", target_text or exp_s) if c.strip()]
    if not clauses:
        clauses = [exp_s]
    covered = sum(1 for cl in clauses if _point_covered(cl))
    has_conflict = any(_negation_conflict(cl, ans_s) for cl in clauses)
    passed = (not has_conflict) and (covered >= max(1, (len(clauses) * 2 + 2) // 3))
    return StemVerifyResult(
        passed=passed,
        tier="stem_rubric",
        misconception_code="",
        zero_spoiler_hint="" if passed else ("回答未覆盖全部核心要点或存在概念边界混淆，请补充关键依据。" if zh else "Answer misses core rubric criteria."),
        details={"checker": bare_checker, "subject_id": subject_id, "covered_clauses": covered, "total_clauses": len(clauses)},
    )


def dispatch_stem_answer(
    expected: str,
    answer: str,
    *,
    question: str = "",
    subject_id: str = "",
    verifier_plugin: str = "",
    checker: str = "",
    language: str = "zh",
    distractor_misconceptions: dict[str, str] | None = None,
    answer_type: str = "",
    problem_context: dict[str, Any] | None = None,
    quantity_kind: str = "default",
    enforce_target_unit: bool = False,
    unit_suffix: str | None = None,
    allow_sympy: bool = True,
    strictness_profile: StrictnessProfile | None = None,
    **extra_kwargs: Any,
) -> StemVerifyResult | None:
    """Route student answer verification to the exact domain verifier plugin."""
    if verifier_plugin == "none":
        return None

    eff_strictness: StrictnessProfile | None = (
        strictness_profile
        if strictness_profile is not None
        else _SUBJECT_STRICTNESS.get((subject_id or "").strip())
    )

    zh = (language or "zh").startswith("zh")
    exp_s = str(expected or "").strip()
    ans_s = str(answer or "").strip()

    if distractor_misconceptions:
        for d_key, d_code in distractor_misconceptions.items():
            if ans_s == d_key or ans_s.strip("$ ") == str(d_key).strip("$ "):
                return make_misconception_result(
                    passed=False,
                    tier="stem_distractor",
                    misconception_code=d_code,
                    expected_answer=exp_s,
                    zh=zh,
                    details={"message": f"命中干扰项误区 ({d_key})。", "misconception_code": d_code},
                )

    _, bare_checker = normalize_checker_name(checker)
    plugin = _infer_plugin(
        question=question,
        expected=exp_s,
        answer=ans_s,
        subject_id=subject_id,
        verifier_plugin=verifier_plugin,
        checker=checker,
    )

    if (answer_type == "json" or (exp_s.startswith("{") and exp_s.endswith("}"))) and plugin != "u_linalg":
        try:
            exp_obj = json.loads(exp_s)
            if isinstance(exp_obj, dict) and "kind" in exp_obj:
                j_vp = str(exp_obj.get("verifier_plugin", "") or "")
                j_ck = str(exp_obj.get("checker", "") or "")
                if j_vp in ("physics", "chemistry", "math_school", "biology", "u_linalg", "u_prob", "u_calc", "univ_stem"):
                    plugin = _infer_plugin(question, exp_s, ans_s, subject_id=subject_id, verifier_plugin=j_vp, checker=j_ck or bare_checker)
                    if j_ck and not bare_checker:
                        _, bare_checker = normalize_checker_name(j_ck)
                elif exp_obj.get("kind") in _ULINALG_JSON_KINDS:
                    plugin = "u_linalg"
        except Exception:
            pass

    if plugin == "rubric":
        return _verify_rubric_answer(
            exp_s,
            ans_s,
            bare_checker=bare_checker or "concept_3pt",
            subject_id=subject_id,
            language=language,
            problem_context=problem_context,
        )

    if plugin == "chemistry":
        return chemistry.verify_chemistry_answer(
            exp_s,
            ans_s,
            question=question,
            checker=bare_checker,
            subject_id=subject_id,
            language=language,
            distractor_misconceptions=distractor_misconceptions,
            answer_type=answer_type,
            problem_context=problem_context,
            strictness_profile=eff_strictness,
        )

    if plugin == "biology":
        return biology.verify_biology_answer(
            exp_s,
            ans_s,
            question=question,
            checker=bare_checker,
            zh=zh,
            subject_id=subject_id,
            language=language,
            distractor_misconceptions=distractor_misconceptions,
            answer_type=answer_type,
            problem_context=problem_context,
        )

    if plugin == "physics":
        if not allow_sympy and physics.parse_quantity_with_unit_meta(exp_s) is None:
            ok = re.sub(r"\s+", "", exp_s) == re.sub(r"\s+", "", ans_s)
            return StemVerifyResult(
                passed=ok,
                tier="stem_physics",
                details={"message": "物理比对完成。", "expected": exp_s, "actual": ans_s},
            )
        return physics.verify_physics_answer(
            exp_s,
            ans_s,
            question=question,
            checker=bare_checker,
            subject_id=subject_id,
            language=language,
            quantity_kind=quantity_kind,
            enforce_target_unit=enforce_target_unit,
            unit_suffix=unit_suffix,
            distractor_misconceptions=distractor_misconceptions,
            answer_type=answer_type,
            problem_context=problem_context,
            strictness_profile=eff_strictness,
        )

    if not allow_sympy:
        ok = re.sub(r"\s+", "", exp_s) == re.sub(r"\s+", "", ans_s)
        return StemVerifyResult(
            passed=ok,
            tier=f"stem_{plugin}",
            details={"message": "静态文本比对完成（SymPy 未启用）。", "expected": exp_s, "actual": ans_s},
        )

    if plugin == "u_linalg":
        return univ_stem.verify_linalg_answer(
            exp_s,
            ans_s,
            question=question,
            checker=bare_checker,
            subject_id=subject_id or "u_linalg",
            language=language,
            distractor_misconceptions=distractor_misconceptions,
            answer_type=answer_type,
            problem_context=problem_context,
            strictness_profile=eff_strictness,
        )

    if plugin == "u_prob":
        return univ_stem.verify_prob_answer(
            exp_s,
            ans_s,
            question=question,
            checker=bare_checker,
            subject_id=subject_id or "u_prob",
            language=language,
            distractor_misconceptions=distractor_misconceptions,
            answer_type=answer_type,
            problem_context=problem_context,
            strictness_profile=eff_strictness,
        )

    if plugin == "u_calc":
        return univ_stem.verify_univ_calc_answer(
            exp_s,
            ans_s,
            question=question,
            checker=bare_checker,
            subject_id=subject_id or "u_calc",
            language=language,
            distractor_misconceptions=distractor_misconceptions,
            answer_type=answer_type,
            problem_context=problem_context,
            strictness_profile=eff_strictness,
        )

    eff_context = dict(problem_context) if isinstance(problem_context, dict) else {}
    for _ctx_key in ("must_be_open_at", "optional_closed_at"):
        if _ctx_key in extra_kwargs and extra_kwargs[_ctx_key] is not None and _ctx_key not in eff_context:
            eff_context[_ctx_key] = extra_kwargs[_ctx_key]

    return math_school.verify_math_school_answer(
        exp_s,
        ans_s,
        question=question,
        checker=bare_checker,
        subject_id=subject_id,
        language=language,
        distractor_misconceptions=distractor_misconceptions,
        answer_type=answer_type,
        problem_context=eff_context or problem_context,
        strictness_profile=eff_strictness,
    )


def dispatch_stem_steps(
    steps: list[str],
    *,
    expected_answer: str = "",
    question: str = "",
    subject_id: str = "",
    verifier_plugin: str = "",
    checker: str = "",
    language: str = "zh",
    strictness_profile: StrictnessProfile | None = None,
) -> dict[str, Any] | None:
    """Route multi-step derivation verification cleanly (never leaking u_linalg into math_school)."""
    if verifier_plugin == "none":
        return None
    eff_strictness: StrictnessProfile | None = (
        strictness_profile
        if strictness_profile is not None
        else _SUBJECT_STRICTNESS.get((subject_id or "").strip())
    )
    _, bare_checker = normalize_checker_name(checker)
    steps_blob = "\n".join(str(s or "") for s in steps)
    plugin = _infer_plugin(
        question=question,
        expected=expected_answer,
        answer=steps_blob,
        subject_id=subject_id,
        verifier_plugin=verifier_plugin,
        checker=checker,
    )

    if plugin in ("u_linalg", "u_prob", "u_calc") or verifier_plugin == "univ_stem" or _has_strict_matrix_syntax(f"{question}\n{steps_blob}"):
        target_sub = subject_id or (plugin if plugin in ("u_linalg", "u_prob", "u_calc") else "u_linalg")
        return univ_stem.verify_univ_steps(
            steps,
            expected_answer=expected_answer,
            question=question,
            subject_id=target_sub,
            checker=bare_checker,
            language=language,
            strictness_profile=eff_strictness,
        )

    if plugin == "physics":
        return physics.verify_physics_steps(
            steps,
            expected_answer=expected_answer,
            question=question,
            subject_id=subject_id,
            checker=bare_checker,
            language=language,
            strictness_profile=eff_strictness,
        )

    if plugin == "rubric":
        res = _verify_rubric_answer(
            expected_answer,
            steps_blob,
            bare_checker=bare_checker or "concept_3pt",
            subject_id=subject_id,
            language=language,
            problem_context=None,
        )
        return {
            "all_valid": bool(res.passed),
            "earliest_error_step": None if res.passed else (len(steps) or 1),
            "misconception_code": res.misconception_code,
            "zero_spoiler_hint": res.zero_spoiler_hint,
            "tier": res.tier,
            "details": res.details,
        }

    if plugin == "chemistry":
        return chemistry.verify_chemistry_steps(
            steps,
            expected_answer=expected_answer,
            question=question,
            subject_id=subject_id,
            checker=bare_checker,
            language=language,
            strictness_profile=eff_strictness,
        )

    if plugin == "biology":
        return biology.verify_biology_steps(
            steps,
            expected_answer=expected_answer,
            question=question,
            subject_id=subject_id,
            checker=bare_checker,
            language=language,
        )

    return math_school.verify_math_school_steps(
        steps,
        expected_answer=expected_answer,
        question=question,
        subject_id=subject_id,
        checker=bare_checker,
        language=language,
        strictness_profile=eff_strictness,
    )


def check_domain_equivalence(
    expected: str,
    candidate: str,
    *,
    subject_id: str = "",
    verifier_plugin: str = "",
    checker: str = "",
    question: str = "",
    strictness_profile: StrictnessProfile | None = None,
) -> bool | None:
    """Check whether `candidate` is domain-equivalent to `expected`."""
    res = dispatch_stem_answer(
        expected,
        candidate,
        question=question,
        subject_id=subject_id,
        verifier_plugin=verifier_plugin,
        checker=checker,
        strictness_profile=strictness_profile,
    )
    if res is None:
        return None
    return res.passed


def solve_offline_reference(user_prompt: str, *, language: str = "zh") -> dict[str, Any]:
    """Deterministic zero-token offline STEM solver (raw chemical equation balancing + math/phys/bio)."""
    raw = str(user_prompt or "").strip()
    if not raw:
        return {"verified": False, "solved": False, "domain": "unknown", "final_answer": "", "answer": "", "details": "Empty prompt"}

    if any(k in raw for k in ("配平", "balance", "化学方程式", "离子方程式")) or chemistry.parse_chemical_equation(raw) is not None:
        cand_eq = raw
        if ":" in raw or "：" in raw:
            cand_eq = re.split(r"[:：]", raw, maxsplit=1)[-1].strip().rstrip("。.?？")
        else:
            m_colon = re.search(r"(?:配平|balance|方程式)\s*(.+)$", raw, flags=re.I)
            if m_colon:
                cand_eq = m_colon.group(1).strip().rstrip("。.?？")
        # Strip any leading CJK instruction words before first chemical species
        cand_eq = re.sub(r"^[\u4e00-\u9fff\s]+(?=[A-Za-z0-9(\[])", "", cand_eq)
        balanced = chemistry.balance_chemical_equation(cand_eq)
        if balanced is None and cand_eq != raw:
            balanced = chemistry.balance_chemical_equation(raw)
        if isinstance(balanced, str) and balanced:
            return {
                "verified": True,
                "solved": True,
                "domain": "chemistry",
                "tier": "stem_chemistry",
                "final_answer": balanced,
                "answer": balanced,
                "details": f"Balanced equation: {balanced}",
            }

    norm, _ = normalize_colloquial_math(raw, math_scripts=True)

    m_dna = re.search(r"([35]\s*['′]?\s*[-–]?\s*[ATCGatcg]+\s*[-–]?\s*[35]\s*['′]?)", raw)
    if m_dna and ("转录" in raw or "mRNA" in raw or "翻译" in raw):
        parsed = biology._parse_strand_with_dir(m_dna.group(1))
        if parsed is not None:
            bases = parsed[1] if parsed[0] == "3" else parsed[1][::-1]
            mrna = biology.transcribe_dna_to_mrna(bases)
            if "翻译" in raw or "多肽" in raw or "氨基酸" in raw:
                pep = "-".join(biology.translate_mrna(mrna))
                return {"verified": True, "solved": True, "domain": "biology", "tier": "stem_biology", "final_answer": pep, "answer": pep, "details": f"5'-{mrna}-3' -> {pep}"}
            ans_s = f"5'-{mrna}-3'"
            return {"verified": True, "solved": True, "domain": "biology", "tier": "stem_biology", "final_answer": ans_s, "answer": ans_s, "details": f"Transcribed {ans_s}"}

    mat = univ_stem.parse_matrix_literal(norm)
    if mat is not None:
        try:
            if "行列式" in raw or "det" in raw.lower():
                if mat.rows == mat.cols:
                    ans_s = str(mat.det())
                    return {"verified": True, "solved": True, "domain": "u_linalg", "tier": "stem_univ_linalg", "final_answer": ans_s, "answer": ans_s, "details": f"det = {ans_s}"}
            if "秩" in raw or "rank" in raw.lower():
                ans_s = str(mat.rank())
                return {"verified": True, "solved": True, "domain": "u_linalg", "tier": "stem_univ_linalg", "final_answer": ans_s, "answer": ans_s, "details": f"rank = {ans_s}"}
            if "逆" in raw or "inv" in raw.lower():
                if mat.rows == mat.cols and mat.det() != 0:
                    ans_s = str(mat.inv().tolist())
                    return {"verified": True, "solved": True, "domain": "u_linalg", "tier": "stem_univ_linalg", "final_answer": ans_s, "answer": ans_s, "details": "Inverted matrix"}
        except Exception:
            pass

    try:
        import sympy as sp
        if "=" in norm and not any(k in norm for k in ("<", ">")):
            lhs_s, rhs_s = norm.split("=", 1)
            le = math_school._parse_safe_sympy(lhs_s)
            re_e = math_school._parse_safe_sympy(rhs_s)
            if le is not None and re_e is not None:
                syms = sorted((le - re_e).free_symbols, key=lambda x: x.name)
                if len(syms) == 1:
                    sols = sp.solve(le - re_e, syms[0])
                    ans_str = ", ".join(str(s) for s in sols) if len(sols) > 1 else (str(sols[0]) if sols else "EMPTYSET")
                    return {"verified": True, "solved": True, "domain": "math_school", "tier": "stem_math_school", "final_answer": ans_str, "answer": ans_str, "details": f"Solved for {syms[0]}"}
        se = math_school._parse_safe_sympy(norm)
        if se is not None:
            simp = sp.simplify(se)
            ans_s = str(simp)
            return {"verified": True, "solved": True, "domain": "math_school", "tier": "stem_math_school", "final_answer": ans_s, "answer": ans_s, "details": "Simplified expression"}
    except Exception:
        pass

    return {"verified": False, "solved": False, "domain": "unknown", "final_answer": "", "answer": "", "details": "No deterministic offline solver matched"}
