"""Subjective rubric grading, turn mistake capture, exam cheatsheet, reading/video briefs & auto-staged cards."""

from __future__ import annotations

import asyncio
from collections import OrderedDict
from copy import deepcopy
import hashlib
import json
import logging
import math
from pathlib import Path
import re
import sqlite3
import threading
import time
from typing import Any
import uuid

from deeptutor.learning.pending import derive_subject_id, is_chem_subject
from deeptutor.services.cognition.objectives import record_practice_observation
from deeptutor.services.storage.sqlite_conn import open_sqlite

from .capture_and_remediation import (
    get_cognitive_habit_ledger,
)
from .diagnostics import (
    _build_extractive_cloze_from_text,
    load_page_symbol_definitions,
)
from .llm_helpers import (
    _call_llm_json,
    _clean_snippet,
    _load_reading_excerpt_with_vision,
    _shuffle_four_options,
    _tokenize_keywords,
    _verify_mcq_with_blind_solver,
    resolve_active_vision_tier,
)
from .pedagogy import (
    RubricUnavailableError,
    _add_column_if_missing,
    _build_antigaming_fast_path_feedback,
    _evaluate_concept_rubric_antigaming,
    _extract_entry_rubric_points,
    ensure_closed_loop_tables,
)

logger = logging.getLogger(__name__)

_CHEATSHEET_CACHE_LOCK = threading.RLock()
_CHEATSHEET_CACHE: OrderedDict[tuple[Any, ...], tuple[float, dict[str, Any]]] = OrderedDict()
_CHEATSHEET_CACHE_TTL_SEC = 15.0
_CHEATSHEET_CACHE_MAXSIZE = 64

_SUBJECT_REDLINES: dict[str, list[dict[str, str]]] = {
    "j_math": [
        {
            "title_zh": "分母与二次项系数先验非零",
            "rx_zh": "解分式方程必检验最简公分母 $\\neq 0$；含参方程 $ax^2+bx+c=0$ 先分类 $a=0$ 与 $a\\neq 0$。",
            "title_en": "Check non-zero denominators & leading coefficients",
            "rx_en": "Verify LCD $\\neq 0$ for rational equations and split $a=0$ vs $a\\neq 0$ in $ax^2+bx+c=0$.",
        },
        {
            "title_zh": "不等式乘除负数与去负括号同步变号",
            "rx_zh": "不等式两边同乘除负数必反转方向；括号前有负号时，去括号内每一项都须变号。",
            "title_en": "Flip signs on negative multiplication & bracket removal",
            "rx_en": "Reverse inequality signs when multiplying/dividing by negatives; negate every term inside $-(\\dots)$.",
        },
        {
            "title_zh": "算术平方根与几何分类不漏解",
            "rx_zh": "化简 $\\sqrt{a^2}=|a|$ 先判 $a$ 正负；等腰/相似三角形未指明对应关系时必做分类讨论。",
            "title_en": "Respect $|a|$ and geometric case splits",
            "rx_en": "Use $\\sqrt{a^2}=|a|$ before dropping signs; split cases when triangle vertex correspondence is unspecified.",
        },
    ],
    "h_math": [
        {
            "title_zh": "研究函数性质前先锁定义域",
            "rx_zh": "涉及 $\\log_a f(x)$、偶次根式或分式时，先列 $f(x)>0$、被开方数 $\\ge 0$、分母 $\\neq 0$ 再求单调区间。",
            "title_en": "Lock domain before analyzing functions",
            "rx_en": "Enforce $f(x)>0$ for logs, $\\ge 0$ for even roots, and non-zero denominators before monotonicity/extrema.",
        },
        {
            "title_zh": "集合空集、等号成立与 $n=1$ 特判",
            "rx_zh": "子集讨论先查 $\\varnothing$；均值不等式 $a+b\\ge 2\\sqrt{ab}$ 必核“一正二定三相等”；由 $S_n$ 求 $a_n$ 必单验 $n=1$。",
            "title_en": "Check empty set, equality condition & $n=1$",
            "rx_en": "Check $\\varnothing$ in subset problems, equality attainment in AM-GM, and $n=1$ separately for $a_n=S_n-S_{n-1}$.",
        },
        {
            "title_zh": "解析几何斜率存在性与 $\\Delta>0$ 校验",
            "rx_zh": "设直线方程前讨论斜率 $k$ 是否存在；直线与圆锥曲线联立求弦长/韦达定理前先验 $\\Delta>0$。",
            "title_en": "Check vertical lines & discriminant $\\Delta>0$",
            "rx_en": "Handle undefined slope separately; verify $\\Delta>0$ before applying Vieta formulas to conic intersections.",
        },
    ],
    "j_phys": [
        {
            "title_zh": "代入公式前先统一国际单位制",
            "rx_zh": "$\\text{km/h}\\div 3.6\\to \\text{m/s}$，$\\text{g/cm}^3\\times 1000\\to \\text{kg/m}^3$，$\\text{cm}^2\\to 10^{-4}\\,\\text{m}^2$，先换算再计算。",
            "title_en": "Convert to SI units before substituting",
            "rx_en": "Convert $\\text{km/h}\\to\\text{m/s}$ ($\\div 3.6$) and $\\text{g/cm}^3\\to\\text{kg/m}^3$ ($\\times 1000$) first.",
        },
        {
            "title_zh": "浮力与压强先辨状态再选公式",
            "rx_zh": "漂浮或悬浮直接用 $F_{\\text{浮}}=G_{\\text{物}}$；沉底用 $F_{\\text{浮}}=\\rho_{\\text{液}}gV_{\\text{排}}$；固体压强看受力面积而非总底面积。",
            "title_en": "Distinguish floating vs submerged & contact area",
            "rx_en": "Use $F_b=G$ for floating/suspended objects and $F_b=\\rho g V_{\\text{disp}}$ when submerged; check actual contact area.",
        },
        {
            "title_zh": "电路串并联识别与凸透镜区间判定",
            "rx_zh": "先去电压表、将电流表看作导线理清串并联；凸透镜成像先定位物距 $u$ 在 $f$ 与 $2f$ 的哪一区间。",
            "title_en": "Trace circuit topology & lens $u$-$f$ intervals",
            "rx_en": "Simplify meters before identifying series/parallel branches; locate object distance $u$ relative to $f$ and $2f$.",
        },
    ],
    "h_phys": [
        {
            "title_zh": "先画隔离受力图并标定正方向",
            "rx_zh": "列牛顿第二定律 $F_{\\text{合}}=ma$ 或动量方程前，先选定研究对象与正方向，严防漏力或反号。",
            "title_en": "Draw free-body diagram & positive axis first",
            "rx_en": "Fix the system boundary and positive direction before writing $F_{\\text{net}}=ma$ or impulse-momentum.",
        },
        {
            "title_zh": "守恒定律成立前提逐条核验",
            "rx_zh": "机械能守恒先核“只有重力或系统内弹力做功”；动量守恒先核该方向合外力为零（或内力远大于外力）。",
            "title_en": "Verify conservation prerequisites first",
            "rx_en": "Check zero non-conservative net work for mechanical energy and zero net external impulse for momentum.",
        },
        {
            "title_zh": "电磁定则左右手与非纯电阻区分",
            "rx_zh": "安培力/洛伦兹力用左手，感应电流用右手；含电动机电路不可套用 $I=U/R$，热功率恒为 $P_{\\text{热}}=I^2R$。",
            "title_en": "Separate left/right-hand rules & non-ohmic power",
            "rx_en": "Use $P_{\\text{heat}}=I^2R$ (not $U^2/R$) for motors; distinguish force (left hand) vs induced EMF (right hand).",
        },
    ],
    "j_chem": [
        {
            "title_zh": "化学方程式四要素零遗漏",
            "rx_zh": "化学式、配平系数、反应条件（点燃/加热/高温）以及气体 $\\uparrow$、沉淀 $\\downarrow$ 符号逐项核查。",
            "title_en": "Check formula, balance, conditions & arrows",
            "rx_en": "Verify chemical formulas, stoichiometric coefficients, reaction conditions, and $\\uparrow/\\downarrow$ symbols.",
        },
        {
            "title_zh": "除杂不引新、气体净化看先后顺序",
            "rx_zh": "除 $\\text{CO}_2$ 中 $\\text{HCl}$ 用饱和 $\\text{NaHCO}_3$ 溶液；检验水蒸气放最前，干燥气体放最后。",
            "title_en": "Purify without new impurities & check gas order",
            "rx_en": "Avoid introducing new impurities; detect $\\text{H}_2\\text{O}$ first and dry gases last.",
        },
        {
            "title_zh": "复分解与金属置换成立条件校验",
            "rx_zh": "复分解反应必有沉淀、气体或水生成；金属置换需符合金属活动性顺序且排除 $\\text{K、Ca、Na}$。",
            "title_en": "Check double-displacement & activity series rules",
            "rx_en": "Ensure precipitate, gas, or water forms in double displacement; exclude $\\text{K/Ca/Na}$ from salt displacement.",
        },
    ],
    "h_chem": [
        {
            "title_zh": "氧化还原与离子方程式三守恒核对",
            "rx_zh": "配平先核电子得失守恒，再核电荷守恒与原子守恒；弱电解质、气体与难溶物不可拆成离子。",
            "title_en": "Check electron, charge & atom balance",
            "rx_en": "Balance electrons, net charge, and atoms; keep weak electrolytes, gases, and precipitates molecular.",
        },
        {
            "title_zh": "标况气体摩尔体积 $22.4\\,\\text{L/mol}$ 双前提",
            "rx_zh": "同时满足“标准状况（$0^\\circ\\text{C}, 101\\,\\text{kPa}$）”与“气态”方可代入（警惕 $\\text{H}_2\\text{O}$、$\\text{SO}_3$、$\\text{HF}$、$\\text{CCl}_4$）。",
            "title_en": "Verify STP AND gaseous state for $22.4\\text{ L/mol}$",
            "rx_en": "Apply $V_m=22.4\\text{ L/mol}$ only when both STP and gaseous state hold (watch $\\text{H}_2\\text{O}$, $\\text{SO}_3$, $\\text{HF}$).",
        },
        {
            "title_zh": "平衡常数只看温度与惰性气体充入条件",
            "rx_zh": "$K$、$K_w$、$K_{sp}$ 仅随温度变化；充入惰性气体判断平衡移动时必须分清恒容还是恒压。",
            "title_en": "$K$ depends only on $T$; check constant $V$ vs $P$",
            "rx_en": "Remember $K, K_w, K_{sp}$ vary only with temperature; distinguish constant-$V$ vs constant-$P$ inert dilution.",
        },
    ],
    "h_bio": [
        {
            "title_zh": "遗传概率分清交配方式与条件分母",
            "rx_zh": "先辨“自交”与“自由交配”；在患病/正常子代中再算某基因型概率时必先缩小分母并剔除致死型。",
            "title_en": "Distinguish selfing vs random mating & conditional denominator",
            "rx_en": "Separate self-cross from random mating, restrict denominators to surviving phenotypes, and prune lethals.",
        },
        {
            "title_zh": "光合与呼吸速率辨别净光合与总光合",
            "rx_zh": "题目写“吸收/释放 $\\text{CO}_2$ 或 $\\text{O}_2$”多为净速率，“制造/固定/产生有机物”为总速率（总 $=$ 净 $+$ 呼吸）。",
            "title_en": "Separate net vs gross photosynthesis rates",
            "rx_en": "Uptake/release usually measures net rate; total fixation/production equals net rate plus respiration.",
        },
        {
            "title_zh": "对照实验单一变量与电位表偏转分析",
            "rx_zh": "实验设计先锁定自变量、因变量与等量无关变量；神经纤维指针偏转次数看两电极先后去极化时间差。",
            "title_en": "Control single variable & trace action-potential timing",
            "rx_en": "Keep non-independent variables equal; count galvanometer deflections by electrode arrival-time difference.",
        },
    ],
    "u_calc": [
        {
            "title_zh": "换元更新上下限与不定积分必加 $+C$",
            "rx_zh": "定积分换元须同步替换 $dx \\to du$ 与积分上下限；不定积分每道结果必带任意常数 $+C$。",
            "title_en": "Update bounds on substitution & keep $+C$",
            "rx_en": "Transform integration limits when substituting $u(x)$; always include $+C$ in indefinite integrals.",
        },
        {
            "title_zh": "洛必达法则前提与无穷小替换边界",
            "rx_zh": "仅 $\\frac{0}{0}$ 或 $\\frac{\\infty}{\\infty}$ 型且导数比极限存在时方可用洛必达；等价无穷小仅可用于乘除因子不可随意加减。",
            "title_en": "Check L'Hopital forms & product-only equivalence",
            "rx_en": "Verify $0/0$ or $\\infty/\\infty$ before L'Hopital; apply asymptotic equivalents to factors, not raw sums.",
        },
        {
            "title_zh": "可导/连续关系与幂级数端点敛散",
            "rx_zh": "某点可导必连续，连续未必可导；求出幂级数收敛半径 $R$ 后必须单独检验 $x=\\pm R$ 两端点。",
            "title_en": "Differentiability vs continuity & series endpoints",
            "rx_en": "Check endpoints $x=\\pm R$ separately after finding the radius of convergence.",
        },
    ],
    "u_linalg": [
        {
            "title_zh": "矩阵乘法非交换与逆/转置反序律",
            "rx_zh": "一般 $AB \\neq BA$，$AB=O$ 不推 $A=O$ 或 $B=O$；展开 $(AB)^T=B^T A^T$、$(AB)^{-1}=B^{-1}A^{-1}$ 必反序。",
            "title_en": "Non-commutativity & reverse-order transpose/inverse",
            "rx_en": "Remember $AB\\neq BA$ and reverse order in $(AB)^T=B^TA^T$ and $(AB)^{-1}=B^{-1}A^{-1}$.",
        },
        {
            "title_zh": "初等变换保秩不保行列式值",
            "rx_zh": "初等行变换不改变矩阵的秩与线性方程组解集，但交换两行变号、某行乘 $k$ 需同步调整 $|A|$。",
            "title_en": "Row ops preserve rank, not determinant value",
            "rx_en": "Row swaps flip sign and row scaling multiplies $\\det(A)$, while rank and solution set remain invariant.",
        },
        {
            "title_zh": "可对角化充要条件与实对称正交性",
            "rx_zh": "一般 $n$ 阶矩阵须有 $n$ 个线性无关特征向量才可相似对角化；实对称矩阵不同特征值的特征向量必正交。",
            "title_en": "Diagonalizability & orthogonal eigenvectors",
            "rx_en": "Verify $n$ linearly independent eigenvectors; real symmetric matrices guarantee orthogonal eigenspaces.",
        },
    ],
    "u_prob": [
        {
            "title_zh": "条件概率缩样本空间与完备事件组校验",
            "rx_zh": "求 $P(A|B)$ 时分母锁定 $P(B)$；用全概率/贝叶斯公式前必确认划分两两互斥且并集为全样本空间。",
            "title_en": "Restrict sample space & verify partition",
            "rx_en": "Condition on $P(B)$ in the denominator; confirm mutually exclusive exhaustive partitions for Bayes' rule.",
        },
        {
            "title_zh": "方差提系数平方与独立/不相关区分",
            "rx_zh": "$D(aX+b)=a^2D(X)$ 线性系数必平方；$\\text{Cov}(X,Y)=0$ 仅代表线性不相关，不可反推独立（二维正态除外）。",
            "title_en": "Square scale factor in $\\text{Var}(aX+b)$",
            "rx_en": "Use $\\text{Var}(aX+b)=a^2\\text{Var}(X)$; uncorrelatedness does not imply independence outside joint normality.",
        },
        {
            "title_zh": "连续分布单点零概率与积分支持域边界",
            "rx_zh": "连续型随机变量 $P(X=c)=0$；联合分布求边缘或条件密度时务必先画支持域确定积分上下限。",
            "title_en": "Zero point mass & support boundaries",
            "rx_en": "Continuous variables satisfy $P(X=c)=0$; sketch the joint support before integrating for marginals.",
        },
    ],
}
_SUBJECT_REDLINES["j_bio"] = _SUBJECT_REDLINES["h_bio"]

_GENERIC_REDLINES: list[dict[str, str]] = [
    {
        "title_zh": "审题先圈否定词与隐藏限定条件",
        "rx_zh": "动笔前先标出“不正确的是 / 至少 / 忽略不计 / 恒定”等关键约束，避免看反或漏掉成立前提。",
        "title_en": "Underline qualifiers & hidden constraints first",
        "rx_en": "Mark negatives ('incorrect', 'at least', 'constant') and domain conditions before solving.",
    },
    {
        "title_zh": "单位量纲、符号方向与特例回检",
        "rx_zh": "每步变形后核对正负号与量纲一致性，得出结果后用边界特例或极端值快速验算自洽性。",
        "title_en": "Verify units, signs & boundary sanity checks",
        "rx_en": "Check sign flips, unit consistency, and extreme boundary cases after computing the final answer.",
    },
    {
        "title_zh": "结论代回原题闭环验证",
        "rx_zh": "算出答案后代回原条件检验是否产生增根、舍根或违背物理/现实约束，确保推导全过程等价。",
        "title_en": "Substitute final answer back into original conditions",
        "rx_en": "Plug results back into the original constraints to catch extraneous roots or dropped branches.",
    },
]

_SUBJECT_CORE_FORMULAS: dict[str, list[dict[str, str]]] = {
    "j_math": [
        {
            "title_zh": "一元二次方程求根公式与判别式",
            "formula_zh": "$ax^2+bx+c=0\\ (a\\neq 0)$，$\\Delta = b^2-4ac$，$x = \\frac{-b\\pm\\sqrt{b^2-4ac}}{2a}$",
            "conclusion_zh": "$\\Delta>0$ 两不等实根，$\\Delta=0$ 两相等实根，$\\Delta<0$ 无实根；韦达定理 $x_1+x_2=-\\frac{b}{a},\\ x_1x_2=\\frac{c}{a}$",
            "tip_zh": "含参方程若未说明“一元二次”，必须先讨论 $a=0$ 退化为一次方程的情况。",
            "title_en": "Quadratic Formula & Vieta's Relations",
            "formula_en": "$ax^2+bx+c=0\\ (a\\neq 0),\\ \\Delta=b^2-4ac,\\ x=\\frac{-b\\pm\\sqrt{\\Delta}}{2a}$",
            "conclusion_en": "$x_1+x_2=-\\frac{b}{a},\\ x_1x_2=\\frac{c}{a}$ when $\\Delta\\ge 0$",
            "tip_en": "Always test $a=0$ first when the leading coefficient contains a parameter.",
        },
        {
            "title_zh": "乘法公式与因式分解核心恒等式",
            "formula_zh": "$(a\\pm b)^2 = a^2\\pm 2ab+b^2$，$a^2-b^2 = (a+b)(a-b)$",
            "conclusion_zh": "分解因式先提公因式，再套用公式法或十字相乘，直至每个因式在有理数范围内不可再分",
            "tip_zh": "最易漏掉提取公因式或分解不彻底（如 $(x^2-1)$ 仍可继续拆为 $(x+1)(x-1)$）。",
            "title_en": "Algebraic Identities & Factoring",
            "formula_en": "$(a\\pm b)^2=a^2\\pm 2ab+b^2,\\quad a^2-b^2=(a+b)(a-b)$",
            "conclusion_en": "Factor out the GCD first, then factor completely over the integers.",
            "tip_en": "Do not stop early on difference-of-squares factors such as $x^4-1$.",
        },
        {
            "title_zh": "二次函数顶点式与区间最值",
            "formula_zh": "$y = a(x-h)^2+k\\ (a\\neq 0)$，对称轴 $x = h = -\\frac{b}{2a}$，顶点 $(h, k)$",
            "conclusion_zh": "求闭区间 $[m, n]$ 最值时，比较对称轴 $x=h$ 与区间的位置：在区间内看顶点，在区间外看端点",
            "tip_zh": "抛物线开口方向（$a>0$ 还是 $a<0$）决定顶点是最小值还是最大值。",
            "title_en": "Quadratic Vertex Form & Interval Extrema",
            "formula_en": "$y=a(x-h)^2+k\\ (a\\neq 0),\\quad h=-\\frac{b}{2a}$",
            "conclusion_en": "On $[m,n]$, check whether $h\\in[m,n]$ before choosing vertex vs endpoints.",
            "tip_en": "Sign of $a$ flips whether the vertex gives a minimum ($a>0$) or maximum ($a<0$).",
        },
        {
            "title_zh": "勾股定理与直角三角形射影关系",
            "formula_zh": "$a^2+b^2=c^2$，直角边与斜边高满足 $S=\\frac{1}{2}ab=\\frac{1}{2}ch$",
            "conclusion_zh": "若仅知两边未指明谁是斜边，需分别按“已知斜边”和“同为直角边”两类求解",
            "tip_zh": "常用勾股数 $(3,4,5)$、$(5,12,13)$、$(7,24,25)$、$(8,15,17)$ 及其整数倍。",
            "title_en": "Pythagorean Theorem & Right-Triangle Altitude",
            "formula_en": "$a^2+b^2=c^2,\\quad ab=ch$",
            "conclusion_en": "Split cases when the hypotenuse is not explicitly identified.",
            "tip_en": "Watch for ambiguous triangle configurations where either given side could be the hypotenuse.",
        },
        {
            "title_zh": "圆周角定理与垂径定理",
            "formula_zh": "同弧所对圆周角 $\\alpha = \\frac{1}{2}\\beta$（圆心角），弦长 $L = 2\\sqrt{R^2-d^2}$",
            "conclusion_zh": "直径所对圆周角恒为 $90^\\circ$；一条弦所对的圆周角在优弧与劣弧上互补",
            "tip_zh": "无图求圆内弦对应的圆周角或两平行弦距离时，必防漏掉“同侧/异侧”双解。",
            "title_en": "Inscribed Angle & Chord-Perpendicular Theorems",
            "formula_en": "$\\alpha = \\frac{1}{2}\\beta,\\quad L = 2\\sqrt{R^2-d^2}$",
            "conclusion_en": "Angle subtended by a diameter is $90^\\circ$; parallel chords admit same-side or opposite-side cases.",
            "tip_en": "Always check two-case symmetry when no diagram is provided.",
        },
    ],
    "h_math": [
        {
            "title_zh": "均值不等式与对勾函数最值",
            "formula_zh": "$a+b \\ge 2\\sqrt{ab}\\ (a>0,b>0)$，当且仅当 $a=b$ 时取等号",
            "conclusion_zh": "配凑“和定积最大、积定和最小”时，必须严格验证“一正、二定、三相等”",
            "tip_zh": "若取等条件 $a=b$ 无法在定义域内实现，则不能直接套用 $2\\sqrt{ab}$，须改用函数单调性。",
            "title_en": "AM-GM Inequality",
            "formula_en": "$a+b\\ge 2\\sqrt{ab}\\quad (a,b>0)$",
            "conclusion_en": "Equality holds iff $a=b$; check positivity, constant sum/product, and attainment.",
            "tip_en": "Fall back to monotonicity whenever $a=b$ lies outside the allowed domain.",
        },
        {
            "title_zh": "三角恒等变换与辅助角公式",
            "formula_zh": "$\\sin^2\\alpha+\\cos^2\\alpha=1$，$a\\sin x+b\\cos x=\\sqrt{a^2+b^2}\\sin(x+\\varphi)$",
            "conclusion_zh": "二倍角升幂降幂：$\\cos 2\\alpha = 2\\cos^2\\alpha-1 = 1-2\\sin^2\\alpha$",
            "tip_zh": "由三角函数值反求角时，先按给定区间缩角范围，再结合象限符号定唯一值。",
            "title_en": "Trigonometric Identities & Auxiliary Angle",
            "formula_en": "$a\\sin x+b\\cos x=\\sqrt{a^2+b^2}\\sin(x+\\varphi),\\quad \\cos 2\\alpha=2\\cos^2\\alpha-1$",
            "conclusion_en": "Use double-angle formulas to unify degrees and angles before bounding range.",
            "tip_en": "Always restrict angle quadrants before inverting sine or cosine values.",
        },
        {
            "title_zh": "正弦定理与余弦定理解三角形",
            "formula_zh": "$\\frac{a}{\\sin A}=\\frac{b}{\\sin B}=\\frac{c}{\\sin C}=2R$，$c^2=a^2+b^2-2ab\\cos C$",
            "conclusion_zh": "面积公式 $S=\\frac{1}{2}ab\\sin C$；已知“边边角（SSA）”解三角形时用大边对大角验解个数",
            "tip_zh": "求周长或面积最值优先结合余弦定理与均值不等式 $a^2+b^2\\ge 2ab$。",
            "title_en": "Law of Sines & Law of Cosines",
            "formula_en": "$\\frac{a}{\\sin A}=\\frac{b}{\\sin B}=2R,\\quad c^2=a^2+b^2-2ab\\cos C$",
            "conclusion_en": "Check ambiguous SSA triangle counts using $A+B<\\pi$ and $a>b\\iff A>B$.",
            "tip_en": "Combine the Law of Cosines with AM-GM for perimeter/area extrema.",
        },
        {
            "title_zh": "等差与等比数列通项和前 $n$ 项和",
            "formula_zh": "$S_n = \\frac{n(a_1+a_n)}{2}$，等比（$q\\neq 1$）：$S_n = \\frac{a_1(1-q^n)}{1-q}$",
            "conclusion_zh": "已知 $S_n$ 求 $a_n$ 必分段：$n=1$ 时 $a_1=S_1$，$n\\ge 2$ 时 $a_n=S_n-S_{n-1}$",
            "tip_zh": "等比数列求和前必须单独讨论公比 $q=1$ 的情形，不可直接套用分式公式。",
            "title_en": "Arithmetic & Geometric Series",
            "formula_en": "$S_n=\\frac{n(a_1+a_n)}{2},\\quad S_n=\\frac{a_1(1-q^n)}{1-q}\\ (q\\neq 1)$",
            "conclusion_en": "Check $q=1$ separately for geometric sums and $n=1$ separately for $S_n-S_{n-1}$.",
            "tip_en": "Never divide by $1-q$ without checking $q=1$ first.",
        },
        {
            "title_zh": "平面向量数量积与夹角公式",
            "formula_zh": "$\\vec{a}\\cdot\\vec{b}=|\\vec{a}||\\vec{b}|\\cos\\theta=x_1x_2+y_1y_2$",
            "conclusion_zh": "垂直充要条件 $\\vec{a}\\cdot\\vec{b}=0$；夹角为锐角需 $\\vec{a}\\cdot\\vec{b}>0$ 且排除同向共线",
            "tip_zh": "夹角为钝角同理需 $\\vec{a}\\cdot\\vec{b}<0$ 且排除反向共线。",
            "title_en": "Vector Dot Product & Angle Criteria",
            "formula_en": "$\\vec{a}\\cdot\\vec{b}=|\\vec{a}||\\vec{b}|\\cos\\theta=x_1x_2+y_1y_2$",
            "conclusion_en": "Acute angle requires $\\vec{a}\\cdot\\vec{b}>0$ AND non-collinear same-direction exclusion.",
            "tip_en": "Zero dot product gives perpendicularity; exclude $\\theta=0,\\pi$ for strict acute/obtuse.",
        },
    ],
    "j_phys": [
        {
            "title_zh": "密度、压强与阿基米德浮力公式",
            "formula_zh": "$\\rho = \\frac{m}{V}$，$p = \\frac{F}{S}$，$p_{\\text{液}}=\\rho_{\\text{液}}gh$，$F_{\\text{浮}}=\\rho_{\\text{液}}gV_{\\text{排}}$",
            "conclusion_zh": "液体压强只取决于液体密度与深度 $h$（液面到研究点的竖直距离），与容器形状无关",
            "tip_zh": "注意“深度 $h$”是从自由液面往下量，不是容器底部往上量的高度。",
            "title_en": "Density, Hydrostatic Pressure & Buoyancy",
            "formula_en": "$\\rho=\\frac{m}{V},\\quad p=\\rho_{\\text{liq}}gh,\\quad F_b=\\rho_{\\text{liq}}gV_{\\text{disp}}$",
            "conclusion_en": "Hydrostatic pressure depends only on fluid density and vertical depth $h$ below the free surface.",
            "tip_en": "Measure $h$ downward from the free surface, never upward from the bottom.",
        },
        {
            "title_zh": "功、功率与机械效率",
            "formula_zh": "$W = Fs$，$P = \\frac{W}{t} = Fv$，$\\eta = \\frac{W_{\\text{有用}}}{W_{\\text{总}}}\\times 100\\%$",
            "conclusion_zh": "物体在力的方向上没有移动距离（如垂直搬重物水平行走）时，该力做功为零",
            "tip_zh": "使用动滑轮组时，额外功包含动滑轮重力及摩擦，$s = n h$ 别数错承担物重的绳子段数 $n$。",
            "title_en": "Work, Power & Mechanical Efficiency",
            "formula_en": "$W=Fs,\\quad P=\\frac{W}{t}=Fv,\\quad \\eta=\\frac{W_{\\text{useful}}}{W_{\\text{total}}}\\times 100\\%$",
            "conclusion_en": "A force perpendicular to displacement does zero work; pulley travel obeys $s=nh$.",
            "tip_en": "Count supporting rope segments $n$ carefully on movable pulleys.",
        },
        {
            "title_zh": "欧姆定律与串并联电路规律",
            "formula_zh": "$I = \\frac{U}{R}$，串联 $R_{\\text{总}}=R_1+R_2$，并联 $\\frac{1}{R_{\\text{总}}}=\\frac{1}{R_1}+\\frac{1}{R_2}$",
            "conclusion_zh": "电阻是导体本身属性，与 $U, I$ 无关（不可说“$R$ 与 $U$ 成正比”）；串联分压、并联分流",
            "tip_zh": "滑片移动引起电阻变化时，优先判断并联支路电压是否恒定再看干路电流。",
            "title_en": "Ohm's Law & Series/Parallel Rules",
            "formula_en": "$I=\\frac{U}{R},\\quad R_s=R_1+R_2,\\quad \\frac{1}{R_p}=\\frac{1}{R_1}+\\frac{1}{R_2}$",
            "conclusion_en": "Resistance is an intrinsic property; series divides voltage, parallel divides current.",
            "tip_en": "Never claim resistance increases proportionally with voltage for an ohmic resistor.",
        },
        {
            "title_zh": "电功、电功率与焦耳定律",
            "formula_zh": "$W = UIt$，$P = UI = \\frac{U^2}{R} = I^2R$，$Q = I^2Rt$",
            "conclusion_zh": "实际功率决定灯泡亮度；纯电阻电路中 $W = Q$，非纯电阻电路必用 $Q=I^2Rt$ 算发热",
            "tip_zh": "额定功率相同的两灯串联比较亮度时用 $P=I^2R$，并联时用 $P=\\frac{U^2}{R}$。",
            "title_en": "Electrical Power & Joule Heating",
            "formula_en": "$W=UIt,\\quad P=UI,\\quad Q=I^2Rt$",
            "conclusion_en": "Brightness follows actual power $P_{\\text{actual}}$; use $Q=I^2Rt$ for heat.",
            "tip_en": "Compare series bulbs via $I^2R$ and parallel bulbs via $U^2/R$.",
        },
        {
            "title_zh": "比热容与热平衡计算",
            "formula_zh": "$Q_{\\text{吸}} = cm\\Delta t$，$q = \\frac{Q_{\\text{放}}}{m}$，$\\eta_{\\text{热}} = \\frac{Q_{\\text{吸}}}{Q_{\\text{放}}}$",
            "conclusion_zh": "注意区分“升高了 $\\Delta t$”与“升高到 $t_{\\text{末}}$”；标准大气压下水沸腾最高到 $100^\\circ\\text{C}$",
            "tip_zh": "算水升温问题时，若初温加上 $\\Delta t$ 超过 $100^\\circ\\text{C}$，末温必须截断在 $100^\\circ\\text{C}$。",
            "title_en": "Specific Heat & Thermal Balance",
            "formula_en": "$Q=cm\\Delta t,\\quad \\eta=\\frac{Q_{\\text{absorbed}}}{Q_{\\text{released}}}$",
            "conclusion_en": "Distinguish temperature rise $\\Delta t$ from final temperature; cap liquid water at $100^\\circ\\text{C}$ at 1 atm.",
            "tip_en": "Read 'raised by' vs 'raised to' carefully in calorimetry word problems.",
        },
    ],
    "h_phys": [
        {
            "title_zh": "匀变速直线运动四大核心公式",
            "formula_zh": "$v = v_0+at$，$x = v_0t+\\frac{1}{2}at^2$，$v^2-v_0^2=2ax$，$\\Delta x = aT^2$",
            "conclusion_zh": "刹车/竖直上抛类减速问题必先求停下时间 $t_{\\text{停}}=\\frac{v_0}{|a|}$，防止时间越界反走",
            "tip_zh": "若给定时间 $t > t_{\\text{停}}$，位移必须按 $t_{\\text{停}}$ 计算而非直接代入 $t$。",
            "title_en": "Uniformly Accelerated Kinematics",
            "formula_en": "$v=v_0+at,\\quad x=v_0t+\\frac{1}{2}at^2,\\quad v^2-v_0^2=2ax$",
            "conclusion_en": "For braking motion, always compute $t_{\\text{stop}}=v_0/|a|$ before plugging in $t$.",
            "tip_en": "Clamp $t$ at $t_{\\text{stop}}$ so a braking car does not reverse direction.",
        },
        {
            "title_zh": "牛顿第二定律与圆周运动临界条件",
            "formula_zh": "$F_{\\text{合}} = ma$，$F_{\\text{向}} = m\\frac{v^2}{r} = m\\omega^2 r$",
            "conclusion_zh": "竖直面圆周最高点：轻绳/外轨最小速度 $v_{\\min}=\\sqrt{gR}$，轻杆/双轨最小速度可为 $0$",
            "tip_zh": "圆周运动中的“向心力”是合力的效果，画受力图时切勿额外画一个向心力。",
            "title_en": "Newton's Second Law & Circular Motion",
            "formula_en": "$F_{\\text{net}}=ma,\\quad F_c=m\\frac{v^2}{r}=m\\omega^2 r$",
            "conclusion_en": "At top of vertical circle: $v_{\\min}=\\sqrt{gR}$ for strings, $v_{\\min}=0$ for rigid rods.",
            "tip_en": "Never draw centripetal force as a separate physical force on a free-body diagram.",
        },
        {
            "title_zh": "动能定理与动量守恒定律",
            "formula_zh": "$W_{\\text{合}} = \\frac{1}{2}mv_2^2 - \\frac{1}{2}mv_1^2$，$m_1v_1+m_2v_2 = m_1v_1'+m_2v_2'$",
            "conclusion_zh": "完全非弹性碰撞损失机械能最多（共速 $v_{\\text{共}}$）；弹性碰撞同时满足动量与动能守恒",
            "tip_zh": "动量守恒表达式是矢量式，代入一维速度前先定正方向，反向速度取负号。",
            "title_en": "Work-Energy Theorem & Momentum Conservation",
            "formula_en": "$W_{\\text{net}}=\\Delta E_k,\\quad m_1v_1+m_2v_2=m_1v_1'+m_2v_2'$",
            "conclusion_en": "Inelastic collision maximizes energy loss at common velocity; elastic conserves both $p$ and $E_k$.",
            "tip_en": "Momentum is a vector: keep signs consistent with your chosen positive axis.",
        },
        {
            "title_zh": "万有引力与天体运行规律",
            "formula_zh": "$G\\frac{Mm}{r^2} = m\\frac{v^2}{r} = m\\omega^2 r = m\\left(\\frac{2\\pi}{T}\\right)^2 r$",
            "conclusion_zh": "“高轨低速大周期”：轨道半径 $r$ 越大，$v, \\omega, a$ 越小，$T$ 越大；黄金代换 $GM = gR^2$",
            "tip_zh": "注意“轨道半径 $r = R+h$”与“地球半径 $R$”不可混淆。",
            "title_en": "Universal Gravitation & Orbital Mechanics",
            "formula_en": "$G\\frac{Mm}{r^2}=m\\frac{v^2}{r}=m\\omega^2r,\\quad GM=gR^2$",
            "conclusion_en": "Higher orbits ($r=R+h$) have lower speed/acceleration and longer period $T$.",
            "tip_en": "Distinguish orbital radius $r=R+h$ from planetary radius $R$.",
        },
        {
            "title_zh": "带电粒子在磁场中的圆周偏转与法拉第电磁感应",
            "formula_zh": "$qvB = m\\frac{v^2}{R}\\Rightarrow R=\\frac{mv}{qB},\\ T=\\frac{2\\pi m}{qB}$；$E = n\\frac{\\Delta\\Phi}{\\Delta t} = BLv$",
            "conclusion_zh": "偏转周期 $T$ 与速率 $v$ 无关，只取决于比荷 $q/m$ 与磁感应强度 $B$；感应电量 $q = n\\frac{\\Delta\\Phi}{R_{\\text{总}}}$",
            "tip_zh": "求某段时间内通过截面的电荷量 $q$ 用平均电动势 $\\bar{E}=n\\Delta\\Phi/\\Delta t$，不可用瞬时值。",
            "title_en": "Lorentz Deflection & Faraday's Law",
            "formula_en": "$R=\\frac{mv}{qB},\\ T=\\frac{2\\pi m}{qB};\\quad E=n\\frac{\\Delta\\Phi}{\\Delta t}=BLv$",
            "conclusion_en": "Cyclotron period is speed-independent; transferred charge obeys $q=n\\Delta\\Phi/R_{\\text{total}}$.",
            "tip_en": "Use average EMF, not instantaneous EMF, when computing total induced charge.",
        },
    ],
    "j_chem": [
        {
            "title_zh": "质量守恒定律与化学方程式计算",
            "formula_zh": "$\\sum m_{\\text{反应物}} = \\sum m_{\\text{生成物}}$，质量比 $=$ 相对分子质量 $\\times$ 化学计量数之比",
            "conclusion_zh": "反应前后原子种类、数目、总质量不变；分子总数和物质种类可能改变",
            "tip_zh": "代入方程式计算的必须是纯净物的质量，含杂质的原料质量要先乘纯度。",
            "title_en": "Conservation of Mass & Stoichiometry",
            "formula_en": "$\\sum m_{\\text{reactants}} = \\sum m_{\\text{products}}$",
            "conclusion_en": "Atom types, atom counts, and total mass stay invariant; convert impure mass to pure mass first.",
            "tip_en": "Never plug raw impure sample mass directly into a stoichiometric proportion.",
        },
        {
            "title_zh": "溶质质量分数与溶液稀释配制",
            "formula_zh": "$w = \\frac{m_{\\text{溶质}}}{m_{\\text{溶液}}}\\times 100\\%$，$m_{\\text{浓}} w_{\\text{浓}} = m_{\\text{稀}} w_{\\text{稀}}$",
            "conclusion_zh": "溶液稀释前后溶质质量守恒；饱和溶液质量分数受溶解度限制 $w_{\\text{饱和}}=\\frac{S}{100+S}\\times 100\\%$",
            "tip_zh": "计算反应后溶液质量时，别忘了减去生成的气体或沉淀质量。",
            "title_en": "Mass Fraction & Solution Dilution",
            "formula_en": "$w=\\frac{m_{\\text{solute}}}{m_{\\text{solution}}}\\times 100\\%,\\quad w_{\\text{sat}}=\\frac{S}{100+S}\\times 100\\%$",
            "conclusion_en": "Solute mass is conserved on dilution; subtract evolved gas or precipitate from final solution mass.",
            "tip_en": "Remember the denominator in saturation is $100+S$, not $100$.",
        },
        {
            "title_zh": "化合价规则与化学式书写",
            "formula_zh": "化合物中各元素正负化合价代数和 $= 0$，单质元素化合价 $= 0$",
            "conclusion_zh": "熟记常见根价：$\\text{OH}^-(-1),\\ \\text{NO}_3^-(-1),\\ \\text{SO}_4^{2-}(-2),\\ \\text{CO}_3^{2-}(-2),\\ \\text{NH}_4^+(+1)$",
            "tip_zh": "同种元素在同一化合物中也可显不同价态（如 $\\text{NH}_4\\text{NO}_3$ 中氮为 $-3$ 与 $+5$）。",
            "title_en": "Oxidation States & Chemical Formulas",
            "formula_en": "$\\sum (\\text{oxidation number}) = 0$ in neutral compounds",
            "conclusion_en": "Check polyatomic ion charges carefully when balancing subscripts.",
            "tip_en": "One element can hold two oxidation states in the same salt (e.g. $\\text{NH}_4\\text{NO}_3$).",
        },
        {
            "title_zh": "常见气体制取与净化检验装置",
            "formula_zh": "氧气 $\\text{O}_2$（高锰酸钾加热 / 过氧化氢催化），二氧化碳 $\\text{CO}_2$（大理石 + 稀盐酸）",
            "conclusion_zh": "选发生装置看“反应物状态与反应条件”，选收集装置看“气体密度与水溶性”",
            "tip_zh": "实验室制 $\\text{CO}_2$ 不用稀硫酸（生成微溶 $\\text{CaSO}_4$ 覆盖阻断反应）也不用浓盐酸（挥发 $\\text{HCl}$）。",
            "title_en": "Gas Preparation & Collection Setup",
            "formula_en": "$\\text{CaCO}_3 + 2\\text{HCl} \\to \\text{CaCl}_2 + \\text{H}_2\\text{O} + \\text{CO}_2\\uparrow$",
            "conclusion_en": "Match generator to reactant phase/temperature and collector to gas density/solubility.",
            "tip_en": "Avoid $\\text{H}_2\\text{SO}_4$ with $\\text{CaCO}_3$ because $\\text{CaSO}_4$ passivates the surface.",
        },
        {
            "title_zh": "酸碱盐复分解与金属活动性顺序",
            "formula_zh": "$\\text{K, Ca, Na, Mg, Al, Zn, Fe, Sn, Pb, (H), Cu, Hg, Ag, Pt, Au}$",
            "conclusion_zh": "铁与稀酸或硫酸铜发生置换反应后生成亚铁盐（$\\text{Fe}^{2+}$，浅绿色），不是 $\\text{Fe}^{3+}$",
            "tip_zh": "检验 $\\text{Cl}^-$ 用 $\\text{AgNO}_3$ + 稀 $\\text{HNO}_3$，检验 $\\text{SO}_4^{2-}$ 先加稀盐酸排除 $\\text{Ag}^+$ 和 $\\text{CO}_3^{2-}$ 干扰。",
            "title_en": "Metal Activity Series & Double Displacement",
            "formula_en": "$\\text{Fe} + \\text{CuSO}_4 \\to \\text{FeSO}_4 + \\text{Cu}$",
            "conclusion_en": "Iron displacement in acid or salt yields $\\text{Fe}^{2+}$ (light green), not $\\text{Fe}^{3+}$.",
            "tip_en": "Acidify before testing $\\text{SO}_4^{2-}$ with $\\text{BaCl}_2$ to rule out $\\text{CO}_3^{2-}$ and $\\text{Ag}^+$.",
        },
    ],
    "h_chem": [
        {
            "title_zh": "物质的量核心换算网络",
            "formula_zh": "$n = \\frac{m}{M} = \\frac{N}{N_A} = cV = \\frac{V}{V_m}\\ (\\text{标况气态})$",
            "conclusion_zh": "浓溶液配制稀释遵循 $c_1V_1 = c_2V_2$，质量分数与物质的量浓度换算 $c = \\frac{1000\\rho w}{M}$",
            "tip_zh": "涉及 $\\text{N}_\\text{A}$ 选择题先核三点：条件是否标况、状态是否气态、微粒是否发生水解或电离。",
            "title_en": "Mole & Molarity Conversions",
            "formula_en": "$n=\\frac{m}{M}=\\frac{N}{N_A}=cV=\\frac{V}{V_m},\\quad c=\\frac{1000\\rho w}{M}$",
            "conclusion_en": "Verify STP, gas phase, and incomplete dissociation/hydrolysis for $N_A$ particle counts.",
            "tip_en": "Do not confuse solution volume $V$ with solvent volume.",
        },
        {
            "title_zh": "化学平衡常数 $K$ 与转化率分析",
            "formula_zh": "$a\\text{A}(g)+b\\text{B}(g) \\rightleftharpoons c\\text{C}(g)+d\\text{D}(g)$，$K = \\frac{c^c(\\text{C})c^d(\\text{D})}{c^a(\\text{A})c^b(\\text{B})}$",
            "conclusion_zh": "固体与纯液体浓度视为常数不写入 $K$ 表达式；三段式（始、变、平）求解平衡分压 $K_p$ 与转化率",
            "tip_zh": "升温吸热方向移动导致 $K$ 增大；等温下增压只移平衡不改 $K$。",
            "title_en": "Equilibrium Constant & ICE Table",
            "formula_en": "$K=\\frac{c^c(\\text{C})c^d(\\text{D})}{c^a(\\text{A})c^b(\\text{B})}$ (gases/aqueous only)",
            "conclusion_en": "Omit pure solids and liquids from $K$; use ICE tables for $K_p$ and conversion.",
            "tip_en": "Pressure shifts equilibrium without changing $K$ at fixed temperature.",
        },
        {
            "title_zh": "三大守恒与溶液 $\\text{pH}$ / $K_{sp}$",
            "formula_zh": "水电离 $K_w = c(\\text{H}^+)\\cdot c(\\text{OH}^-)=10^{-14}\\ (25^\\circ\\text{C})$，$K_{sp}(\\text{AB}) = c(\\text{A}^+)c(\\text{B}^-)$",
            "conclusion_zh": "电荷守恒列正负离子浓度（乘各自电荷绝对值）；物料守恒按初始溶质原子配比列式",
            "tip_zh": "酸碱混合先判过量再算 $\\text{pH}$，强酸稀释只能无限趋近 $7$ 不可越过。",
            "title_en": "Charge/Mass Balance, $K_w$ & $K_{sp}$",
            "formula_en": "$K_w=[\\text{H}^+][\\text{OH}^-]=10^{-14}\\ (25^\\circ\\text{C}),\\quad Q_c > K_{sp}\\Rightarrow\\text{precipitate}$",
            "conclusion_en": "Multiply each ion concentration by its charge magnitude in charge balance.",
            "tip_en": "Check limiting reagent first when mixing acids and bases.",
        },
        {
            "title_zh": "电化学原电池与电解池电极判断",
            "formula_zh": "原电池：负极失电子氧化，正极得电子还原；电解池：阳极氧化，阴极还原",
            "conclusion_zh": "外电路电子流向“负$\\to$正（阳$\\to$阴）”；内电路阳离子移向正极（或阴极）",
            "tip_zh": "写电极反应式必核电解质环境（酸性补 $\\text{H}^+/\\text{H}_2\\text{O}$，碱性补 $\\text{OH}^-/\\text{H}_2\\text{O}$）。",
            "title_en": "Galvanic & Electrolytic Cells",
            "formula_en": "Anode: oxidation ($-e^-$); Cathode: reduction ($+e^-$)",
            "conclusion_en": "Cations migrate toward the cathode (electrolytic) or positive pole (galvanic) inside the cell.",
            "tip_en": "Match balancing species ($\\text{H}^+$ vs $\\text{OH}^-$) to electrolyte pH.",
        },
        {
            "title_zh": "盖斯定律与热化学反应热计算",
            "formula_zh": "$\\Delta H = \\sum E_{\\text{断键}} - \\sum E_{\\text{成键}} = \\sum \\Delta H_{\\text{生成物}} - \\sum \\Delta H_{\\text{反应物}}$",
            "conclusion_zh": "方程式系数加倍时 $\\Delta H$ 同倍放大，逆反应 $\\Delta H$ 符号取反；标注物质聚集状态 $(g/l/s)$",
            "tip_zh": "由燃烧热求 $\\Delta H$ 时记住公式与键能恰好反号：$\\Delta H = \\sum \\Delta H_{\\text{燃,反应物}} - \\sum \\Delta H_{\\text{燃,生成物}}$。",
            "title_en": "Hess's Law & Reaction Enthalpy",
            "formula_en": "$\\Delta H = \\sum E_{\\text{broken}} - \\sum E_{\\text{formed}}$",
            "conclusion_en": "Scale $\\Delta H$ with coefficients, flip sign on reversal, and include $(g/l/s)$ states.",
            "tip_en": "Remember combustion-enthalpy sign is opposite to bond-energy summation.",
        },
    ],
    "h_bio": [
        {
            "title_zh": "光合作用与细胞呼吸速率关系",
            "formula_zh": "$P_{\\text{总}} = P_{\\text{净}} + R_{\\text{呼吸}}$，$\\text{C}_6\\text{H}_{12}\\text{O}_6 + 6\\text{O}_2 + 6\\text{H}_2\\text{O} \\to 6\\text{CO}_2 + 12\\text{H}_2\\text{O} + \\text{能量}$",
            "conclusion_zh": "无氧呼吸产物为酒精$+\\text{CO}_2$ 或乳酸（均不彻底释放能量，只在细胞质基质进行）",
            "tip_zh": "光补偿点时叶肉细胞光合速率大于其自身呼吸速率（因存在根/茎等非光合细胞）。",
            "title_en": "Photosynthesis & Cellular Respiration",
            "formula_en": "$P_{\\text{gross}} = P_{\\text{net}} + R_{\\text{resp}}$",
            "conclusion_en": "Anaerobic fermentation occurs only in the cytosol; whole-plant compensation implies mesophyll $P>R$.",
            "tip_en": "Distinguish mesophyll cells from whole-plant gas exchange at the compensation point.",
        },
        {
            "title_zh": "DNA 半保留复制与碱基互补配对",
            "formula_zh": "$A=T,\\ G=C$；复制 $n$ 次后含母链的 DNA 占 $\\frac{2}{2^n}$，需游离脱氧核苷酸 $(2^n-1)m$",
            "conclusion_zh": "计算“第 $n$ 次复制”所需游离碱基数用 $2^{n-1}m$，计算“共 $n$ 次复制”用 $(2^n-1)m$",
            "tip_zh": "PCR 引物扩增 $n$ 轮共产生 $2^n$ 个片段，需要引物总数为 $2^{n+1}-2$ 条。",
            "title_en": "DNA Replication & PCR Stoichiometry",
            "formula_en": "$A=T,\\ G=C;\\quad \\text{dNTPs for } n \\text{ rounds} = (2^n-1)m$",
            "conclusion_en": "Distinguish 'during round $n$' ($2^{n-1}m$) from 'cumulative $n$ rounds' ($(2^n-1)m$).",
            "tip_en": "Total PCR primers consumed over $n$ cycles equal $2^{n+1}-2$.",
        },
        {
            "title_zh": "遗传分离比、自由组合与哈代-温伯格定律",
            "formula_zh": "$p + q = 1$，$p^2 + 2pq + q^2 = 1$（理想自由交配平衡群体）",
            "conclusion_zh": "显性纯合致死时 $F_2$ 分离比变为 $2:1$；双杂合自交 $9:3:3:1$ 变型（$9:7$、$12:3:1$ 等）必查互作类型",
            "tip_zh": "伴 X 隐性遗传特征：“女病父必病、母病子必病”；系谱图先排伴 Y 再判显隐。",
            "title_en": "Mendelian Ratios & Hardy-Weinberg Equilibrium",
            "formula_en": "$p+q=1,\\quad p^2+2pq+q^2=1$",
            "conclusion_en": "Verify lethal alleles ($2:1$) and epistasis ($9:7, 12:3:1$); apply X-linked rules on pedigrees.",
            "tip_en": "Exclude Y-linkage first, then determine dominance before testing autosomal vs X-linked.",
        },
        {
            "title_zh": "有丝分裂与减数分裂染色体/DNA 数量变化",
            "formula_zh": "减Ⅰ后期同源染色体分离、非同源自由组合；减Ⅱ后期着丝粒分裂、姐妹染色单体分开",
            "conclusion_zh": "着丝粒分裂发生于有丝后期和减Ⅱ后期，此时染色体数加倍而核 DNA 数不变",
            "tip_zh": "一个精原细胞减数分裂产生 $2$ 种（$4$ 个）精子，一个卵原细胞只产生 $1$ 种（$1$ 个）卵细胞。",
            "title_en": "Mitosis vs Meiosis Chromosome Counts",
            "formula_en": "Anaphase II / Mitotic Anaphase: centromere split $\\Rightarrow 2n$ chromatids become $2n$ chromosomes",
            "conclusion_en": "Homologs separate in Anaphase I; sister chromatids separate in Anaphase II without DNA replication.",
            "tip_en": "One primary oocyte yields 1 ovum + 3 polar bodies, not 4 functional gametes.",
        },
        {
            "title_zh": "生态系统能量传递效率与种群增长",
            "formula_zh": "能量传递效率 $10\\%\\text{–}20\\%$，$K/2$ 时种群增长速率最大（S 型曲线）",
            "conclusion_zh": "“至少消耗生产者”按 $20\\%$ 最短食物链计算；“最多消耗”按 $10\\%$ 最长食物链计算",
            "tip_zh": "流入某一营养级的总能量指其同化量（摄入量 $-$ 粪便量），粪便属于上一营养级同化量。",
            "title_en": "Trophic Energy Transfer & Logistic Growth",
            "formula_en": "$\\text{Transfer efficiency } 10\\%\\text{–}20\\%;\\quad \\text{Max } dN/dt \\text{ at } N = K/2$",
            "conclusion_en": "Assimilated energy equals intake minus feces (feces belong to the previous trophic level).",
            "tip_en": "Use $20\\%$ + shortest chain for minimum producer requirement and $10\\%$ + longest for maximum.",
        },
    ],
    "u_calc": [
        {
            "title_zh": "两个重要极限与泰勒展开",
            "formula_zh": "$\\lim_{x\\to 0}\\frac{\\sin x}{x}=1$，$\\lim_{x\\to\\infty}\\left(1+\\frac{1}{x}\\right)^x=e$，$e^x=1+x+\\frac{x^2}{2!}+\\cdots$",
            "conclusion_zh": "遇 $1^\\infty$ 型幂指极限直接化为 $\\exp\\left(\\lim f(x)\\ln g(x)\\right)$ 或 $\\exp\\left(\\lim [g(x)-1]f(x)\\right)$",
            "tip_zh": "加减项消去时切勿用一阶等价无穷小，应展开泰勒公式至首项不抵消阶数。",
            "title_en": "Fundamental Limits & Taylor Expansions",
            "formula_en": "$\\lim_{x\\to 0}\\frac{\\sin x}{x}=1,\\quad \\lim_{x\\to\\infty}(1+\\tfrac{1}{x})^x=e$",
            "conclusion_en": "Rewrite $1^\\infty$ forms via $\\exp(\\lim (g(x)-1)f(x))$; expand Taylor terms past leading cancellations.",
            "tip_en": "Keep higher-order Taylor terms whenever leading terms cancel in differences.",
        },
        {
            "title_zh": "中值定理与导数求极值",
            "formula_zh": "拉格朗日中值定理：$f(b)-f(a)=f'(\\xi)(b-a)\\ (\\xi\\in(a,b))$",
            "conclusion_zh": "驻点 $f'(x_0)=0$ 与不可导点均可能是极值点；拐点还需左右 $f''(x)$ 变号",
            "tip_zh": "验证区间端点与不可导点（如 $x=0$ 处的 $|x|$）是最容易丢分的环节。",
            "title_en": "Mean Value Theorem & Extrema",
            "formula_en": "$f(b)-f(a)=f'(\\xi)(b-a),\\quad \\xi\\in(a,b)$",
            "conclusion_en": "Test both stationary points ($f'=0$) and non-differentiable points plus endpoints.",
            "tip_en": "Check non-differentiable cusps like $|x|$ at $x=0$.",
        },
        {
            "title_zh": "分部积分与定积分对称性",
            "formula_zh": "$\\int u\\,dv = uv - \\int v\\,du$，对称区间 $[-a,a]$ 奇函数积分为 $0$",
            "conclusion_zh": "选 $u$ 顺序记忆“反对幂指三”（反三角、对数优先作 $u$，三角、指数优先凑 $dv$）",
            "tip_zh": "积分出现对称区间或 $\\sin x / (\\sin x + \\cos x)$ 结构先验奇偶性与区间再现公式。",
            "title_en": "Integration by Parts & Symmetry",
            "formula_en": "$\\int u\\,dv = uv - \\int v\\,du;\\quad \\int_{-a}^a f_{\\text{odd}}(x)\\,dx = 0$",
            "conclusion_en": "Choose $u$ via LIATE; check even/odd symmetry on $[-a,a]$ before integrating.",
            "tip_en": "Verify domain continuity across $[-a,a]$ before applying odd-symmetry cancellation.",
        },
        {
            "title_zh": "变限积分求导与一阶线性微分方程",
            "formula_zh": "$\\frac{d}{dx}\\int_{a(x)}^{b(x)} f(t)\\,dt = f(b(x))b'(x) - f(a(x))a'(x)$",
            "conclusion_zh": "被积函数含变量 $x$ 时，必须先换元将 $x$ 移出被积表达式再求导",
            "tip_zh": "一阶线性微分方程 $y'+P(x)y=Q(x)$ 通解因子为 $\\mu(x)=e^{\\int P(x)dx}$，注意 $+C$ 位置。",
            "title_en": "Leibniz Rule & Linear First-Order ODE",
            "formula_en": "$\\frac{d}{dx}\\int_{a(x)}^{b(x)} f(t)\\,dt = f(b(x))b'(x)-f(a(x))a'(x)$",
            "conclusion_en": "Substitute $x$ out of the integrand before differentiating parameter-dependent integrals.",
            "tip_en": "Multiply $C$ by $e^{-\\int P(x)dx}$, do not add $+C$ outside the exponential.",
        },
        {
            "title_zh": "无穷级数审敛与幂级数收敛域",
            "formula_zh": "$p$-级数 $\\sum \\frac{1}{n^p}$ 当 $p>1$ 收敛、$p\\le 1$ 发散；收敛半径 $R=\\lim |\\frac{a_n}{a_{n+1}}|$",
            "conclusion_zh": "一般项 $\\lim u_n \\neq 0$ 必发散，但 $\\lim u_n = 0$ 未必收敛（如调和级数 $\\sum \\frac{1}{n}$）",
            "tip_zh": "交错级数判条件收敛：先验绝对值级数是否发散，再验莱布尼茨单调递减趋零。",
            "title_en": "Series Convergence Tests & Power Series",
            "formula_en": "$\\sum_{n=1}^\\infty \\frac{1}{n^p}$ converges iff $p>1$;\\quad $R = \\lim_{n\\to\\infty}\\left|\\frac{a_n}{a_{n+1}}\\right|$",
            "conclusion_en": "Check endpoints $x=x_0\\pm R$ separately; $\\lim u_n=0$ is necessary, not sufficient.",
            "tip_en": "Test absolute convergence before applying the alternating series test.",
        },
    ],
    "u_linalg": [
        {
            "title_zh": "行列式数乘与伴随矩阵核心公式",
            "formula_zh": "$|kA| = k^n |A|$，$AA^* = A^*A = |A|E$，$|A^*| = |A|^{n-1}$",
            "conclusion_zh": "数乘 $k$ 作用于 $n$ 阶矩阵是每一行都乘 $k$，故行列式提出 $k^n$ 而非 $k$",
            "tip_zh": "当 $|A|\\neq 0$ 时，$A^{-1}=\\frac{1}{|A|}A^*$ 且 $(A^*)^{-1}=\\frac{1}{|A|}A$。",
            "title_en": "Determinant Scaling & Adjugate Matrix",
            "formula_en": "$\\det(kA)=k^n\\det(A),\\quad A\\operatorname{adj}(A)=\\det(A)I,\\quad \\det(\\operatorname{adj}(A))=(\\det A)^{n-1}$",
            "conclusion_en": "Scaling an $n\\times n$ matrix multiplies its determinant by $k^n$, not $k$.",
            "tip_en": "Verify matrix order $n$ before writing $k^n$.",
        },
        {
            "title_zh": "秩-零化度定理与方程组解的结构",
            "formula_zh": "$r(A) + \\dim(\\ker A) = n$，$r(AB)\\le \\min(r(A), r(B))$",
            "conclusion_zh": "非齐次通解 $=$ 特解 $+$ 对应齐次通解；$Ax=b$ 有解充要条件为 $r(A)=r(A|b)$",
            "tip_zh": "两个特解之差 $\\eta_1-\\eta_2$ 必为齐次方程 $Ax=0$ 的解，可直接用于构造基础解系。",
            "title_en": "Rank-Nullity & Linear Systems",
            "formula_en": "$\\operatorname{rank}(A)+\\operatorname{nullity}(A)=n,\\quad \\operatorname{rank}(AB)\\le\\min(\\operatorname{rank}A,\\operatorname{rank}B)$",
            "conclusion_en": "$Ax=b$ is consistent iff $\\operatorname{rank}(A)=\\operatorname{rank}(A\\mid b)$; general solution is $x_p + x_h$.",
            "tip_en": "Differences of two particular solutions satisfy the homogeneous system $Ax=0$.",
        },
        {
            "title_zh": "特征值与矩阵迹、行列式关系",
            "formula_zh": "$\\sum_{i=1}^n \\lambda_i = \\operatorname{tr}(A) = \\sum a_{ii}$，$\\prod_{i=1}^n \\lambda_i = |A|$",
            "conclusion_zh": "若 $A$ 有特征值 $\\lambda$，则 $f(A)$ 有特征值 $f(\\lambda)$，$A^{-1}$ 有特征值 $\\lambda^{-1}$",
            "tip_zh": "相似矩阵具有相同的特征多项式、特征值、迹、行列式与秩，但特征向量不一定相同。",
            "title_en": "Eigenvalues, Trace & Determinant",
            "formula_en": "$\\sum \\lambda_i = \\operatorname{tr}(A),\\quad \\prod \\lambda_i = \\det(A)$",
            "conclusion_en": "Similar matrices share eigenvalues, trace, determinant, and rank; $f(A)$ has eigenvalues $f(\\lambda)$.",
            "tip_en": "Watch algebraic vs geometric multiplicity when checking diagonalizability.",
        },
        {
            "title_zh": "实对称矩阵正交对角化与施密特正交化",
            "formula_zh": "$A^T=A \\Rightarrow Q^T A Q = \\Lambda$（$Q^TQ=E$），$\\beta_2 = \\alpha_2 - \\frac{\\langle\\alpha_2,\\beta_1\\rangle}{\\langle\\beta_1,\\beta_1\\rangle}\\beta_1$",
            "conclusion_zh": "不同特征值对应的特征向量天然正交，只需在重特征值子空间内做正交化再全体单位化",
            "tip_zh": "单位化时分母是向量模长 $\\|\\beta\\| = \\sqrt{\\beta^T\\beta}$，别漏开根号。",
            "title_en": "Orthogonal Diagonalization & Gram-Schmidt",
            "formula_en": "$A^T=A\\Rightarrow Q^TAQ=\\Lambda,\\quad \\beta_2=\\alpha_2-\\frac{\\langle\\alpha_2,\\beta_1\\rangle}{\\langle\\beta_1,\\beta_1\\rangle}\\beta_1$",
            "conclusion_en": "Distinct-eigenvalue eigenvectors are already orthogonal; orthonormalize within repeated eigenspaces.",
            "tip_en": "Normalize by vector norm $\\|\\beta\\|$, not squared norm $\\|\\beta\\|^2$.",
        },
        {
            "title_zh": "二次型规范形与正定性判别",
            "formula_zh": "$f(x)=x^T A x$（$A^T=A$），正定 $\\iff$ 所有特征值 $\\lambda_i>0 \\iff$ 各阶顺序主子式 $>0$",
            "conclusion_zh": "二次型矩阵 $A$ 必须写成对称阵（交叉项 $2a_{ij}x_ix_j$ 系数平分给 $a_{ij}$ 与 $a_{ji}$）",
            "tip_zh": "合同变换保留正负惯性指数，不保留特征值数值本身。",
            "title_en": "Quadratic Forms & Positive Definiteness",
            "formula_en": "$f(x)=x^TAx\\ (A^T=A)\\text{ is positive definite}\\iff \\lambda_i>0\\ \\forall i$",
            "conclusion_en": "Split cross-term coefficients equally ($a_{ij}=a_{ji}=c_{ij}/2$) to form the symmetric matrix.",
            "tip_en": "Congruence preserves inertia (signs of eigenvalues), not eigenvalue magnitudes.",
        },
    ],
    "u_prob": [
        {
            "title_zh": "全概率公式与贝叶斯公式",
            "formula_zh": "$P(A) = \\sum_i P(B_i)P(A|B_i)$，$P(B_k|A) = \\frac{P(B_k)P(A|B_k)}{\\sum_i P(B_i)P(A|B_i)}$",
            "conclusion_zh": "使用前必须确认 $\\{B_i\\}$ 构成样本空间的互斥完备划分",
            "tip_zh": "分清“已知因求果”$P(A|B)$ 与“已知果溯因”$P(B|A)$，切勿把条件与结果颠倒。",
            "title_en": "Law of Total Probability & Bayes' Theorem",
            "formula_en": "$P(B_k|A)=\\frac{P(B_k)P(A|B_k)}{\\sum_i P(B_i)P(A|B_i)}$",
            "conclusion_en": "Verify that $\\{B_i\\}$ partitions the sample space into mutually exclusive exhaustive events.",
            "tip_en": "Never confuse $P(A|B)$ with $P(B|A)$.",
        },
        {
            "title_zh": "期望与方差的核心运算律",
            "formula_zh": "$D(X)=E(X^2)-[E(X)]^2$，$D(aX+b)=a^2D(X)$，$D(X\\pm Y)=D(X)+D(Y)\\pm 2\\operatorname{Cov}(X,Y)$",
            "conclusion_zh": "无论是否独立，$E(X+Y)=E(X)+E(Y)$ 恒成立；仅当不相关时 $D(X\\pm Y)=D(X)+D(Y)$",
            "tip_zh": "注意 $D(X-Y) = D(X)+D(Y)$（不相关时依然是加号而非减号！）。",
            "title_en": "Expectation, Variance & Covariance",
            "formula_en": "$\\operatorname{Var}(X)=E[X^2]-(E[X])^2,\\quad \\operatorname{Var}(aX+b)=a^2\\operatorname{Var}(X)$",
            "conclusion_en": "Linearity of expectation always holds; $\\operatorname{Var}(X-Y)=\\operatorname{Var}(X)+\\operatorname{Var}(Y)$ when uncorrelated.",
            "tip_en": "Do not subtract variances in $\\operatorname{Var}(X-Y)$.",
        },
        {
            "title_zh": "正态分布标准化与常见分布均值方差",
            "formula_zh": "$X\\sim N(\\mu,\\sigma^2) \\Rightarrow Z=\\frac{X-\\mu}{\\sigma}\\sim N(0,1)$，$\\Phi(-x)=1-\\Phi(x)$",
            "conclusion_zh": "记住参数含义：二项 $B(n,p)$ 均值 $np$、方差 $np(1-p)$；泊松 $P(\\lambda)$ 均值方差均为 $\\lambda$",
            "tip_zh": "记清正态记号第二个参数是方差 $\\sigma^2$ 还是标准差 $\\sigma$，标准化分母是 $\\sigma$。",
            "title_en": "Standard Normal & Key Distributions",
            "formula_en": "$Z=\\frac{X-\\mu}{\\sigma}\\sim N(0,1),\\quad \\Phi(-x)=1-\\Phi(x)$",
            "conclusion_en": "Binomial $B(n,p)$ has mean $np$, variance $np(1-p)$; Poisson($\\lambda$) has mean $=$ variance $=\\lambda$.",
            "tip_en": "Divide by $\\sigma$ (standard deviation), not $\\sigma^2$ (variance), when normalizing.",
        },
        {
            "title_zh": "切比雪夫不等式与中心极限定理",
            "formula_zh": "$P(|X-\\mu|\\ge \\varepsilon)\\le \\frac{\\sigma^2}{\\varepsilon^2}$，$\\frac{\\sum_{i=1}^n X_i - n\\mu}{\\sqrt{n}\\sigma} \\xrightarrow{d} N(0,1)$",
            "conclusion_zh": "独立同分布随机变量和的标准化分母是 $\\sqrt{n}\\sigma$，样本均值 $\\bar{X}$ 的方差是 $\\frac{\\sigma^2}{n}$",
            "tip_zh": "切比雪夫不等式放缩方向是“$\\ge\\varepsilon$ 上界 $\\frac{\\sigma^2}{\\varepsilon^2}$”或“$<\\varepsilon$ 下界 $1-\\frac{\\sigma^2}{\\varepsilon^2}$”。",
            "title_en": "Chebyshev Inequality & Central Limit Theorem",
            "formula_en": "$P(|X-\\mu|\\ge\\varepsilon)\\le\\frac{\\sigma^2}{\\varepsilon^2},\\quad \\frac{\\bar{X}-\\mu}{\\sigma/\\sqrt{n}}\\xrightarrow{d}N(0,1)$",
            "conclusion_en": "Sample mean variance scales as $\\sigma^2/n$ with standard error $\\sigma/\\sqrt{n}$.",
            "tip_en": "Check whether the problem asks for $\\sum X_i$ or $\\bar{X}$ before normalizing.",
        },
        {
            "title_zh": "最大似然估计（MLE）与置信区间",
            "formula_zh": "$L(\\theta)=\\prod_{i=1}^n f(x_i;\\theta)$，$\\frac{\\partial \\ln L(\\theta)}{\\partial \\theta}=0$；已知 $\\sigma$ 均值置信区间 $\\bar{x}\\pm z_{\\alpha/2}\\frac{\\sigma}{\\sqrt{n}}$",
            "conclusion_zh": "若似然函数随 $\\theta$ 单调（如均匀分布 $U(0,\\theta)$），导数不为零，MLE 取边界次序统计量 $\\max x_i$",
            "tip_zh": "未知方差 $\\sigma^2$ 且小样本正态总体时，改用 $t_{n-1}$ 分布与样本标准差 $S$。",
            "title_en": "Maximum Likelihood & Confidence Intervals",
            "formula_en": "$\\frac{\\partial\\ln L(\\theta)}{\\partial\\theta}=0;\\quad \\bar{x}\\pm z_{\\alpha/2}\\frac{\\sigma}{\\sqrt{n}}$",
            "conclusion_en": "For monotonic likelihoods like $U(0,\\theta)$, check boundary order statistics $\\max x_i$.",
            "tip_en": "Switch from $z$ to $t_{n-1}$ when $\\sigma$ is unknown.",
        },
    ],
}
_SUBJECT_CORE_FORMULAS["j_bio"] = _SUBJECT_CORE_FORMULAS["h_bio"]

_GENERIC_CORE_FORMULAS: list[dict[str, str]] = [
    {
        "title_zh": "核心命题成立条件与反例核对",
        "formula_zh": "若条件 $P \\Rightarrow Q$，逆命题 $Q \\Rightarrow P$ 未必成立；等价变形必须双向可逆",
        "conclusion_zh": "检验一个命题是否恒成立，先尝试构造边界反例（零值、负数、极端状态）",
        "tip_zh": "必要条件与充分条件方向切勿写反。",
        "title_en": "Necessary vs Sufficient Conditions",
        "formula_en": "$P\\Rightarrow Q$ does not imply converse $Q\\Rightarrow P$",
        "conclusion_en": "Test candidate boundary counterexamples (zero, negative, extreme cases) before finalizing.",
        "tip_en": "Verify every algebraic step is reversible if equivalence is claimed.",
    },
    {
        "title_zh": "比例、变化率与增量关系",
        "formula_zh": "相对变化率 $= \\frac{x_2 - x_1}{x_1}\\times 100\\%$，平均变化量 $= \\frac{\\Delta y}{\\Delta x}$",
        "conclusion_zh": "计算百分比变化时分母始终是“变化前的基准量 $x_1$”，而非变化后的量",
        "tip_zh": "连续增长 $a\\%$ 后再下降 $a\\%$，净值为原值的 $(1-a^2\\%) < 1$。",
        "title_en": "Rates, Proportions & Relative Change",
        "formula_en": "$\\text{Relative change} = \\frac{x_2-x_1}{x_1}\\times 100\\%$",
        "conclusion_en": "Always divide by the baseline value $x_1$, never by the post-change value.",
        "tip_en": "Equal percentage rise and fall does not return to the original baseline.",
    },
    {
        "title_zh": "守恒量与不变量追踪法",
        "formula_zh": "$\\text{初态总量} + \\text{输入} - \\text{输出} = \\text{末态总量}$",
        "conclusion_zh": "复杂多步过程优先寻找过程中保持不变的总量（质量、总和、面积、概率之和 $=1$）",
        "tip_zh": "列总和方程后可用各分量正负号检验是否漏项。",
        "title_en": "Invariants & Conservation Accounting",
        "formula_en": "$\\text{Initial} + \\text{Inflow} - \\text{Outflow} = \\text{Final}$",
        "conclusion_en": "Track conserved totals across multi-step processes before solving intermediate states.",
        "tip_en": "Check sum-to-1 or total-balance constraints as a quick sanity test.",
    },
    {
        "title_zh": "分类讨论的互斥完备原则",
        "formula_zh": "总体集合 $U = C_1 \\sqcup C_2 \\sqcup \\cdots \\sqcup C_k$（不重不漏）",
        "conclusion_zh": "参数或几何位置不确定时，按临界点将全集拆分为互斥子区间并逐段作答",
        "tip_zh": "最后汇总答案时需核对各分支是否满足题干公共约束，避免把特例遗漏在端点上。",
        "title_en": "Mutually Exclusive & Exhaustive Case Splits",
        "formula_en": "$U = C_1 \\sqcup C_2 \\sqcup \\cdots \\sqcup C_k$",
        "conclusion_en": "Split at critical boundary values so every sub-case is disjoint and exhaustive.",
        "tip_en": "Check boundary endpoints explicitly so no edge case falls between intervals.",
    },
]


def invalidate_exam_cheatsheet_cache() -> None:
    """Clear the in-process exam cheatsheet TTL cache."""
    with _CHEATSHEET_CACHE_LOCK:
        _CHEATSHEET_CACHE.clear()


def _stat_sig(path: Path) -> tuple[int, int] | None:
    try:
        st = path.stat()
        return (st.st_mtime_ns, st.st_size)
    except OSError:
        return None


def _wal_stat_sig(db_path: Path) -> tuple[tuple[int, int] | None, tuple[int, int] | None]:
    return (_stat_sig(db_path), _stat_sig(db_path.with_name(db_path.name + "-wal")))


async def grade_subjective_submission(
    db_path: Path,
    *,
    entry: dict[str, Any],
    user_answer: str = "",
    image_base64: str = "",
    language: str = "zh",
    exam_mode: bool = False,
) -> dict[str, Any]:
    """Grade symbolic fill-in, calculation, proof, subjective essay, OR handwritten scratchpad photo!

    Combines:
    1. PrairieLearn / Math-Verify SymPy symbolic equivalence + constant-offset detection.
    2. PrairieLearn AI Grading atomic Rubric Items (partial credit).
    3. ProcessBench earliest broken step localization + ErrorRadar 3-way error categorization.
    Never taints `answer_revealed`; records misses into `practice_step_diagnoses` for the Cognitive Ledger!
    """
    import asyncio

    from deeptutor.services.practice.attempt_artifacts import (
        persist_attempt_artifact,
        save_scratchpad_image,
    )
    from deeptutor.services.practice.math_verifier import check_symbolic_equivalence
    from deeptutor.services.practice.step_verifier import (
        _scrub_spoiler,
        check_step_limit,
        is_step_number,
        split_derivation_steps,
        valid_step_diagnosis,
        verify_derivation_steps,
    )
    from deeptutor.services.practice.storage import PracticeStore
    from deeptutor.utils.latex.text_safe import truncate_math_safe

    zh = language.lower().startswith("zh")
    entry_id = int(entry["id"])
    orig_q = str(entry.get("question") or "").strip()
    expected = str(entry.get("correct_answer") or "").strip()
    explanation = str(entry.get("explanation") or "").strip()
    ans_text = (user_answer or "").strip()
    subject_id = derive_subject_id(
        subject_id=str(entry.get("subject_id") or ""),
        knowledge_point_id=str(entry.get("knowledge_point_id") or ""),
        atlas_kc_id=str(entry.get("atlas_kc_id") or ""),
        kc_id=str(entry.get("kc_label") or entry.get("kc_id") or ""),
        verifier_plugin=str(entry.get("verifier_plugin") or ""),
    )
    is_chem = is_chem_subject(subject_id)
    v_plugin = str(entry.get("verifier_plugin") or "").strip() or (
        "chemistry" if is_chem else ""
    )
    checker = str(entry.get("checker") or "").strip()
    img_url = ""
    artifact_id = f"art_{uuid.uuid4().hex[:20]}"
    scratchpad_images: list[dict[str, Any]] = []
    if image_base64:
        cleaned = image_base64.strip()
        img_url = cleaned if cleaned.startswith("data:image/") else f"data:image/png;base64,{cleaned}"

    if not ans_text and not img_url:
        raise ValueError("Please enter your answer or upload a handwritten scratchpad photo.")

    if image_base64:
        img_meta = save_scratchpad_image(
            db_path,
            entry_id=entry_id,
            artifact_id=artifact_id,
            idx=0,
            image_base64=image_base64,
        )
        scratchpad_images.append(img_meta)

    # Mock exams show the original question without the delayed prompt.
    confirmation_source = ""
    rephrased_question = None
    if not exam_mode:
        confirmation = await asyncio.to_thread(
            PracticeStore(db_path).confirmation_context, entry_id, entry, for_grading=True
        )
        confirmation_source = confirmation["confirmation_source_request_id"]
        rephrased_question = confirmation["rephrased_question"]
    is_strict_recheck = bool(confirmation_source)

    async def _try_deterministic_grade(ans_override: str | None = None) -> dict[str, Any] | None:
        from deeptutor.services.practice.grading import GradeResult, grade_deterministic

        eff_ans = (ans_override if ans_override is not None else ans_text).strip()
        if not eff_ans:
            return None

        det = await asyncio.to_thread(
            grade_deterministic,
            expected,
            eff_ans,
            question=orig_q,
            language=language,
            allow_sympy=(not is_chem),
            subject_id=subject_id,
            verifier_plugin=v_plugin,
            checker=checker,
        )
        if is_chem and det.tier == "exact" and det.correct is True and expected != eff_ans:
            det = GradeResult(False, "stem_chemistry", "chem_case_mismatch")
        if is_chem and (det.correct is None or det.feedback == "chem_case_mismatch"):
            from deeptutor.services.practice.stem_verifiers import dispatch_stem_answer

            stem_res = await asyncio.to_thread(
                dispatch_stem_answer,
                expected,
                eff_ans,
                question=orig_q,
                subject_id=subject_id,
                verifier_plugin="chemistry",
                checker=checker,
                language=language,
            )
            if stem_res is not None and stem_res.passed is not None:
                det = GradeResult(
                    stem_res.passed,
                    "sympy",
                    stem_res.misconception_code or stem_res.tier,
                    details={
                        **stem_res.details,
                        "stem_tier": stem_res.tier,
                        "misconception_code": stem_res.misconception_code,
                        "zero_spoiler_hint": stem_res.zero_spoiler_hint,
                        "bridge_zh": stem_res.bridge_zh,
                    },
                )
        if det.tier == "code_unit_test":
            ce = det.details.get("counterexample") if isinstance(det.details, dict) else None
            code_ok = bool(det.correct)
            ratio = 1.0 if code_ok else 0.3
            if not code_ok:
                btag = "边界/样本单元测试未通过" if zh else "Unit Test Counterexample"
                _record_rubric_diagnosis(
                    db_path,
                    entry,
                    step_num=1,
                    step_text=str((ce or {}).get("input") or eff_ans[:120]),
                    bug_tag=btag,
                    diagnosis=det.feedback,
                )
            code_rubric = [
                {
                    "criterion": "AST 静态安全与 Python 语法合规" if zh else "AST Sandbox & Python Syntax",
                    "points": 3,
                    "earned": 0 if (isinstance(det.details, dict) and det.details.get("policy_or_syntax_error")) else 3,
                    "hit": not bool(isinstance(det.details, dict) and det.details.get("policy_or_syntax_error")),
                    "comment": det.feedback if (isinstance(det.details, dict) and det.details.get("policy_or_syntax_error")) else ("静态安全与语法通过。" if zh else "Syntax & AST checks passed."),
                },
                {
                    "criterion": "沙盒单元测试与边界用例核验" if zh else "Sandboxed Unit & Edge Cases",
                    "points": 7,
                    "earned": 7 if code_ok else 0,
                    "hit": code_ok,
                    "comment": det.feedback,
                },
            ]
            code_btag = "" if code_ok else ("边界/样本单元测试未通过" if zh else "Unit Test Counterexample")
            code_err_text = "" if code_ok else str((ce or {}).get("input") or eff_ans[:120])
            code_err_cat = "complete" if code_ok else "premise_misuse"
            persist_attempt_artifact(
                db_path,
                entry_id=entry_id,
                artifact_id=artifact_id,
                grading_mode="code_unit_test",
                score_earned=10.0 if code_ok else 3.0,
                score_max=10.0,
                score_ratio=ratio,
                earliest_error_step=None if code_ok else 1,
                earliest_error_text=code_err_text,
                error_category=code_err_cat,
                bug_tag=code_btag,
                misconception_code="",
                feedback_summary=det.feedback,
                transcribed_steps=[eff_ans] if eff_ans else [],
                step_verdicts=[],
                rubric_items=code_rubric,
                scratchpad_images=scratchpad_images,
            )
            gtok = _issue_grade_token(
                db_path,
                entry=entry,
                user_answer=eff_ans,
                passed=code_ok,
                score_ratio=ratio,
                transcribed_steps=[eff_ans],
                grading_mode="code_unit_test",
                artifact_id=artifact_id,
            )
            return {
                "entry_id": entry_id,
                "grade_token": gtok,
                "artifact_id": artifact_id,
                "passed": code_ok,
                "grading_mode": "code_unit_test",
                "score_earned": 10.0 if code_ok else 3.0,
                "score_max": 10.0,
                "score_ratio": ratio,
                "transcribed_steps": [],
                "step_verdicts": [],
                "code_counterexample": ce,
                "key_point_checklist": [],
                "rubric_items": code_rubric,
                "earliest_error_step": None if code_ok else 1,
                "earliest_error_text": code_err_text,
                "error_category": code_err_cat,
                "bug_tag": code_btag,
                "misconception_code": "",
                "scratchpad_image_urls": [m["url"] for m in scratchpad_images],
                "feedback_summary": det.feedback,
            }

        raw_split_steps = [] if det.feedback == "code_check_unavailable" else split_derivation_steps(eff_ans)
        det_steps = (
            await verify_derivation_steps(
                eff_ans,
                expected_answer=expected,
                question=orig_q,
                language=language,
                allow_llm=False,
                subject_id=subject_id,
                verifier_plugin=v_plugin,
            )
            if len(raw_split_steps) >= 2
            else None
        )
        det_steps_tier = str(det_steps.get("verification_tier") or "") if det_steps is not None else ""
        if (
            det_steps is not None
            and (det_steps_tier == "deterministic_sympy" or det_steps_tier.startswith("stem_"))
            and det_steps.get("all_valid") is False
            and is_step_number(det_steps.get("earliest_error_step"), len(raw_split_steps))
        ):
            k_err = det_steps["earliest_error_step"]
            n_steps = max(1, len(det_steps["steps"]))
            valid_prefix = max(0, k_err - 1)
            earned_pts = round(max(2.0, 8.0 * (valid_prefix / n_steps)), 1) if valid_prefix > 0 else 2.0
            ratio = round(earned_pts / 10.0, 3)
            err_cat = str(det_steps.get("error_category") or "algebra_slip")
            det_step_mc = det_steps.get("detected_misconception")
            flat_mc_code = str(det_steps.get("misconception_code") or "").strip()[:64]
            sym_mc_code = (
                str(det_step_mc.get("code") or "").strip()[:64]
                if isinstance(det_step_mc, dict)
                else ""
            ) or flat_mc_code
            if isinstance(det_step_mc, dict) and det_step_mc.get("tag"):
                btag = str(det_step_mc["tag"]).strip()[:32]
            elif sym_mc_code:
                from deeptutor.services.practice.misconceptions import humanize_misconception_tag

                btag = (
                    humanize_misconception_tag(sym_mc_code, language=language)[:32]
                    or (f"第 {k_err} 步等价变形失误" if zh else f"Step {k_err} Equivalence Break")
                )
            else:
                btag = f"第 {k_err} 步等价变形失误" if zh else f"Step {k_err} Equivalence Break"
            _record_rubric_diagnosis(
                db_path,
                entry,
                step_num=k_err,
                step_text=str(det_steps.get("earliest_error_text") or eff_ans[:120]),
                bug_tag=btag,
                diagnosis=str(det_steps.get("socratic_followup") or btag),
                misconception_code=sym_mc_code,
            )
            sym_rubric = [
                {
                    "criterion": f"前序有效推导（第 1~{valid_prefix} 步）" if valid_prefix > 0 and zh else ("列式与起始方向" if zh else "Initial Setup & Valid Prefix"),
                    "points": 6,
                    "earned": min(6.0, earned_pts),
                    "hit": valid_prefix > 0,
                    "comment": (
                        f"第 1~{valid_prefix} 步经 SymPy 核验等价正确。"
                        if valid_prefix > 0 and zh
                        else ("起始步骤出现偏差。" if zh else "Prefix steps verified.")
                    ),
                },
                {
                    "criterion": f"关键跃迁步骤（第 {k_err} 步）与后续计算" if zh else f"Transition at Step {k_err}",
                    "points": 4,
                    "earned": 0,
                    "hit": False,
                    "comment": str(det_steps.get("socratic_followup") or ""),
                },
            ]
            sym_err_text = str(det_steps.get("earliest_error_text") or "")
            sym_summary = str(det_steps.get("socratic_followup") or "")
            persist_attempt_artifact(
                db_path,
                entry_id=entry_id,
                artifact_id=artifact_id,
                grading_mode="symbolic_partial",
                score_earned=earned_pts,
                score_max=10.0,
                score_ratio=ratio,
                earliest_error_step=k_err,
                earliest_error_text=sym_err_text,
                error_category=err_cat,
                bug_tag=btag,
                misconception_code=sym_mc_code,
                feedback_summary=sym_summary,
                transcribed_steps=raw_split_steps,
                step_verdicts=det_steps["steps"],
                rubric_items=sym_rubric,
                scratchpad_images=scratchpad_images,
            )
            gtok = _issue_grade_token(
                db_path,
                entry=entry,
                user_answer=eff_ans,
                passed=False,
                score_ratio=ratio,
                transcribed_steps=raw_split_steps,
                grading_mode="symbolic_partial",
                artifact_id=artifact_id,
                misconception_code=sym_mc_code,
            )
            return {
                "entry_id": entry_id,
                "grade_token": gtok,
                "artifact_id": artifact_id,
                "passed": False,
                "grading_mode": "symbolic_partial",
                "score_earned": earned_pts,
                "score_max": 10.0,
                "score_ratio": ratio,
                "transcribed_steps": raw_split_steps,
                "step_verdicts": det_steps["steps"],
                "code_counterexample": None,
                "key_point_checklist": [],
                "rubric_items": sym_rubric,
                "earliest_error_step": k_err,
                "earliest_error_text": sym_err_text,
                "error_category": err_cat,
                "bug_tag": btag,
                "misconception_code": sym_mc_code,
                "scratchpad_image_urls": [m["url"] for m in scratchpad_images],
                "feedback_summary": sym_summary,
            }

        if det_steps is not None and det_steps.get("all_valid") is not True:
            # A matching final value alone cannot certify an unverified derivation.
            return None
        if det.correct is True:
            is_rubric_fast_path = (
                checker.startswith("rubric.")
                or (isinstance(det.details, dict) and det.details.get("stem_tier") == "stem_rubric")
                or bool(entry.get("concept_rubric"))
                or str(entry.get("kp_type") or "").strip().lower() in {"concept", "design"}
            )
            if is_rubric_fast_path and eff_ans:
                ag_rubric_pts = _extract_entry_rubric_points(entry, expected)
                ag_res = _evaluate_concept_rubric_antigaming(
                    eff_ans,
                    question_text=orig_q,
                    rubric_points=ag_rubric_pts,
                )
                if ag_res is not None and ag_res.get("is_gaming"):
                    ag_bug_tag, ag_summary, ag_rubric = _build_antigaming_fast_path_feedback(zh)
                    _record_rubric_diagnosis(
                        db_path,
                        entry,
                        step_num=1,
                        step_text=eff_ans[:120],
                        bug_tag=ag_bug_tag,
                        diagnosis=ag_summary,
                    )
                    persist_attempt_artifact(
                        db_path,
                        entry_id=entry_id,
                        artifact_id=artifact_id,
                        grading_mode="ai_rubric",
                        score_earned=3.0,
                        score_max=10.0,
                        score_ratio=0.3,
                        earliest_error_step=1,
                        earliest_error_text=eff_ans[:120],
                        error_category="premise_misuse",
                        bug_tag=ag_bug_tag,
                        misconception_code="",
                        feedback_summary=ag_summary,
                        transcribed_steps=[eff_ans],
                        step_verdicts=[],
                        rubric_items=ag_rubric,
                        scratchpad_images=scratchpad_images,
                    )
                    gtok = _issue_grade_token(
                        db_path,
                        entry=entry,
                        user_answer=eff_ans,
                        passed=False,
                        score_ratio=0.3,
                        transcribed_steps=[eff_ans],
                        grading_mode="ai_rubric",
                        artifact_id=artifact_id,
                    )
                    return {
                        "entry_id": entry_id,
                        "grade_token": gtok,
                        "artifact_id": artifact_id,
                        "passed": False,
                        "grading_mode": "ai_rubric",
                        "score_earned": 3.0,
                        "score_max": 10.0,
                        "score_ratio": 0.3,
                        "transcribed_steps": [],
                        "step_verdicts": [],
                        "code_counterexample": None,
                        "key_point_checklist": [],
                        "rubric_items": ag_rubric,
                        "earliest_error_step": 1,
                        "earliest_error_text": eff_ans[:120],
                        "error_category": "premise_misuse",
                        "bug_tag": ag_bug_tag,
                        "misconception_code": "",
                        "scratchpad_image_urls": [m["url"] for m in scratchpad_images],
                        "feedback_summary": ag_summary,
                    }
            sv_rubric = [
                {
                    "criterion": "数学符号/数值严格等价" if zh else "Exact Symbolic / Numeric Equivalence",
                    "points": 10,
                    "earned": 10,
                    "hit": True,
                    "comment": (
                        "SymPy 代数化简与多点核验确认与标准答案严格等价！"
                        if zh
                        else "Verified algebraically equivalent via SymPy symbolic engine."
                    ),
                }
            ]
            sv_verdicts = det_steps["steps"] if (det_steps and det_steps.get("all_valid")) else []
            sv_summary = (
                "确定性数学引擎核验通过：你的表达式与标准答案完全等价，无需担心写法差异。"
                if zh
                else "Deterministic symbolic check passed: algebraically equivalent to the reference."
            )
            persist_attempt_artifact(
                db_path,
                entry_id=entry_id,
                artifact_id=artifact_id,
                grading_mode="symbolic_verified",
                score_earned=10.0,
                score_max=10.0,
                score_ratio=1.0,
                earliest_error_step=None,
                earliest_error_text="",
                error_category="complete",
                bug_tag="",
                misconception_code="",
                feedback_summary=sv_summary,
                transcribed_steps=[eff_ans] if eff_ans else [],
                step_verdicts=sv_verdicts,
                rubric_items=sv_rubric,
                scratchpad_images=scratchpad_images,
            )
            gtok = _issue_grade_token(
                db_path,
                entry=entry,
                user_answer=eff_ans,
                passed=True,
                score_ratio=1.0,
                transcribed_steps=[eff_ans],
                grading_mode="symbolic_verified",
                artifact_id=artifact_id,
            )
            return {
                "entry_id": entry_id,
                "grade_token": gtok,
                "artifact_id": artifact_id,
                "passed": True,
                "grading_mode": "symbolic_verified",
                "score_earned": 10.0,
                "score_max": 10.0,
                "score_ratio": 1.0,
                "transcribed_steps": [],
                "step_verdicts": sv_verdicts,
                "code_counterexample": None,
                "key_point_checklist": [],
                "rubric_items": sv_rubric,
                "earliest_error_step": None,
                "earliest_error_text": "",
                "error_category": "complete",
                "bug_tag": "",
                "misconception_code": "",
                "scratchpad_image_urls": [m["url"] for m in scratchpad_images],
                "feedback_summary": sv_summary,
            }
        if det.feedback == "constant_offset" or (
            not is_chem
            and det.feedback == "fragment_of_reference"
            and check_symbolic_equivalence(eff_ans, expected) == (False, "constant_offset")
        ):
            bug_tag = "积分常数/边界常数项偏误" if zh else "Constant Offset / Missing +C"
            diag_text = (
                "你的导数与原函数主体完全正确，但遗漏了积分常数 `+C` 或常数偏移项有偏差！"
                if zh
                else "Derivative matches the target, but the constant term / `+C` is missing or shifted."
            )
            _record_rubric_diagnosis(db_path, entry, step_num=1, step_text=eff_ans, bug_tag=bug_tag, diagnosis=diag_text)
            co_rubric = [
                {
                    "criterion": "核心函数主体 / 导数结构正确" if zh else "Core functional antiderivative structure",
                    "points": 6,
                    "earned": 6,
                    "hit": True,
                    "comment": "求导检验一致，主表达式方向正确。" if zh else "Derivative matches target.",
                },
                {
                    "criterion": "常数项 / 积分常数 +C 完整准确" if zh else "Exact constant term / +C",
                    "points": 4,
                    "earned": 0,
                    "hit": False,
                    "comment": diag_text,
                },
            ]
            persist_attempt_artifact(
                db_path,
                entry_id=entry_id,
                artifact_id=artifact_id,
                grading_mode="symbolic_partial",
                score_earned=6.0,
                score_max=10.0,
                score_ratio=0.6,
                earliest_error_step=1,
                earliest_error_text=eff_ans[:120],
                error_category="premise_misuse",
                bug_tag=bug_tag,
                misconception_code="",
                feedback_summary=diag_text,
                transcribed_steps=[eff_ans] if eff_ans else [],
                step_verdicts=[],
                rubric_items=co_rubric,
                scratchpad_images=scratchpad_images,
            )
            gtok = _issue_grade_token(
                db_path,
                entry=entry,
                user_answer=eff_ans,
                passed=False,
                score_ratio=0.6,
                transcribed_steps=[eff_ans],
                grading_mode="symbolic_partial",
                artifact_id=artifact_id,
            )
            return {
                "entry_id": entry_id,
                "grade_token": gtok,
                "artifact_id": artifact_id,
                "passed": False,
                "grading_mode": "symbolic_partial",
                "score_earned": 6.0,
                "score_max": 10.0,
                "score_ratio": 0.6,
                "transcribed_steps": [],
                "rubric_items": co_rubric,
                "earliest_error_step": 1,
                "earliest_error_text": eff_ans[:120],
                "error_category": "premise_misuse",
                "bug_tag": bug_tag,
                "misconception_code": "",
                "scratchpad_image_urls": [m["url"] for m in scratchpad_images],
                "feedback_summary": diag_text,
            }
        return None

    # The original reference only supports deterministic grading of the original stem.
    if ans_text and not img_url and expected and not rephrased_question:
        det_out = await _try_deterministic_grade()
        if det_out is not None:
            return det_out

    # Tier 2: Multimodal PrairieLearn Rubric + ProcessBench Earliest-Broken-Step Grader
    strict_clause_zh = (
        "\n【隔日独立严审模式（关键）】本题上次由 AI 判通过，本次为隔日换问法二次确认："
        "按本次题目评分，原题答案与解析只用于核对学科内容。"
        "仅当每个核心条件、因果方向与关键结论完全准确无遗漏时才给 hit=true；任何含糊、漏前提或只罗列关键词一律扣分！"
        if is_strict_recheck
        else "\n4. 同时生成 1 句换角度的隔日复核追问 `rephrase_question`（不剧透答案，换一种问法检验同一核心机制）。"
    )
    strict_clause_en = (
        "\n[Strict Delayed Re-Check] Grade the current question. Use the original answer and explanation only for subject-matter context. "
        "Award hit=true ONLY if every required premise, causal link, and conclusion is stated rigorously."
        if is_strict_recheck
        else "\n4. Also include `rephrase_question`: a concise re-phrased question testing the same core mechanism from a fresh angle without spoiling the answer."
    )
    sys_p = (
        "你是融合了 PrairieLearn 原子采分点机制与 ProcessBench 过程级找错范式的资深阅卷导师。\n"
        "任务：批改学生的文字作答或手写演草照片（绝不剧透过多无关废话）。\n"
        "1. 若附带手写草稿图片，先将学生手写内容逐行准确转录到 `transcribed_steps`（数学公式用 $...$），便于学生核对是否认字准确；\n"
        "2. 将本题拆解为 3~4 个原子采分点 `rubric_items`（总分 10 分），逐项诚实给出 `earned` 与 `hit`（true/false）及 1 句点评；\n"
        "3. 若未拿满分，严格遵循 ProcessBench 铁律找出**第一个出错的步骤**（`earliest_error_step` 从 1 开始，全对则 null）并归入 `error_category`：\n"
        "   - `reading_misread`（抄错题/看漏条件）\n"
        "   - `premise_misuse`（定理前提/换元上下限/定义域误用）\n"
        "   - `algebra_slip`（符号/代数/计算失误）\n"
        "   - `complete`（全对）"
        + strict_clause_zh
        + "\n严格只输出 JSON："
        '{"transcribed_steps":["第1步..."],"rubric_items":[{"criterion":"采分点","points":4,"earned":4,"hit":true,"comment":"简评"}],'
        '"earliest_error_step":2,"earliest_error_text":"出错那一步原句","error_category":"premise_misuse",'
        '"bug_tag":"4到12字错因标签","feedback_summary":"2句以内总评与改进抓手","rephrase_question":"换个问法的复核题干"}'
        if zh
        else "You are an expert rubric grader combining PrairieLearn atomic rubric scoring and ProcessBench earliest-error localization.\n"
        "1. If a handwritten image is attached, transcribe the learner's work line-by-line into `transcribed_steps` using $...$ math.\n"
        "2. Grade against 3-4 atomic `rubric_items` summing to 10 points (`points`, `earned`, `hit`, `comment`).\n"
        "3. Identify `earliest_error_step` (1-indexed, or null if full credit) and `error_category` (`reading_misread` | `premise_misuse` | `algebra_slip` | `complete`)."
        + strict_clause_en
        + "\nReturn ONLY JSON: "
        '{"transcribed_steps":["Step 1..."],"rubric_items":[{"criterion":"...","points":4,"earned":4,"hit":true,"comment":"..."}],'
        '"earliest_error_step":null,"earliest_error_text":"","error_category":"complete","bug_tag":"","feedback_summary":"...","rephrase_question":"..."}'
    )
    from deeptutor.services.practice.encoding_ladder import build_key_point_checklist

    answer_steps = split_derivation_steps(ans_text)
    check_step_limit(answer_steps, zh=zh)

    kp_checklist = build_key_point_checklist(expected, explanation, zh=zh) if expected else []
    checklist_block = (
        (
            "预设关键采分要点清单（请逐条对齐评分）：\n"
            + "\n".join(f"- {idx}. {pt}" for idx, pt in enumerate(kp_checklist, start=1))
            + "\n"
        )
        if len(kp_checklist) >= 2
        else ""
    )
    original_context = f"原题（供参考）：{orig_q}\n" if rephrased_question else ""
    usr_p = (
        f"题目：{rephrased_question or orig_q}\n"
        f"{original_context}"
        f"参考答案：{expected or '(未预设，请按学科严谨标准核验)'}\n"
        f"{checklist_block}"
        f"参考解析：{explanation[:900]}\n"
        f"学生文字作答：{ans_text or '(见附带手写草稿照片)'}"
    )

    vision_tier_used, is_local_vision = resolve_active_vision_tier() if img_url else ("", False)
    call_timeout = (60.0 if is_local_vision else 22.0) if img_url else 18.0
    try:
        llm_res = await _call_llm_json(
            sys_p,
            usr_p,
            timeout_sec=call_timeout,
            image_data_url=img_url,
            temperature=0.0,
            purpose="scratchpad_grading",
            language=language,
            raise_on_vision_required=True,
        )
    except RubricUnavailableError:
        if not img_url:
            raise
        llm_res = None

    transcribed_steps: list[str] = []
    rubric_items: list[dict[str, Any]] = []
    earliest_step: int | None = None
    earliest_text = ""
    error_cat = "complete"
    bug_tag = ""
    misconception_code = ""
    summary = ""

    if isinstance(llm_res, dict) and isinstance(llm_res.get("rubric_items"), list) and llm_res["rubric_items"]:
        raw_steps = llm_res.get("transcribed_steps", [])
        if not isinstance(raw_steps, list) or any(not isinstance(s, str) or not s.strip() for s in raw_steps):
            raise RubricUnavailableError("无法核验转录步骤，请重试。" if zh else "Cannot verify the transcript. Try again.")
        if raw_steps:
            transcribed_steps = [s.strip() for s in raw_steps]
            check_step_limit(transcribed_steps, zh=zh)
            check_step_limit(split_derivation_steps("\n".join(transcribed_steps)), zh=zh)
        for r in llm_res["rubric_items"][:6]:
            if not isinstance(r, dict) or not r.get("criterion"):
                continue
            try:
                pts = float(r["points"])
                earned = float(r["earned"])
            except (KeyError, TypeError, ValueError, OverflowError):
                rubric_items.clear()
                break
            if not (math.isfinite(pts) and math.isfinite(earned) and 0 < pts <= 10 and 0 <= earned <= pts):
                rubric_items.clear()
                break
            rubric_items.append(
                {
                    "criterion": str(r["criterion"]).strip()[:120],
                    "points": round(pts, 1),
                    "earned": round(earned, 1),
                    "hit": bool(r.get("hit")) if "hit" in r else (earned >= pts * 0.8),
                    "comment": str(r.get("comment") or "").strip()[:220],
                }
            )
        basis_steps = transcribed_steps if img_url and transcribed_steps else answer_steps
        if rubric_items and not valid_step_diagnosis(llm_res, len(basis_steps)):
            raise RubricUnavailableError(
                "步骤诊断暂时无法核验，请重试。" if zh else "Step diagnosis is unverified. Try again."
            )
        earliest_step = llm_res.get("earliest_error_step")
        earliest_text = str(llm_res.get("earliest_error_text") or "").strip()[:180]
        error_cat = llm_res.get("error_category")
        bug_tag = str(llm_res.get("bug_tag") or "").strip()[:32]
        summary = truncate_math_safe(
            _scrub_spoiler(str(llm_res.get("feedback_summary") or ""), expected, zh=zh), 360
        )

    if not rubric_items:
        if img_url:
            if expected and not rephrased_question:
                try:
                    from deeptutor.services.ocr.formula_onnx import (
                        is_local_formula_ocr_available,
                        recognize_formula_png,
                    )

                    if is_local_formula_ocr_available():
                        import base64

                        raw_img_bytes = b""
                        if img_url.startswith("data:image/") and "," in img_url:
                            _, _, b64_part = img_url.partition(",")
                            raw_img_bytes = base64.b64decode(b64_part.strip())
                        elif scratchpad_images:
                            first_rel = str(scratchpad_images[0].get("path") or "").strip()
                            if first_rel:
                                cand_path = Path(first_rel)
                                if not cand_path.is_absolute():
                                    cand_path = Path(db_path).parent / first_rel
                                if cand_path.is_file():
                                    raw_img_bytes = await asyncio.to_thread(cand_path.read_bytes)
                        if raw_img_bytes:
                            ocr_res = await recognize_formula_png(raw_img_bytes)
                            ocr_latex = str(ocr_res.get("latex") or "").strip() if ocr_res.get("ok") else ""
                            if ocr_latex:
                                det_out = await _try_deterministic_grade(ans_override=ocr_latex)
                                if det_out is not None:
                                    det_out["vision_tier_used"] = "l0_local_formula_onnx"
                                    if not det_out.get("transcribed_steps"):
                                        det_out["transcribed_steps"] = [ocr_latex]
                                    return det_out
                except Exception:
                    logger.debug("Local formula_onnx scratchpad fallback skipped", exc_info=True)
            if ans_text and expected and not rephrased_question:
                det_out = await _try_deterministic_grade()
                if det_out is not None:
                    det_out["vision_tier_used"] = "l4_archived_text_fallback"
                    return det_out
            if isinstance(llm_res, dict):
                # A malformed diagnosis is not evidence for an incorrect first step.
                raise RubricUnavailableError(
                    "步骤诊断暂时无法核验，请重试。" if zh else "Step diagnosis is unverified. Try again."
                )
            l4_bug_tag = (
                "手写照片已存档（待补录关键式）"
                if zh
                else "Photo Archived (Key Expression Needed)"
            )
            l4_summary = (
                "已为你完整存档手写演草照片；当前视觉识图暂不可用，请在下方补充关键结果表达式，系统将立即通过 257 套 SymPy 确定性引擎为你免费核验。"
                if zh
                else "Your handwritten scratchpad photo is archived. Vision grading is currently unavailable; enter your key result expression below for instant SymPy verification."
            )
            l4_steps = [ans_text] if ans_text else []
            l4_rubric = [
                {
                    "criterion": (
                        "手写照片存档与 SymPy 手动核验引导"
                        if zh
                        else "Archived Photo & Manual SymPy Verification"
                    ),
                    "points": 10.0,
                    "earned": 0.0,
                    "hit": False,
                    "comment": l4_summary,
                }
            ]
            persist_attempt_artifact(
                db_path,
                entry_id=entry_id,
                artifact_id=artifact_id,
                grading_mode="symbolic_partial",
                score_earned=0.0,
                score_max=10.0,
                score_ratio=0.0,
                earliest_error_step=1,
                earliest_error_text=ans_text[:120],
                error_category="premise_misuse",
                bug_tag=l4_bug_tag,
                misconception_code="",
                feedback_summary=l4_summary,
                transcribed_steps=l4_steps,
                step_verdicts=[],
                rubric_items=l4_rubric,
                scratchpad_images=scratchpad_images,
            )
            return {
                "entry_id": entry_id,
                "artifact_id": artifact_id,
                "passed": False,
                "grading_mode": "symbolic_partial",
                "vision_tier_used": "l4_archived_text_fallback",
                "score_earned": 0.0,
                "score_max": 10.0,
                "score_ratio": 0.0,
                "transcribed_steps": l4_steps,
                "step_verdicts": [],
                "code_counterexample": None,
                "key_point_checklist": kp_checklist,
                "rubric_items": l4_rubric,
                "earliest_error_step": 1,
                "earliest_error_text": ans_text[:120],
                "error_category": "premise_misuse",
                "bug_tag": l4_bug_tag,
                "misconception_code": "",
                "scratchpad_image_urls": [m["url"] for m in scratchpad_images],
                "feedback_summary": l4_summary,
            }
        raise RubricUnavailableError(
            "暂未获得有效批改结果，请检查模型连接后重试。" if zh
            else "No valid grade was returned. Check the model connection and try again."
        )

    score_max = round(sum(float(item["points"]) for item in rubric_items), 1) or 10.0
    score_earned = round(sum(float(item["earned"]) for item in rubric_items), 1)
    score_ratio = round(min(1.0, max(0.0, score_earned / score_max)), 3)
    if is_strict_recheck:
        passed = score_ratio >= 0.90 and all(item["hit"] for item in rubric_items)
    else:
        passed = score_ratio >= 0.85 and all(item["hit"] for item in rubric_items if float(item["points"]) >= 4.0)

    if (earliest_step is None) != passed:
        raise RubricUnavailableError(
            "步骤诊断与评分不一致，请重试。" if zh else "Step diagnosis and score disagree. Try again."
        )

    det_step_verdicts: list[dict[str, Any]] = []
    if transcribed_steps:
        try:
            det_audit = await verify_derivation_steps(
                "\n".join(transcribed_steps),
                expected_answer=expected,
                question=orig_q,
                language=language,
                allow_llm=False,
                subject_id=subject_id,
                verifier_plugin=v_plugin,
            )
            if isinstance(det_audit, dict):
                raw_es = det_audit.get("earliest_error_step")
                if is_step_number(raw_es, len(det_audit.get("steps") or [])) and det_audit.get("all_valid") is False:
                    passed = False
                    earliest_step = raw_es
                    raw_det_steps = det_audit.get("steps")
                    total_det_steps = max(
                        len(raw_det_steps) if isinstance(raw_det_steps, list) and raw_det_steps else len(transcribed_steps),
                        1,
                    )
                    max_ratio_allowed = round(
                        min(0.65, max(0.0, (earliest_step - 1) / total_det_steps)),
                        3,
                    )
                    if score_ratio > max_ratio_allowed:
                        score_ratio = max_ratio_allowed
                        score_earned = round(score_max * score_ratio, 1)
                    earliest_text = str(
                        det_audit.get("earliest_error_text")
                        or (
                            transcribed_steps[earliest_step - 1]
                            if 1 <= earliest_step <= len(transcribed_steps)
                            else ""
                        )
                        or earliest_text
                    ).strip()[:180]
                    det_cat = str(det_audit.get("error_category") or "").strip().lower()
                    if det_cat in ("reading_misread", "premise_misuse", "algebra_slip"):
                        error_cat = det_cat
                    det_mc = det_audit.get("detected_misconception")
                    if isinstance(det_mc, dict) and det_mc.get("tag"):
                        bug_tag = str(det_mc["tag"]).strip()[:32]
                        misconception_code = str(det_mc.get("code") or "").strip()[:64]
                        det_hint = str(
                            det_mc.get("bridge") or det_audit.get("socratic_followup") or ""
                        ).strip()
                    else:
                        if isinstance(det_mc, dict) and det_mc.get("code"):
                            misconception_code = str(det_mc.get("code") or "").strip()[:64]
                        det_hint = str(det_audit.get("socratic_followup") or "").strip()
                    if det_hint:
                        summary = truncate_math_safe(_scrub_spoiler(det_hint, expected, zh=zh), 360)
                    if isinstance(raw_det_steps, list) and raw_det_steps:
                        for i, item in enumerate(raw_det_steps, start=1):
                            st_status = str(item.get("status") or "unverified")
                            st_hint = str(item.get("hint") or "")
                            if st_status == "error" and st_hint:
                                st_hint = truncate_math_safe(_scrub_spoiler(st_hint, expected, zh=zh), 160)
                            elif st_status == "unverified" and i > earliest_step and not st_hint:
                                st_hint = (
                                    f"待先修正第 {earliest_step} 步。"
                                    if zh
                                    else f"Fix Step {earliest_step} first."
                                )
                            det_step_verdicts.append(
                                {
                                    "index": int(item.get("index") or i),
                                    "text": str(item.get("text") or ""),
                                    "status": st_status,
                                    "hint": st_hint,
                                }
                            )
        except Exception as exc:  # noqa: BLE001
            logger.debug("Deterministic transcribed_steps audit skipped: %s", exc)

    if passed and ans_text:
        ag_rubric_pts = _extract_entry_rubric_points(
            entry,
            expected,
            kp_checklist=kp_checklist,
            rubric_items=rubric_items,
        )
        ag_res = _evaluate_concept_rubric_antigaming(
            ans_text,
            question_text=orig_q,
            rubric_points=ag_rubric_pts,
        )
        if ag_res is not None and ag_res.get("is_gaming"):
            passed = False
            score_ratio = min(score_ratio, 0.4)
            score_earned = round(score_max * score_ratio, 1)
            earliest_step = earliest_step or 1
            earliest_text = earliest_text or ans_text[:180]
            error_cat = "premise_misuse"
            bug_tag = "空洞套话/关键词堆砌" if zh else "Low-Substance / Rubric Gaming"
            summary = (
                "作答存在空洞套话、机械复述题干或仅堆砌关键词，缺少针对核心原理/因果机制的具体说明，请用自己的话写出关键依据。"
                if zh
                else "Answer relies on hollow filler, prompt parroting, or keyword stuffing without concrete causal/mechanism reasoning."
            )

    if not passed:
        if not bug_tag:
            cat_fallback = {
                "reading_misread": "审题/抄录条件遗漏" if zh else "Condition Misread",
                "premise_misuse": "定理前提/边界条件失守" if zh else "Premise / Boundary Misuse",
                "algebra_slip": "符号/代数变形失误" if zh else "Algebraic / Sign Slip",
            }
            bug_tag = cat_fallback.get(error_cat, "关键采分点缺失" if zh else "Rubric Gap")
        _record_rubric_diagnosis(
            db_path,
            entry,
            step_num=earliest_step or 1,
            step_text=earliest_text or ans_text[:120] or "(handwritten)",
            bug_tag=bug_tag,
            diagnosis=summary or bug_tag,
            misconception_code=misconception_code,
        )

    if is_strict_recheck:
        gmode = "multimodal_rubric_strict" if img_url else "ai_rubric_strict"
    else:
        gmode = "multimodal_rubric" if img_url else "ai_rubric"

    # Compute step_verdicts before persisting artifact and issuing grade token.
    step_verdicts: list[dict[str, Any]] = det_step_verdicts
    if not step_verdicts and len(basis_steps) >= 2:
        eff_err = None if passed else earliest_step
        safe_summary = truncate_math_safe(summary, 160)
        for s_idx, s_txt in enumerate(basis_steps, start=1):
            if eff_err is None or s_idx < eff_err:
                step_verdicts.append({"index": s_idx, "text": s_txt, "status": "valid", "hint": ""})
            elif s_idx == eff_err:
                step_verdicts.append({"index": s_idx, "text": s_txt, "status": "error", "hint": safe_summary})
            else:
                step_verdicts.append(
                    {
                        "index": s_idx,
                        "text": s_txt,
                        "status": "unverified",
                        "hint": f"待先修正第 {eff_err} 步。" if zh else f"Fix Step {eff_err} first.",
                    }
                )

    eff_mc = "" if passed else misconception_code
    persist_attempt_artifact(
        db_path,
        entry_id=entry_id,
        artifact_id=artifact_id,
        grading_mode=gmode,
        score_earned=score_earned,
        score_max=score_max,
        score_ratio=score_ratio,
        earliest_error_step=None if passed else earliest_step,
        earliest_error_text="" if passed else earliest_text,
        error_category="complete" if passed else error_cat,
        bug_tag="" if passed else bug_tag,
        misconception_code=eff_mc,
        feedback_summary=summary,
        transcribed_steps=transcribed_steps,
        step_verdicts=step_verdicts,
        rubric_items=rubric_items,
        scratchpad_images=scratchpad_images,
    )
    gtok = _issue_grade_token(
        db_path,
        entry=entry,
        user_answer=ans_text,
        passed=passed,
        score_ratio=score_ratio,
        transcribed_steps=transcribed_steps or ([ans_text] if ans_text else []),
        grading_mode=gmode,
        confirmation_source_request_id=confirmation_source,
        artifact_id=artifact_id,
        misconception_code=eff_mc,
    )

    # Round 66 Q2: Store a re-phrased stem for the upcoming delayed strict confirmation.
    if passed and not is_strict_recheck:
        rephrased_q = ""
        if isinstance(llm_res, dict):
            rephrased_q = str(llm_res.get("rephrase_question") or "").strip()[:500]
        if not rephrased_q:
            rephrased_q = (
                f"【隔日换问法独立复核】不依赖上次原话，请用你自己的推导/反例说明：{orig_q}"
                if zh
                else f"[Delayed Re-Check] Without repeating prior wording, justify in your own words: {orig_q}"
            )
        try:
            from contextlib import closing

            from deeptutor.services.practice.storage import initialize_practice

            with closing(sqlite3.connect(db_path, timeout=6)) as conn, conn:
                initialize_practice(conn)
                conn.execute(
                    """INSERT OR REPLACE INTO practice_confirmation_prompts(
                        entry_id, source_request_id, question, created_at
                    ) VALUES (?, ?, ?, ?)""",
                    (entry_id, gtok, rephrased_q, time.time()),
                )
        except Exception as exc:
            logger.debug("rubric_and_staging:L525 fallback skipped: %s", exc)

    result_payload: dict[str, Any] = {
        "entry_id": entry_id,
        "grade_token": gtok,
        "artifact_id": artifact_id,
        "passed": passed,
        "grading_mode": gmode,
        "score_earned": score_earned,
        "score_max": score_max,
        "score_ratio": score_ratio,
        "transcribed_steps": transcribed_steps,
        "step_verdicts": step_verdicts,
        "code_counterexample": None,
        "key_point_checklist": kp_checklist,
        "rubric_items": rubric_items,
        "earliest_error_step": None if passed else earliest_step,
        "earliest_error_text": "" if passed else earliest_text,
        "error_category": "complete" if passed else error_cat,
        "bug_tag": "" if passed else bug_tag,
        "misconception_code": eff_mc,
        "scratchpad_image_urls": [m["url"] for m in scratchpad_images],
        "feedback_summary": summary,
    }
    if img_url:
        result_payload["vision_tier_used"] = (
            vision_tier_used
            if vision_tier_used and vision_tier_used != "l4_archived_text_fallback"
            else "l3_cloud_byok"
        )
    return result_payload


def _issue_grade_token(
    db_path: Path,
    *,
    entry: dict[str, Any],
    user_answer: str,
    passed: bool,
    score_ratio: float,
    transcribed_steps: list[str],
    grading_mode: str,
    confirmation_source_request_id: str = "",
    artifact_id: str = "",
    misconception_code: str = "",
) -> str:
    """Persist a one-use receipt for the exact answer and reference graded."""
    from contextlib import closing

    from deeptutor.services.practice.storage import grade_answer_digest, grade_question_digest

    token = "gt_" + uuid.uuid4().hex[:20]
    transcribed = "\n".join(s.strip() for s in transcribed_steps if s and s.strip())[:20000]
    with closing(sqlite3.connect(db_path, timeout=10)) as conn, conn:
        ensure_closed_loop_tables(conn)
        conn.commit()
        conn.execute("BEGIN IMMEDIATE")
        # Existing receipts without a binding must be graded again. Serialize
        # the additive migration so simultaneous grading requests can both save.
        _add_column_if_missing(conn, "practice_grade_tokens", "question_digest", "TEXT NOT NULL DEFAULT ''")
        _add_column_if_missing(conn, "practice_grade_tokens", "answer_digest", "TEXT NOT NULL DEFAULT ''")
        _add_column_if_missing(
            conn, "practice_grade_tokens", "confirmation_source_request_id", "TEXT NOT NULL DEFAULT ''"
        )
        _add_column_if_missing(conn, "practice_grade_tokens", "artifact_id", "TEXT NOT NULL DEFAULT ''")
        _add_column_if_missing(conn, "practice_grade_tokens", "misconception_code", "TEXT NOT NULL DEFAULT ''")
        conn.execute(
            """
            INSERT INTO practice_grade_tokens(
                grade_token, entry_id, passed, score_ratio, transcribed_text,
                grading_mode, created_at, question_digest, answer_digest,
                confirmation_source_request_id, artifact_id, misconception_code
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                token,
                int(entry["id"]),
                int(bool(passed)),
                float(score_ratio),
                transcribed,
                grading_mode,
                time.time(),
                grade_question_digest(entry),
                grade_answer_digest(user_answer),
                confirmation_source_request_id,
                str(artifact_id or "").strip(),
                str(misconception_code or "").strip()[:64],
            ),
        )
    return token


def _record_rubric_diagnosis(
    db_path: Path,
    entry: dict[str, Any],
    *,
    step_num: int,
    step_text: str,
    bug_tag: str,
    diagnosis: str,
    misconception_code: str = "",
) -> None:
    diag_id = "rg_" + uuid.uuid4().hex[:16]
    try:
        from contextlib import closing

        with closing(sqlite3.connect(db_path, timeout=10)) as conn, conn:
            ensure_closed_loop_tables(conn)
            conn.execute(
                """
                INSERT INTO practice_step_diagnoses(
                    diag_id, entry_id, broken_step_number, broken_step_text,
                    bug_tag, diagnosis, fix_guide, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (diag_id, int(entry["id"]), int(step_num), step_text[:240], bug_tag[:48], diagnosis[:360], "", time.time()),
            )
    except Exception as exc:  # noqa: BLE001
        logger.debug("Rubric diagnosis log skipped: %s", exc)
    record_practice_observation(
        db_path,
        event_kind="step_diagnosis",
        blindspot_tag=bug_tag,
        material_id=str(entry.get("material_id") or ""),
        question_text=str(entry.get("question") or ""),
        passed=False,
        source_id=diag_id,
        misconception_code=misconception_code,
    )


async def capture_turn_as_mistake(
    store: Any,
    *,
    user_prompt: str,
    assistant_answer: str,
    session_id: str = "",
    turn_id: str = "",
    material_id: str = "",
    material_title: str = "",
    locator: int = 0,
    language: str = "zh",
) -> dict[str, Any]:
    """One-click '📌 收入错题闭环池' directly from a Chat / Reading / Mastery Q&A turn."""
    from deeptutor.services.practice.storage import initialize_practice

    zh = language.lower().startswith("zh")
    u_text = (user_prompt or "").strip()
    a_text = (assistant_answer or "").strip()
    if len(u_text) < 2 and len(a_text) < 10:
        raise ValueError("Turn content is too short to capture as a mistake card")

    sys_p = (
        "你是错题本结构化提炼引擎。用户刚在对话中询问了一道不懂的题目或核心难题，请直接将本轮问答提炼为 **1 张可直接复习的错题卡**。\n"
        "要求：保留原题完整题干（公式用 $...$），提炼准确简洁的 `correct_answer`、3 句以内直击要害的 `explanation` 和 4～12 字 `blindspot_tag`。\n"
        "严格只输出 JSON："
        '{"question":"完整题干","question_type":"fill_in_blank","correct_answer":"精炼标准答案","explanation":"核心解析与防坑要点","blindspot_tag":"核心考点标签"}'
        if zh
        else "Distill this Q&A turn into ONE clean, review-ready mistake card for spaced repetition.\n"
        'Return ONLY JSON: {"question":"clean stem","question_type":"fill_in_blank","correct_answer":"concise target","explanation":"key rationale","blindspot_tag":"short tag"}'
    )
    usr_p = f"学生提问：{u_text[:1800]}\nAI 讲解：{a_text[:2800]}"
    llm_res = await _call_llm_json(sys_p, usr_p, timeout_sec=12.0)

    q_stem = str((llm_res or {}).get("question") or "").strip()
    correct_ans = str((llm_res or {}).get("correct_answer") or "").strip()
    explanation = str((llm_res or {}).get("explanation") or "").strip()
    tag = str((llm_res or {}).get("blindspot_tag") or "").strip()[:32]

    if not q_stem:
        from deeptutor.utils.latex.text_safe import truncate_math_safe

        q_stem = truncate_math_safe(u_text, 600) if len(u_text) >= 6 else _clean_snippet(a_text, 240)
    if not correct_ans:
        from deeptutor.utils.latex.text_safe import collapse_display_math

        # Collapse multiline `$$...$$` before grabbing the first paragraph so `$$` lines aren't dropped
        collapsed_a = collapse_display_math(a_text, allow_inline_demotion=True)
        first_para = [p.strip() for p in collapsed_a.splitlines() if len(p.strip()) >= 6]
        correct_ans = _clean_snippet(first_para[0] if first_para else collapsed_a, 140)
    if not explanation:
        explanation = _clean_snippet(a_text, 420)
    if not tag:
        tag = _clean_snippet(u_text or material_title or ("对话错题沉淀" if zh else "Chat Mistake"), 16)

    q_hash = hashlib.sha256(f"{session_id}:{turn_id}:{q_stem[:160]}".encode("utf-8")).hexdigest()[:20]
    question_id = f"turncap:{q_hash}"
    origin_ref = session_id or material_id or "chat-capture"

    entry_payload = {
        "origin_type": "external_import",
        "origin_ref": origin_ref,
        "question_id": question_id,
        "question": q_stem,
        "question_type": "fill_in_blank",
        "options": {},
        "correct_answer": correct_ans,
        "explanation": explanation,
        "difficulty": "medium",
        "is_correct": False,
        "source": "deep_question",
        "material_id": material_id,
        "material_title": material_title or ("对话错题本" if zh else "Chat Mistake Capture"),
        "section_id": str(locator) if locator > 0 else "",
        "section_title": f"p.{locator}" if locator > 0 else "",
        "knowledge_point_id": tag,
        "attempt_count": 0,
    }
    from deeptutor.reading.paper_guard import enforce_paper_fsrs_guard

    entry_id = 0
    if enforce_paper_fsrs_guard(material_id, source="deep_question").allowed:
        await store.upsert_notebook_entries(None, [entry_payload])
        saved = await store.find_notebook_entry_by_origin("external_import", origin_ref, question_id)
        entry_id = int(saved["id"]) if saved and saved.get("id") else 0

    now = time.time()
    db_path = Path(store.db_path)
    if entry_id > 0:
        with open_sqlite(db_path, timeout=10) as conn:
            initialize_practice(conn)
            ensure_closed_loop_tables(conn)
            conn.execute(
                "UPDATE notebook_entries SET resolved = 0, updated_at = ? WHERE id = ?",
                (now, entry_id),
            )
            conn.execute(
                """
                INSERT INTO practice_review_state(
                    entry_id, is_mistake, first_wrong_at, due_at, interval_days,
                    ease, streak, lapses, review_count, last_review_at, version
                ) VALUES (?, 1, ?, ?, 1.0, 2.5, 0, 0, 0, ?, 1)
                ON CONFLICT(entry_id) DO UPDATE SET
                    is_mistake = 1,
                    due_at = MIN(practice_review_state.due_at, excluded.due_at),
                    last_review_at = excluded.last_review_at
                """,
                (entry_id, now, now, now),
            )
            conn.commit()

    synced_kps = record_practice_observation(
        store.db_path,
        event_kind="micro_check",
        blindspot_tag=tag,
        material_id=material_id,
        question_text=q_stem,
        passed=False,
        source_id=question_id,
    )

    return {
        "entry_id": entry_id,
        "question_id": question_id,
        "blindspot_tag": tag,
        "question": q_stem,
        "practice_href": f"/learning/practice?question={entry_id}" if entry_id > 0 else "/learning/practice",
        "synced_mastery_kps": synced_kps,
    }


async def generate_exam_cheatsheet(
    db_path: Path,
    *,
    course_filter: str = "",
    language: str = "zh",
    path_id: str = "",
    allowed_material_ids: set[str] | None = None,
    pinned_notes: list[dict[str, str]] | None = None,
) -> dict[str, Any]:
    """Synthesize a personalized 1-page Pre-Exam Pitfall & Formula Cheat-Sheet from real user history."""
    from deeptutor.learning import policy as learning_policy
    from deeptutor.learning.storage import LearningStore
    from deeptutor.multi_user.learning_access import (
        assigned_reading_material_ids,
        is_learning_path_allowed,
        notebook_entry_acl_sql,
    )

    def _build_sync() -> dict[str, Any]:
        zh = language.lower().startswith("zh")
        clean_course = course_filter.strip()
        clean_pid = str(path_id or "").strip()
        eff_allowed = (
            set(allowed_material_ids)
            if allowed_material_ids is not None
            else assigned_reading_material_ids()
        )
        clean_pinned = [
            n
            for n in (pinned_notes or ())
            if isinstance(n, dict)
            and (str(n.get("title") or "").strip() or str(n.get("body") or "").strip())
        ]
        pinned_fp = hashlib.sha256(
            json.dumps(
                [
                    [
                        str(n.get("title") or ""),
                        str(n.get("body") or ""),
                        str(n.get("kp_id") or ""),
                        str(n.get("frame_id") or ""),
                    ]
                    for n in clean_pinned
                ],
                ensure_ascii=False,
            ).encode("utf-8")
        ).hexdigest()

        lstore = LearningStore()

        def _lstore_stat_sig() -> tuple[Any, ...]:
            l_db = getattr(lstore, "db_path", None)
            l_root = getattr(lstore, "_root", None)
            l_db_resolved = str(Path(l_db).resolve()) if l_db else ""
            l_db_sig = _wal_stat_sig(Path(l_db)) if l_db else (None, None)
            legacy_sig = (
                _stat_sig(Path(l_root) / f"{clean_pid}.json")
                if (l_root and clean_pid)
                else None
            )
            return (l_db_resolved, l_db_sig, legacy_sig)

        db_resolved = str(Path(db_path).resolve())
        base_key = (
            db_resolved,
            clean_pid,
            clean_course,
            language.lower(),
            frozenset(eff_allowed) if eff_allowed is not None else None,
            pinned_fp,
        )
        init_db_sig = _wal_stat_sig(Path(db_path))
        init_ls_sig = _lstore_stat_sig()
        cache_key = (*base_key, init_db_sig, init_ls_sig)
        now_mono = time.monotonic()
        with _CHEATSHEET_CACHE_LOCK:
            cached = _CHEATSHEET_CACHE.get(cache_key)
            if cached is not None and (now_mono - cached[0]) <= _CHEATSHEET_CACHE_TTL_SEC:
                _CHEATSHEET_CACHE.move_to_end(cache_key)
                return deepcopy(cached[1])

        ledger = get_cognitive_habit_ledger(
            db_path,
            language=language,
            allowed_material_ids=eff_allowed,
        )
        habits = ledger.get("cognitive_habits") or []

        acl_sql, acl_params = notebook_entry_acl_sql(eff_allowed, alias="n")

        registry = None
        try:
            from deeptutor.learning.atlas.loader import get_atlas_registry

            registry = get_atlas_registry()
        except Exception:  # noqa: BLE001
            registry = None

        resolved_subj_obj = None
        display_course = clean_course
        if clean_course and registry is not None:
            get_subj = getattr(registry, "get_subject_or_none", None)
            if callable(get_subj):
                resolved_subj_obj = get_subj(clean_course)
                if resolved_subj_obj is None and clean_course.lower() != clean_course:
                    resolved_subj_obj = get_subj(clean_course.lower())
            if resolved_subj_obj is not None:
                display_course = (
                    (resolved_subj_obj.name_zh if zh else resolved_subj_obj.name_en)
                    or resolved_subj_obj.name_zh
                    or resolved_subj_obj.name_en
                    or clean_course
                )

        def _looks_like_raw_kp_id(val: str) -> bool:
            s = val.strip()
            if not s:
                return False
            if s.lower().startswith("kc_") and len(s) >= 8:
                return True
            return bool(re.match(r"^[a-z]+_[a-z]+\.(?:u\d+|m\d+)", s, re.IGNORECASE))

        def _has_known_kc_prefix(cand: str) -> bool:
            if not cand or registry is None:
                return False
            if "." in cand:
                prefix = cand.split(".", 1)[0].strip()
                get_subj = getattr(registry, "get_subject_or_none", None)
                if prefix and callable(get_subj):
                    try:
                        if get_subj(prefix) is not None:
                            return True
                    except Exception:  # noqa: BLE001
                        pass
            v1_to_v2 = getattr(registry, "_v1_to_v2", None)
            if isinstance(v1_to_v2, dict) and cand in v1_to_v2:
                return True
            kcs_map = getattr(registry, "_kcs", None)
            if isinstance(kcs_map, dict) and cand in kcs_map:
                return True
            if cand.lower().startswith("kc_"):
                is_v2_fn = getattr(registry, "is_v2", None)
                if not callable(is_v2_fn) or not is_v2_fn():
                    return True
            return False

        def _resolve_kp_label(raw_kp: str, fallback: str = "") -> str:
            raw_s = str(raw_kp or "").strip()
            fb_s = str(fallback or "").strip()
            if registry is not None:
                for cand in (raw_s, fb_s):
                    if not cand or not _has_known_kc_prefix(cand):
                        continue
                    kc = None
                    get_kc = getattr(registry, "get_kc_or_none", None)
                    if callable(get_kc):
                        try:
                            kc = get_kc(cand)
                        except Exception:  # noqa: BLE001
                            kc = None
                    if kc is None:
                        try:
                            kc = registry.get_kc_or_alias(cand)
                        except Exception:  # noqa: BLE001
                            kc = None
                    if kc is not None and getattr(kc, "name_zh", ""):
                        return str(kc.name_zh).strip()
            if fb_s and not _looks_like_raw_kp_id(fb_s):
                return fb_s
            if raw_s and not _looks_like_raw_kp_id(raw_s):
                return raw_s
            return fb_s or raw_s

        stubborn_rows: list[dict[str, Any]] = []
        illusions: list[dict[str, Any]] = []
        if db_path.exists():
            try:
                with open_sqlite(db_path, timeout=10) as conn:
                    conn.row_factory = sqlite3.Row
                    ensure_closed_loop_tables(conn)
                    has_nb = bool(
                        conn.execute(
                            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='notebook_entries'"
                        ).fetchone()
                    )
                    has_rs = conn.execute(
                        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='practice_review_state'"
                    ).fetchone()
                    if has_rs and has_nb:
                        nb_cols = {
                            str(r[1])
                            for r in conn.execute("PRAGMA table_info(notebook_entries)").fetchall()
                        }
                        sql = f"""
                            SELECT n.id, n.question, n.correct_answer, n.explanation,
                                   n.material_title, n.section_title, n.knowledge_point_id,
                                   r.lapses, r.review_count
                            FROM notebook_entries n
                            JOIN practice_review_state r ON r.entry_id = n.id
                            WHERE r.is_mistake = 1
                              {acl_sql}
                        """  # nosec B608
                        params: list[Any] = [*acl_params]
                        if clean_course:
                            like_q = f"%{clean_course}%"
                            if "subject_id" in nb_cols:
                                sql += " AND (n.subject_id = ? OR n.material_title LIKE ? OR n.knowledge_point_id LIKE ?)"
                                params.extend([clean_course, like_q, like_q])
                            else:
                                sql += " AND (n.material_title LIKE ? OR n.knowledge_point_id LIKE ?)"
                                params.extend([like_q, like_q])
                        sql += " ORDER BY r.lapses DESC, r.review_count DESC, n.updated_at DESC LIMIT 8"
                        for row in conn.execute(sql, params).fetchall():
                            stubborn_rows.append(dict(row))

                    if has_nb:
                        for row in conn.execute(
                            f"""
                            SELECT tc.diagnosis_tag, tc.diagnosis_detail, tc.question
                            FROM practice_transfer_challenges tc
                            LEFT JOIN notebook_entries n ON n.id = tc.entry_id
                            WHERE tc.verified = 1 AND tc.passed = 0
                              {acl_sql}
                            ORDER BY tc.created_at DESC LIMIT 5
                            """,  # nosec B608 - fixed scope SQL; values bound
                            acl_params,
                        ).fetchall():
                            illusions.append(dict(row))
                    elif eff_allowed is None:
                        for row in conn.execute(
                            """
                            SELECT diagnosis_tag, diagnosis_detail, question
                            FROM practice_transfer_challenges
                            WHERE verified = 1 AND passed = 0
                            ORDER BY created_at DESC LIMIT 5
                            """
                        ).fetchall():
                            illusions.append(dict(row))
                    if _wal_stat_sig(Path(db_path)) != init_db_sig:
                        conn.commit()
                        conn.execute("PRAGMA wal_checkpoint(PASSIVE)")
            except Exception as exc:  # noqa: BLE001
                logger.debug("Exam cheatsheet DB read skipped: %s", exc)

        weak_kps: list[str] = []
        weak_kp_items: list[dict[str, str]] = []
        loaded_progress_subject = ""
        try:
            def _collect_weak_from_progress(prog: Any, pid_val: str) -> None:
                nonlocal display_course, loaded_progress_subject
                if prog is None:
                    return
                prog_subj = str(getattr(prog, "atlas_subject_id", "") or "").strip()
                if (
                    clean_course
                    and prog_subj
                    and prog_subj.casefold() != clean_course.casefold()
                    and pid_val != clean_course
                ):
                    return
                if not loaded_progress_subject and prog_subj:
                    loaded_progress_subject = prog_subj
                if not display_course and getattr(prog, "name", ""):
                    display_course = str(prog.name).strip()
                summary = learning_policy.map_summary(prog)
                target_subj_cf = prog_subj.casefold()
                for mod in summary.get("modules") or []:
                    mod_id = str(mod.get("id") or "").strip()
                    if mod_id == "M0" or mod_id.endswith(".m0") or mod.get("order") == 0:
                        continue
                    for kp in mod.get("knowledge_points") or []:
                        if not kp.get("mastered") and str(kp.get("status") or "") != "mastered":
                            raw_kp_name = str(kp.get("name") or "").strip()
                            raw_kp_id = str(kp.get("atlas_kc_id") or kp.get("id") or "").strip()
                            kp_subj = str(kp.get("subject_id") or "").strip()
                            if target_subj_cf and kp_subj and kp_subj.casefold() != target_subj_cf:
                                continue
                            if (
                                target_subj_cf
                                and raw_kp_id
                                and _has_known_kc_prefix(raw_kp_id)
                                and raw_kp_id.split(".", 1)[0].strip().casefold() != target_subj_cf
                            ):
                                continue
                            kp_tier = str(kp.get("tier") or "A").strip() or "A"
                            kp_name = _resolve_kp_label(raw_kp_id, raw_kp_name)
                            if kp_name and kp_name not in weak_kps:
                                weak_kps.append(kp_name)
                                weak_kp_items.append(
                                    {
                                        "kp_id": raw_kp_id or kp_name,
                                        "title": kp_name,
                                        "tier": kp_tier,
                                    }
                                )
                        if len(weak_kps) >= 6:
                            return

            if clean_pid:
                if is_learning_path_allowed(clean_pid, eff_allowed, lstore=lstore):
                    prog = lstore.load(clean_pid)
                    if (
                        prog is not None
                        and clean_course
                        and display_course == clean_course
                        and getattr(prog, "name", "")
                    ):
                        display_course = str(prog.name).strip()
                    _collect_weak_from_progress(prog, clean_pid)
            else:
                if clean_course and display_course == clean_course and lstore.exists(clean_course):
                    pr_direct = lstore.load(clean_course)
                    if pr_direct is not None and getattr(pr_direct, "name", ""):
                        display_course = str(pr_direct.name).strip()
                for pid in lstore.list_all()[:12]:
                    if not is_learning_path_allowed(pid, eff_allowed, lstore=lstore):
                        continue
                    _collect_weak_from_progress(lstore.load(pid), pid)
                    if len(weak_kps) >= 6:
                        break
        except Exception as exc:  # noqa: BLE001
            logger.debug("rubric_and_staging:L841 fallback skipped: %s", exc)

        resolved_subject_id = (
            (resolved_subj_obj.subject_id if resolved_subj_obj is not None else "")
            or loaded_progress_subject
            or (
                clean_course.lower()
                if clean_course.lower() in _SUBJECT_REDLINES
                else ""
            )
        ).strip()
        if (
            not display_course
            and resolved_subject_id
            and registry is not None
        ):
            atlas_lookup_sid = "h_bio" if resolved_subject_id == "j_bio" else resolved_subject_id
            subj_dirs = getattr(registry, "_subject_dirs", {})
            loaded_subjs = getattr(registry, "_subjects", {})
            if atlas_lookup_sid in subj_dirs or atlas_lookup_sid in loaded_subjs:
                try:
                    lazy_subj = registry.get_subject_or_none(atlas_lookup_sid)
                    if lazy_subj is not None:
                        display_course = (
                            (lazy_subj.name_zh if zh else lazy_subj.name_en)
                            or lazy_subj.name_zh
                            or lazy_subj.name_en
                            or display_course
                        )
                except Exception:  # noqa: BLE001
                    pass

        if display_course:
            title = (
                f"《{display_course}》考前 1 页防坑急救单"
                if zh
                else f"{display_course} — 1-Page Pre-Exam Pitfall Cheat-Sheet"
            )
        else:
            title = (
                "我的个人专属考前 1 页防坑与必背急救单"
                if zh
                else "Personalized 1-Page Pre-Exam Pitfall Cheat-Sheet"
            )

        # Build structured metrics (3 pills)
        dr_rate = ledger.get("delayed_retention_rate")
        dr_samples = int(ledger.get("delayed_retention_samples", 0) or 0)
        if zh:
            dr_str = (
                f"{dr_rate}% (n={dr_samples})"
                if dr_rate is not None
                else f"样本不足 (n={dr_samples}/5)"
            )
            metrics_items = [
                {
                    "key": "first_pass_transfer_rate",
                    "label": "变式首次通关率",
                    "value": f"{ledger.get('first_pass_transfer_rate', 0)}%",
                    "detail": f"n={ledger.get('total_transfer_tested', 0)}",
                },
                {
                    "key": "verified_mastered_count",
                    "label": "独立验证掌握",
                    "value": f"{ledger.get('verified_mastered_count', 0)}",
                    "detail": "题",
                },
                {
                    "key": "delayed_retention_rate",
                    "label": "隔日延迟留存",
                    "value": f"{dr_rate}%" if dr_rate is not None else "样本不足",
                    "detail": f"n={dr_samples}" if dr_rate is not None else f"n={dr_samples}/5",
                },
            ]
        else:
            dr_str = (
                f"{dr_rate}% (n={dr_samples})"
                if dr_rate is not None
                else f"insufficient samples (n={dr_samples}/5)"
            )
            metrics_items = [
                {
                    "key": "first_pass_transfer_rate",
                    "label": "1st-Pass Transfer",
                    "value": f"{ledger.get('first_pass_transfer_rate', 0)}%",
                    "detail": f"n={ledger.get('total_transfer_tested', 0)}",
                },
                {
                    "key": "verified_mastered_count",
                    "label": "Verified Mastered",
                    "value": f"{ledger.get('verified_mastered_count', 0)}",
                    "detail": "items",
                },
                {
                    "key": "delayed_retention_rate",
                    "label": "Delayed Retention",
                    "value": f"{dr_rate}%" if dr_rate is not None else "Insufficient",
                    "detail": f"n={dr_samples}" if dr_rate is not None else f"n={dr_samples}/5",
                },
            ]

        # Build structured redlines (user cognitive habits OR 3 subject-specific redlines)
        redlines_items: list[dict[str, Any]] = []
        if habits:
            for hb in habits[:3]:
                redlines_items.append(
                    {
                        "title": str(hb.get("label") or "").strip(),
                        "prescription": str(hb.get("prescription") or "").strip(),
                        "count": int(hb.get("count") or 0),
                        "source": "habit",
                    }
                )
        else:
            preset_redlines = _SUBJECT_REDLINES.get(resolved_subject_id, _GENERIC_REDLINES)
            for item in preset_redlines[:3]:
                redlines_items.append(
                    {
                        "title": item["title_zh"] if zh else item["title_en"],
                        "prescription": item["rx_zh"] if zh else item["rx_en"],
                        "count": None,
                        "source": "subject_rule",
                    }
                )

        # Build structured Section 2: stubborn mistakes OR 4-6 core formulas via single-subject lazy Atlas load
        formula_mistake_items: list[dict[str, Any]] = []
        if stubborn_rows:
            for r in stubborn_rows[:6]:
                src = " ".join(
                    p
                    for p in (
                        str(r.get("material_title") or "").strip(),
                        str(r.get("section_title") or "").strip(),
                    )
                    if p
                )
                kp_label = (
                    _resolve_kp_label(
                        str(r.get("knowledge_point_id") or ""),
                        str(r.get("section_title") or ""),
                    )
                    or ("高频薄弱点" if zh else "Weak Spot")
                )
                q_snip = _clean_snippet(str(r.get("question") or ""), 90)
                a_snip = _clean_snippet(str(r.get("correct_answer") or ""), 90)
                e_snip = _clean_snippet(str(r.get("explanation") or ""), 120)
                formula_mistake_items.append(
                    {
                        "kind": "mistake",
                        "title": kp_label,
                        "source_label": src,
                        "formula_or_prompt": q_snip,
                        "key_conclusion": a_snip,
                        "pitfall_tip": e_snip,
                    }
                )
        else:
            core_unit_labels: list[str] = []
            if registry is not None and resolved_subject_id:
                atlas_lookup_sid = "h_bio" if resolved_subject_id == "j_bio" else resolved_subject_id
                subj_dirs = getattr(registry, "_subject_dirs", {})
                loaded_subjs = getattr(registry, "_subjects", {})
                if atlas_lookup_sid in subj_dirs or atlas_lookup_sid in loaded_subjs:
                    try:
                        v2_plan = registry.get_v2_plan(atlas_lookup_sid)
                        if v2_plan is not None and getattr(v2_plan, "units", None):
                            for u in v2_plan.units:
                                u_name = str(getattr(u, "name_zh", "") or "").strip()
                                if u_name and not _looks_like_raw_kp_id(u_name):
                                    core_unit_labels.append(u_name)
                                if len(core_unit_labels) >= 6:
                                    break
                        else:
                            s_spec = registry.get_subject_or_none(atlas_lookup_sid)
                            if s_spec is not None:
                                for mod in s_spec.modules:
                                    m_name = str(getattr(mod, "name_zh", "") or "").strip()
                                    if m_name and not _looks_like_raw_kp_id(m_name):
                                        core_unit_labels.append(m_name)
                                    if len(core_unit_labels) >= 6:
                                        break
                    except Exception:  # noqa: BLE001
                        pass
            preset_formulas = _SUBJECT_CORE_FORMULAS.get(
                resolved_subject_id, _GENERIC_CORE_FORMULAS
            )
            for f_item in preset_formulas[:6]:
                # Never blindly zip unrelated weak_kps[idx] or module titles onto curated formula cards.
                unit_tag = str(f_item.get("unit_zh" if zh else "unit_en") or "").strip()
                formula_mistake_items.append(
                    {
                        "kind": "formula",
                        "title": f_item["title_zh"] if zh else f_item["title_en"],
                        "source_label": unit_tag,
                        "formula_or_prompt": f_item["formula_zh"] if zh else f_item["formula_en"],
                        "key_conclusion": f_item["conclusion_zh"] if zh else f_item["conclusion_en"],
                        "pitfall_tip": f_item["tip_zh"] if zh else f_item["tip_en"],
                    }
                )

        # Build structured transfer traps
        trap_items: list[dict[str, str]] = [
            {
                "tag": str(ill.get("diagnosis_tag") or ("变式陷阱" if zh else "Transfer Trap")),
                "detail": _clean_snippet(str(ill.get("diagnosis_detail") or ""), 110),
            }
            for ill in illusions[:4]
        ]

        # Build structured priority KPs
        priority_kp_items: list[dict[str, str]] = [
            {
                "kp_id": str(item.get("kp_id") or ""),
                "title": str(item.get("title") or ""),
                "tier": str(item.get("tier") or "A"),
            }
            for item in weak_kp_items[:6]
        ]

        lines: list[str] = [f"# {title}", ""]
        if zh:
            lines.append(
                f"> 变式首次通关率 **{ledger.get('first_pass_transfer_rate', 0)}%** (n={ledger.get('total_transfer_tested', 0)}) · "
                f"独立验证掌握 **{ledger.get('verified_mastered_count', 0)}** 题 · "
                f"隔日延迟留存 **{dr_str}**"
            )
            if clean_pinned:
                lines.append("")
                lines.append("## 零、我的课堂精选重点与核心公式")
                for idx, note in enumerate(clean_pinned[:12], 1):
                    n_title = str(note.get("title") or f"课堂重点 {idx}").strip()
                    n_body = _clean_snippet(str(note.get("body") or ""), 280)
                    kp_label = _resolve_kp_label(str(note.get("kp_id") or "")) if note.get("kp_id") else ""
                    kp_tag = f"（{kp_label}）" if kp_label else ""
                    lines.append(f"- **[{idx}] {n_title}**{kp_tag}：{n_body}")

            zh_sections: list[tuple[str, list[str]]] = []

            habit_lines: list[str] = []
            for idx, rl in enumerate(redlines_items, 1):
                if rl["source"] == "habit" and rl["count"] is not None:
                    habit_lines.append(
                        f"{idx}. **{rl['title']}（累计踩坑 {rl['count']} 次）** — 急救口诀：{rl['prescription']}"
                    )
                else:
                    habit_lines.append(
                        f"{idx}. **{rl['title']}** — 急救口诀：{rl['prescription']}"
                    )
            redline_heading = (
                f"进考场前必须盯死的 {len(redlines_items)} 条个人思维病根红线"
                if habits
                else f"进考场前必须盯死的 {len(redlines_items)} 条学科防坑红线"
            )
            zh_sections.append((redline_heading, habit_lines))

            stubborn_lines: list[str] = []
            for idx, fm in enumerate(formula_mistake_items, 1):
                src_part = f"（{fm['source_label']}）" if fm["source_label"] else ""
                if fm["kind"] == "mistake":
                    stubborn_lines.append(f"- **[{idx}] {fm['title']}**{src_part}：{fm['formula_or_prompt']}")
                    stubborn_lines.append(f"  - 必记结论：{fm['key_conclusion']}")
                    if fm["pitfall_tip"]:
                        stubborn_lines.append(f"  - 防坑提示：{fm['pitfall_tip']}")
                else:
                    stubborn_lines.append(f"- **[{idx}] {fm['title']}**{src_part}：{fm['formula_or_prompt']}")
                    stubborn_lines.append(f"  - 核心要点：{fm['key_conclusion']}")
                    if fm["pitfall_tip"]:
                        stubborn_lines.append(f"  - 易错提醒：{fm['pitfall_tip']}")
            formula_heading = (
                f"高频顽固错题与核心必背公式速查（{len(formula_mistake_items)} 项）"
                if stubborn_rows
                else f"核心必背公式与易错点速查（{len(formula_mistake_items)} 项）"
            )
            zh_sections.append((formula_heading, stubborn_lines))

            if trap_items:
                ill_lines = [
                    f"- **{tr['tag']}**：{tr['detail']}"
                    for tr in trap_items
                ]
                zh_sections.append(
                    (f"曾被抓包的「假学会」换皮陷阱警戒（{len(trap_items)} 项）", ill_lines)
                )

            if priority_kp_items:
                weak_lines = [f"- {kp['title']}" for kp in priority_kp_items]
                zh_sections.append(
                    (f"考前最后 30 分钟优先扫雷的知识节点（{len(priority_kp_items)} 项）", weak_lines)
                )

            zh_numerals = ("一", "二", "三", "四", "五")
            for s_idx, (heading, sec_lines) in enumerate(zh_sections):
                num_label = zh_numerals[s_idx] if s_idx < len(zh_numerals) else str(s_idx + 1)
                lines.append("")
                lines.append(f"## {num_label}、{heading}")
                lines.extend(sec_lines)
        else:
            lines.append(
                f"> 1st-Pass Transfer **{ledger.get('first_pass_transfer_rate', 0)}%** (n={ledger.get('total_transfer_tested', 0)}) · "
                f"Verified Mastered **{ledger.get('verified_mastered_count', 0)}** · "
                f"Delayed Retention **{dr_str}**"
            )
            if clean_pinned:
                lines.append("")
                lines.append("## 0. Pinned Classroom Keypoints & Core Formulas")
                for idx, note in enumerate(clean_pinned[:12], 1):
                    n_title = str(note.get("title") or f"Keypoint {idx}").strip()
                    n_body = _clean_snippet(str(note.get("body") or ""), 280)
                    kp_label = _resolve_kp_label(str(note.get("kp_id") or "")) if note.get("kp_id") else ""
                    kp_tag = f" ({kp_label})" if kp_label else ""
                    lines.append(f"- **[{idx}] {n_title}**{kp_tag}: {n_body}")

            en_sections: list[tuple[str, list[str]]] = []

            en_habit_lines: list[str] = []
            for idx, rl in enumerate(redlines_items, 1):
                if rl["source"] == "habit" and rl["count"] is not None:
                    en_habit_lines.append(
                        f"{idx}. **{rl['title']} (×{rl['count']})** — Rule: {rl['prescription']}"
                    )
                else:
                    en_habit_lines.append(
                        f"{idx}. **{rl['title']}** — Rule: {rl['prescription']}"
                    )
            en_redline_heading = (
                f"Personal Cognitive Redlines ({len(redlines_items)} Checks)"
                if habits
                else f"Subject Pitfall Redlines ({len(redlines_items)} Checks)"
            )
            en_sections.append((en_redline_heading, en_habit_lines))

            en_stubborn_lines: list[str] = []
            for idx, fm in enumerate(formula_mistake_items, 1):
                src_part = f" ({fm['source_label']})" if fm["source_label"] else ""
                en_stubborn_lines.append(f"- **[{idx}] {fm['title']}**{src_part}: {fm['formula_or_prompt']}")
                en_stubborn_lines.append(f"  - Key takeaway: {fm['key_conclusion']}")
                if fm["pitfall_tip"]:
                    en_stubborn_lines.append(f"  - Watch out: {fm['pitfall_tip']}")
            en_formula_heading = (
                f"High-Risk Stubborn Mistakes & Key Formulas ({len(formula_mistake_items)})"
                if stubborn_rows
                else f"Core Formulas, Theorems & Pitfall Tips ({len(formula_mistake_items)})"
            )
            en_sections.append((en_formula_heading, en_stubborn_lines))

            if trap_items:
                en_ill_lines = [
                    f"- **{tr['tag']}**: {tr['detail']}"
                    for tr in trap_items
                ]
                en_sections.append(
                    (f"Illusion-of-Competence Transfer Traps ({len(trap_items)})", en_ill_lines)
                )

            if priority_kp_items:
                en_weak_lines = [f"- {kp['title']}" for kp in priority_kp_items]
                en_sections.append(
                    (f"Final 30-Minute Priority Objectives ({len(priority_kp_items)})", en_weak_lines)
                )

            for s_idx, (heading, sec_lines) in enumerate(en_sections, 1):
                lines.append("")
                lines.append(f"## {s_idx}. {heading}")
                lines.extend(sec_lines)

        markdown = "\n".join(lines).strip()
        result = {
            "title": title,
            "markdown": markdown,
            "habits_count": len(habits),
            "stubborn_count": len(stubborn_rows),
            "illusions_count": len(illusions),
            "weak_kps_count": len(weak_kps),
            "pinned_notes_count": len(clean_pinned),
            "subject_id": resolved_subject_id or None,
            "metrics": metrics_items,
            "redlines": redlines_items,
            "formulas_and_mistakes": formula_mistake_items,
            "transfer_traps": trap_items,
            "priority_kps": priority_kp_items,
        }
        post_db_sig = _wal_stat_sig(Path(db_path))
        post_ls_sig = _lstore_stat_sig()
        post_key = (*base_key, post_db_sig, post_ls_sig)
        stored_at = time.monotonic()
        with _CHEATSHEET_CACHE_LOCK:
            _CHEATSHEET_CACHE[post_key] = (stored_at, deepcopy(result))
            _CHEATSHEET_CACHE.move_to_end(post_key)
            while len(_CHEATSHEET_CACHE) > _CHEATSHEET_CACHE_MAXSIZE:
                _CHEATSHEET_CACHE.popitem(last=False)
        return result

    return await asyncio.to_thread(_build_sync)


# ── 9. Round 63 P2: First-Pass Active Reading Synthesis & Embedded Mastery Gate ─


async def generate_reading_active_brief(
    db_path: Path,
    *,
    material_id: str,
    locator: int = 1,
    language: str = "zh",
) -> dict[str, Any]:
    """Orbit-inspired 3-minute active reading brief + embedded mastery gate for the open page.

    Combines:
    - Real textbook unit text + auto-attached PDF page PNG when formula garbling is detected.
    - 3-sentence conceptual backbone (`skeleton`), exam-critical formula + domain prerequisites,
      1 intuition-breaking `killer_counterexample`, and 1 embedded 4-choice checkpoint (`gate_question`).
    """
    zh = language.lower().startswith("zh")
    mid = (material_id or "").strip()
    target_loc = max(1, int(locator or 1))
    if not mid:
        raise ValueError("material_id is required")

    mat_title = ""
    unit_count = 0
    try:
        from deeptutor.reading.store import ReadingStore

        manifest = ReadingStore().manifest(mid)
        mat_title = str(getattr(manifest, "title", "") or "").strip()
        unit_count = manifest.unit_count
    except Exception as exc:  # noqa: BLE001
        logger.debug("rubric_and_staging:L971 fallback skipped: %s", exc)

    if unit_count and target_loc > unit_count:
        raise ValueError("页码已失效，请重新打开资料。" if zh else "The page is no longer available.")
    excerpt, page_img_url, has_garble = _load_reading_excerpt_with_vision(
        mid, target_loc, max_chars=2400
    )
    # render_units wraps empty pages in a diagnostic label. Neither that label
    # nor the file name is evidence from which to manufacture a question.
    excerpt = re.sub(r"^--- \w+ \d+ ---\s*", "", excerpt.strip())
    if excerpt == "(empty)":
        excerpt = ""
    no_text = (
        "这一页没有可核对的文字。请查看原图，或先识别本页再试。"
        if zh else "No readable text on this page. Check the original image or recognize the page first."
    )
    if not excerpt and not page_img_url:
        raise ValueError(no_text)
    # Round 64 P2.1: ScholarPhi cross-page symbol definitions injected directly into active brief
    page_symbols = load_page_symbol_definitions(mid, target_loc, excerpt=excerpt, limit=6)
    symbols_prompt_block = ""
    if page_symbols:
        sym_lines = "\n".join(
            f"- {s['symbol']}: {s['definition']} (首次定义 p.{s['first_locator']})"
            for s in page_symbols
        )
        symbols_prompt_block = f"\n本页涉及的跨页符号定义（ScholarPhi 自动溯源）：\n{sym_lines}\n"

    sys_p = (
        "你是学科研读导师。只依据当前原页和有明确出处的符号定义。\n"
        "辨明图中的横纵轴、图例、单位和条件。看不清的数值明确留空。自编举例与原图分开标注。没有可用证据就返回空对象。\n"
        "要求：\n"
        "1. `skeleton`：提炼 3 句极简因果主干（每句 ≤ 42 字，串起定义→推导→结论）；\n"
        "2. `core_formula_and_boundary`：点出本页最核心的公式/定理及其成立前提边界（所有数学公式必须用 $...$ 包裹）；\n"
        "3. `killer_counterexample`：给出 1 个最容易打破直觉的反例或前提失效情形；\n"
        "4. `gate_question`：设计 1 道 30 秒通关核验四选题，直击上述前提/反例（绝不考死记原句）。\n"
        "严格只输出 JSON："
        '{"skeleton":["主干1","主干2","主干3"],"core_formula_and_boundary":"核心公式与前提",'
        '"killer_counterexample":"1个经典反例",'
        '"gate_question":{"blindspot_tag":"4到12字考点","question":"题干",'
        '"choices":["正确结论","误区1","误区2","误区3"],"correct_index":0,"explanation":"2句话解析"}}'
        if zh
        else "Use only this page and cited definitions. Name visible axes, units and conditions. Never infer unreadable numbers. Label invented examples. Return {} if unsupported.\n"
        "Synthesize this textbook page into a crisp 3-minute active-construction brief:\n"
        "1. `skeleton`: 3 concise causal backbone sentences;\n"
        "2. `core_formula_and_boundary`: the exam-critical formula/theorem and its domain boundary (wrap math in $...$);\n"
        "3. `killer_counterexample`: 1 concrete counterexample where naive intuition breaks;\n"
        "4. `gate_question`: 1 30-second 4-choice mastery gate testing that exact boundary/counterexample.\n"
        "Return ONLY JSON: "
        '{"skeleton":["...","...","..."],"core_formula_and_boundary":"...","killer_counterexample":"...",'
        '"gate_question":{"blindspot_tag":"...","question":"...","choices":["correct","d1","d2","d3"],"correct_index":0,"explanation":"..."}}'
    )
    usr_p = (
        f"教材名称：{mat_title or mid}（第 {target_loc} 页/节）\n"
        f"{symbols_prompt_block}"
        f"页面文本节选：\n{excerpt or '(仅有原图。没有可读图像时请返回空对象。)'}"
    )

    llm_data = await _call_llm_json(
        sys_p,
        usr_p,
        timeout_sec=16.0,
        image_data_url=page_img_url,
        temperature=0.25,
    )

    skeleton: list[str] = []
    core_formula = ""
    counterexample = ""
    gate_tag = ""
    gate_q = ""
    gate_choices: list[str] = []
    gate_idx = 0
    gate_expl = ""

    if isinstance(llm_data, dict):
        raw_sk = llm_data.get("skeleton")
        if isinstance(raw_sk, list):
            skeleton = [str(s).strip() for s in raw_sk if str(s).strip()][:3]
        core_formula = str(llm_data.get("core_formula_and_boundary") or "").strip()[:480]
        counterexample = str(llm_data.get("killer_counterexample") or "").strip()[:420]
        raw_gq = llm_data.get("gate_question")
        if isinstance(raw_gq, dict):
            gate_tag = str(raw_gq.get("blindspot_tag") or "").strip()[:32]
            gate_q = str(raw_gq.get("question") or "").strip()
            rc = raw_gq.get("choices")
            if isinstance(rc, list) and len(rc) >= 4:
                gate_choices = [str(c).strip() for c in rc[:4] if str(c).strip()]
            try:
                gate_idx = int(raw_gq.get("correct_index", 0))
            except (TypeError, ValueError):
                gate_idx = 0
            gate_expl = str(raw_gq.get("explanation") or "").strip()
            if gate_q and len(gate_choices) >= 4:
                gate_idx, _ = await _verify_mcq_with_blind_solver(
                    gate_q, gate_choices, gate_idx, language=language
                )

    is_offline_fallback = False
    extractive_cloze: dict[str, Any] | None = None
    # Round 64 P2.2: Honest offline extractive brief fallback (full comprehension — never censor
    # reading-guide explanations with `[待下方默写]` blanks or slice across LaTeX environments!)
    if len(skeleton) < 2 or not core_formula or not counterexample or not gate_q or len(gate_choices) < 4:
        from deeptutor.utils.latex.text_safe import (
            has_broken_latex_env_or_braces,
            split_sentences_math_safe,
            stitch_formula_continuations,
        )

        from ..card_quality import has_unbalanced_math_or_markdown
        from .llm_helpers import _normalize_inline_math_text

        if not excerpt:
            raise ValueError(no_text)
        # Never present a partial model result as a literal excerpt.
        is_offline_fallback = True
        skeleton, core_formula, counterexample, gate_q, gate_choices, gate_tag = [], "", "", "", [], ""
        normalized_excerpt = stitch_formula_continuations(_normalize_inline_math_text(excerpt or ""))
        extractive_cloze = _build_extractive_cloze_from_text(normalized_excerpt, language=language)
        raw_lines = [
            ln.strip()
            for ln in split_sentences_math_safe(normalized_excerpt, min_len=8, split_pattern=r"[\n。！？!?]+")
            if len(ln.strip()) >= 8
            and not re.match(r"^-{2,}\s*(?:Page|Section)\b", ln.strip(), re.I)
            and not has_unbalanced_math_or_markdown(ln.strip())
            and not has_broken_latex_env_or_braces(ln.strip())
        ]
        # Exclude raw display environments (`\begin{array}`, `\begin{matrix}`, etc.) from quoted prose topics
        prose_lines = [
            ln
            for ln in raw_lines
            if r"\begin{" not in ln
            and "$$" not in ln
            and len(re.sub(r"\$[^$]*\$", "", ln).strip()) >= 6
        ]
        clean_lines = prose_lines or [ln for ln in raw_lines if r"\begin{" not in ln]
        if not clean_lines and not extractive_cloze:
            raise ValueError(no_text)
        page_label = f"{mat_title or mid} p.{target_loc}"
        fallback_topic = f"《{mat_title or mid}》第 {target_loc} 页核心结论" if zh else f"{mat_title or mid} (p.{target_loc})"
        lead_topic = _clean_snippet(clean_lines[0], 140) if clean_lines else fallback_topic
        if not lead_topic or r"\begin{" in lead_topic or has_broken_latex_env_or_braces(lead_topic):
            lead_topic = fallback_topic
        second_pt = _clean_snippet(clean_lines[1], 140) if len(clean_lines) > 1 else lead_topic
        if not second_pt or r"\begin{" in second_pt or has_broken_latex_env_or_braces(second_pt):
            second_pt = lead_topic
        third_pt = _clean_snippet(clean_lines[2], 140) if len(clean_lines) > 2 else second_pt
        if not third_pt or r"\begin{" in third_pt or has_broken_latex_env_or_braces(third_pt):
            third_pt = second_pt
        # Pick the richest complete formula-bearing sentence (uncensored!) for the Core Formula card
        formula_anchor = ""
        if extractive_cloze and extractive_cloze.get("source_sentence"):
            cand_anchor = str(extractive_cloze["source_sentence"]).strip()
            if not has_broken_latex_env_or_braces(cand_anchor) and not has_unbalanced_math_or_markdown(cand_anchor):
                formula_anchor = cand_anchor
        if not formula_anchor:
            formula_anchor = next(
                (ln for ln in raw_lines if "$" in ln and r"\begin{" not in ln and len(ln) <= 320),
                "",
            )

        if zh:
            if len(skeleton) < 2:
                skeleton = [
                    f"【原文句 1】{lead_topic}",
                    f"【原文句 2】{second_pt}",
                    f"【原文句 3】{third_pt}",
                ]
            if not core_formula:
                core_formula = (
                    f"原文核心锚点：{formula_anchor}（来源：{page_label}）"
                    if formula_anchor
                    else f"本页围绕「{lead_topic}」展开，请核对定义域与前提假设（来源：{page_label}）。"
                )
            if not counterexample:
                probe_subject = _clean_snippet(lead_topic, 64)
                if not probe_subject or "$" in probe_subject and has_broken_latex_env_or_braces(probe_subject):
                    probe_subject = fallback_topic
                counterexample = (
                    f"边界自查提示：若改写或删去「{probe_subject}」中的关键约束，原文命题是否仍然成立？"
                )
            if not gate_q or len(gate_choices) < 4:
                gate_tag = gate_tag or _clean_snippet(mat_title or "本页原文挖空", 14) or "本页原文核心"
                if extractive_cloze:
                    gate_q = extractive_cloze["prompt"]
                    gate_choices = []
                    gate_expl = f"原文对照：{extractive_cloze['source_sentence']}（{page_label}）"
                else:
                    gate_q = f"【第 {target_loc} 页离线原文填空】请用 1 句话复述本页「{lead_topic}」成立的关键前提或核心结论："
                    gate_choices = []
                    gate_expl = f"原文依据：{second_pt or lead_topic}（{page_label}）。"
                gate_idx = 0
        else:
            if len(skeleton) < 2:
                skeleton = [
                    f"Excerpt 1: {lead_topic}",
                    f"Excerpt 2: {second_pt}",
                    f"Excerpt 3: {third_pt}",
                ]
            if not core_formula:
                core_formula = (
                    f"Grounded anchor: {formula_anchor} ({page_label})"
                    if formula_anchor
                    else f"Verify all domain and prerequisite conditions of '{lead_topic}' ({page_label})."
                )
            if not counterexample:
                probe_subject = _clean_snippet(lead_topic, 72)
                if not probe_subject or has_broken_latex_env_or_braces(probe_subject):
                    probe_subject = fallback_topic
                counterexample = (
                    f"Boundary probe: What breaks if a constraint in '{probe_subject}' is relaxed?"
                )
            if not gate_q or len(gate_choices) < 4:
                gate_tag = gate_tag or _clean_snippet(mat_title or "Page Cloze", 20) or "Page Cloze"
                if extractive_cloze:
                    gate_q = extractive_cloze["prompt"]
                    gate_choices = []
                    gate_expl = f"Grounded sentence: {extractive_cloze['source_sentence']} ({page_label})"
                else:
                    gate_q = f"[Page {target_loc} Offline Recall] State the key premise or conclusion behind '{lead_topic}':"
                    gate_choices = []
                    gate_expl = f"Grounded source: {second_pt or lead_topic} ({page_label})."
                gate_idx = 0

    if len(gate_choices) >= 4:
        seed_key = f"rb:{mid}:{target_loc}:{gate_q[:60]}"
        options_map, correct_letter = _shuffle_four_options(gate_choices, gate_idx, seed_key)
        gate_mode = "choice"
        gate_expected = options_map.get(correct_letter, "")
        gate_hint = ""
    else:
        options_map = {}
        gate_mode = "cloze"
        gate_expected = (
            extractive_cloze["expected_answer"]
            if extractive_cloze
            else (second_pt if is_offline_fallback and second_pt else lead_topic if is_offline_fallback else "")
        )
        correct_letter = gate_expected
        gate_hint = (
            extractive_cloze["hint"]
            if extractive_cloze
            else ("输入挖空处的关键词或核心表达式…" if zh else "Type the missing term or core expression…")
        )

    rb_check_id = "mc_rb_" + uuid.uuid4().hex[:16]
    rb_tag = gate_tag or (mat_title[:16] if mat_title else "本页核心")
    rb_mc_mode = "generative" if gate_mode == "cloze" else "choice"
    rb_now = time.time()
    with open_sqlite(db_path, timeout=10) as conn:
        ensure_closed_loop_tables(conn)
        conn.execute(
            """
            INSERT INTO practice_micro_checks(
                check_id, blindspot_tag, question, options_json, correct_answer, explanation,
                session_id, turn_id, material_id, material_title, locator,
                question_mode, expected_answer, key_concepts_json, prompt_hint, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                rb_check_id,
                rb_tag,
                gate_q,
                json.dumps(options_map, ensure_ascii=False),
                correct_letter,
                gate_expl,
                "",
                f"reading_brief:{mid}:{target_loc}",
                mid,
                mat_title or mid,
                target_loc,
                rb_mc_mode,
                gate_expected,
                json.dumps([gate_expected] if gate_expected else [], ensure_ascii=False),
                gate_hint,
                rb_now,
            ),
        )
        conn.commit()

    return {
        "material_id": mid,
        "material_title": mat_title or mid,
        "locator": target_loc,
        "skeleton": skeleton[:3],
        "core_formula_and_boundary": core_formula,
        "killer_counterexample": counterexample,
        "gate_question": {
            "check_id": rb_check_id,
            "question_mode": gate_mode,
            "blindspot_tag": rb_tag,
            "question": gate_q,
            "options": options_map,
            "correct_answer": correct_letter,
            "expected_answer": gate_expected,
            "prompt_hint": gate_hint,
            "explanation": gate_expl,
        },
        "page_symbols": page_symbols,
        "is_offline_fallback": is_offline_fallback,
        "extractive_cloze": extractive_cloze,
        "has_formula_garble": has_garble,
        "vision_used": bool(page_img_url) and not is_offline_fallback,
    }


# ── 10. Round 64 P2.1: Video Slide Keyframe -> Active Micro-Check into FSRS ──


async def generate_video_slide_micro_check(
    db_path: Path,
    *,
    material_id: str,
    keyframe_id: str = "",
    timestamp: float = 0.0,
    time_label: str = "",
    caption: str = "",
    language: str = "zh",
) -> dict[str, Any]:
    """Turn a captured lecture slide / blackboard keyframe into a 30s active recall check.

    Loads the real saved slide JPEG (when present on disk) + surrounding transcript
    context, runs Vision LLM (or honest extractive cloze fallback), and persists into
    `practice_micro_checks` so missing it immediately enters the FSRS Mistake Loop.
    """
    import base64

    from deeptutor.multi_user.learning_access import assert_learning_material
    from deeptutor.reading.store import ReadingStore
    from deeptutor.reading.video_keyframes import (
        format_media_timestamp,
        list_video_keyframes,
        resolve_keyframe_image_path,
    )

    mid = (material_id or "").strip()
    if not mid:
        raise ValueError("material_id is required")
    assert_learning_material(mid)

    rstore = ReadingStore()
    mat_title = mid
    try:
        manifest = rstore.manifest(mid)
        mat_title = str(getattr(manifest, "title", "") or mid).strip()
    except Exception as exc:
        logger.debug("rubric_and_staging:L1260 fallback skipped: %s", exc)

    slide_item: dict[str, Any] | None = None
    try:
        kf_payload = list_video_keyframes(rstore, mid)
        for item in kf_payload.get("items") or []:
            if keyframe_id and str(item.get("id") or "") == keyframe_id:
                slide_item = item
                break
    except Exception:
        slide_item = None

    eff_ts = float(slide_item.get("timestamp", timestamp) if slide_item else timestamp)
    eff_label = (
        str(slide_item.get("time_label") or "").strip()
        if slide_item
        else ""
    ) or (time_label or format_media_timestamp(eff_ts))
    eff_caption = (
        str(slide_item.get("caption") or "").strip()
        if slide_item
        else ""
    ) or (caption or "").strip()
    eff_locator = int(slide_item.get("locator") or 0) if slide_item else max(1, int(eff_ts))

    image_data_url = ""
    raw_fname = ""
    if slide_item:
        raw_fname = str(slide_item.get("filename") or "").strip()
        if not raw_fname and slide_item.get("image_url"):
            raw_fname = str(slide_item["image_url"]).rstrip("/").rsplit("/", 1)[-1]
    if raw_fname:
        try:
            img_path = resolve_keyframe_image_path(rstore, mid, raw_fname)
            if img_path.exists() and img_path.stat().st_size <= 4_000_000:
                raw_bytes = img_path.read_bytes()
                mime = "image/png" if img_path.suffix.lower() == ".png" else "image/jpeg"
                b64 = base64.b64encode(raw_bytes).decode("ascii")
                image_data_url = f"data:{mime};base64,{b64}"
        except Exception:
            image_data_url = ""

    zh = language.lower().startswith("zh")
    sys_p = (
        "你是擅长网课板书精炼的认知科学导师。学生刚在视频课程中定格了下面这帧板书/幻灯片。\n"
        "请直接围绕这帧板书中的核心公式、定理条件或推导转折，出 1 道 30 秒高区分度四选一微测题（绝不考死记硬背），"
        "并提炼 1 句板书核心结论 `slide_takeaway`。\n"
        "严格只输出 JSON："
        '{"slide_takeaway":"1句话板书核心结论","blindspot_tag":"4到12字考点标签",'
        '"question":"题干（含公式用$...$）","choices":["正确结论","误区1","误区2","误区3"],'
        '"correct_index":0,"explanation":"2句话解析"}'
        if zh
        else "You are an active-learning video tutor. Based on this lecture slide frame and caption, "
        "design ONE 30-second 4-choice conceptual micro-check plus a 1-sentence `slide_takeaway`.\n"
        'Return ONLY JSON: {"slide_takeaway":"...","blindspot_tag":"...","question":"...",'
        '"choices":["correct","d1","d2","d3"],"correct_index":0,"explanation":"..."}'
    )
    usr_p = (
        f"课程视频：{mat_title}（时间锚点：{eff_label}）\n"
        f"板书周边字幕/笔记：{eff_caption or '(以所附板书截图为准)'}"
    )

    llm_data = await _call_llm_json(
        sys_p,
        usr_p,
        timeout_sec=16.0,
        image_data_url=image_data_url,
        temperature=0.3,
        purpose="slide_check",
        language=language,
    )

    slide_takeaway = ""
    blindspot_tag = ""
    question_text = ""
    choices_list: list[str] = []
    correct_idx = 0
    explanation_text = ""
    solver_verified = False
    is_offline_fallback = False

    if isinstance(llm_data, dict):
        slide_takeaway = str(llm_data.get("slide_takeaway") or "").strip()[:240]
        blindspot_tag = str(llm_data.get("blindspot_tag") or "").strip()[:32]
        question_text = str(llm_data.get("question") or "").strip()
        raw_c = llm_data.get("choices")
        if isinstance(raw_c, list) and len(raw_c) >= 4:
            choices_list = [str(c).strip() for c in raw_c[:4] if str(c).strip()]
        try:
            correct_idx = int(llm_data.get("correct_index", 0))
        except (TypeError, ValueError):
            correct_idx = 0
        explanation_text = str(llm_data.get("explanation") or "").strip()
        if question_text and len(choices_list) >= 4:
            correct_idx, solver_verified = await _verify_mcq_with_blind_solver(
                question_text, choices_list, correct_idx, language=language
            )

    extractive_cloze: dict[str, Any] | None = None
    slide_mode: str = "choice"
    slide_expected = ""
    slide_key_concepts: list[str] = []
    slide_hint = ""
    if not question_text or len(choices_list) < 4:
        # Round 65 P1.2: Never synthesize throwaway distractors offline; emit honest cloze recall!
        is_offline_fallback = True
        slide_mode = "generative"
        choices_list = []
        extractive_cloze = _build_extractive_cloze_from_text(eff_caption, language=language)
        focus = _clean_snippet(eff_caption or mat_title, 44)
        if zh:
            slide_takeaway = slide_takeaway or f"板书节点 {eff_label}：{focus}"
            blindspot_tag = blindspot_tag or f"板书节点 {eff_label}"
            if extractive_cloze:
                question_text = f"【板书 {eff_label} 离线填空】{extractive_cloze['prompt']}"
                slide_expected = extractive_cloze["expected_answer"]
                slide_key_concepts = [slide_expected]
                slide_hint = extractive_cloze["hint"]
                explanation_text = f"对照视频 {eff_label} 处板书原句：{extractive_cloze['source_sentence']}"
            else:
                question_text = f"【板书 {eff_label} 主动回忆】请写出「{focus}」成立的核心条件或关键变换："
                slide_expected = focus
                slide_key_concepts = list(_tokenize_keywords(focus))[:4] or [focus]
                slide_hint = "填入板书核心公式/关键词…"
                explanation_text = f"建议定格复盘视频 {eff_label} 处的推导条件：{focus}。"
        else:
            slide_takeaway = slide_takeaway or f"Slide {eff_label}: {focus}"
            blindspot_tag = blindspot_tag or f"Slide {eff_label}"
            if extractive_cloze:
                question_text = f"[Slide {eff_label} Offline Cloze] {extractive_cloze['prompt']}"
                slide_expected = extractive_cloze["expected_answer"]
                slide_key_concepts = [slide_expected]
                slide_hint = extractive_cloze["hint"]
                explanation_text = f"Grounded slide sentence at {eff_label}: {extractive_cloze['source_sentence']}"
            else:
                question_text = f"[Slide {eff_label} Active Recall] State the key condition or step behind '{focus}':"
                slide_expected = focus
                slide_key_concepts = list(_tokenize_keywords(focus))[:4] or [focus]
                slide_hint = "Type the missing formula or key premise…"
                explanation_text = f"Revisit lecture slide at {eff_label}: {focus}."

    check_id = "mc_slide_" + uuid.uuid4().hex[:16]
    if slide_mode == "choice" and len(choices_list) >= 4:
        options_map, correct_letter = _shuffle_four_options(choices_list, correct_idx, check_id)
    else:
        options_map = {}
        correct_letter = slide_expected
    now = time.time()
    with open_sqlite(db_path, timeout=10) as conn:
        ensure_closed_loop_tables(conn)
        conn.execute(
            """
            INSERT INTO practice_micro_checks(
                check_id, blindspot_tag, question, options_json, correct_answer, explanation,
                session_id, turn_id, material_id, material_title, locator,
                question_mode, expected_answer, key_concepts_json, prompt_hint, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                check_id,
                blindspot_tag,
                question_text,
                json.dumps(options_map, ensure_ascii=False),
                correct_letter,
                explanation_text,
                "",
                keyframe_id or f"slide:{eff_label}",
                mid,
                mat_title,
                max(0, eff_locator),
                slide_mode,
                slide_expected,
                json.dumps(slide_key_concepts, ensure_ascii=False),
                slide_hint,
                now,
            ),
        )
        conn.commit()

    return {
        "check_id": check_id,
        "question_mode": slide_mode,
        "blindspot_tag": blindspot_tag,
        "slide_takeaway": slide_takeaway or eff_caption[:120],
        "time_label": eff_label,
        "timestamp": eff_ts,
        "question": question_text,
        "options": options_map,
        "expected_answer": slide_expected,
        "prompt_hint": slide_hint,
        "material_id": mid,
        "material_title": mat_title,
        "locator": max(0, eff_locator),
        "vision_used": bool(image_data_url),
        "solver_verified": solver_verified,
        "is_offline_fallback": is_offline_fallback,
        "extractive_cloze": extractive_cloze,
    }


from .staging_ops import (  # noqa: E402, F401
    auto_draft_staged_cards_from_turn,
    batch_decide_staged_cards,
    decide_staged_card,
    list_staged_cards,
    undo_auto_enqueued_card,
)
