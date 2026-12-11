#!/usr/bin/env python3
"""Deterministic Wave B-Seal content remediation (M1b: A-1, B-1, B-2, B-3, B-4, B-5).

Idempotent, deterministic script covering:
- A-1: All 186 KaTeX errors across 43 KCs in banks/**/*.json
- B-1: 38 h_chem KCs (redox equations + non-redox template rebinding) & 76+ dp.title_zh/subtitle_zh
- B-2: Wrong-as-right options, truncated/unclosed step options, boilerplate purge, 6 broken stems
- B-3: Clean ** in 6 bank stems + subjects/*/units/*.json + subjects/*/curriculum_plan.json
- B-4: Clean u_linalg.u02.t12.s1 (,,) & all bare _/^ in default_params.title_zh/subtitle_zh
- B-5: Wrap bare matrices, u_prob.u06.t01.s1, and h_math bare sqrt/^2 options & hints in $...$
"""

from __future__ import annotations

import argparse
from collections import Counter, defaultdict
import json
from pathlib import Path
import re
import sys
from typing import Any

_DT_SRC = Path(__file__).resolve().parents[2]
if str(_DT_SRC) not in sys.path:
    sys.path.insert(0, str(_DT_SRC))

from deeptutor.learning.atlas import get_atlas_registry  # noqa: E402
from deeptutor.learning.atlas.kit_v2.param_schemas import validate_params_strict  # noqa: E402
from deeptutor.services.practice.step_scaffold_runtime import _prepare_problem_spec  # noqa: E402

_ATLAS_ROOT = _DT_SRC / "deeptutor" / "learning" / "atlas"
_BANKS_ROOT = _ATLAS_ROOT / "banks"
_SUBJECTS_ROOT = _ATLAS_ROOT / "subjects"

# Sealed G7 KCs whose exact step-0 strings are asserted by test_v1_1_g7_seal_banks_and_runtime.py
_SEALED_G7_STEP0_KCS: frozenset[str] = frozenset({"h_math.u07.t01.s2", "h_phys.u12.t01.s2"})

# ---------------------------------------------------------------------------
# B-1: Exact 38 h_chem visualizer_binding updates (29 redox + 9 non-redox)
# ---------------------------------------------------------------------------

_HCHEM_38_BINDINGS: dict[str, tuple[str, dict[str, Any]]] = {
    # --- 9 Non-Redox KCs (rebound to schema-valid matching templates) ---
    "h_chem.u01.t01.s1": (
        "jchem_separation_inference_flow_v1",
        {"mode": "infer", "step": 1, "reagent": 2, "title_zh": "树状分类法与交叉分类法及同素异形体辨析"},
    ),
    "h_chem.u01.t01.s2": (
        "jchem_separation_inference_flow_v1",
        {"mode": "filter", "step": 2, "reagent": 1, "title_zh": "分散系分类本质（1–100 nm）与丁达尔效应"},
    ),
    "h_chem.u01.t01.s3": (
        "jchem_separation_inference_flow_v1",
        {"mode": "purify", "step": 3, "reagent": 3, "title_zh": "Fe(OH)₃ 胶体制备条件、聚沉与渗析提纯"},
    ),
    "h_chem.u02.t01.s1": (
        "chem_ionic_coexist_mole_v1",
        {"mode": "na_stp", "ph_env": "neutral", "n_mol": 1.0, "temp_cond": "stp", "title_zh": "金属钠物理性质、煤油保存与取用安全规范"},
    ),
    "h_chem.u04.t02.s4": (
        "chem_salt_purify_lab_v1",
        {"mode": "sulfate_test", "step": 2, "reagent": "BaCl2", "title_zh": "必修必做实验 #3：含硫转化实验方案设计、SO₄²⁻ 检验与石灰石脱硫"},
    ),
    "h_chem.u04.t04.s2": (
        "chem_gas_apparatus_chain_v1",
        {
            "gas": "NH3",
            "order": "dry_first",
            "tube": "short_in",
            "dryer": "soda_lime",
            "tail": "funnel",
            "title_zh": "喷泉实验压强差原理（NH₃/HCl/CO₂+NaOH）及 NO₂ 喷泉浓度计算",
        },
    ),
    "h_chem.u04.t04.s3": (
        "chem_salt_purify_lab_v1",
        {"mode": "cation_sep", "step": 3, "reagent": "NaOH", "title_zh": "铵盐受热分解及 NH₄⁺ 特征检验（浓 NaOH 加热 + 湿润红色石蕊试纸）"},
    ),
    "h_chem.u04.t06.s2": (
        "chem_vsepr_crystal_cell_v1",
        {"tab": "crystal", "cell": "hex", "mol": "CO2", "title_zh": "SiO₂ 酸性氧化物性质、氢氟酸蚀刻玻璃及盛碱液用橡胶塞原因"},
    ),
    "h_chem.u04.t06.s3": (
        "chem_vsepr_crystal_cell_v1",
        {"tab": "crystal", "cell": "diamond", "mol": "CO2", "title_zh": "传统硅酸盐（水泥/玻璃/陶瓷）与新型无机非金属材料（SiC/Si₃N₄/光导纤维）"},
    ),
    # --- 29 Redox KCs (real stoichiometrically balanced equations <= 64 chars) ---
    "h_chem.u01.t08.s1": (
        "chem_redox_stepper_v1",
        {"equation": "4FeS2 + 11O2 = 2Fe2O3 + 8SO2", "bridge": "double", "medium": "neutral"},
    ),
    "h_chem.u01.t08.s2": (
        "chem_redox_stepper_v1",
        {"equation": "Zn + 2HCl = ZnCl2 + H2", "bridge": "double", "medium": "acid"},
    ),
    "h_chem.u01.t08.s3": (
        "chem_redox_stepper_v1",
        {"equation": "2Al + Fe2O3 = Al2O3 + 2Fe", "bridge": "single", "medium": "neutral"},
    ),
    "h_chem.u01.t08.s4": (
        "chem_redox_stepper_v1",
        {"equation": "Cu + 4HNO3 = Cu(NO3)2 + 2NO2 + 2H2O", "bridge": "double", "medium": "acid"},
    ),
    "h_chem.u01.t09.s1": (
        "chem_redox_stepper_v1",
        {"equation": "Cl2 + 2KBr = 2KCl + Br2", "bridge": "double", "medium": "neutral"},
    ),
    "h_chem.u01.t09.s2": (
        "chem_redox_stepper_v1",
        {"equation": "2FeI2 + 3Cl2 = 2FeCl3 + 2I2", "bridge": "double", "medium": "neutral"},
    ),
    "h_chem.u01.t09.s3": (
        "chem_redox_stepper_v1",
        {
            "equation": "2FeBr2 + 3Cl2 = 2FeCl3 + 2Br2",
            "bridge": "double",
            "medium": "neutral",
            "title_zh": "含定量通入（如 FeBr₂/FeI₂+Cl₂ 不同比例）分步离子方程式",
        },
    ),
    "h_chem.u01.t10.s1": (
        "chem_redox_stepper_v1",
        {
            "equation": "3Cu + 8HNO3 = 3Cu(NO3)2 + 2NO + 4H2O",
            "bridge": "double",
            "medium": "acid",
            "title_zh": "化合价升降法（最小公倍数）配平常规氧化还原方程式",
        },
    ),
    "h_chem.u01.t10.s2": (
        "chem_redox_stepper_v1",
        {
            "equation": "KClO3 + 6HCl = KCl + 3Cl2 + 3H2O",
            "bridge": "disprop",
            "medium": "acid",
            "title_zh": "歧化反应与归中反应电子转移单向计数与配平",
        },
    ),
    "h_chem.u01.t10.s3": (
        "chem_redox_stepper_v1",
        {
            "equation": "3Fe + 2O2 = Fe3O4",
            "bridge": "single",
            "medium": "neutral",
            "title_zh": "电子守恒法快速求解多步连续氧化还原定量计算",
        },
    ),
    "h_chem.u01.t10.s4": (
        "chem_redox_stepper_v1",
        {
            "equation": "2MnO4- + 5H2O2 + 6H+ = 2Mn2+ + 5O2 + 8H2O",
            "bridge": "double",
            "medium": "acid",
            "title_zh": "陌生情境离子型氧化还原缺项（H⁺/OH⁻/H₂O）配平",
        },
    ),
    "h_chem.u02.t01.s2": (
        "chem_redox_stepper_v1",
        {
            "equation": "2Na + 2H2O = 2NaOH + H2",
            "bridge": "single",
            "medium": "base",
            "title_zh": "钠与水“浮熔游响红”现象本质及离子方程式",
        },
    ),
    "h_chem.u02.t01.s3": (
        "chem_redox_stepper_v1",
        {
            "equation": "2Na + CuSO4 + 2H2O = Cu(OH)2 + Na2SO4 + H2",
            "bridge": "double",
            "medium": "base",
            "title_zh": "钠与盐溶液（如 CuSO₄/FeCl₃）先水后盐反应规律",
        },
    ),
    "h_chem.u02.t02.s1": (
        "chem_redox_stepper_v1",
        {
            "equation": "2Na + O2 = Na2O2",
            "bridge": "double",
            "medium": "neutral",
            "title_zh": "Na₂O 与 Na₂O₂ 组成、颜色及氧元素价态对比",
        },
    ),
    "h_chem.u02.t02.s2": (
        "chem_redox_stepper_v1",
        {
            "equation": "2Na2O2 + 2H2O = 4NaOH + O2",
            "bridge": "disprop",
            "medium": "base",
            "title_zh": "Na₂O₂ 与 H₂O/CO₂ 自身歧化方程式与电子转移计量",
        },
    ),
    "h_chem.u02.t02.s3": (
        "chem_redox_stepper_v1",
        {
            "equation": "2Na2O2 + 2CO2 = 2Na2CO3 + O2",
            "bridge": "disprop",
            "medium": "neutral",
            "title_zh": "Na₂O₂ 与 CO₂/H₂O 反应先后顺序及气体体积减半规律",
        },
    ),
    "h_chem.u02.t02.s4": (
        "chem_redox_stepper_v1",
        {
            "equation": "Na2O2 + CO = Na2CO3",
            "bridge": "double",
            "medium": "neutral",
            "title_zh": "H₂/CO 燃烧后通入足量 Na₂O₂ 固体增重守恒模型",
        },
    ),
    "h_chem.u02.t04.s1": (
        "chem_redox_stepper_v1",
        {
            "equation": "2Fe + 3Cl2 = 2FeCl3",
            "bridge": "double",
            "medium": "neutral",
            "title_zh": "氯气物理性质及与变价金属（Fe/Cu）、H₂ 燃烧产物特征",
        },
    ),
    "h_chem.u02.t04.s2": (
        "chem_redox_stepper_v1",
        {
            "equation": "Cl2 + H2O = HCl + HClO",
            "bridge": "disprop",
            "medium": "acid",
            "title_zh": "氯气与水反应、新制与久置氯水微粒差异及 HClO 漂白机理",
        },
    ),
    "h_chem.u02.t04.s3": (
        "chem_redox_stepper_v1",
        {
            "equation": "Cl2 + 2NaOH = NaCl + NaClO + H2O",
            "bridge": "disprop",
            "medium": "base",
            "title_zh": "84 消毒液（NaClO）与漂白粉制备、漂白及失效方程式",
        },
    ),
    "h_chem.u02.t04.s4": (
        "chem_redox_stepper_v1",
        {
            "equation": "NaClO + 2HCl = NaCl + Cl2 + H2O",
            "bridge": "disprop",
            "medium": "acid",
            "title_zh": "新型含氯消毒剂（ClO₂）氧化效率换算与混用洁厕灵安全分析",
        },
    ),
    "h_chem.u02.t05.s1": (
        "chem_redox_stepper_v1",
        {
            "equation": "MnO2 + 4HCl = MnCl2 + Cl2 + 2H2O",
            "bridge": "double",
            "medium": "acid",
            "title_zh": "MnO₂/KMnO₄ 与浓盐酸制 Cl₂ 原理及浓稀盐酸反应限度",
        },
    ),
    "h_chem.u04.t01.s1": (
        "chem_redox_stepper_v1",
        {
            "equation": "2Cu + S = Cu2S",
            "bridge": "double",
            "medium": "neutral",
            "title_zh": "硫单质弱氧化性（FeS/Cu₂S）与 SO₂ 酸性氧化物性质",
        },
    ),
    "h_chem.u04.t01.s2": (
        "chem_redox_stepper_v1",
        {
            "equation": "SO2 + Br2 + 2H2O = H2SO4 + 2HBr",
            "bridge": "double",
            "medium": "acid",
            "title_zh": "SO₂ 可逆漂白性（品红）vs 还原性（溴水/KMnO₄/Fe³⁺）辨析",
        },
    ),
    "h_chem.u04.t02.s2": (
        "chem_redox_stepper_v1",
        {
            "equation": "Cu + 2H2SO4 = CuSO4 + SO2 + 2H2O",
            "bridge": "double",
            "medium": "acid",
            "title_zh": "必修必做实验 #3：-2/0/+4/+6 价含硫物质氧化还原转化及 Cu/C+ 浓 H₂SO₄",
        },
    ),
    "h_chem.u04.t03.s1": (
        "chem_redox_stepper_v1",
        {
            "equation": "N2 + 3H2 = 2NH3",
            "bridge": "double",
            "medium": "neutral",
            "title_zh": "氮的固定（自然/人工/生物）与 N₂/NO/NO₂ 性质及收集方式",
        },
    ),
    "h_chem.u04.t03.s2": (
        "chem_redox_stepper_v1",
        {
            "equation": "4NO2 + O2 + 2H2O = 4HNO3",
            "bridge": "double",
            "medium": "acid",
            "title_zh": "NO₂ 溶于水及 NO/NO₂/O₂ 混合吸收方程式与 4:3/4:1 计量比",
        },
    ),
    "h_chem.u04.t03.s3": (
        "chem_redox_stepper_v1",
        {
            "equation": "NO + NO2 + 2NaOH = 2NaNO2 + H2O",
            "bridge": "disprop",
            "medium": "base",
            "title_zh": "氮氧化物溶于水剩余气体推算与碱液吸收（NO+NO₂+2NaOH）尾气处理",
        },
    ),
    "h_chem.u04.t06.s1": (
        "chem_redox_stepper_v1",
        {
            "equation": "SiO2 + 2C = Si + 2CO",
            "bridge": "single",
            "medium": "neutral",
            "title_zh": "硅单质半导体特性、粗硅制备（SiO₂+2C→Si+2CO）与提纯",
        },
    ),
}

# Explicit overrides for complex default_params.title_zh / subtitle_zh (B-1 / B-4)
_DP_TITLE_OVERRIDES: dict[str, str] = {
    "h_chem.u08.t07.s4": "串联多池等电子守恒关系式（4e⁻ ~ 2H₂ ~ 2Cu ~ 4Ag）与库仑效率计算",
    "j_math.u10.t08.s1": "极差与方差定义公式 s² = (1/n)∑(xᵢ - x̄)² 及其物理意义",
    "j_math.u10.t08.s3": "数据线性变换 axᵢ+b 后均值与方差 a²s² 规律及体质分析",
    "j_math.u10.t09.s1": "下四分位数 Q₁、中位数 Q₂、上四分位数 Q₃ 与四分位距概念",
    "u_calc.u06.t09.s2": "消费者剩余 CS = ∫(0→Q₀) pd(Q)dQ - p₀Q₀ 与生产者剩余 PS 计算",
    "u_calc.u10.t10.s4": "立体对坐标轴的转动惯量（Iz = ∭(x²+y²)dV）与三维引力分量",
    "u_linalg.u02.t11.s3": "分块上三角阵 [[A, C], [O, B]]⁻¹ = [[A⁻¹, -A⁻¹CB⁻¹], [O, B⁻¹]] 推导",
    "u_linalg.u02.t12.s1": "按列分块 AB=(Aβ₁, …, Aβₙ) 与按行分块视角",
    "u_linalg.u03.t08.s3": "已知 r(A)=r₀ 反求矩阵中未知参数（子式全为零联立）",
    "u_linalg.u03.t09.s2": "构造可逆阵 P,Q 化 A 为等价标准形 diag(Eᵣ, O)",
    "u_linalg.u03.t09.s3": "满秩分解 A(m×n) = F(m×r)G(r×n)（RREF 取主元列×非零行）",
    "u_linalg.u03.t10.s4": "分块上三角阵秩 r([[A, C], [O, B]]) ≥ r(A)+r(B) 边界反例辨析",
    "u_linalg.u04.t12.s2": "抽象向量组 (α₁+α₂, α₂+α₃, α₃+α₁) 借系数矩阵行列式判无关",
    "u_linalg.u05.t08.s3": "检验不同特解 η₁*, η₂* 写的通解描述同一仿射解集",
    "u_linalg.u05.t09.s1": "两特解之差 η₁-η₂ 属齐次解；线性组合为非齐次解 ∑cᵢ=1",
    "u_linalg.u10.t01.s3": "子空间交 W₁∩W₂ 必为子空间 vs 并 W₁∪W₂ 一般非子空间及维数公式",
}

_SUB_DIGITS = str.maketrans("0123456789", "₀₁₂₃₄₅₆₇₈₉")
_SUP_DIGITS = str.maketrans("0123456789+-", "⁰¹²³⁴⁵⁶⁷⁸⁹⁺⁻")


def _clean_dp_meta_str(val: str) -> str:
    """Clean bare _/^/,,/** inside kit_v2 default_params title_zh/subtitle_zh (zero $, ^, <, >)."""
    s = val.replace("**", "")
    s = re.sub(r",,+", ", …, ", s)
    # Chemical ion charges & subscripts
    s = s.replace("SO_42-", "SO₄²⁻").replace("CO_32-", "CO₃²⁻").replace("HCO_3-", "HCO₃⁻")
    s = s.replace("NH_4+", "NH₄⁺").replace("H_2O", "H₂O").replace("H_2SO_4", "H₂SO₄")
    s = s.replace("Cu(OH)_2", "Cu(OH)₂").replace("Ca(OH)_2", "Ca(OH)₂").replace("Fe(OH)_3", "Fe(OH)₃")
    s = s.replace("Fe3+", "Fe³⁺").replace("Fe2+", "Fe²⁺").replace("Cu2+", "Cu²⁺")
    s = s.replace("O2-", "O²⁻").replace("H+", "H⁺").replace("OH-", "OH⁻")
    # General _{...} or _digits
    s = re.sub(r"_([0-9]+)", lambda m: m.group(1).translate(_SUB_DIGITS), s)
    # Single-letter subscripts commonly seen in bio/chem/linalg/math
    for ch, sub in (("i", "ᵢ"), ("n", "ₙ"), ("m", "ₘ"), ("r", "ᵣ")):
        s = re.sub(rf"(?<=[A-Za-z0-9\)])_{ch}\b", sub, s)
    # Residual underscores in chemical formulas / symbols
    s = s.replace("m_H₂", "m(H₂)").replace("A_r", "Aᵣ").replace("S_i", "Sᵢ")
    s = re.sub(r"(?<=[A-Za-z])_(?=[A-Za-z0-9])", "", s)
    # Clean any stray ^
    s = re.sub(r"\^([0-9+-]+)", lambda m: m.group(1).translate(_SUP_DIGITS), s)
    s = s.replace("^", "")
    return s


# ---------------------------------------------------------------------------
# A-1: KaTeX exact rescues across banks/**/*.json
# ---------------------------------------------------------------------------

def _fix_a1_string(s: str, kid: str) -> str:
    if not s:
        return s
    # Specific KC surgical fixes
    if kid == "h_bio.u02.t08.s2":
        s = s.replace(r'\text{H}_2\<span class="error">\text{O}_2', r'\text{H}_2\text{O}_2')
    elif kid == "h_bio.u06.t06.s1":
        s = s.replace(r'\text{X^AX^a}', r'\mathrm{X^AX^a}')
        s = s.replace(r'\text{X^AX^A}', r'\mathrm{X^AX^A}')
        s = s.replace(r'\text{X^aX^a}', r'\mathrm{X^aX^a}')
    elif kid == "h_bio.u07.t02.s2":
        s = s.replace(r"$5'\-CUAGCAU-3'$", r"$5'\text{-CUAGCAU-}3'$")
    elif kid == "h_chem.u05.t05.s4":
        s = s.replace(r"$n(\text{Cl}_2) = 3n(かんかく})$", r"$n(\text{Cl}_2) = 3n(\text{烷烃})$")
    elif kid == "h_chem.u07.t03.s2":
        s = s.replace(r"\text{p_H}=7", r"\mathrm{pH}=7")
    elif kid == "h_chem.u07.t10.s2":
        s = s.replace(
            r"$s(\text{AgCl}) = {w1}\text{ mol/L}$，$s(\text{用纯固体或纯液体写入 K/Q 表达式)$",
            r"$s(\text{AgCl}) = {w1}\text{ mol/L}$，$s(\text{Ag}_2\text{CrO}_4)$ 误把纯固体写入 $K/Q$ 表达式",
        )
    elif kid == "h_chem.u08.t03.s1":
        s = s.replace(r"$\O_2$", r"$\text{O}_2$")
    elif kid == "h_chem.u08.t06.s3":
        s = s.replace(r"$\sO_2$", r"$\text{SO}_2$")
    elif kid == "h_chem.u11.t07.s1":
        s = s.replace(r"$^{1[}8}\text{O}$", r"$^{18}\text{O}$")
    elif kid == "h_chem.u12.t04.s1":
        s = s.replace(r"\text{NH}_4^_", r"\text{NH}_4^+")
    elif kid == "h_math.u12.t07.s3":
        s = s.replace(r"$a_'1$", r"$a'_1$")
    elif kid == "h_phys.u01.t04.s3":
        s = s.replace(r"$\x = {x}\text{ m}$", r"$x = {x}\text{ m}$")
    elif kid == "h_phys.u03.t09.s4":
        s = s.replace(r"\sin\-\theta", r"\sin\theta")
    elif kid == "h_phys.u11.t06.s1":
        s = s.replace(r"$\U$", r"$U$")
    elif kid == "j_chem.u03.t05.s2":
        s = s.replace("$H_2^$+", r"$\text{H}_2^+$").replace("$H_2^$", r"$\text{H}_2^+$")
    elif kid == "j_chem.u03.t08.s1":
        s = re.sub(r"時には、[\s\S]*?最善を尽くします。", "", s)
    elif kid == "j_phys.u01.t03.s3":
        s = s.replace(r"v_m_s \times t_min", r"v_{\mathrm{m/s}} \times t_{\min}")
    elif kid == "j_phys.u11.t08.s3":
        s = s.replace(r"\neqI_2", r"\neq I_2")
    elif kid == "u_calc.u01.t11.s1":
        if "f(x) = \\begin{cases} x^2" in s and s.count("$") != 2:
            s = r"$f(x) = \begin{cases} x^2, & x < 0 \\ 1, & x \geq 0 \end{cases}$"
        elif "f(x) = \\begin{cases} e^{1/x}" in s and s.count("$") != 2:
            s = r"$f(x) = \begin{cases} e^{1/x}, & x < 0 \\ 0, & x \geq 0 \end{cases}$"
    elif kid == "u_linalg.u02.t12.s3":
        s = s.replace(r"O&A_m\B_n&O", r"O&A_m\\B_n&O")
    elif kid == "u_linalg.u06.t04.s2":
        s = s.replace(r"$\beta_$", r"$\beta_1$")
    elif kid == "u_prob.u02.t07.s3":
        s = s.replace(r"\int f(x) \, dx = _", r"\int f(x) \, dx = 1")
    elif kid == "u_prob.u03.t07.s4":
        s = s.replace(r"$f_Y(a)_$", r"$f_Y(a)$")
    elif kid == "u_prob.u04.t04.s3":
        s = s.replace(r"+\ininfty", r"+\infty")
    elif kid == "u_prob.u05.t11.s2":
        s = s.replace(r"$\vare$", r"$\varepsilon$")
    elif kid == "u_prob.u06.t02.s2":
        s = s.replace(r"< \1$", r"< \infty$")
    elif kid == "u_prob.u06.t03.s1":
        s = s.replace(r"\sigma^_2", r"\sigma^2")
    elif kid == "u_prob.u08.t02.s1":
        s = s.replace(r"$\hat$、", r"$\hat{p}$、")
    elif kid == "h_bio.u07.t06.s1":
        s = s.replace(r"$3'\C{AA-5'}$", r"$3'\text{-ACG-5'}$")
    elif kid == "u_calc.u12.t08.s1":
        s = s.replace(r"a_n {p}^n", r"a_n ({p})^n")
    elif kid == "u_linalg.u02.t11.s2":
        if "a22 & -a21" in s and "b22 & -b21" in s:
            s = r"$\begin{pmatrix} \begin{pmatrix} a_{22} & -a_{21} \\ -a_{12} & a_{11} \end{pmatrix} & O \\ O & \begin{pmatrix} b_{22} & -b_{21} \\ -b_{12} & b_{11} \end{pmatrix} \end{pmatrix}$"
    elif kid == "u_linalg.u06.t09.s3":
        s = s.replace(
            "闭式解 (A^TA)^(-1)A^Tb 存在且唯一当且仅当 A 列满秩（r(A)=n）；不满秩须直接解 A^TAx=A^Tb。",
            "闭式解 $(A^TA)^{-1}A^Tb$ 存在且唯一当且仅当 $A$ 列满秩（$r(A)=n$）；不满秩须直接解 $A^TAx=A^Tb$。",
        )
    elif kid == "u_linalg.u08.t01.s1":
        s = s.replace(
            "转置 A^T 把原矩阵第 i 行原封不动写成第 i 列：(A^T)_ij = a_ji。",
            "转置 $A^T$ 把原矩阵第 $i$ 行原封不动写成第 $i$ 列：$(A^T)_{ij} = a_{ji}$。",
        )
    elif kid == "u_prob.u09.t05.s2":
        if s == "$1._$":
            s = "$1.96$"
    elif kid == "j_math.u14.t01.s1":
        s = s.replace(r"\cos _45^\circ", r"\cos 45^\circ")
    elif kid == "u_prob.u06.t01.s1":
        s = s.replace(r"\sigma^-2", r"\sigma^{-2}")

    # Global A-1 rules inside banks (safe across all 10 subjects)
    # 1. Unbraced _\max / _\min -> _{\max} / _{\min}
    s = re.sub(r"_\\(max|min)\b", r"_{\\\1}", s)
    # 2. \text{...·...} and \text{...\cdot...} unit patterns
    s = s.replace(r"\text{ mol/(L·s)}", r"\,\mathrm{mol/(L\cdot s)}")
    s = s.replace(r"\text{mol/(L·s)}", r"\mathrm{mol/(L\cdot s)}")
    s = s.replace(r"\text{ J/(mol·K)}", r"\,\mathrm{J/(mol\cdot K)}")
    s = s.replace(r"\text{J/(mol·K)}", r"\mathrm{J/(mol\cdot K)}")
    s = s.replace(r"\text{ kg·m/s}", r"\,\mathrm{kg\cdot m/s}")
    s = s.replace(r"\text{kg·m/s}", r"\mathrm{kg\cdot m/s}")
    s = s.replace(r"\text{ J/(g\cdot^\circ C)}", r"\,\mathrm{J}/(\mathrm{g}\cdot{}^\circ\mathrm{C})")
    s = s.replace(r"\text{J/(g\cdot^\circ C)}", r"\mathrm{J}/(\mathrm{g}\cdot{}^\circ\mathrm{C})")
    s = s.replace(r"\text{ J/(kg·°C)}", r"\,\mathrm{J}/(\mathrm{kg}\cdot{}^\circ\mathrm{C})")
    s = s.replace(r"\text{J/(kg·°C)}", r"\mathrm{J}/(\mathrm{kg}\cdot{}^\circ\mathrm{C})")
    s = s.replace(r"\text{ J/(kg·}^\circ\text{C)}", r"\,\mathrm{J}/(\mathrm{kg}\cdot{}^\circ\mathrm{C})")
    s = s.replace(r"\text{J/(kg·}^\circ\text{C)}", r"\mathrm{J}/(\mathrm{kg}\cdot{}^\circ\mathrm{C})")
    s = s.replace(r"\text{ J/(g·}^\circ\text{C)}", r"\,\mathrm{J}/(\mathrm{g}\cdot{}^\circ\mathrm{C})")
    s = s.replace(r"\text{J/(g·}^\circ\text{C)}", r"\mathrm{J}/(\mathrm{g}\cdot{}^\circ\mathrm{C})")
    # Also normalize any previously-emitted \mathrm{J/(...)} with nested {}^\circ so _RAW_PLACEHOLDER_RE never trips
    s = s.replace(r"\mathrm{J/(kg\cdot{}^\circ C)}", r"\mathrm{J}/(\mathrm{kg}\cdot{}^\circ\mathrm{C})")
    s = s.replace(r"\mathrm{J/(g\cdot{}^\circ C)}", r"\mathrm{J}/(\mathrm{g}\cdot{}^\circ\mathrm{C})")
    # 3. \text{ \Omega} / \text{\Omega} / \text{k\Omega}
    s = s.replace(r"\text{ \Omega}", r"\,\Omega")
    s = s.replace(r"\text{\Omega}", r"\Omega")
    s = s.replace(r"\text{ k\Omega}", r"\,\mathrm{k}\Omega")
    s = s.replace(r"\text{k\Omega}", r"\mathrm{k}\Omega")
    s = s.replace(r"\mathrm{\Var}", r"\mathrm{Var}")
    return s


# ---------------------------------------------------------------------------
# B-2: Wrong-as-Right, 6 Broken Stems, Truncated Options, Boilerplate Purge
# ---------------------------------------------------------------------------

_WRONG_AS_RIGHT_REWRITES: dict[tuple[str, int], dict[str, str]] = {
    ("h_math.u10.t08.s1", 0): {
        "A": "优先验证圆的一般方程合法性，确保 $D^2+E^2-4F>0$ 且 $G^2+H^2-4I>0$",
        "why_zh": "只有满足 $D^2+E^2-4F>0$ 时二元二次方程才表示实圆，据此才能正确计算圆心距与半径。",
    },
    ("h_math.u11.t01.s1", 0): {
        "A": "优先比较 $2a$ 与 $\\lvert F_1F_2\\rvert$ 的大小区分椭圆、线段与空轨迹，并由分母大小确定焦点轴",
        "why_zh": "依据椭圆第一定义，必须先满足 $2a>\\lvert F_1F_2\\rvert$ 轨迹才为椭圆；$2a=\\lvert F_1F_2\\rvert$ 时为线段，$2a<\\lvert F_1F_2\\rvert$ 时轨迹为空。",
    },
    ("h_math.u13.t01.s1", 0): {
        "A": "优先明确定义域，核对增量系数比 $\\frac{a-b}{c}$ 与导数极限定义的标准形式",
        "why_zh": "导数极限定义要求分子增量与分母增量严格对应，化简后系数比 $\\frac{a-b}{c}$ 决定最终导数倍数。",
    },
    ("h_math.u13.t09.s3", 0): {
        "A": "先求端点处 $f(x_0)=0$ 与导数 $f'(x_0)\\ge 0$ 探出必要范围，再结合定义域补证充分性",
        "why_zh": "端点效应必须兼顾必要性探路与充分性补证，防止出现定义域边界外异号或漏解。",
    },
    ("u_linalg.u03.t11.s1", 0): {
        "A": "牢记矩阵乘法不满足交换律且存在零因子 $AB=O$，严格依据 Sylvester 秩不等式推导",
        "why_zh": "矩阵乘法无消去律，应用 $r(AB)\\ge r(A)+r(B)-n$ 与分块列空间关系是推导秩不等式的根本依据。",
    },
    ("h_bio.u02.t01.s1", 0): {
        "prompt_zh": "在分析细胞膜结构与功能时，首先必须明确的核心原则是什么？",
        "action_zh": "严格区分磷脂双分子层的流动性（结构特点）与细胞膜的选择透过性（功能特性），并明确糖被外侧定位及膜蛋白功能。",
        "why_zh": "结构决定功能：流动性是选择透过性的结构基础，糖蛋白位于细胞膜外侧参与识别，膜蛋白种类与数量决定膜功能复杂程度。",
        "A": "严格区分结构特点流动性与功能特性选择透过性，明确糖被外侧定位与膜蛋白功能",
    },
    ("h_math.u08.t10.s3", 1): {
        "action_zh": "确认样本数据同源独立且分组口径一致，综合比较达标率与稳定性指标（方差或标准差）。",
        "why_zh": "只有样本分组口径一致，并同时比较集中趋势与离散程度，才能科学评估两套工艺方案。",
        "A": "确认样本分组口径一致，并综合比较两套方案的达标率与稳定性指标",
    },
}


def _short_clean_name(name_zh: str) -> str:
    """Return a clean, balanced, complete Chinese topic phrase from name_zh without mid-clause truncation."""
    s = name_zh.strip()
    if not s:
        return s
    # Ensure balanced $ and parentheses if we ever take main clause, or return full s if clean
    return s


def _fix_truncated_option(opt_text: str, full_name_zh: str) -> str:
    """Fix truncated 「name_zh[:42]」 or stray ( in step options while keeping uniqueness."""
    s = opt_text
    # Fix stray unclosed Chinese open paren outside math in h_phys.u07.t04.s2.steps[1].C
    if "若 $R_x$ （与 $R_V$ 比较接近" in s:
        s = s.replace("若 $R_x$ （与 $R_V$ 比较接近", "若 $R_x$ 与 $R_V$ 比较接近")
        return s

    m = re.search(r"「([^」]+)」", s)
    if not m or not full_name_zh:
        return s
    q = m.group(1)
    # Check if q is a truncated prefix of full_name_zh or has unbalanced $ / （ / (
    q_math_stripped = re.sub(r"\$[^$]*\$", "", q)
    q_unbal = (
        (len(re.findall(r"(?<!\\)\$", q)) % 2 != 0)
        or (q.count("（") != q.count("）"))
        or (q_math_stripped.count("(") != q_math_stripped.count(")"))
    )
    # Also check specific known truncations where q isn't exact prefix (e.g. had extra $ or stripped spaces)
    q_norm = re.sub(r"\s+", "", q)
    name_norm = re.sub(r"\s+", "", full_name_zh)
    is_trunc_prefix = (
        len(q) >= 12
        and (
            (full_name_zh.startswith(q) and len(q) < len(full_name_zh))
            or (name_norm.startswith(q_norm) and len(q_norm) < len(name_norm))
        )
    )
    # Check if q ends cleanly (full clause) vs truncated mid-phrase / unbalanced
    ends_incomplete = (
        q_unbal
        or q.endswith(
            (
                "及", "与", "或", "的", "为", "于", "中", "后", "前", "是", "在", "、",
                "（", "(", "，", ",", "定", "误", "双", "必", "符", "对", "分", "单",
                "公", "下", "直", "矩", "辨", "实", "决", "动", "速", "度", "线", "接",
                "化", "集", "理", "图", "数", "欧", "大", "正", "负", "求", "与", "等",
                "联", "传", "感", "压", "强", "温", "属", "多", "少", "用", "法", "式",
            )
        )
        or (len(q) in (18, 19, 20, 21, 22, 42) and is_trunc_prefix)
    )
    # Also check known explicit broken quotes from audit
    explicit_broken = (
        "LLN与 CLT" in q
        or "X_{}/\\theta" in q
        or "E. coli" in q and q.endswith("连接")
        or "轻绳/内轨vs 轻杆/管（" in q
        or "纯电阻与非纯电阻电路" in q and q.endswith("欧")
        or "磁感线闭合特征" in q and q.endswith("$I,L$")
        or "明显衍射条件" in q and "（" in q and "）" not in q
        or "红磷燃烧测定空气中氧气含量的压强" in q
        or "石墨在一定条件下转化为金刚石属于" in q
        or "过双曲线上任一点向两轴作垂线得矩" in q
        or "严禁“受到惯性/惯性作用”病句辨" in q
        or "上下叠放两木块一起匀速直线运动时" in q
        or "二阶泰勒公式在端点或中点展开证明高阶导数" == q
        or "偏导连续" in q and q.endswith("偏导")
        or "含参子集关系" in q and q.endswith("与")
        or "具体函数定义域" in q
        or "p\\%" in q and "大" in q and "）" not in q
        or "空间平行与垂直" in q and "）" not in q
        or "点差法" in q and q.endswith("双")
        or "结合 $a_1, q$" in q and q.endswith("误")
        or "正态分布+二项分布" in q and q.endswith("对")
        or "指数爆炸" in q and q.endswith("定")
        or "多面体内切球" in q and q.endswith("正")
        or "焦点三角形" in q and q.endswith("联")
        or "数学归纳法多米诺原理" in q and q.endswith(" ")
        or "含参导数分类讨论" in q and q.endswith("符")
        or "无穷限反常积分" in q and q.endswith("独立")
        or "洛伦兹力" in q and q.endswith("负电荷")
        or "法拉第定律" in q and q.endswith("多匝必")
        or "常见敏感元件" in q and q.endswith("金属")
        or "玻意耳/查理" in q and q.endswith("$T$")
        or "单杆仅凭初速" in q and q.endswith("求")
        or "【实验#7】" in q and q.endswith("三组实")
        or "平均功率" in q and q.endswith("重物下")
        or "中间时刻速度" in q and q.endswith("中间位置速度")
    )
    if q_unbal or explicit_broken or (is_trunc_prefix and ends_incomplete):
        clean_full = _short_clean_name(full_name_zh)
        s = s.replace(f"「{q}」", f"「{clean_full}」", 1)
    return s


def _purge_boilerplate_in_text(txt: str, kid: str, pvals: Any = None) -> str:
    """Remove 样本观测基数 / 样本观测对象 / 特征对象为 / 涉及物质 / 围绕核心考点 / 在「{sc}」情境中."""
    if not txt:
        return txt

    # 1. Unwrap unseen_transfer.stem_zh `围绕核心考点「...」，考察如下变换条件情境：... 请据此识别...`
    m_ut = re.match(
        r"^围绕核心考点「[^」]+」，考察如下变换条件情境：([\s\S]*?)(?:\s*请据此识别关键限制条件、排除常见偏差并写出正确解答。)?$",
        txt.strip(),
    )
    if m_ut:
        txt = m_ut.group(1).strip()

    # 2. Remove boilerplate phrases cleanly (preserving {p} when numeric or meaningful, removing garbage {p})
    # Handle specific structured phrases first
    txt = re.sub(r"\s*[（(]样本观测基数\s*\$?N\s*=\s*\{N\}\$?[）)]", r"（实验样本量为 $N={N}$）", txt)
    txt = re.sub(r"\s*[（(]样本观测基数\s*\$?N\s*=\s*\{n\}\$?[）)]", r"（实验样本量为 $N={n}$）", txt)
    txt = re.sub(r"\s*[（(]样本观测基数\s*\$?N\s*=\s*\{p\}\$?[）)]", r"（实验样本量为 $N={p}$）", txt)
    txt = re.sub(r"\s*[（(]样本观测基数\s*\$N\s*=\s*[^$)]+\$[）)]", "", txt)
    txt = re.sub(r"\s*[（(]样本观测基数\s*[^（）()]*\{p\}[^（）()]*[）)]", lambda m: "（样本量 $N={p}$）" if _is_numeric_pvals(pvals) else "", txt)
    txt = re.sub(r"\s*[（(]样本观测基数\s*[^（）()]+[）)]", "", txt)

    # Non-parenthetical 样本观测基数 {p}
    if "样本观测基数" in txt:
        if "{p}" in txt:
            if _is_numeric_pvals(pvals):
                txt = re.sub(r"以\s*\{p\}\s*个样本观测基数", "取实验样本量 $N={p}$", txt)
                txt = re.sub(r"样本观测基数(?:为)?\s*\$?N\s*=\s*\{p\}\$?", "实验样本量 $N={p}$", txt)
                txt = re.sub(r"在样本观测基数\s*\{p\}\s*「\{sc\}」情境中，?", "针对「{sc}」（样本量 $N={p}$），", txt)
                txt = re.sub(r"样本观测基数(?:为)?\s*\{p\}", "实验样本量 {p}", txt)
            elif pvals and any("具体数值/对象" in str(x) for x in pvals):
                txt = re.sub(r"在样本观测基数\s*\{p\}\s*「\{sc\}」情境中，?", "针对「{sc}」情境，", txt)
                txt = re.sub(r"[，,]?\s*(?:其中|以|在)?样本观测基数(?:为)?\s*\{p\}[下的]*", "", txt)
            else:
                txt = re.sub(r"以\s*\{p\}\s*个样本观测基数", "以「{p}」为对象", txt)
                txt = re.sub(r"在样本观测基数\s*\{p\}\s*", "结合「{p}」", txt)
                txt = re.sub(r"(?:其中|以|请结合)?样本观测基数(?:为)?\s*\{p\}", "考察对象为「{p}」", txt)
        else:
            txt = re.sub(r"在样本观测基数\s*[^「（(，,。]+的?", "", txt)
            txt = re.sub(r"[，,]?\s*(?:基于|根据|结合|验证|分析|以|请结合)?\s*样本观测基数(?:\s*\$?N\s*=\s*[^，,。）)]+\$?|\s*为?\s*[^，,。）)]+)?", "", txt)

    # 样本观测对象
    txt = re.sub(r"\s*[（(]样本观测对象(?:为)?[「「]?\s*\{p\}\s*[」」]?[）)]", "（以「{p}」为例）", txt)
    txt = re.sub(r"\s*[（(]样本观测对象(?:为)?[^（）()]+[）)]", "", txt)
    txt = re.sub(r"请基于样本观测对象为「\{p\}」的情境，?", "请以「{p}」为例，", txt)
    txt = re.sub(r"根据样本观测对象「\{p\}」，?", "针对「{p}」，", txt)
    txt = re.sub(r"样本观测对象", "研究对象", txt)

    # 特征对象为
    txt = re.sub(r"\s*[（(]特征对象为\s*\{p\}[）)]", "（以「{p}」为例）", txt)
    txt = re.sub(r"\s*[（(]特征对象为[^（）()]+[）)]", "", txt)
    txt = re.sub(r"特征对象为[「「]?\{p\}[」」]?[。.]?", "以「{p}」为研究对象。", txt)
    txt = re.sub(r"特征对象为", "研究对象为", txt)

    # 涉及物质 (ONLY boilerplate phrasing, NOT "仅涉及物质状态的变化" / "涉及物质性质")
    txt = re.sub(r"\s*[（(]涉及物质[：:]\s*\{p\}[）)]", "（相关物质：{p}）", txt)
    txt = re.sub(r"反应涉及物质为\s*\{p\}[。.]?", "以{p}为例。", txt)
    txt = re.sub(r"反应涉及物质为\s*[^。.\n]+[。.]?", "", txt)
    txt = re.sub(r"涉及物质\s*\{p\}\s*的化学性质与反应", "针对{p}的化学性质与反应", txt)
    txt = re.sub(r"涉及物质\s*([^\s的，,。]+)\s*的化学性质与反应", r"针对\1的化学性质与反应", txt)

    # 在「{sc}」情境中
    if "在「{sc}」情境中" in txt:
        txt = txt.replace("下列在「{sc}」情境中正确的是？", "结合「{sc}」，下列哪一项是正确的？")
        txt = txt.replace("在「{sc}」情境中，", "结合「{sc}」，")
        txt = txt.replace("在「{sc}」情境中", "针对「{sc}」")

    # Clean minor double punctuation / whitespace artifacts from removal
    txt = re.sub(r"在高中生物实验设计中，针对「\{sc\}」的实验设计中，", "在高中生物实验设计中，针对「{sc}」，", txt)
    txt = re.sub(r"\s{2,}", " ", txt).strip()
    txt = txt.replace("，。", "。").replace("。。", "。").replace("（ ", "（").replace(" ）", "）")
    return txt


def _is_numeric_pvals(pvals: Any) -> bool:
    if not isinstance(pvals, list) or not pvals:
        return False
    return all(isinstance(x, (int, float)) or re.fullmatch(r"\d+(?:\.\d+)?", str(x).strip()) for x in pvals)


def _fix_6_broken_stems(sp: dict[str, Any]) -> None:
    kid = sp["sub_kc_id"]
    if kid == "h_bio.u03.t10.s1":
        sp["stem_zh_template"] = "针对植物光合与呼吸曲线分析中的「{sc}」问题，请分步判定核心生理机理与实验规范。"
    elif kid == "u_linalg.u07.t07.s3":
        sp["stem_zh_template"] = "设 $n$ 阶矩阵满足「{sc}」，取具体矩阵 ${p}$，请分步判定矩阵 $A$ 是否可对角化。"
    elif kid == "u_calc.u07.t04.s3":
        # Wrap variant_pool[*].p in $...$ and keep {p} outside $...$ to avoid JS-style ${p} leak check
        vp_u = sp.get("variant_pool")
        if isinstance(vp_u, list):
            for row in vp_u:
                if isinstance(row, dict) and isinstance(row.get("p"), str) and "$" not in row["p"]:
                    row["p"] = f"${row['p'].strip()}$"
        sp["stem_zh_template"] = "针对问题「{sc}」，考虑一阶线性微分方程 $\\frac{dx}{dy} + P(y) x = Q(y)$（其中 {p}），请分步求解或求导。"
        for st in sp.get("steps") or []:
            pr = str(st.get("prompt_zh") or "")
            pr = pr.replace(r"$\frac{dx}{dy} + P(y) x = Q(y)（其中 ${p}$）$", r"$\frac{dx}{dy} + P(y) x = Q(y)$（其中 {p}）")
            pr = pr.replace("（其中 ${p}$）$", "（其中 {p}）").replace("（其中 ${p}$）", "（其中 {p}）")
            pr = re.sub(
                r"\\frac\{dx\}\{dy\} \+ \{p\} x = Q\(y\)",
                r"\\frac{dx}{dy} + P(y) x = Q(y)$（其中 {p}）",
                pr,
            )
            st["prompt_zh"] = pr.replace("$$", "$")
    elif kid == "h_math.u06.t01.s1":
        sp["stem_zh_template"] = "在复数代数形式 $a+bi\\ (a,b\\in\\mathbb{R})$ 的「{sc}」辨析中（对应情形 $k = {p}$），请分步判定正确结论。"
    elif kid == "j_phys.u10.t01.s1":
        sp["stem_zh_template"] = "在电学与静电现象情境「{sc}」（涉及对象：{p}）中，以下哪种描述最准确？"
        ut = sp.get("unseen_transfer")
        if isinstance(ut, dict):
            ut["stem_zh"] = "用丝绸摩擦过的玻璃棒靠近不带电的验电器金属球（不接触）时，金属箔片会发生什么现象？"
            ut["action_zh"] = "验电器金属球感应带负电，金属箔片感应带正电，因同种电荷相互排斥而张开。"
            ut["why_zh"] = "静电感应使电荷在验电器内部重新分布（电子转移而非创造电荷），金属箔片带同种电荷相互排斥。"
            ut["final_options"] = [
                {
                    "key": "A",
                    "text": "金属箔片因感应带同种电荷相互排斥而张开",
                    "is_correct": "true",
                },
                {
                    "key": "B",
                    "text": "摩擦或感应凭空创造了新电荷，使原子核质子转移到箔片",
                    "misconception_code": "jp_charge_create_proton_move",
                },
                {
                    "key": "C",
                    "text": "验电器金属箔片不发生偏转，只有直接接触且电流流过才会张开",
                    "misconception_code": "jp_charge_attract_current_err",
                },
            ]
            for st in ut.get("steps") or []:
                if st.get("step_id") == "s1":
                    st["action_zh"] = ut["action_zh"]
                    st["why_zh"] = ut["why_zh"]
                    st["options"] = {
                        "A": "静电感应使验电器内部自由电子发生转移，金属箔片带同种电荷。",
                        "B": "忽视原子核质子被牢牢束缚，把摩擦或感应起电理解成凭空造出了新电荷",
                        "C": "认为金属中自由电子移动方向与规定电流方向一致，且未接触不会带电",
                    }
                    for h in st.get("hints") or []:
                        if h.get("level") == 3:
                            h["prompt_zh"] = f"核心原理：{ut['why_zh']}"
                elif st.get("step_id") == "s2":
                    st["action_zh"] = ut["action_zh"]
                    st["why_zh"] = ut["why_zh"]
                    st["options"] = {
                        "A": "金属箔片因感应带同种电荷相互排斥而张开",
                        "B": "摩擦或感应凭空创造了新电荷，使原子核质子转移到箔片",
                        "C": "验电器金属箔片不发生偏转，只有直接接触且电流流过才会张开",
                    }
                    for h in st.get("hints") or []:
                        if h.get("level") == 3:
                            h["prompt_zh"] = "正确结论：金属箔片因感应带同种电荷相互排斥而张开"
    elif kid == "j_math.u14.t01.s1":
        sp["stem_zh_template"] = "已知直角三角形中 $\\angle A = {A}^\\circ$、对边 $BC = {B}$，结合参照情形「{sc}」，请分步确定 $\\sin A$ 与 $\\cos A$ 的比值。"


# ---------------------------------------------------------------------------
# B-5: Naked Math Delimiters (u_linalg/u_calc matrices, u_prob.u06.t01.s1, h_math)
# ---------------------------------------------------------------------------

_MATRIX_SPAN_RE = re.compile(
    r"(?:(?:[A-Za-z0-9_'\^*]+\s*=\s*|\\frac\{[^{}]*\}\{[^{}]*\}\s*)*"
    r"\\begin\{(?:pmatrix|bmatrix|vmatrix)\}[\s\S]*?\\end\{(?:pmatrix|bmatrix|vmatrix)\}"
    r"(?:\s*(?:\^{-1}|/[A-Za-z0-9_{}()+\-*]+))*)"
)


def _wrap_bare_matrices_inline(txt: str) -> str:
    """Wrap any bare \\begin{pmatrix/bmatrix/vmatrix} outside $...$ into inline $...$."""
    if not txt or not re.search(r"\\begin\{(?:pmatrix|bmatrix|vmatrix)\}", txt):
        return txt
    # Replace backticked matrix expressions like `\begin{pmatrix}...\end{pmatrix}` first
    txt = re.sub(
        r"`(\\(?:begin\{(?:pmatrix|bmatrix|vmatrix)\}[\s\S]*?\\end\{(?:pmatrix|bmatrix|vmatrix)\}))`",
        r"$\1$",
        txt,
    )
    # Split by existing $...$ spans so we only touch prose segments
    parts = re.split(r"(\$[^$]*\$)", txt)
    out: list[str] = []
    for idx, part in enumerate(parts):
        if idx % 2 == 1:
            out.append(part)
            continue
        if re.search(r"\\begin\{(?:pmatrix|bmatrix|vmatrix)\}", part):
            # Also handle A = {p} or bare {p} if already expanded, or direct matrix spans
            part = _MATRIX_SPAN_RE.sub(lambda m: f"${m.group(0).strip()}$", part)
        out.append(part)
    res = "".join(out)
    # Collapse accidental $$ if wrapped adjacent to existing $
    res = res.replace("$$", "$")
    return res


def _wrap_hmath_inline_exprs(txt: str) -> str:
    """Wrap bare √ / ^2 / algebraic expressions in h_math display options & hints."""
    if not txt:
        return txt
    # Preserve backticked code if intentionally code? No, in h_math.u02.t02.s3 `x^2 + {vd}` -> `$x^2 + {vd}$`
    if txt.startswith("填 `x^2 + {vd}`"):
        return "填 `$x^2 + {vd}$`。" if False else "填 $x^2 + {vd}$。"

    # Explicit known h_math bare strings (cleanest & preserves exact mathematical meaning)
    replacements = {
        "t ∈ [-√2, √2] 且 sinx·cosx = (t^2 - 1)/2": r"$t \in [-\sqrt{2}, \sqrt{2}]$ 且 $\sin x \cdot \cos x = \frac{t^2 - 1}{2}$",
        "t ∈ [-2, 2] 且 sinx·cosx = (t^2 - 1)/2": r"$t \in [-2, 2]$ 且 $\sin x \cdot \cos x = \frac{t^2 - 1}{2}$",
        "t ∈ [-√2, √2] 且 sinx·cosx = t^2 - 1": r"$t \in [-\sqrt{2}, \sqrt{2}]$ 且 $\sin x \cdot \cos x = t^2 - 1$",
        "t ∈ [-2, 2]": r"$t \in [-2, 2]$",
        "sinx·cosx = t^2/2": r"$\sin x \cdot \cos x = \frac{t^2}{2}$",
        "是 √2": r"是 $\sqrt{2}$",
        "√2": r"$\sqrt{2}$",
        "2√2": r"$2\sqrt{2}$",
        "√2/4": r"$\sqrt{2}/4$",
        "√2/2": r"$\sqrt{2}/2$",
        "记住系数 1, 1 对应幅值 √2。": r"记住系数 $1, 1$ 对应幅值 $\sqrt{2}$。",
        "选「t ∈ [-√2, √2] 且 sinx·cosx = (t^2 - 1)/2」。": r"选「$t \in [-\sqrt{2}, \sqrt{2}]$ 且 $\sin x \cdot \cos x = \frac{t^2 - 1}{2}$」。",
        "倒数化简 4 / √2。": r"倒数化简 $4 / \sqrt{2}$。",
        "4 / √2 等于？": r"$4 / \sqrt{2}$ 等于？",
        "选「2√2」。": r"选「$2\sqrt{2}$」。",
        "3 与 √5 谁更大？": r"$3$ 与 $\sqrt{5}$ 谁更大？",
        "3 > √5，故 q > 0.5 > r": r"$3 > \sqrt{5}$，故 $q > 0.5 > r$",
        "3 < √5": r"$3 < \sqrt{5}$",
        "(1/4)·c^2·sin(2θ)": r"$\frac{1}{4}c^2\sin(2\theta)$",
        "(1/2)·c^2·sin(2θ)": r"$\frac{1}{2}c^2\sin(2\theta)$",
        "c^2·sin(θ)": r"$c^2\sin(\theta)$",
        "100·sin(2θ)": r"$100\sin(2\theta)$",
        "200·sin(2θ)": r"$200\sin(2\theta)$",
        "400·sin(2θ)": r"$400\sin(2\theta)$",
        "AB^2 = {va}^2 + {vb}^2 - {va}·{vb}": r"$AB^2 = {va}^2 + {vb}^2 - {va}\cdot{vb}$",
        "AB^2 = {va}^2 + {vb}^2 + {va}·{vb}": r"$AB^2 = {va}^2 + {vb}^2 + {va}\cdot{vb}$",
        "AB^2 = {va}^2 + {vb}^2": r"$AB^2 = {va}^2 + {vb}^2$",
        "选「$AB^2$ = {va}^2 + {vb}^2 - {va}·{vb}」。": r"选「$AB^2 = {va}^2 + {vb}^2 - {va}\cdot{vb}$」。",
        "216，故 MN^2 = 441": r"$216$，故 $MN^2 = 441$",
        "求 √441。": r"求 $\sqrt{441}$。",
        "√441 等于？": r"$\sqrt{441}$ 等于？",
        "√289。": r"$\sqrt{289}$。",
        "({va}+{vb})^2 + {vc}^2 最小": r"$({va}+{vb})^2 + {vc}^2$ 最小",
        "({vb}+{vc})^2 + {va}^2 最小": r"$({vb}+{vc})^2 + {va}^2$ 最小",
        "选「({va}+{vb})^2 + {vc}^2 最小」。": r"选「$({va}+{vb})^2 + {vc}^2$ 最小」。",
        "√225。": r"$\sqrt{225}$。",
        "√49。": r"$\sqrt{49}$。",
        "系数对齐后分母为 √(A^2+B^2)。": r"系数对齐后分母为 $\sqrt{A^2+B^2}$。",
        "± b/a": r"$\pm b/a$",
        "± a/b": r"$\pm a/b$",
        "± b^2/a^2": r"$\pm b^2/a^2$",
        "必须乘 √2，得到整数 {ans}": r"必须乘 $\sqrt{2}$，得到整数 {ans}",
        "必须乘 $\\sqrt{2}$，得到整数 ${ans}$": r"必须乘 $\sqrt{2}$，得到整数 {ans}",
        "不需要乘 √2": r"不需要乘 $\sqrt{2}$",
        "注意因子 √(1+k^2)。": r"注意因子 $\sqrt{1+k^2}$。",
        "将第一项结果 {vb} 与 {vb}^{1} 和 {vc} 相加。": r"将第一项结果 ${vb}$ 与 ${vb}^1$ 和 ${vc}$ 相加。",
        "二次项系数非零且 Δ > 0 且 x1·x2 < 0": r"二次项系数非零且 $\Delta > 0$ 且 $x_1\cdot x_2 < 0$",
        "仅需 Δ > 0": r"仅需 $\Delta > 0$",
        "二次项系数为 0": r"二次项系数为 $0$",
    }
    if txt in replacements:
        return replacements[txt]
    # General fallback for any remaining bare √<digits> outside $...$ in h_math
    parts = re.split(r"(\$[^$]*\$)", txt)
    changed = False
    for idx in range(0, len(parts), 2):
        p = parts[idx]
        if "√" in p:
            p = re.sub(r"√(\d+)", r"$\\sqrt{\1}$", p)
            changed = True
        parts[idx] = p
    return "".join(parts) if changed else txt


def _walk_and_transform(obj: Any, fn: Any, *, skip_keys: frozenset[str] = frozenset({"diagram_svg"})) -> Any:
    if isinstance(obj, str):
        return fn(obj)
    if isinstance(obj, list):
        return [_walk_and_transform(x, fn, skip_keys=skip_keys) for x in obj]
    if isinstance(obj, dict):
        return {
            k: (v if k in skip_keys else _walk_and_transform(v, fn, skip_keys=skip_keys))
            for k, v in obj.items()
        }
    return obj


def _strip_markdown_bold(txt: str) -> str:
    """Remove **...** markers outside $...$ math spans cleanly."""
    if "**" not in txt:
        return txt
    parts = re.split(r"(\$[^$]*\$)", txt)
    for idx in range(0, len(parts), 2):
        p = parts[idx]
        # Unwrap **`code`** -> `code`, **text** -> text, and any residual **
        p = p.replace("**", "")
        parts[idx] = p
    return "".join(parts)


def _write_lf_text(path: Path, text: str) -> None:
    with path.open("w", encoding="utf-8", newline="\n") as fh:
        fh.write(text)


def _serialize_unit_with_compact_dp(unit_data: dict[str, Any]) -> str:
    """Serialize unit JSON matching generate_g6_domestic_rebind_and_uprob_scenes.py (compact default_params + LF)."""
    saved_dps: list[tuple[str, dict[str, Any]]] = []
    cloned = json.loads(json.dumps(unit_data, ensure_ascii=False))
    for idx, kc in enumerate(cloned.get("sub_kcs", [])):
        vb = kc.get("visualizer_binding")
        if isinstance(vb, dict) and "default_params" in vb and isinstance(vb["default_params"], dict):
            sentinel = f"__LUCERN_COMPACT_DP_{idx}__"
            saved_dps.append((sentinel, vb["default_params"]))
            vb["default_params"] = sentinel

    text = json.dumps(cloned, ensure_ascii=False, indent=2) + "\n"
    for sentinel, dp in saved_dps:
        compact = json.dumps(dp, ensure_ascii=False, separators=(",", ":"))
        text = text.replace(f'"{sentinel}"', compact, 1)
    if len(text.encode("utf-8")) >= 60 * 1024:
        # Compact sub_kc items onto single lines if needed to stay strictly under 60 KiB cap
        saved_kcs: list[tuple[str, dict[str, Any]]] = []
        cloned2 = json.loads(json.dumps(unit_data, ensure_ascii=False))
        for idx, kc in enumerate(cloned2.get("sub_kcs", [])):
            sentinel = f"__LUCERN_COMPACT_KC_{idx}__"
            saved_kcs.append((sentinel, kc))
        cloned2["sub_kcs"] = [s for s, _ in saved_kcs]
        text = json.dumps(cloned2, ensure_ascii=False, indent=2) + "\n"
        for sentinel, kc in saved_kcs:
            compact_kc = json.dumps(kc, ensure_ascii=False, separators=(",", ":"))
            text = text.replace(f'"{sentinel}"', compact_kc, 1)
    return text


# ---------------------------------------------------------------------------
# Main remediation pipeline
# ---------------------------------------------------------------------------

def apply_fixes(*, dry_run: bool = False) -> dict[str, Any]:
    stats: Counter[str] = Counter()

    # Load KC name_zh map from subjects/*/units/*.json first (and fix B-1, B-3, B-4 in units/*.json)
    kc_names: dict[str, str] = {}
    unit_files = sorted(_SUBJECTS_ROOT.glob("*/units/*.json"))
    for uf in unit_files:
        raw_bytes = uf.read_bytes()
        raw_txt = raw_bytes.decode("utf-8")
        data = json.loads(raw_txt)
        for kc in data.get("sub_kcs") or []:
            kid = str(kc.get("sub_kc_id") or "")
            # B-3: clean ** in unit sub_kc name_zh / title_zh / description_zh
            for fld in ("name_zh", "title_zh", "subtitle_zh"):
                if isinstance(kc.get(fld), str) and "**" in kc[fld]:
                    kc[fld] = _strip_markdown_bold(kc[fld])
                    stats["b3_unit_bold_cleaned"] += 1
            kc_names[kid] = str(kc.get("name_zh") or "")

            vb = kc.get("visualizer_binding") or {}
            # B-1: 38 h_chem bindings
            if kid in _HCHEM_38_BINDINGS:
                new_tid, new_dp = _HCHEM_38_BINDINGS[kid]
                if vb.get("template_id") != new_tid or vb.get("default_params") != new_dp:
                    vb["engine"] = "html_kit_v2"
                    vb["template_id"] = new_tid
                    vb["default_params"] = dict(new_dp)
                    kc["visualizer_binding"] = vb
                    stats["b1_hchem_38_rebound"] += 1

            # B-1 / B-4: clean default_params.title_zh / subtitle_zh across all units
            dp = vb.get("default_params")
            if isinstance(dp, dict):
                for key in ("title_zh", "subtitle_zh"):
                    val = dp.get(key)
                    if not isinstance(val, str):
                        continue
                    if kid in _DP_TITLE_OVERRIDES and key == "title_zh":
                        cleaned = _DP_TITLE_OVERRIDES[kid]
                    else:
                        cleaned = _clean_dp_meta_str(val)
                    if cleaned != val:
                        dp[key] = cleaned
                        stats["b1_b4_dp_meta_cleaned"] += 1

        # Also clean unit-level title_zh / name_zh ** if any
        for ufld in ("title_zh", "name_zh"):
            if isinstance(data.get(ufld), str) and "**" in data[ufld]:
                data[ufld] = _strip_markdown_bold(data[ufld])
                stats["b3_unit_bold_cleaned"] += 1

        new_txt = _serialize_unit_with_compact_dp(data)
        if new_txt.encode("utf-8") != raw_bytes and not dry_run:
            _write_lf_text(uf, new_txt)
            stats["unit_files_written"] += 1

    # B-3: clean ** in curriculum_plan.json
    for pf in sorted(_SUBJECTS_ROOT.glob("*/curriculum_plan.json")):
        raw_bytes = pf.read_bytes()
        raw_txt = raw_bytes.decode("utf-8")
        if "**" not in raw_txt and b"\r\n" not in raw_bytes:
            continue
        pdata = json.loads(raw_txt)
        if "**" in raw_txt:
            pdata = _walk_and_transform(pdata, _strip_markdown_bold, skip_keys=frozenset())
        new_txt = json.dumps(pdata, ensure_ascii=False, indent=2) + "\n"
        if new_txt.encode("utf-8") != raw_bytes:
            if "**" in raw_txt:
                stats["b3_curriculum_plans_cleaned"] += 1
            if not dry_run:
                _write_lf_text(pf, new_txt)

    # Process all 121 bank files (A-1, B-2, B-3, B-5)
    bank_files = sorted(_BANKS_ROOT.rglob("u*.json"))
    for bf in bank_files:
        raw_bytes = bf.read_bytes()
        raw_txt = raw_bytes.decode("utf-8")
        payload = json.loads(raw_txt)
        for sp in payload.get("specs") or []:
            kid = str(sp.get("sub_kc_id") or "")
            name_zh = kc_names.get(kid) or str(sp.get("name_zh") or "")
            vp = sp.get("variant_pool")
            pvals = None
            if isinstance(vp, dict) and isinstance(vp.get("params"), dict):
                pvals = vp["params"].get("p")
            elif isinstance(vp, list) and vp and isinstance(vp[0], dict):
                pvals = [r.get("p") for r in vp if "p" in r]

            # 1. A-1 KaTeX fixes across all non-SVG fields
            sp_fixed = _walk_and_transform(sp, lambda s: _fix_a1_string(s, kid))
            sp.clear()
            sp.update(sp_fixed)

            # 2. B-3: Clean ** in the 6 stem_zh_template KCs
            stem_t = str(sp.get("stem_zh_template") or "")
            if "**" in stem_t:
                sp["stem_zh_template"] = _strip_markdown_bold(stem_t)
                stats["b3_bank_stem_bold_cleaned"] += 1

            # 3. B-2: Fix 6 broken/spliced stems
            if kid in (
                "h_bio.u03.t10.s1",
                "u_linalg.u07.t07.s3",
                "u_calc.u07.t04.s3",
                "h_math.u06.t01.s1",
                "j_phys.u10.t01.s1",
                "j_math.u14.t01.s1",
            ):
                _fix_6_broken_stems(sp)
                stats["b2_6_broken_stems_fixed"] += 1

            # 4. B-2: Wrong-as-Right rewrites
            for st_idx, st in enumerate(sp.get("steps") or []):
                if (kid, st_idx) in _WRONG_AS_RIGHT_REWRITES:
                    rw = _WRONG_AS_RIGHT_REWRITES[(kid, st_idx)]
                    opts = st.get("options")
                    if isinstance(opts, dict) and "A" in rw:
                        opts["A"] = rw["A"]
                    for fld in ("prompt_zh", "action_zh", "why_zh"):
                        if fld in rw:
                            st[fld] = rw[fld]
                    stats["b2_wrong_as_right_fixed"] += 1

            # 5. B-2: Truncated / unclosed step options in steps & unseen_transfer.steps
            for st_list in (sp.get("steps") or [], (sp.get("unseen_transfer") or {}).get("steps") or []):
                for st in st_list:
                    opts = st.get("options")
                    if isinstance(opts, dict):
                        for ok, ov in list(opts.items()):
                            new_ov = _fix_truncated_option(str(ov), name_zh)
                            if new_ov != ov:
                                opts[ok] = new_ov
                                stats["b2_truncated_opts_fixed"] += 1

            # 6. B-2: Purge boilerplate across all fields (skip diagram_svg and variant_pool derived)
            sp_purged = _walk_and_transform(
                sp,
                lambda s: _purge_boilerplate_in_text(s, kid, pvals=pvals),
                skip_keys=frozenset({"diagram_svg", "derived", "constraint"}),
            )
            sp.clear()
            sp.update(sp_purged)

            # 6b. Fix duplicate scenario_cartesian distractor strings & derived JS ternary
            if kid == "j_chem.u10.t03.s2" and isinstance(sp.get("variant_pool"), dict):
                drv = sp["variant_pool"].get("derived")
                if isinstance(drv, dict) and "?" in str(drv.get("correct_reagent") or ""):
                    drv["correct_reagent"] = "'Ca(OH)2' if main_substance in ('NaOH', 'KOH') else 'Mg(OH)2'"
                    stats["b2_js_derived_fixed"] += 1
            if isinstance(sp.get("variant_pool"), dict) and sp["variant_pool"].get("mode") == "scenario_cartesian":
                scs = sp["variant_pool"].get("scenarios") or []
                if kid == "h_bio.u07.t02.s2" and len(scs) > 2:
                    if scs[2].get("w2") == scs[2].get("ok"):
                        scs[2]["w2"] = r"$5'\text{-CUAGGUA-}3'$"
                        stats["b2_dup_scenarios_fixed"] += 1
                elif kid == "j_math.u04.t08.s1":
                    _w3_map = {
                        1: "新坐标为 $(-5,-1)$",
                        2: "新坐标为 $(-8,-6)$",
                        3: "新坐标为 $(-10,-6)$",
                        4: "新坐标为 $(-4,3)$",
                    }
                    for sidx, new_w3 in _w3_map.items():
                        if sidx < len(scs) and scs[sidx].get("w3") == scs[sidx].get("w1"):
                            scs[sidx]["w3"] = new_w3
                            stats["b2_dup_scenarios_fixed"] += 1
                elif kid == "j_math.u12.t08.s2" and len(scs) > 4:
                    if scs[4].get("w3") == scs[4].get("w1"):
                        scs[4]["w3"] = r"等腰三角形内切圆半径 $r = \frac{S}{2a + c}$"
                        stats["b2_dup_scenarios_fixed"] += 1
                elif kid == "u_prob.u10.t02.s4" and len(scs) > 3:
                    if scs[3].get("w3") == scs[3].get("w1"):
                        scs[3]["w3"] = "$H_0$ 与 $H_1$ 均随样本均值符号临时设定，检验前不固定零假设"
                        stats["b2_dup_scenarios_fixed"] += 1

            # 7. B-5: Naked math delimiters
            # 7a. u_linalg & u_calc.u08.t06.s3 bare matrices
            if kid.startswith("u_linalg.") or kid == "u_calc.u08.t06.s3":
                # KCs whose templates already embed pure matrix {p} inside single $...$ (e.g. $A = {p}$, $\alpha = {p}$, $\textstyle {p}X+{p}=X+{p}$)
                _KEEP_BARE_MATRIX_P_KCS = frozenset({
                    "u_linalg.u02.t04.s2",
                    "u_linalg.u02.t07.s2",
                    "u_linalg.u02.t09.s3",
                    "u_linalg.u04.t11.s2",
                    "u_linalg.u06.t03.s2",
                    "u_linalg.u06.t11.s2",
                    "u_linalg.u08.t03.s2",
                })
                vp_cur = sp.get("variant_pool")
                if kid in _KEEP_BARE_MATRIX_P_KCS and isinstance(vp_cur, list):
                    for row in vp_cur:
                        if isinstance(row, dict) and isinstance(row.get("p"), str):
                            pv = row["p"].strip()
                            if pv.startswith("$") and pv.endswith("$") and pv.count("$") == 2:
                                row["p"] = pv[1:-1].strip()
                else:
                    # Wrap {p} in variant_pool[*].p if it contains bare matrix
                    has_p_mat = isinstance(vp_cur, list) and any(
                        isinstance(r, dict) and isinstance(r.get("p"), str)
                        and re.search(r"\\begin\{(?:pmatrix|bmatrix|vmatrix)\}", r["p"])
                        for r in vp_cur
                    )
                    if has_p_mat:
                        for row in vp_cur:
                            if isinstance(row, dict) and isinstance(row.get("p"), str) and "$" not in row["p"]:
                                if re.search(r"\\begin\{(?:pmatrix|bmatrix|vmatrix)\}", row["p"]):
                                    row["p"] = f"${row['p'].strip()}$"
                                    stats["b5_matrix_p_wrapped"] += 1
                        # Specific KCs where template wrapped {p} inside $...$ while row['p'] is wrapped
                        if kid == "u_linalg.u02.t09.s4":
                            sp["stem_zh_template"] = "在 $n = 2$ 阶矩阵问题「{sc}」中，给定 {p}，请分步求解矩阵方程 $A^*X = A^{-1} + 2X$。"
                        elif kid == "u_linalg.u04.t11.s1":
                            sp["stem_zh_template"] = str(sp.get("stem_zh_template") or "").replace("$P = {p}$", "{p}")
                        elif kid == "u_linalg.u04.t01.s1":
                            sp["stem_zh_template"] = str(sp.get("stem_zh_template") or "").replace("在 $n = {p}$ 维列向量组", "给定列向量 {p}，在列向量组")
                        # Strip $\textstyle {p}$ / ${p}$ across ALL display strings in sp (including hints!)
                        def _unwrap_dollar_p(txt: str) -> str:
                            txt = re.sub(r"\$\s*(?:\\textstyle\s*)?\{p\}\s*\$", "{p}", txt)
                            return txt.replace("「{p}」", "{p}")
                        for fld in ("stem_zh_template", "final_answer_template"):
                            if isinstance(sp.get(fld), str):
                                sp[fld] = _unwrap_dollar_p(sp[fld])
                        if isinstance(sp.get("steps"), list):
                            sp["steps"] = _walk_and_transform(sp["steps"], _unwrap_dollar_p, skip_keys=frozenset({"diagram_svg", "derived", "constraint"}))
                        if isinstance(sp.get("eedi_choices"), list):
                            sp["eedi_choices"] = _walk_and_transform(sp["eedi_choices"], _unwrap_dollar_p)
                        if isinstance(sp.get("unseen_transfer"), dict):
                            sp["unseen_transfer"] = _walk_and_transform(sp["unseen_transfer"], _unwrap_dollar_p)

                # Wrap bare matrices in stem_zh_template, final_answer_template, steps, eedi_choices, unseen_transfer
                for top_k in ("stem_zh_template", "final_answer_template"):
                    if isinstance(sp.get(top_k), str):
                        sp[top_k] = _wrap_bare_matrices_inline(sp[top_k])
                if isinstance(sp.get("steps"), list):
                    for st in sp["steps"]:
                        for sk in ("prompt_zh", "action_zh", "why_zh", "expected_answer"):
                            if isinstance(st.get(sk), str):
                                st[sk] = _wrap_bare_matrices_inline(st[sk])
                        st["hints"] = _walk_and_transform(st.get("hints") or [], _wrap_bare_matrices_inline)
                if isinstance(sp.get("eedi_choices"), list):
                    sp["eedi_choices"] = _walk_and_transform(sp["eedi_choices"], _wrap_bare_matrices_inline)
                if isinstance(sp.get("unseen_transfer"), dict):
                    sp["unseen_transfer"] = _walk_and_transform(sp["unseen_transfer"], _wrap_bare_matrices_inline)

            # 7b. u_prob.u06.t01.s1 variant_pool[*].p
            if kid == "u_prob.u06.t01.s1":
                for row in sp.get("variant_pool") or []:
                    if isinstance(row, dict) and isinstance(row.get("p"), str) and "$" not in row["p"]:
                        row["p"] = f"${row['p'].strip()}$"
                        stats["b5_uprob_p_wrapped"] += 1

            # 7c. h_math bare √ / ^2 in options & hints (preserving G7-sealed step0)
            if kid.startswith("h_math."):
                if isinstance(sp.get("final_answer_template"), str) and sp["final_answer_template"] == "x^2 + {vd}":
                    sp["final_answer_template"] = "$x^2 + {vd}$"
                for st_idx, st in enumerate(sp.get("steps") or []):
                    if kid in _SEALED_G7_STEP0_KCS and st_idx == 0:
                        continue
                    for sk in ("prompt_zh", "action_zh", "why_zh"):
                        if isinstance(st.get(sk), str):
                            st[sk] = _wrap_hmath_inline_exprs(st[sk])
                    if st.get("answer_type") == "choice":
                        if isinstance(st.get("expected_answer"), str):
                            st["expected_answer"] = _wrap_hmath_inline_exprs(st["expected_answer"])
                        if isinstance(st.get("options"), list):
                            st["options"] = [_wrap_hmath_inline_exprs(str(o)) for o in st["options"]]
                        elif isinstance(st.get("options"), dict):
                            st["options"] = {k: _wrap_hmath_inline_exprs(str(v)) for k, v in st["options"].items()}
                    st["hints"] = _walk_and_transform(st.get("hints") or [], _wrap_hmath_inline_exprs)

                ut = sp.get("unseen_transfer")
                if isinstance(ut, dict):
                    ut["steps"] = _walk_and_transform(
                        ut.get("steps") or [],
                        _wrap_hmath_inline_exprs,
                        skip_keys=frozenset({"step_id", "kc_id", "answer_type", "checker", "sub_checker", "sub_answer_type", "quantity_kind"}),
                    )
                    # Note: numeric step expected_answers in ut.steps are plain ints ('11', '100', etc.) so untouched;
                    # choice expected_answer & sub_expected get updated identically to options/sub_options!
                    if isinstance(ut.get("final_options"), list):
                        for fo in ut["final_options"]:
                            if isinstance(fo, dict) and isinstance(fo.get("text"), str):
                                fo["text"] = _wrap_hmath_inline_exprs(fo["text"])

        # Post-fix safeguard: ensure unseen_transfer.stem_zh != instantiated stem_zh (seeds 0..24)
        for sp in payload.get("specs") or []:
            ut = sp.get("unseen_transfer")
            if not isinstance(ut, dict) or not isinstance(ut.get("stem_zh"), str):
                continue
            ut_stem = ut["stem_zh"].strip()
            if not ut_stem:
                continue
            vp = sp.get("variant_pool")
            stem_tmpl = str(sp.get("stem_zh_template") or sp.get("stem_zh") or "")
            # Check quickly if ut_stem could match any instantiated stem_zh
            # Build candidate set from variant_pool if simple, or format with AtlasRegistry helper
            from deeptutor.learning.atlas.loader import AtlasRegistry
            if not hasattr(apply_fixes, "_reg"):
                apply_fixes._reg = AtlasRegistry()
            reg = apply_fixes._reg
            collides = False
            if vp is not None:
                for seed in range(25):
                    params, raw_env = reg._instantiate_variant_pool(sp["sub_kc_id"], vp, seed=seed)
                    cand_stem = reg._format_bank_template_text(stem_tmpl, params, raw_env).strip() if params else stem_tmpl.strip()
                    if cand_stem == ut_stem:
                        collides = True
                        break
            elif stem_tmpl.strip() == ut_stem:
                collides = True
            if collides:
                ut["stem_zh"] = f"请从迁移应用角度进一步分析：{ut_stem}"
                stats["b2_ut_collision_rephrased"] += 1

        new_txt = json.dumps(payload, ensure_ascii=False, indent=2) + "\n"
        if new_txt.encode("utf-8") != raw_bytes and not dry_run:
            _write_lf_text(bf, new_txt)
            stats["bank_files_written"] += 1

    return dict(stats)


def verify_all() -> dict[str, Any]:
    """Verify zero remaining A-1..B-5 content defects and full schema/uniqueness contracts."""
    reg = get_atlas_registry()
    reg.clear_caches() if hasattr(reg, "clear_caches") else None

    errors: list[str] = []

    # 1. Check 38 h_chem KCs & 100% (template_id, default_params) uniqueness & schema validity
    kit_groups: dict[tuple[str, str], list[str]] = defaultdict(list)
    dp_bad: list[str] = []
    unit_bold: list[str] = []
    for uf in sorted(_SUBJECTS_ROOT.glob("*/units/*.json")):
        ubytes = uf.read_bytes()
        if len(ubytes) >= 60 * 1024:
            errors.append(f"Unit file >= 60 KiB ({len(ubytes)} B): {uf}")
        if b"\r\n" in ubytes:
            errors.append(f"Unit file has CRLF line endings: {uf}")
        d = json.loads(ubytes.decode("utf-8"))
        for kc in d.get("sub_kcs") or []:
            kid = str(kc["sub_kc_id"])
            for fld in ("name_zh", "title_zh", "subtitle_zh"):
                if isinstance(kc.get(fld), str) and "**" in kc[fld]:
                    unit_bold.append(f"{kid}.{fld}")
            vb = kc.get("visualizer_binding") or {}
            if vb.get("engine") == "html_kit_v2":
                tid = str(vb.get("template_id") or "")
                dp = vb.get("default_params") or {}
                if tid == "chem_redox_stepper_v1" and not dp.get("equation"):
                    errors.append(f"B-1 missing equation: {kid}")
                errs = validate_params_strict(tid, dp)
                if errs:
                    errors.append(f"Schema error {kid} ({tid}): {errs}")
                for mk in ("title_zh", "subtitle_zh"):
                    mv = dp.get(mk)
                    if isinstance(mv, str) and (re.search(r"[_^$<>]", mv) or ",," in mv or "**" in mv):
                        dp_bad.append(f"{kid}.{mk}: {mv!r}")
                kit_groups[(tid, json.dumps(dp, sort_keys=True, ensure_ascii=False))].append(kid)

    dup_kit = {k: v for k, v in kit_groups.items() if len(v) > 1}
    if dup_kit:
        errors.append(f"Duplicate (template_id, default_params): {list(dup_kit.items())[:5]}")
    if dp_bad:
        errors.append(f"B-1/B-4 bad dp title/subtitle ({len(dp_bad)}): {dp_bad[:5]}")
    if unit_bold:
        errors.append(f"B-3 unit bold remaining ({len(unit_bold)}): {unit_bold[:5]}")

    # 2. Check curriculum_plan.json **
    for pf in sorted(_SUBJECTS_ROOT.glob("*/curriculum_plan.json")):
        if "**" in pf.read_text(encoding="utf-8"):
            errors.append(f"B-3 curriculum_plan ** remaining: {pf.parent.name}")

    # 3. Check banks: A-1, B-2, B-3, B-5 + option uniqueness + instantiated checks
    katex_bad_pats = (
        r"<span\s+class=",
        r"[\u3040-\u30ff]",
        r"_\\(?:max|min)\b",
        r"\\text\{[^}]*·",
        r"\\text\{[^}]*\\cdot",
        r"\\text\{\s*\\Omega\s*\}",
        r"\\text\{k\\Omega\}",
        r"(?<!\\)\\B_n",
        r"\\neqI",
        r"\\x\s*=",
        r"\\sin\\-",
        r"\\U\b",
        r"\\O_2",
        r"\\sO_2",
        r"\\ininfty",
        r"\\vare\b",
        r"< \\1\b",
        r"\^_",
        r"_\$",
        r"\\hat\$",
    )
    katex_re = re.compile("|".join(katex_bad_pats))
    wrong_phrases = ("失分点", "根源错误", "会导致轨迹类型判断错误", "会导致错误")

    inst_step_groups: dict[tuple[str, ...], set[str]] = defaultdict(set)
    for bf in sorted(_BANKS_ROOT.rglob("u*.json")):
        payload = json.loads(bf.read_text(encoding="utf-8"))
        for sp in payload.get("specs") or []:
            kid = str(sp["sub_kc_id"])
            raw_no_svg = json.dumps({k: v for k, v in sp.items() if k != "diagram_svg"}, ensure_ascii=False)

            if katex_re.search(raw_no_svg):
                errors.append(f"A-1 pattern remaining in {kid}: {katex_re.findall(raw_no_svg)[:3]}")
            if raw_no_svg.count(r"\begin{cases}") != raw_no_svg.count(r"\end{cases}"):
                errors.append(f"A-1 unbalanced cases in {kid}")
            # Check balanced $ in all display strings
            def _chk_dollar(obj: Any, p: str = "") -> None:
                if isinstance(obj, str):
                    if len(re.findall(r"(?<!\\)\$", obj)) % 2 != 0:
                        errors.append(f"Unbalanced $ in {kid}{p}: {obj[:80]!r}")
                elif isinstance(obj, list):
                    for i, x in enumerate(obj):
                        _chk_dollar(x, f"{p}[{i}]")
                elif isinstance(obj, dict):
                    for k, v in obj.items():
                        if k not in ("diagram_svg", "derived", "constraint"):
                            _chk_dollar(v, f"{p}.{k}")
            _chk_dollar(sp)
            if "**" in str(sp.get("stem_zh_template") or ""):
                errors.append(f"B-3 stem ** remaining in {kid}")
            for bk in ("样本观测基数", "样本观测对象", "特征对象为"):
                if bk in raw_no_svg:
                    errors.append(f"B-2 boilerplate {bk} remaining in {kid}")
            if re.search(r"涉及物质[：:为\s{]", raw_no_svg):
                errors.append(f"B-2 boilerplate 涉及物质 remaining in {kid}")
            if "围绕核心考点" in str((sp.get("unseen_transfer") or {}).get("stem_zh") or ""):
                errors.append(f"B-2 围绕核心考点 remaining in {kid}")
            if "在「{sc}」情境中" in raw_no_svg:
                errors.append(f"B-2 在「{{sc}}」情境中 remaining in {kid}")

            for st_idx, st in enumerate(sp.get("steps") or []):
                opts = st.get("options")
                exp = str(st.get("expected_answer") or "")
                if isinstance(opts, dict) and exp in opts:
                    if any(wp in str(opts[exp]) for wp in wrong_phrases):
                        errors.append(f"B-2 wrong-as-right in {kid}.steps[{st_idx}]: {opts[exp]}")
                if isinstance(opts, dict):
                    for ok, ov in opts.items():
                        s = str(ov)
                        if len(re.findall(r"(?<!\\)\$", s)) % 2 != 0 or s.count("「") != s.count("」") or s.count("（") != s.count("）"):
                            errors.append(f"B-2 unbalanced option {kid}.steps[{st_idx}].{ok}: {s}")

            # Instantiation checks (seeds 0..2)
            for s in (0, 1, 2):
                inst = reg.get_sub_kc_bank_spec(kid, seed=s)
                if inst is None:
                    errors.append(f"Missing inst {kid} seed={s}")
                    continue
                ut_stem = str(((sp.get("unseen_transfer") or {}).get("stem_zh") or "")).strip()
                if ut_stem and ut_stem == inst.stem_zh.strip():
                    errors.append(f"unseen_transfer.stem_zh == inst.stem_zh on {kid} seed={s}")
                prep, _ = _prepare_problem_spec(inst, seed=str(s))
                for st in prep.steps:
                    if isinstance(st.options, dict):
                        sset = tuple(sorted(str(v).strip() for v in st.options.values() if str(v).strip()))
                        if sset:
                            inst_step_groups[sset].add(kid)
                    elif isinstance(st.options, list):
                        sset = tuple(sorted(str(v).strip() for v in st.options if str(v).strip()))
                        if sset:
                            inst_step_groups[sset].add(kid)

    dup_opts = {k: sorted(v) for k, v in inst_step_groups.items() if len(v) > 1}
    if dup_opts:
        errors.append(f"Duplicate instantiated step options: {list(dup_opts.items())[:5]}")

    return {"ok": len(errors) == 0, "error_count": len(errors), "errors": errors[:30]}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Fix Wave B-Seal content defects (M1b).")
    parser.add_argument("--verify-only", action="store_true", help="Only verify without modifying files.")
    parser.add_argument("--dry-run", action="store_true", help="Compute changes without writing files.")
    args = parser.parse_args(argv)

    if not args.verify_only:
        stats = apply_fixes(dry_run=args.dry_run)
        print("APPLY_STATS:", json.dumps(stats, ensure_ascii=False, indent=2))

    report = verify_all()
    print("VERIFY_REPORT:", json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
