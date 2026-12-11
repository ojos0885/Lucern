"""Authoritative Assessment Modality & Domain Router for Lucern Practice.

Routes every practice entry and variant into one of four canonical modalities:
- ``stem_symbolic``: Mathematics, physics, quantitative STEM computations/derivations
  (the ONLY modality eligible for SymPy symbolic verification, parameter-reroll copy,
  and InteractiveMathLab canvases).
- ``verbal_reasoning``: Analogy reasoning (类比推理), logical deduction (逻辑判断),
  reading comprehension (言语理解), definition matching (定义判断), civil-service
  aptitude tests (行测).
- ``exam_mcq``: Non-symbolic objective MCQs across accounting/CPA, law, medicine,
  humanities, economics, history, politics, or general knowledge.
- ``concept_written``: Non-symbolic conceptual short-answer / essay / explanation items.

Also provides deterministic inline choice option splitting (healing legacy glued
``A. ... B. ... C. ... D. ...`` stems), per-option rationale extraction from
explanations, and source-label sanitization.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
import json
import math
from pathlib import Path
import re
from types import MappingProxyType
from typing import Any, Literal

from deeptutor.services.calibrator_bus import (
    FeatureSpec,
    compute_feature_schema_hash,
    get_calibrator_bus,
)

AssessmentModality = Literal[
    "stem_symbolic",
    "verbal_reasoning",
    "exam_mcq",
    "concept_written",
]
VariantQuestionMode = Literal["choice", "symbolic", "written"]
IntrinsicTaskFamily = Literal[
    "stem_symbolic",
    "verbal_logic",
    "accounting_case",
    "law_humanities_essay",
    "code_algorithm",
    "language_reading",
]

MODALITY_FAMILIES_6: tuple[str, ...] = (
    "stem_symbolic",
    "verbal_logic",
    "accounting_case",
    "law_humanities_essay",
    "code_algorithm",
    "language_reading",
)

_ITEM_22D_SPECS: tuple[FeatureSpec, ...] = (
    ("is_choice", "float", (0.0, 1.0)),
    ("has_latex_or_symbolic", "float", (0.0, 1.0)),
    ("has_explicit_latex_math", "float", (0.0, 1.0)),
    ("has_math_expr", "float", (0.0, 1.0)),
    ("has_unambiguous_stem_kw", "float", (0.0, 1.0)),
    ("has_calc_action", "float", (0.0, 1.0)),
    ("only_ambiguous_en_stem", "float", (0.0, 1.0)),
    ("has_genotype_or_codon_pattern", "float", (0.0, 1.0)),
    ("has_chem_arrow_or_formula", "float", (0.0, 1.0)),
    ("has_si_unit_with_number", "float", (0.0, 1.0)),
    ("has_bio_chem_phys_kw", "float", (0.0, 1.0)),
    ("has_programming_code", "float", (0.0, 1.0)),
    ("has_verbal_logic_cue", "float", (0.0, 1.0)),
    ("has_accounting_cue", "float", (0.0, 1.0)),
    ("has_law_humanities_cue", "float", (0.0, 1.0)),
    ("has_english_cloze_or_reading", "float", (0.0, 1.0)),
    ("has_non_stem_exam_cue", "float", (0.0, 1.0)),
    ("number_density", "float", (0.0, 1.0)),
    ("math_operator_density", "float", (0.0, 1.0)),
    ("answer_is_numeric_or_expr", "float", (0.0, 1.0)),
    ("stem_char_len_log", "float", (0.0, 10.0)),
    ("cjk_ratio", "float", (0.0, 1.0)),
)

FEATURE_NAMES_22D: tuple[str, ...] = tuple(spec[0] for spec in _ITEM_22D_SPECS)

FEATURE_SPECS: Mapping[str, tuple[FeatureSpec, ...]] = MappingProxyType(
    {
        "item_22d": _ITEM_22D_SPECS,
    }
)

MODALITY_SCHEMA_HASH: str = compute_feature_schema_hash(FEATURE_SPECS)
_DEFAULT_ARTIFACT_PATH = Path(__file__).with_name("modality_calibrator.json")


@dataclass(frozen=True, slots=True)
class AssessmentProfile:
    modality: AssessmentModality
    domain: str
    is_choice: bool
    allow_sympy: bool
    question_mode: VariantQuestionMode

    def to_dict(self) -> dict[str, Any]:
        return {
            "modality": self.modality,
            "domain": self.domain,
            "is_choice": self.is_choice,
            "allow_sympy": self.allow_sympy,
            "question_mode": self.question_mode,
        }


_VERBAL_ANALOGY_RE = re.compile(
    r"(?:类比推理|对于\s*[（(]\s*[）)]\s*相当于|之于\s*[（(]\s*[）)]\s*相当于|"
    r"相当于\s*[（(]\s*[）)]\s*对于|依次填入括号中?最恰当|"
    r"逻辑关系上最(?:为)?(?:贴近|相似|相近|接近|一致))",
    re.I,
)
_VERBAL_LOGIC_RE = re.compile(
    r"(?:逻辑判断|最能(?:削弱|加强|质疑|支持|反驳|解释|说明)|以下哪项如果为真|下列哪项如果为真|"
    r"由此(?:可以|不能)推出|不能推出的是|哪项最能反驳|前提假设|论证结构|真假推理|削弱论证|加强论证|"
    r"论证方式最(?:为)?(?:相似|相近|接近|一致)|逻辑结构最(?:为)?(?:相似|相近|接近|一致)|"
    r"如果(?:上述|以上)[^。！？\n]{0,12}为真)",
    re.I,
)
_VERBAL_COMPREHENSION_RE = re.compile(
    r"(?:言语理解|定义判断|填入画横线|画横线部分最恰当|这段文字(?:意在说明|主要(?:说明|讲的是|介绍|强调))|"
    r"文段(?:意在|主要|重在)|语病|病句|成语|句子排序|将以上\d*个句子重新排列|下列句子中(?:有|没有)语病|"
    r"根据上述定义|下列(?:哪项)?(?:符合|属于|不属于)上述定义|主旨概括|意图判断|下列说法与原文(?:相符|不相符))",
    re.I,
)

_QUANT_EXAM_RE = re.compile(
    r"(?:数量关系|资料分析|同比增长|环比增长|基期量?|现期量?|占.{1,16}的比重|百分点|"
    r"工程问题|行程问题|利润率|打折销售|排列组合|多少种不同.{0,8}(?:选法|排法|分组|方案)|"
    r"问.{0,28}多少(?:元|个|天|小时|分钟|千米|米|人|%|倍|种|件|辆|次))",
    re.I,
)

_GENERAL_EXAM_RE = re.compile(
    r"(?:常识判断|政治理论|党的二十|中共中央|习近平|马克思主义|毛泽东思想|中国特色社会主义|"
    r"下列说法(?:正确|错误|不准确|符合|不符合)的是|下列关于.{1,18}(?:说法|表述|叙述))",
    re.I,
)

_GONGKAO_META_RE = re.compile(
    r"(?:\bgongkaonaoku(?:\.json)?\b|\bkaogong[-_]?shuati(?:\.json)?\b|行测|申论|公务员录用考试)",
    re.I,
)

_NON_STEM_EXAM_RE = re.compile(
    r"(?:注册会计师|\bcpa\b|主教材-会计|会计分录|资产负债表|利润表|现金流量表|"
    r"借方|贷方|公允价值|长期股权投资|合并财务报表|所得税费用|增值税|企业所得税|"
    r"审计报告|经济法|税法|民法典|刑法|宪法|行政法|法考|司法考试|"
    r"临床医学|病理学|药理学|西医综合|诊断学|内科学|外科学|"
    r"马克思主义|毛泽东思想|中国特色社会主义|近代史|世界史|中国史|政治经济学|"
    r"管理学|市场营销|文学常识|历史常识|地理常识)",
    re.I,
)

_LATEX_OR_SYMBOLIC_RE = re.compile(
    r"(?:\\(?:frac|int|sum|prod|lim|sqrt|sin|cos|tan|cot|sec|csc|ln|log|exp|partial|infty|cdot|times|pm|le|ge|neq|approx|alpha|beta|gamma|theta|lambda|sigma|omega|nabla|vec|hat|bar|left|right|begin\{)|\$\$|"
    r"\b(?:sin|cos|tan|cot|arcsin|arccos|arctan|ln|log|exp|sqrt|lim)\s*\(|"
    r"\b(?:f|g|h|y)'\s*\(|"
    r"\bd[a-z]/d[a-z]\b|"
    r"[a-zA-Z]\s*\^\s*[\(\-\d]|"
    r"∫|∑|∏|∂|√|±|≠|≤|≥|∞)",
)

_MATH_EXPR_RE = re.compile(
    r"(?:(?<![A-Za-z])(?:[+-]?\d+\s*[\*·×/]\s*[a-zA-Z]|[a-zA-Z]\s*[+\-]\s*\d+\s*=|"
    r"\d+\s*[xXyYtTnN]\s*[+\-*/^=])|\b[xXyYtT]\s*=\s*-?\d+(?:\.\d+)?(?:/\d+)?\b)"
)

_STEM_KEYWORD_RE = re.compile(
    r"(?:导数|求导|微分|积分|不定积分|定积分|偏导|梯度|散度|旋度|极值|驻点|单调性|凹凸性|拐点|"
    r"极限|洛必达|泰勒展开|麦克劳林|级数|收敛|发散|微分方程|拉普拉斯|傅里叶|"
    r"矩阵|行列式|特征值|特征向量|秩|线性方程组|向量空间|正交|二次型|"
    r"概率分布|数学期望|方差|协方差|正态分布|泊松分布|二项分布|贝叶斯|中心极限定理|大数定律|假设检验|置信区间|"
    r"解方程|化简|因式分解|不等式|函数图像|解析几何|抛物线|双曲线|椭圆|"
    r"牛顿定律|动量守恒|能量守恒|拉格朗日|麦克斯韦|欧姆定律|基尔霍夫|热力学|化学方程式|物质的量|摩尔|"
    r"\b(?:derivative|differentiate|integral|integrate|limit|taylor|maclaurin|eigenvalue|eigenvector|"
    r"determinant|matrix|polynomial|quadratic|equation|inequality|expand|simplify|evaluate|solve\s+for|"
    r"probability|variance|expectation|gaussian|bayesian|fourier|laplace|newton|lagrangian)\b)",
    re.I,
)

_STEM_CALC_ACTION_RE = re.compile(
    r"(?:求(?:导|积分|极限|解|值|偏导|特征值|行列式|概率|期望|方差|最值|极值)|"
    r"计算|化简|展开|解方程|求证|证明|"
    r"\b(?:find|compute|calculate|evaluate|solve|differentiate|integrate|expand|simplify|prove)\b)",
    re.I,
)

_PROGRAMMING_CODE_RE = re.compile(
    r"(?:```(?:python|py|cpp|c\+\+|c|java|javascript|js|ts|typescript|rust|go|sql|bash|sh)\b|"
    r"\b(?:def\s+[A-Za-z_]\w*\s*\(|for\s+[A-Za-z_]\w*\s+in\s+range\s*\(|"
    r"while\s*\(?[A-Za-z_0-9]|printf\s*\(|console\.log\s*\(|std::|int\s+main\s*\(|"
    r"public\s+class\b|import\s+[A-Za-z_]|#include\s*<|SELECT\s+.+\s+FROM\b|"
    r"O\s*\(\s*[nmk]\s*(?:\*\s*)?(?:log\s*\(?\s*[nmk]\s*\)?)?\s*\))|"
    r"时间复杂度|空间复杂度|代码输出|运行结果|\b(?:time\s+complexity|space\s+complexity|"
    r"output\s+of\s+(?:the\s+)?(?:code|program|snippet)|python|java|javascript|c\+\+|golang|rust)\b)",
    re.I,
)

_EXPLICIT_LATEX_MATH_RE = re.compile(
    r"\\(?:frac|int|sum|prod|lim|sqrt|partial|nabla|begin\{)|\$\$|∫|∑|∂"
)

_ENGLISH_CLOZE_OR_READING_RE = re.compile(
    r"(?:_{3,}|\b(?:fill\s+in\s+the\s+blank|cloze|reading\s+comprehension|passage|paragraph|"
    r"the\s+author|main\s+idea|tone\s+of|vocabulary|grammar|speed\s+limit|time\s+limit|"
    r"age\s+limit|credit\s+limit|integral\s+part|derivative\s+work|decision\s+matrix|"
    r"expand\s+(?:the|your|our)|simplify\s+(?:the|your|our)|"
    r"evaluate\s+(?:the\s+)?(?:author|argument|claim|evidence|effectiveness|impact))\b)",
    re.I,
)

_AMBIGUOUS_EN_PROSE_STEM_RE = re.compile(
    r"\b(?:limit|evaluate|integral|derivative|matrix|expand|simplify)\b",
    re.I,
)

_UNAMBIGUOUS_STEM_KW_RE = re.compile(
    r"(?:导数|求导|微分|积分|不定积分|定积分|偏导|梯度|散度|旋度|极值|驻点|单调性|凹凸性|拐点|"
    r"极限|洛必达|泰勒展开|麦克劳林|级数|收敛|发散|微分方程|拉普拉斯|傅里叶|"
    r"矩阵|行列式|特征值|特征向量|秩|线性方程组|向量空间|正交|二次型|"
    r"概率分布|数学期望|方差|协方差|正态分布|泊松分布|二项分布|贝叶斯|中心极限定理|大数定律|假设检验|置信区间|"
    r"解方程|化简|因式分解|不等式|函数图像|解析几何|抛物线|双曲线|椭圆|"
    r"牛顿定律|动量守恒|能量守恒|拉格朗日|麦克斯韦|欧姆定律|基尔霍夫|热力学|化学方程式|物质的量|摩尔|"
    r"\b(?:differentiate|integrate|taylor|maclaurin|eigenvalue|eigenvector|"
    r"determinant|polynomial|quadratic|equation|inequality|solve\s+for|"
    r"probability|variance|expectation|gaussian|bayesian|fourier|laplace|newton|lagrangian)\b)",
    re.I,
)

_SINGLE_LETTER_ANSWER_RE = re.compile(r"^[A-E](?:\s*[,，、/]\s*[A-E])*$", re.I)

# Patch #3 + M8-STEM §6.1: biology/chemistry/physics quantitative structural signals
_GENOTYPE_CODON_RE = re.compile(
    r"(?-i:(?:^|[^A-Za-z])(?:"
    r"(?:AA|Aa|aa|BB|Bb|bb|CC|Cc|cc|DD|Dd|dd|EE|Ee|ee|FF|Ff|ff|GG|Gg|gg|HH|Hh|hh|RR|Rr|rr|TT|Tt|tt|YY|Yy|yy){2,}"
    r"|(?:AA|Aa|aa|BB|Bb|bb|DD|Dd|dd|EE|Ee|ee|FF|Ff|ff|GG|Gg|gg|HH|Hh|hh|RR|Rr|rr|TT|Tt|tt|YY|Yy|yy|XX|XY|XO|ZW|ZZ|I\^?[AB]|ii)"
    r"|X\^?\{?[A-Za-z+\-]+\}?(?:X\^?\{?[A-Za-z+\-]+\}?|Y)?"
    r"|[35]['′]\s*[-–→]\s*[AUCGT]{3,}"
    r"|\b(?:AUG|UAA|UAG|UGA)\b"
    r")(?![A-Za-z0-9]))"
    r"|(?:庞氏方格|性状分离比|表型比|基因型比|半保留复制|碱基互补配对|哈迪[-—]?温伯格|环境容纳量|K\s*/\s*2|净光合|总光合|呼吸熵|"
    r"\b(?:punnett\s+square|hardy[- ]weinberg|phenotype\s+ratio|genotype\s+ratio)\b)",
    re.I,
)

_CHEM_ARROW_FORMULA_RE = re.compile(
    r"(?:[⇌→↑↓]|\\xrightarrow|\\xlongequal|\\stackrel|\\rightleftharpoons|\\xrightleftharpoons|\\uparrow|\\downarrow|"
    r"(?-i:(?:[A-Z][a-z]?\d+){2,}|[A-Z][a-z]?\d*\([A-Z][a-z]?\d*\)\d+|"
    r"(?:H2SO4|HCl|NaOH|NaCl|CO2|H2O|H2O2|NH3|CH4|O2|N2|H2|Cl2|KMnO4|KClO3|MnO2|CaCO3|CuSO4|AgNO3|AgCl|BaSO4|HNO3|Na2CO3|NaHCO3|Fe2O3|Fe3O4|Al2O3|CuO|MgO|Ca\(OH\)2)|"
    r"(?:MnO4|Cr2O7|SO4|NO3|CO3|NH4|OH)\^?\{?\d*[+-]\}?|(?:Mg|Fe|Cu|Ca)\^?\{?[23][+-]\}?)|"
    r"\b22\.4\s*L\s*/\s*mol\b|\bmol\s*/\s*L\b|\bpH\s*=|"
    r"化学方程式|离子方程式|配平|物质的量|摩尔|氧化还原|溶解度|溶质质量分数|质量守恒|化合价|相对分子质量|复分解|stoichiometry|molarity)",
    re.I,
)

_SI_UNIT_NUMBER_RE = re.compile(
    r"(?<![A-Za-z])[-+]?\d+(?:\.\d+)?\s*(?:"
    r"m/s\^?2?|m/s²|km/h|kg/m\^?3|kg/m³|g/cm\^?3|g/cm³|kWh|mol/L|kPa|MPa|Pa|"
    r"cm/s|Ω|kΩ|mA|kV|mV|kW|MW|kJ|Hz|kHz|MHz|℃|°C|N·m|"
    r"(?<=\d)\s*(?:m/s|kg|N|J|W|V|A|K)(?![A-Za-z.])"
    r")",
)

_BIO_CHEM_PHYS_KW_RE = re.compile(
    r"(?:孟德尔|伴性遗传|庞氏方格|基因型|表型比|性状分离比|半保留复制|碱基配对|密码子|减数分裂|"
    r"净光合|总光合|呼吸熵|哈迪[-—]?温伯格|环境容纳量|自由交配|自交|系谱图|"
    r"化学方程式|离子方程式|物质的量|摩尔质量|摩尔体积|阿伏伽德罗|氧化还原|化学平衡|勒夏特列|溶度积|"
    r"化合价|化学式|质量守恒|溶解度|溶质质量分数|金属活动性|复分解|除杂|滤渣|滤液|托盘天平|气密性|"
    r"牛顿定律|动能定理|动量守恒|机械能守恒|库仑定律|洛伦兹力|法拉第|闭合电路|欧姆定律|电阻|加速度|向心力|简谐运动|"
    r"\b(?:punnett|hardy[- ]weinberg|allele|genotype|codon|stoichiometry|molarity|enthalpy|gibbs|"
    r"equilibrium\s+constant|kinematics|acceleration|momentum|ohms?\s+law|lorentz|faraday)\b)",
    re.I,
)

_VERBAL_LOGIC_CUE_RE = re.compile(
    r"(?:类比推理|逻辑判断|言语理解|定义判断|削弱|加强|质疑|前提假设|论证结构|"
    r"\b(?:lsat|critical\s+reasoning|weaken|strengthen|assumption|logical\s+flaw)\b)",
    re.I,
)
_ACCOUNTING_CUE_RE = re.compile(
    r"(?:借：|贷：|借方|贷方|注册会计师|\bcpa\b|资产负债表|利润表|现金流量表|公允价值|长期股权投资|"
    r"合并财务报表|所得税费用|增值税|\b(?:debit|credit|ebitda|gaap|ifrs|balance\s+sheet)\b)",
    re.I,
)
_LAW_HUMANITIES_CUE_RE = re.compile(
    r"(?:民法典|刑法|宪法|行政法|法考|司法考试|第\s*\d+\s*条|善意取得|近代史|世界史|中国史|"
    r"\b(?:tort|statute|constitution|jurisdiction|casehold|plaintiff|defendant)\b)",
    re.I,
)
_NUM_TOKEN_RE = re.compile(r"(?<![A-Za-z_])[-+]?\d+(?:\.\d+)?")
_MATH_OP_CHAR_RE = re.compile(r"[=+\-*/^∫∑∏∂√≤≥≠≈]")
_CJK_CHAR_RE = re.compile(r"[\u3400-\u9fff]")

_INTERNAL_DATASET_TOKEN_RE = re.compile(
    r"(?:\bgongkaonaoku(?:\.json)?\b|\bkaogong[-_]?shuati(?:\.json)?\b|\bnaoku[-_]?bank\b)",
    re.I,
)
_QID_SUFFIX_RE = re.compile(r"(?:\s*[·•|｜\-–—]\s*|\s+)(?:qid|question_id|item_id)\s*[:：#]?\s*\d+\b", re.I)
_SOURCE_FOOTER_RE = re.compile(r"(?:^|\n{1,2})\s*(?:来源|出处|source)\s*[:：]?\s*([^\n]+)\s*$", re.I)


def _normalize_options_dict(raw: Any) -> dict[str, str]:
    if isinstance(raw, str):
        raw = raw.strip()
        if raw.startswith("{"):
            try:
                raw = json.loads(raw)
            except (TypeError, ValueError):
                raw = {}
        else:
            raw = {}
    if not isinstance(raw, Mapping):
        return {}
    out: dict[str, str] = {}
    for k, v in raw.items():
        ks = str(k or "").strip().upper()
        if ks in {"A", "B", "C", "D", "E", "F"}:
            vs = str(v or "").strip()
            if vs:
                out[ks] = vs
    return out


def split_inline_choice_options(
    question: str,
    existing_options: Mapping[str, Any] | None = None,
) -> tuple[str, dict[str, str]]:
    """Split glued ``A. ... B. ... C. ... D. ...`` choice blocks out of a question stem.

    Handles both multiline blocks (``\\nA. ...\\nB. ...``) and inline single-paragraph
    options (``... A. ... B. ... C. ... D. ...``). If valid ``existing_options`` are
    already provided, preserves them while removing any duplicate inline block from stem.
    """
    text = str(question or "").strip()
    opts = _normalize_options_dict(existing_options)
    if not text:
        return "", opts

    # 1. Multiline option lines at the end of the stem:
    #    \nA. foo\nB. bar\nC. baz\nD. qux
    lines = text.splitlines()
    opt_line_re = re.compile(r"^\s*(?:[（(]\s*)?([A-E])(?:\s*[）)])?\s*[.．、:：]\s*(.+?)\s*$")
    parsed_tail: dict[str, str] = {}
    tail_start_idx: int | None = None
    idx = len(lines) - 1
    while idx >= 0:
        line = lines[idx].strip()
        if not line:
            idx -= 1
            continue
        m = opt_line_re.match(line)
        if not m:
            break
        key = m.group(1).upper()
        val = m.group(2).strip()
        if key in parsed_tail:
            break
        parsed_tail[key] = val
        tail_start_idx = idx
        idx -= 1

    if tail_start_idx is not None and {"A", "B"}.issubset(parsed_tail.keys()) and len(parsed_tail) >= 2:
        ordered = {k: parsed_tail[k] for k in ("A", "B", "C", "D", "E") if k in parsed_tail}
        stem = "\n".join(lines[:tail_start_idx]).strip()
        if stem:
            return stem, (opts if len(opts) >= 2 else ordered)

    # 2. Inline single-paragraph options:
    #    - "stem ... A. optA B. optB C. optC D. optD"
    #    - "stem ... A.苹果；B.香蕉；C.橘子；D.西瓜"
    #    - "stem ... (A) optA (B) optB (C) optC (D) optD"
    #    - "stem ... （A）optA （B）optB （C）optC （D）optD"
    _GEOM_LABEL_GUARD_RE = re.compile(
        r"(?:点|顶点|角|边|直线|线段|射线|向量|矩阵|集合|point|vertex|angle|line)\s*$",
        re.I,
    )
    inline_patterns = (
        # Parenthesized inline options: (A) ... (B) ... (C) ... (D) ... or （A）...
        re.compile(
            r"(?:^|[\s\n:：？?！!。.)）])"
            r"[（(]\s*A\s*[）)]\s*[.．、:：]?\s*(?P<A>.+?)\s*[;；\s]\s*"
            r"[（(]\s*B\s*[）)]\s*[.．、:：]?\s*(?P<B>.+?)\s*[;；\s]\s*"
            r"[（(]\s*C\s*[）)]\s*[.．、:：]?\s*(?P<C>.+?)\s*[;；\s]\s*"
            r"[（(]\s*D\s*[）)]\s*[.．、:：]?\s*(?P<D>.+?)\s*$",
            re.S,
        ),
        # Punctuated inline options: A. ... B. ... C. ... D. ... or A、... / A.苹果；B.香蕉...
        re.compile(
            r"(?:^|[\s\n:：？?！!。.)）])"
            r"A\s*[.．、:：]\s*(?P<A>.+?)(?:\s+|[;；]\s*)"
            r"B\s*[.．、:：]\s*(?P<B>.+?)(?:\s+|[;；]\s*)"
            r"C\s*[.．、:：]\s*(?P<C>.+?)(?:\s+|[;；]\s*)"
            r"D\s*[.．、:：]\s*(?P<D>.+?)\s*$",
            re.S,
        ),
    )
    for inline_re in inline_patterns:
        m_inline = inline_re.search(text)
        if not m_inline:
            continue
        # Keep any trailing punctuation (like `？` or `：`) that belonged to the stem.
        prefix = text[: m_inline.start()]
        leading = m_inline.group(0)[0]
        if leading in ":：？?！!。.)）":
            stem = (prefix + leading).strip()
        else:
            stem = prefix.strip()
        if _GEOM_LABEL_GUARD_RE.search(stem):
            continue
        parsed_inline = {
            k: " ".join(m_inline.group(k).split()).strip(" ;；")
            for k in ("A", "B", "C", "D")
        }
        if stem and all(parsed_inline.values()):
            return stem, (opts if len(opts) >= 2 else parsed_inline)

    return text, opts


def _derive_subject_from_ctx(
    subject_id: str = "",
    knowledge_point_id: str = "",
    kc_label: str = "",
) -> str:
    sid = str(subject_id or "").strip()
    if sid:
        return sid
    for candidate in (knowledge_point_id, kc_label):
        val = str(candidate or "").strip()
        if "." in val:
            prefix = val.split(".", 1)[0].strip()
            try:
                from deeptutor.services.practice.taxonomy import STEM_SUBJECT_IDS

                if prefix in STEM_SUBJECT_IDS:
                    return prefix
            except Exception:  # noqa: BLE001
                pass
    return ""


def _resolve_stem_domain(
    *,
    subject_id: str = "",
    feats_22d: Mapping[str, float] | None = None,
) -> str:
    sid = str(subject_id or "").strip()
    if sid in {"j_chem", "h_chem"}:
        return "chemistry"
    if sid in {"j_phys", "h_phys"}:
        return "physics"
    if sid == "h_bio":
        return "biology"
    if sid in {"j_math", "h_math", "u_calc", "u_linalg", "u_prob"}:
        return "math"
    if feats_22d:
        if feats_22d.get("has_chem_arrow_or_formula", 0.0) > 0.0:
            return "chemistry"
        if feats_22d.get("has_si_unit_with_number", 0.0) > 0.0:
            return "physics"
        if feats_22d.get("has_genotype_or_codon_pattern", 0.0) > 0.0:
            return "biology"
    return "math"


def _is_chem_answer_for_modality(ans_clean: str, eff_subj: str, full_probe: str) -> bool:
    """Detect chemical formulas, ions, or equations in `ans_clean` without hijacking physics equations."""
    ans = (ans_clean or "").strip()
    if not ans:
        return False
    if eff_subj and eff_subj not in {"j_chem", "h_chem"}:
        return False

    try:
        from deeptutor.services.practice.grading import _is_chemical_equation_syntax
        from deeptutor.services.practice.stem_verifiers.chemistry import parse_species
        from deeptutor.services.practice.stem_verifiers.physics import parse_quantity_with_unit_meta
    except Exception:  # noqa: BLE001
        return False

    if _is_chemical_equation_syntax(ans, eff_subj):
        return True

    q_meta = parse_quantity_with_unit_meta(ans)
    if q_meta is not None and q_meta.get("has_unit"):
        return False

    if eff_subj in {"j_chem", "h_chem"}:
        if ans == "NO" or re.fullmatch(r"\d+\s+[A-Z][a-z]?\d*", ans):
            return True

    parsed = parse_species(ans)
    if parsed is not None:
        _, _, atoms, charge = parsed
        if ans == "NO":
            return eff_subj in {"j_chem", "h_chem"} or bool(_CHEM_ARROW_FORMULA_RE.search(full_probe))
        has_multi_elem = len(atoms) >= 2
        has_charge = charge != 0
        has_sub_ge2 = any(cnt >= 2 for cnt in atoms.values()) and not re.fullmatch(r"(?:BB|CC|PP|SS)", ans)
        if has_multi_elem or has_charge or has_sub_ge2:
            return True
    return False


def project_family_to_assessment_profile(
    family: str,
    *,
    is_choice: bool,
    domain_override: str = "",
    allow_sympy_override: bool | None = None,
) -> AssessmentProfile:
    """Deterministic 6-family x ``is_choice`` projection table (M10 §2.3, Patch #3).

    Invariant: ``allow_sympy=True`` ONLY when ``family == "stem_symbolic" and not is_choice``
    (and never for chemistry formulas/equations routed through domain dispatchers).
    """
    fam = str(family or "").strip()
    if fam == "stem_symbolic":
        dom = domain_override or "math"
        allow_sym = (not is_choice) if allow_sympy_override is None else allow_sympy_override
        return AssessmentProfile(
            modality="stem_symbolic",
            domain=dom,
            is_choice=is_choice,
            allow_sympy=allow_sym,
            question_mode="choice" if is_choice else "symbolic",
        )
    if fam == "verbal_logic":
        return AssessmentProfile(
            modality="verbal_reasoning",
            domain="verbal_logic",
            is_choice=is_choice,
            allow_sympy=False,
            question_mode="choice" if is_choice else "written",
        )
    domain_map = {
        "accounting_case": "accounting_case",
        "law_humanities_essay": "law_humanities",
        "code_algorithm": "code_algorithm",
        "language_reading": "language_reading",
    }
    domain = domain_override or domain_map.get(fam, "exam_general" if is_choice else "concept")
    return AssessmentProfile(
        modality="exam_mcq" if is_choice else "concept_written",
        domain=domain,
        is_choice=is_choice,
        allow_sympy=False,
        question_mode="choice" if is_choice else "written",
    )


def _prepare_modality_probes(
    *,
    question: str = "",
    options: Mapping[str, Any] | str | None = None,
    correct_answer: str = "",
    explanation: str = "",
    question_type: str = "",
    material_title: str = "",
    section_title: str = "",
    categories: Sequence[str] | None = None,
    kc_label: str = "",
) -> dict[str, Any]:
    stem, parsed_opts = split_inline_choice_options(question, _normalize_options_dict(options))
    q_type = str(question_type or "").strip().lower()
    ans_clean = str(correct_answer or "").strip()
    is_choice = bool(
        len(parsed_opts) >= 2
        or q_type in {"single_choice", "multiple_choice", "choice", "mcq"}
        or (len(parsed_opts) >= 1 and bool(_SINGLE_LETTER_ANSWER_RE.match(ans_clean)))
    )
    cat_text = " ".join(str(c or "") for c in (categories or ()))
    meta_probe = f"{material_title}\n{section_title}\n{cat_text}\n{kc_label}"
    content_probe = f"{stem}\n" + "\n".join(parsed_opts.values()) + f"\n{ans_clean}\n{(explanation or '')[:600]}"
    full_probe = f"{meta_probe}\n{content_probe}"
    return {
        "stem": stem,
        "parsed_opts": parsed_opts,
        "ans_clean": ans_clean,
        "is_choice": is_choice,
        "content_probe": content_probe,
        "full_probe": full_probe,
    }


def extract_modality_features_22d(
    *,
    question: str = "",
    options: Mapping[str, Any] | str | None = None,
    correct_answer: str = "",
    explanation: str = "",
    question_type: str = "",
    material_title: str = "",
    section_title: str = "",
    categories: Sequence[str] | None = None,
    kc_label: str = "",
    _prepared: Mapping[str, Any] | None = None,
) -> dict[str, float]:
    """Extract the frozen 22d ``modality`` feature vector (Patch #3 + M8-STEM §6.1)."""
    prep = _prepared or _prepare_modality_probes(
        question=question,
        options=options,
        correct_answer=correct_answer,
        explanation=explanation,
        question_type=question_type,
        material_title=material_title,
        section_title=section_title,
        categories=categories,
        kc_label=kc_label,
    )
    stem: str = prep["stem"]
    ans_clean: str = prep["ans_clean"]
    is_choice: bool = bool(prep["is_choice"])
    content_probe: str = prep["content_probe"]
    full_probe: str = prep["full_probe"]

    has_latex_or_sym = bool(_LATEX_OR_SYMBOLIC_RE.search(content_probe))
    has_explicit_latex = bool(_EXPLICIT_LATEX_MATH_RE.search(content_probe))
    has_math_expr = bool(_MATH_EXPR_RE.search(content_probe))
    has_stem_kw = bool(_STEM_KEYWORD_RE.search(full_probe))
    has_unambiguous_stem = bool(_UNAMBIGUOUS_STEM_KW_RE.search(full_probe))
    has_calc_action = bool(_STEM_CALC_ACTION_RE.search(stem))
    only_ambiguous = bool(
        has_stem_kw
        and not has_unambiguous_stem
        and _AMBIGUOUS_EN_PROSE_STEM_RE.search(full_probe)
        and not has_latex_or_sym
        and not has_math_expr
        and not re.search(r"[=+\-*/^\\∫∑∏∂√]", content_probe)
        and not re.search(r"[0-9=+\-*/^\\]", ans_clean)
    )

    has_genotype = bool(_GENOTYPE_CODON_RE.search(content_probe) or _GENOTYPE_CODON_RE.search(full_probe))
    has_chem = bool(_CHEM_ARROW_FORMULA_RE.search(content_probe) or _CHEM_ARROW_FORMULA_RE.search(full_probe))
    has_si_unit = bool(_SI_UNIT_NUMBER_RE.search(content_probe))
    has_bcp_kw = bool(_BIO_CHEM_PHYS_KW_RE.search(full_probe))

    has_prog = bool(_PROGRAMMING_CODE_RE.search(full_probe)) and not has_explicit_latex
    has_verbal = bool(
        _VERBAL_ANALOGY_RE.search(full_probe)
        or _VERBAL_LOGIC_RE.search(full_probe)
        or _VERBAL_COMPREHENSION_RE.search(full_probe)
        or _VERBAL_LOGIC_CUE_RE.search(full_probe)
    )
    has_acct = bool(_ACCOUNTING_CUE_RE.search(full_probe))
    has_law = bool(_LAW_HUMANITIES_CUE_RE.search(full_probe))
    has_cloze = bool(
        not is_choice
        and not has_latex_or_sym
        and not has_math_expr
        and _ENGLISH_CLOZE_OR_READING_RE.search(content_probe)
    )
    has_non_stem = bool(_NON_STEM_EXAM_RE.search(full_probe) or _GONGKAO_META_RE.search(full_probe))

    n_chars = max(1, len(stem))
    num_hits = len(_NUM_TOKEN_RE.findall(content_probe))
    op_hits = len(_MATH_OP_CHAR_RE.findall(content_probe))
    number_density = min(1.0, (num_hits * 8.0) / max(24.0, float(n_chars)))
    math_operator_density = min(1.0, (op_hits * 8.0) / max(24.0, float(n_chars)))

    ans_is_num_expr = 1.0 if (
        bool(ans_clean)
        and not bool(_SINGLE_LETTER_ANSWER_RE.match(ans_clean))
        and bool(re.search(r"(?:\d|[=+\-*/^\\]|frac|sqrt)", ans_clean))
    ) else 0.0
    stem_len_log = min(10.0, math.log1p(len(stem)))
    non_ws = max(1, sum(1 for ch in stem if not ch.isspace()))
    cjk_ratio = min(1.0, len(_CJK_CHAR_RE.findall(stem)) / non_ws)

    return {
        "is_choice": 1.0 if is_choice else 0.0,
        "has_latex_or_symbolic": 1.0 if has_latex_or_sym else 0.0,
        "has_explicit_latex_math": 1.0 if has_explicit_latex else 0.0,
        "has_math_expr": 1.0 if has_math_expr else 0.0,
        "has_unambiguous_stem_kw": 1.0 if has_unambiguous_stem else 0.0,
        "has_calc_action": 1.0 if has_calc_action else 0.0,
        "only_ambiguous_en_stem": 1.0 if only_ambiguous else 0.0,
        "has_genotype_or_codon_pattern": 1.0 if has_genotype else 0.0,
        "has_chem_arrow_or_formula": 1.0 if has_chem else 0.0,
        "has_si_unit_with_number": 1.0 if has_si_unit else 0.0,
        "has_bio_chem_phys_kw": 1.0 if has_bcp_kw else 0.0,
        "has_programming_code": 1.0 if has_prog else 0.0,
        "has_verbal_logic_cue": 1.0 if has_verbal else 0.0,
        "has_accounting_cue": 1.0 if has_acct else 0.0,
        "has_law_humanities_cue": 1.0 if has_law else 0.0,
        "has_english_cloze_or_reading": 1.0 if has_cloze else 0.0,
        "has_non_stem_exam_cue": 1.0 if has_non_stem else 0.0,
        "number_density": round(number_density, 6),
        "math_operator_density": round(math_operator_density, 6),
        "answer_is_numeric_or_expr": ans_is_num_expr,
        "stem_char_len_log": round(stem_len_log, 6),
        "cjk_ratio": round(cjk_ratio, 6),
    }


def classify_assessment_modality(
    *,
    question: str = "",
    options: Mapping[str, Any] | str | None = None,
    correct_answer: str = "",
    explanation: str = "",
    question_type: str = "",
    material_title: str = "",
    section_title: str = "",
    categories: Sequence[str] | None = None,
    kc_label: str = "",
    subject_id: str = "",
    knowledge_point_id: str = "",
    calibrator_path: Path | None = None,
) -> AssessmentProfile:
    """Deterministically classify a practice item into its authoritative modality & domain."""
    eff_subj = _derive_subject_from_ctx(subject_id, knowledge_point_id, kc_label)
    prep = _prepare_modality_probes(
        question=question,
        options=options,
        correct_answer=correct_answer,
        explanation=explanation,
        question_type=question_type,
        material_title=material_title,
        section_title=section_title,
        categories=categories,
        kc_label=knowledge_point_id or kc_label,
    )
    stem: str = prep["stem"]
    ans_clean: str = prep["ans_clean"]
    is_choice: bool = bool(prep["is_choice"])
    content_probe: str = prep["content_probe"]
    full_probe: str = prep["full_probe"]

    feats_22d = extract_modality_features_22d(_prepared=prep)
    stem_domain = _resolve_stem_domain(subject_id=eff_subj, feats_22d=feats_22d)

    # Protect short chemical formulas/ions/equations from item_22d downgrade to concept_written
    # while keeping allow_sympy=False so isomorphic_variant_service never sends chemistry to SymPy algebra.
    if _is_chem_answer_for_modality(ans_clean, eff_subj, full_probe):
        return AssessmentProfile(
            modality="stem_symbolic",
            domain="chemistry",
            is_choice=is_choice,
            allow_sympy=False,
            question_mode="choice" if is_choice else "symbolic",
        )

    if eff_subj in {"j_chem", "h_chem"}:
        has_quant_chem = bool(
            feats_22d["answer_is_numeric_or_expr"] > 0.0
            or feats_22d["has_latex_or_symbolic"] > 0.0
            or feats_22d["has_math_expr"] > 0.0
        )
        if has_quant_chem and not is_choice:
            return AssessmentProfile(
                modality="stem_symbolic",
                domain="chemistry",
                is_choice=False,
                allow_sympy=False,
                question_mode="symbolic",
            )
        return AssessmentProfile(
            modality="exam_mcq" if is_choice else "concept_written",
            domain="chemistry",
            is_choice=is_choice,
            allow_sympy=False,
            question_mode="choice" if is_choice else "written",
        )

    has_gongkao_meta = bool(_GONGKAO_META_RE.search(full_probe))
    has_quant_exam = bool(_QUANT_EXAM_RE.search(full_probe))
    has_general_exam = bool(_GENERAL_EXAM_RE.search(full_probe))
    has_non_stem_domain = bool(_NON_STEM_EXAM_RE.search(full_probe))

    # Fine-grained verbal reasoning & Gongkao sub-domains must take precedence over
    # the coarse 6-family calibrator collapse (`verbal_logic` / `accounting_case` / `law_humanities`).
    if not eff_subj:
        if _VERBAL_ANALOGY_RE.search(full_probe):
            return AssessmentProfile(
                modality="verbal_reasoning",
                domain="verbal_analogy",
                is_choice=is_choice,
                allow_sympy=False,
                question_mode="choice" if is_choice else "written",
            )
        if _VERBAL_LOGIC_RE.search(full_probe):
            return AssessmentProfile(
                modality="verbal_reasoning",
                domain="verbal_logic",
                is_choice=is_choice,
                allow_sympy=False,
                question_mode="choice" if is_choice else "written",
            )
        if _VERBAL_COMPREHENSION_RE.search(full_probe):
            return AssessmentProfile(
                modality="verbal_reasoning",
                domain="verbal_comprehension",
                is_choice=is_choice,
                allow_sympy=False,
                question_mode="choice" if is_choice else "written",
            )
        if is_choice and has_quant_exam and (
            has_gongkao_meta or not _LATEX_OR_SYMBOLIC_RE.search(content_probe)
        ):
            return AssessmentProfile(
                modality="exam_mcq",
                domain="exam_quantitative",
                is_choice=True,
                allow_sympy=False,
                question_mode="choice",
            )
        if is_choice and (has_gongkao_meta or (has_general_exam and not has_non_stem_domain)):
            return AssessmentProfile(
                modality="exam_mcq",
                domain="exam_general",
                is_choice=True,
                allow_sympy=False,
                question_mode="choice",
            )

    decision = get_calibrator_bus().predict(
        "modality",
        regime="item_22d",
        features=feats_22d,
        path=calibrator_path or _DEFAULT_ARTIFACT_PATH,
        expected_feature_schema_hash=MODALITY_SCHEMA_HASH,
    )
    if not decision.used_fallback and decision.label in MODALITY_FAMILIES_6:
        dom_ov = stem_domain if (decision.label == "stem_symbolic" or eff_subj) else ""
        return project_family_to_assessment_profile(
            decision.label,
            is_choice=is_choice,
            domain_override=dom_ov,
            allow_sympy_override=False if dom_ov == "chemistry" else None,
        )

    # 1. Explicit verbal reasoning sub-domains (analogy, logic deduction, verbal comprehension/definition)
    if _VERBAL_ANALOGY_RE.search(full_probe):
        return AssessmentProfile(
            modality="verbal_reasoning",
            domain="verbal_analogy",
            is_choice=is_choice,
            allow_sympy=False,
            question_mode="choice" if is_choice else "written",
        )
    if _VERBAL_LOGIC_RE.search(full_probe):
        return AssessmentProfile(
            modality="verbal_reasoning",
            domain="verbal_logic",
            is_choice=is_choice,
            allow_sympy=False,
            question_mode="choice" if is_choice else "written",
        )
    if _VERBAL_COMPREHENSION_RE.search(full_probe):
        return AssessmentProfile(
            modality="verbal_reasoning",
            domain="verbal_comprehension",
            is_choice=is_choice,
            allow_sympy=False,
            question_mode="choice" if is_choice else "written",
        )

    # 2. Civil-service quantitative/data-analysis & general-knowledge MCQs stay in exam_mcq
    #    (never misrouted to analogy/verbal comprehension or SymPy symbolic grading).
    if is_choice and has_quant_exam and (has_gongkao_meta or not _LATEX_OR_SYMBOLIC_RE.search(content_probe)):
        return AssessmentProfile(
            modality="exam_mcq",
            domain="exam_quantitative",
            is_choice=True,
            allow_sympy=False,
            question_mode="choice",
        )
    if is_choice and (has_general_exam or has_gongkao_meta):
        return AssessmentProfile(
            modality="exam_mcq",
            domain="exam_general",
            is_choice=True,
            allow_sympy=False,
            question_mode="choice",
        )

    # 3. Explicit STEM symbolic computation / math / physics expressions.
    #    CRITICAL: SymPy symbolic solver/grader is strictly restricted to non-choice symbolic items!
    #    STEM multiple-choice items keep `modality="stem_symbolic"` (for STEM misconceptions + MathLab)
    #    while `allow_sympy=False` and `question_mode="choice"` ensure MCQ variants & option grading.
    has_latex_or_sym = bool(_LATEX_OR_SYMBOLIC_RE.search(content_probe))
    has_math_expr = bool(_MATH_EXPR_RE.search(content_probe))
    has_stem_kw = bool(_STEM_KEYWORD_RE.search(full_probe))
    has_calc_action = bool(_STEM_CALC_ACTION_RE.search(stem))
    is_programming = bool(_PROGRAMMING_CODE_RE.search(full_probe)) and not bool(
        _EXPLICIT_LATEX_MATH_RE.search(content_probe)
    )
    is_english_cloze = bool(
        not is_choice
        and not has_latex_or_sym
        and not has_math_expr
        and _ENGLISH_CLOZE_OR_READING_RE.search(content_probe)
    )
    only_ambiguous_en_stem = bool(
        has_stem_kw
        and not _UNAMBIGUOUS_STEM_KW_RE.search(full_probe)
        and _AMBIGUOUS_EN_PROSE_STEM_RE.search(full_probe)
        and not has_latex_or_sym
        and not has_math_expr
        and not re.search(r"[=+\-*/^\\∫∑∏∂√]", content_probe)
        and not re.search(r"[0-9=+\-*/^\\]", ans_clean)
    )

    has_bio_chem_phys_quant = bool(
        feats_22d["has_genotype_or_codon_pattern"] > 0.0
        or feats_22d["has_chem_arrow_or_formula"] > 0.0
        or feats_22d["has_si_unit_with_number"] > 0.0
    )
    has_quant_ratio_or_num = bool(
        re.search(r"\d+(?::\d+|/\d+)", content_probe) or feats_22d["answer_is_numeric_or_expr"] > 0.0
    )
    # M8-STEM §6.1: pure conceptual prose in physics/chemistry/biology without quantitative
    # signals must stay `concept_written` (never allow_sympy=True).
    pure_conceptual_bcp = bool(
        feats_22d["has_bio_chem_phys_kw"] > 0.0
        and not has_bio_chem_phys_quant
        and not has_latex_or_sym
        and not has_math_expr
        and not has_quant_ratio_or_num
    )

    if (
        not has_non_stem_domain
        and not is_programming
        and not is_english_cloze
        and not only_ambiguous_en_stem
        and not pure_conceptual_bcp
        and (
            has_latex_or_sym
            or has_math_expr
            or has_bio_chem_phys_quant
            or (has_stem_kw and (has_calc_action or not is_choice))
            or (has_stem_kw and bool(re.search(r"[=+\-*/^]", ans_clean)))
        )
    ):
        return AssessmentProfile(
            modality="stem_symbolic",
            domain=stem_domain,
            is_choice=is_choice,
            allow_sympy=False if stem_domain == "chemistry" else (not is_choice),
            question_mode="choice" if is_choice else "symbolic",
        )

    # 4. Non-STEM objective exam MCQ (CPA/accounting, law, medicine, humanities, general)
    if is_choice:
        domain = (
            "accounting_law"
            if has_non_stem_domain
            else (stem_domain if eff_subj else "exam_general")
        )
        return AssessmentProfile(
            modality="exam_mcq",
            domain=domain,
            is_choice=True,
            allow_sympy=False,
            question_mode="choice",
        )

    # 5. Non-symbolic written / conceptual question
    return AssessmentProfile(
        modality="concept_written",
        domain=(
            "accounting_law"
            if has_non_stem_domain
            else (stem_domain if eff_subj else "concept")
        ),
        is_choice=False,
        allow_sympy=False,
        question_mode="written",
    )


def classify_entry_modality(
    entry: Mapping[str, Any],
    *,
    subject_id: str = "",
    knowledge_point_id: str = "",
) -> AssessmentProfile:
    """Classify a persisted notebook/practice entry dict into its authoritative modality."""
    raw_cats = entry.get("categories")
    cat_names: list[str] = []
    if isinstance(raw_cats, list):
        for item in raw_cats:
            if isinstance(item, Mapping):
                name = str(item.get("name") or "").strip()
                if name:
                    cat_names.append(name)
            elif item:
                name = str(item).strip()
                if name:
                    cat_names.append(name)
    raw_opts = entry.get("options")
    if not raw_opts and entry.get("options_json"):
        raw_opts = entry.get("options_json")
    options = raw_opts if isinstance(raw_opts, (Mapping, str)) else None
    eff_kp = str(knowledge_point_id or entry.get("knowledge_point_id") or entry.get("kc_label") or "")
    eff_subj = str(subject_id or entry.get("subject_id") or "")
    return classify_assessment_modality(
        question=str(entry.get("question") or ""),
        options=options,
        correct_answer=str(entry.get("correct_answer") or ""),
        explanation=str(entry.get("explanation") or ""),
        question_type=str(entry.get("question_type") or ""),
        material_title=str(entry.get("material_title") or ""),
        section_title=str(entry.get("section_title") or ""),
        categories=cat_names,
        kc_label=eff_kp,
        subject_id=eff_subj,
        knowledge_point_id=eff_kp,
    )


def extract_option_rationale_from_explanation(explanation: str, option_key: str) -> str:
    """Extract the specific rationale for ``option_key`` (e.g. ``A``) from a structured explanation."""
    key = str(option_key or "").strip().upper()
    text = str(explanation or "").strip()
    if not key or key not in {"A", "B", "C", "D", "E"} or not text:
        return ""
    patterns = (
        re.compile(
            rf"(?:^|\n)\s*(?:选项\s*)?{key}\s*(?:项|选项)?\s*[:：、.\s]\s*([^\n]+)",
            re.I,
        ),
        re.compile(
            rf"(?:^|\n)\s*(?:Option\s*)?{key}\s*[:.)\-]\s*([^\n]+)",
            re.I,
        ),
    )
    for pat in patterns:
        m = pat.search(text)
        if m:
            snippet = " ".join(m.group(1).split()).strip()
            # Drop noisy trailing exclusion boilerplate while preserving full reasoning
            snippet = re.sub(r"[，,；;]\s*(?:排除|不选|当选|正确|错误)[。.;；]?$", "。", snippet)
            if len(snippet) >= 6:
                return snippet[:260]
    return ""


def sanitize_source_label(raw: str) -> str:
    """Strip internal dataset tokens (e.g. GongkaoNaoku) and engineering qid tags from user-facing source strings."""
    text = " ".join(str(raw or "").split()).strip()
    if not text:
        return ""
    text = _QID_SUFFIX_RE.sub("", text)
    parts = [p.strip() for p in re.split(r"\s*[·•|｜]\s*", text) if p.strip()]
    clean_parts: list[str] = []
    for part in parts:
        cleaned = _INTERNAL_DATASET_TOKEN_RE.sub("", part).strip(" -_·•:：")
        if not cleaned:
            continue
        if re.fullmatch(r"[A-Za-z0-9_-]+\.json", cleaned, re.I):
            continue
        clean_parts.append(cleaned)
    return " · ".join(clean_parts)


def strip_internal_source_footer(explanation: str) -> tuple[str, str]:
    """Return ``(cleaned_explanation, sanitized_source_label)`` with internal IDs removed."""
    text = str(explanation or "")
    m = _SOURCE_FOOTER_RE.search(text)
    if not m:
        return text, ""
    source_raw = m.group(1).strip()
    clean_source = sanitize_source_label(source_raw)
    body = text[: m.start()].rstrip()
    return body, clean_source


__all__ = [
    "AssessmentModality",
    "AssessmentProfile",
    "FEATURE_NAMES_22D",
    "FEATURE_SPECS",
    "IntrinsicTaskFamily",
    "MODALITY_FAMILIES_6",
    "MODALITY_SCHEMA_HASH",
    "VariantQuestionMode",
    "classify_assessment_modality",
    "classify_entry_modality",
    "extract_modality_features_22d",
    "extract_option_rationale_from_explanation",
    "project_family_to_assessment_profile",
    "sanitize_source_label",
    "split_inline_choice_options",
    "strip_internal_source_footer",
]
