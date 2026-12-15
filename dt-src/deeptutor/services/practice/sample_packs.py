"""Day-1 Progressive Story-First Sample Study Packs.

Editorial & pedagogical principles:
- Calm classic-textbook typography: white paper, crisp dark ink, generous
  margins and whitespace, at most one restrained slate-navy accent (zero
  rainbow boxes or cluttered card stacks).
- Dignified adult topics (familiar concepts people have heard of yet rarely
  mastered deeply — zero juvenile "detective club" copy).
- Progressive 3-page cognitive arc per pack (one cognitive goal per page):
  * Page 1: Real-world case & intuition pause (zero formulas, zero spoilers).
  * Page 2: Intuitive payoff -> genuine formal equation -> explicit guidance
    to use Lucern's area-snip tool to unpack unfamiliar mathematical symbols.
  * Page 3: Named conceptual framework & concise real-world transfers,
    flowing cleanly into 3 paired self-check drills.
"""

from __future__ import annotations

import asyncio
from collections.abc import Mapping
import hashlib
import io
import json
import logging
import os
from pathlib import Path
import sqlite3
import tempfile
import textwrap
import time
from typing import Any, Literal

import httpx

from deeptutor.reading.material_lock import material_lock
from deeptutor.reading.models import OutlineEntry
from deeptutor.services.file_io import atomic_write_json
from deeptutor.services.storage.sqlite_conn import open_sqlite
from deeptutor.utils.net_guard import validate_outbound_url

logger = logging.getLogger(__name__)

SamplePackId = Literal[
    "stem_math",
    "humanities_reading",
    "exam_cert",
    "calculus_lagrange_mvt",
    "linalg_eigen_diag",
    "prob_clt",
    "bergtrom-cell-biology-ch6-7",
    "favero-stats",
    "kuttler-linalg-ch1-3",
    "lane-intro-stats-ch5-7",
    "malik-general-chemistry-ch4-6",
    "orcca-algebra-quadratics-ch7-9",
    "shea-organic-synthesis",
    "siklos-step-math",
    "sochi-calculus-vector-ch1-2",
    "wiggins-classical-mechanics-ch4-8",
]
SAMPLE_ORIGIN_PREFIX = "tarn-sample-pack:"
_MANIFEST_NAME = "_tarn_sample_packs.json"
SAMPLE_PACK_CONTENT_VERSION = 7
EXPERIENCE_CHAPTER_CONTENT_VERSION = 1
E5P1_MANIFEST_VERSION = 1
MAX_BOOKPACK_BYTES = 2_000_000
OPEN_EXPERIENCE_CHAPTER_IDS: tuple[str, ...] = (
    "calculus_lagrange_mvt",
    "linalg_eigen_diag",
    "prob_clt",
)
E5P1_FEATURED_PACK_IDS: tuple[str, ...] = (
    "kuttler-linalg-ch1-3",
    "orcca-algebra-quadratics-ch7-9",
)

OPEN_EXPERIENCE_CHAPTERS: dict[str, dict[str, Any]] = {
    "calculus_lagrange_mvt": {
        "pack_id": "calculus_lagrange_mvt",
        "domain": "stem",
        "subject_slot": "u_calc",
        "subject_tag_zh": "高等数学",
        "subject_tag_en": "Calculus",
        "license_spdx": "CC-BY-4.0",
        "title_zh": "【体验章节】高等数学 · 拉格朗日中值定理",
        "title_en": "[Sample] Calculus · Lagrange Mean Value Theorem",
        "collection_zh": "Lucern 体验章节 · 拉格朗日中值定理",
        "collection_en": "Lucern Experience · Lagrange Mean Value Theorem",
        "summary_zh": "从区间测速直觉切入，10 秒拆解闭区间连续、开区间可导与辅助函数构造，原生高清 PDF 即点即问。",
        "summary_en": "From highway average-speed intuition to formal hypotheses, auxiliary function construction, and cusp counterexamples.",
        "filename": "Lucern_Sample_Calculus_Lagrange_MVT.pdf",
        "page_count": 3,
        "starter_highlight_zh": (
            "途中必定存在某一瞬间，你的瞬时车速恰好等于全程平均车速。",
            "体验提示：点击右侧预埋追问钩子，10 秒体验快速直觉与原文高亮定位。",
        ),
        "starter_highlight_en": (
            "There must be at least one instant when your speedometer equals the exact average speed.",
            "Experience tip: click any pre-seeded hook in the companion to try instant intuition + amber anchors.",
        ),
        "quick_hooks_zh": [
            {
                "id": "mvt-hypotheses",
                "label": "为什么必须闭区间连续、开区间可导？",
                "prompt": "拉格朗日中值定理为什么要求闭区间 [a, b] 连续、开区间 (a, b) 可导，端点不可导行不行？",
                "locator": 2,
                "highlight_quote": "在闭区间 [a, b] 上连续，在开区间 (a, b) 内可导",
            },
            {
                "id": "mvt-auxiliary",
                "label": "辅助函数 $g(x)$ 是怎么想出来的？",
                "prompt": "证明拉格朗日中值定理时，辅助函数 g(x) 的几何直觉是什么，怎么自然构造出来？",
                "locator": 2,
                "highlight_quote": "构造辅助函数 g(x) = f(x) - f(a) - [(f(b) - f(a)) / (b - a)](x - a)",
            },
            {
                "id": "mvt-counterexample",
                "label": "不满足条件就失效的反例长什么样？",
                "prompt": "能举一个连续但不可导导致拉格朗日中值定理失效的经典反例吗？",
                "locator": 3,
                "highlight_quote": "f(x) = |x| 在 x = 0 处存在尖点",
            },
        ],
        "quick_hooks_en": [
            {
                "id": "mvt-hypotheses",
                "label": "Why continuous on $[a,b]$ and differentiable on $(a,b)$?",
                "prompt": "Why does the Mean Value Theorem require continuity on [a, b] and differentiability only on (a, b)?",
                "locator": 2,
                "highlight_quote": "continuous on the closed interval [a, b] and differentiable on the open interval (a, b)",
            },
            {
                "id": "mvt-auxiliary",
                "label": "How is the auxiliary function $g(x)$ constructed?",
                "prompt": "What is the geometric intuition behind constructing the auxiliary function g(x) in the MVT proof?",
                "locator": 2,
                "highlight_quote": "auxiliary function g(x) = f(x) - f(a) - [(f(b) - f(a)) / (b - a)](x - a)",
            },
            {
                "id": "mvt-counterexample",
                "label": "What counterexample breaks MVT?",
                "prompt": "Give a classic counterexample where continuity holds but lack of differentiability breaks MVT.",
                "locator": 3,
                "highlight_quote": "f(x) = |x| has a sharp cusp at x = 0",
            },
        ],
        "outline_zh": [
            {"title": "1. 区间测速与平均斜率直觉", "locator": 1, "level": 1},
            {"title": "2. 定理严格表述与辅助函数构造", "locator": 2, "level": 1},
            {"title": "3. 失效反例与单调性证明迁移", "locator": 3, "level": 1},
        ],
        "outline_en": [
            {"title": "1. Average Speed & Secant Slope Intuition", "locator": 1, "level": 1},
            {"title": "2. Formal Statement & Auxiliary Function", "locator": 2, "level": 1},
            {"title": "3. Counterexamples & Monotonicity Transfer", "locator": 3, "level": 1},
        ],
        "pages_zh": [
            (
                "高等数学体验章节 · 拉格朗日中值定理（第 1 页）\n\n"
                "1. 从高速公路区间测速看平均变化率\n"
                "假设你在限速 120 km/h 的高速路段行驶 120 公里，用时恰好 54 分钟，全程平均速度达到 133 km/h。"
                "即便测速龙门架没有拍到你超速的瞬间，交管系统依然可以断定你一定超速了。\n\n"
                "背后的数学直觉非常朴素：只要路程函数 s(t) 连续不断且速度变化平滑，"
                "途中必定存在某一瞬间，你的瞬时车速恰好等于全程平均车速。\n\n"
                "在几何图像上，连接曲线两端点 (a, f(a)) 与 (b, f(b)) 的割线斜率代表平均变化率；"
                "把这条割线平行向上或向下平移，总会至少在内部某一点 ξ 与曲线相切。"
            ),
            (
                "高等数学体验章节 · 拉格朗日中值定理（第 2 页）\n\n"
                "2. 定理的严格条件与核心等式\n"
                "设函数 f(x) 满足两个前提条件：在闭区间 [a, b] 上连续，在开区间 (a, b) 内可导。"
                "则至少存在一点 ξ ∈ (a, b)，使得：\n"
                "    f(b) - f(a) = f'(ξ) · (b - a)\n"
                "或等价写为 [f(b) - f(a)] / (b - a) = f'(ξ)。\n\n"
                "为什么只需开区间可导？因为我们要找的是严格落在内部 (a, b) 的切点 ξ，端点处的导数是否存在不影响内部极值。\n\n"
                "证明核心是化斜为平：构造辅助函数 g(x) = f(x) - f(a) - [(f(b) - f(a)) / (b - a)](x - a)。"
                "g(x) 度量的是曲线与割线之间的竖直高度差，满足 g(a) = g(b) = 0，直接应用罗尔定理即得 g'(ξ) = 0。"
            ),
            (
                "高等数学体验章节 · 拉格朗日中值定理（第 3 页）\n\n"
                "3. 条件缺一不可：经典失效反例与迁移\n"
                "反例一（缺内部可导）：考虑 f(x) = |x| 在 [-1, 1] 上。虽然闭区间连续，但 f(x) = |x| 在 x = 0 处存在尖点，不可导。"
                "割线斜率为 0，而其余各点导数非 -1 即 +1，不存在 f'(ξ) = 0。\n\n"
                "反例二（缺闭区间连续）：若函数在端点突然跳变，割线斜率被人为拉偏，内部切线也未必能追平。\n\n"
                "高阶迁移：拉格朗日中值定理是连接「局部导数符号」与「整体函数单调性 / 微分不等式」的桥梁，"
                "例如利用 sin x - sin 0 = (cos ξ) x 一步即证 |sin x| ≤ |x|。"
            ),
        ],
        "pages_en": [
            (
                "Calculus Open Experience · Lagrange Mean Value Theorem (Page 1)\n\n"
                "1. Highway Average Speed & Secant Intuition\n"
                "Suppose you travel 120 km along an expressway in 54 minutes, averaging 133 km/h in a 120 km/h zone. "
                "Even without a roadside radar photo, traffic enforcement knows you exceeded the limit.\n\n"
                "The mathematical reason is direct: as long as your position s(t) moves continuously with a well-defined velocity, "
                "There must be at least one instant when your speedometer equals the exact average speed.\n\n"
                "Geometrically, the secant line connecting (a, f(a)) and (b, f(b)) has slope equal to the average rate of change; "
                "shifting that line parallel to itself touches the curve tangentially at some interior point ξ."
            ),
            (
                "Calculus Open Experience · Lagrange Mean Value Theorem (Page 2)\n\n"
                "2. Formal Hypotheses & Auxiliary Function\n"
                "Assume f(x) is continuous on the closed interval [a, b] and differentiable on the open interval (a, b). "
                "Then there exists at least one ξ in (a, b) such that:\n"
                "    f(b) - f(a) = f'(ξ) · (b - a)\n"
                "equivalently, [f(b) - f(a)] / (b - a) = f'(ξ).\n\n"
                "Why only open-interval differentiability? Because ξ lies strictly inside (a, b); endpoint derivatives are never needed.\n\n"
                "To reduce the proof to Rolle's theorem, introduce the auxiliary function g(x) = f(x) - f(a) - [(f(b) - f(a)) / (b - a)](x - a), "
                "which measures vertical height above the secant line and satisfies g(a) = g(b) = 0."
            ),
            (
                "Calculus Open Experience · Lagrange Mean Value Theorem (Page 3)\n\n"
                "3. Sharp Counterexamples & Inequality Transfer\n"
                "Counterexample 1 (loss of differentiability): f(x) = |x| on [-1, 1] is continuous everywhere, "
                "yet f(x) = |x| has a sharp cusp at x = 0. The secant slope is 0, while f'(x) is only -1 or +1.\n\n"
                "Counterexample 2 (endpoint jump): a jump discontinuity at an endpoint breaks the link between endpoint secant and interior slopes.\n\n"
                "Key transfer: MVT bridges local derivative signs to global monotonicity and inequalities, "
                "for example |sin x| <= |x| follows immediately from sin x - sin 0 = (cos ξ) x."
            ),
        ],
        "questions": [
            {
                "question_id": "exp_calc_mvt_q1",
                "locator": 1,
                "knowledge_point_id": "exp.calc.mvt_intuition",
                "question": "【体验微测】拉格朗日中值定理的几何意义是：在光滑曲线弧上，至少存在一点，其切线与两端点连成的割线满足什么关系？",
                "question_en": "Geometrically, the Mean Value Theorem guarantees an interior point whose tangent line has what relation to the endpoint secant?",
                "question_type": "choice",
                "options": {
                    "A": "切线与割线平行（斜率相等）",
                    "B": "切线与割线垂直",
                    "C": "切线必过原点",
                    "D": "切线斜率恒为 0",
                },
                "options_en": {
                    "A": "The tangent is parallel to the secant (equal slopes)",
                    "B": "The tangent is perpendicular to the secant",
                    "C": "The tangent passes through the origin",
                    "D": "The tangent slope is always 0",
                },
                "correct_answer": "A",
                "explanation": r"$f'(\xi) = \frac{f(b)-f(a)}{b-a}$ 正表示点 $\xi$ 处切线斜率等于两端点割线斜率，即两者平行。",
                "explanation_en": r"$f'(\xi) = \frac{f(b)-f(a)}{b-a}$ states that the tangent slope equals the secant slope.",
            },
            {
                "question_id": "exp_calc_mvt_q2",
                "locator": 2,
                "knowledge_point_id": "exp.calc.mvt_auxiliary",
                "question": r"【体验微测】证明拉格朗日中值定理时构造辅助函数 $g(x) = f(x) - f(a) - \frac{f(b)-f(a)}{b-a}(x-a)$，最核心的目的是让 $g(x)$ 满足哪条定理的条件？",
                "question_en": r"Why is $g(x) = f(x) - f(a) - \frac{f(b)-f(a)}{b-a}(x-a)$ introduced in the proof of MVT?",
                "question_type": "choice",
                "options": {
                    "A": "使 $g(a)=g(b)=0$，从而直接套用罗尔定理",
                    "B": "使 $g(x)$ 恒等于 0",
                    "C": "消除函数的连续性要求",
                    "D": "让二阶导数恒正",
                },
                "options_en": {
                    "A": "To achieve g(a) = g(b) = 0 and apply Rolle's theorem",
                    "B": "To make g(x) identically zero",
                    "C": "To remove continuity hypotheses",
                    "D": "To force a positive second derivative",
                },
                "correct_answer": "A",
                "explanation": "减去割线后两端高度差归零，即可直接对 $g(x)$ 使用罗尔定理得到 $g'(\\xi)=0$。",
                "explanation_en": "Subtracting the secant forces g(a) = g(b) = 0 so Rolle's theorem yields g'(ξ) = 0.",
            },
            {
                "question_id": "exp_calc_mvt_q3",
                "locator": 3,
                "knowledge_point_id": "exp.calc.mvt_counterexample",
                "question": r"【体验微测】函数 $f(x)=|x|$ 在 $[-1,1]$ 上不满足拉格朗日中值定理结论，是因为它违反了哪一条前提？",
                "question_en": "Which hypothesis of the Mean Value Theorem fails for f(x) = |x| on [-1, 1]?",
                "question_type": "short_answer",
                "options": {},
                "options_en": {},
                "correct_answer": "开区间可导",
                "correct_answer_en": "differentiability on (-1, 1)",
                "explanation": r"$f(x)=|x|$ 在 $[-1,1]$ 连续，但在内点 $x=0$ 处存在尖点不可导。",
                "explanation_en": "f(x) = |x| is continuous on [-1, 1] but not differentiable at the interior point x = 0.",
            },
        ],
    },
    "linalg_eigen_diag": {
        "pack_id": "linalg_eigen_diag",
        "domain": "stem",
        "subject_slot": "u_linalg",
        "subject_tag_zh": "线性代数",
        "subject_tag_en": "Linear Algebra",
        "license_spdx": "CC-BY-4.0",
        "title_zh": "【体验章节】线性代数 · 特征值与对角化",
        "title_en": "[Sample] Linear Algebra · Eigenvalues & Diagonalization",
        "collection_zh": "Lucern 体验章节 · 特征值与对角化",
        "collection_en": "Lucern Experience · Eigenvalues & Diagonalization",
        "summary_zh": "看懂矩阵变换里「绝不拐弯的不变轴」，10 秒打通 Av = λv、特征方程与相似对角化的几何与计算意义。",
        "summary_en": "See why eigenvectors stay on invariant lines, why det(A - λI) = 0 finds eigenvalues, and when diagonalization fails.",
        "filename": "Lucern_Sample_Linalg_Eigen_Diag.pdf",
        "page_count": 3,
        "starter_highlight_zh": (
            "绝大多数向量经过矩阵 A 变换后都会偏离原方向，唯独特征向量留在原本的直线上，只发生纯粹伸缩。",
            "体验提示：点击右侧预埋追问钩子，立刻体验特征向量直觉与原文定位。",
        ),
        "starter_highlight_en": (
            "Most vectors rotate off their line under A, while eigenvectors stay on their span and only stretch or flip.",
            "Experience tip: click a pre-seeded hook in the companion for instant intuition + amber anchors.",
        ),
        "quick_hooks_zh": [
            {
                "id": "eigen-geometry",
                "label": "特征向量在几何上为什么「不拐弯」？",
                "prompt": "矩阵 A 作用在特征向量 v 上满足 Av = λv，这在几何上到底意味着什么？",
                "locator": 1,
                "highlight_quote": "唯独特征向量留在原本的直线上，只发生纯粹伸缩",
            },
            {
                "id": "eigen-det",
                "label": r"为什么求特征值一定要算 $\det(A-\lambda I)=0$？",
                "prompt": "为什么求矩阵特征值必须解特征方程 det(A - λI) = 0？",
                "locator": 2,
                "highlight_quote": "特征方程 det(A - λI) = 0",
            },
            {
                "id": "eigen-defective",
                "label": "什么样的矩阵不能对角化？举个反例",
                "prompt": "什么样的方阵不能相似对角化？请举一个 2x2 剪切矩阵反例讲清原因。",
                "locator": 3,
                "highlight_quote": "剪切矩阵无法凑齐 n 个线性无关的特征向量",
            },
        ],
        "quick_hooks_en": [
            {
                "id": "eigen-geometry",
                "label": "Why don't eigenvectors rotate off their line?",
                "prompt": "What is the geometric meaning of Av = λv for an eigenvector v?",
                "locator": 1,
                "highlight_quote": "eigenvectors stay on their span and only stretch or flip",
            },
            {
                "id": "eigen-det",
                "label": r"Why must we solve $\det(A-\lambda I)=0$?",
                "prompt": "Why does finding eigenvalues require solving the characteristic equation det(A - λI) = 0?",
                "locator": 2,
                "highlight_quote": "characteristic equation det(A - λI) = 0",
            },
            {
                "id": "eigen-defective",
                "label": "Which matrices cannot be diagonalized?",
                "prompt": "Give a 2x2 non-diagonalizable shear matrix example and explain why diagonalization fails.",
                "locator": 3,
                "highlight_quote": "shear matrix lacks a full basis of linearly independent eigenvectors",
            },
        ],
        "outline_zh": [
            {"title": "1. 线性变换中的不变方向直觉", "locator": 1, "level": 1},
            {"title": "2. 特征方程与相似对角化 A = PΛP⁻¹", "locator": 2, "level": 1},
            {"title": "3. 矩阵高次幂加速与不可对角化反例", "locator": 3, "level": 1},
        ],
        "outline_en": [
            {"title": "1. Invariant Axes of a Linear Transformation", "locator": 1, "level": 1},
            {"title": "2. Characteristic Equation & A = PΛP⁻¹", "locator": 2, "level": 1},
            {"title": "3. Fast Matrix Powers & Defective Counterexample", "locator": 3, "level": 1},
        ],
        "pages_zh": [
            (
                "线性代数体验章节 · 特征值与对角化（第 1 页）\n\n"
                "1. 矩阵不只是数表，更是空间变形指令\n"
                "把 n 阶方阵 A 看作对整个空间的线性拉伸、旋转与剪切。"
                "绝大多数向量经过矩阵 A 变换后都会偏离原方向，唯独特征向量留在原本的直线上，只发生纯粹伸缩。\n\n"
                "用代数等式写出来就是：A v = λ v（其中 v ≠ 0）。\n"
                "λ 称为特征值，决定缩放倍率与是否反向；v 称为特征向量，标出矩阵变换的「天然主轴」。"
            ),
            (
                "线性代数体验章节 · 特征值与对角化（第 2 页）\n\n"
                "2. 从 (A - λI)v = 0 到相似对角化\n"
                "将 A v = λ v 移项整理为齐次方程 (A - λI) v = 0。要求存在非零解 v ≠ 0，"
                "等价于矩阵 A - λI 把空间压扁降维、行列式为零，由此得到核心判据：特征方程 det(A - λI) = 0。\n\n"
                "当 n 阶方阵 A 拥有 n 个线性无关的特征向量 v1, ..., vn 时，把它们按列拼成可逆矩阵 P，"
                "就能实现相似对角化：\n"
                "    A = P Λ P^(-1)\n"
                "其中 Λ 是以特征值为对角元素的对角阵。本质是换到特征向量坐标系看问题，各轴完全解耦。"
            ),
            (
                "线性代数体验章节 · 特征值与对角化（第 3 页）\n\n"
                "3. 高次幂的降维打击与不可对角化边界\n"
                "对角化最惊艳的威力在于计算高次幂：A^k = P Λ^k P^(-1)。"
                "只需把对角线上的特征值各自求 k 次方，即可瞬算马尔可夫链稳态或线性微分方程组解。\n\n"
                "边界反例：并非所有矩阵都能对角化。例如二维剪切矩阵 A = [[1, 1], [0, 1]]，"
                "虽有二重特征值 λ = 1，但特征子空间只有一维，剪切矩阵无法凑齐 n 个线性无关的特征向量，"
                "因此不能相似对角化（需要进一步引入若尔当标准型）。"
            ),
        ],
        "pages_en": [
            (
                "Linear Algebra Open Experience · Eigenvalues & Diagonalization (Page 1)\n\n"
                "1. Matrices as Geometric Transformations\n"
                "View an n x n matrix A as a transformation that stretches, rotates, and shears space. "
                "Most vectors rotate off their line under A, while eigenvectors stay on their span and only stretch or flip.\n\n"
                "In symbols: A v = λ v with v != 0.\n"
                "The scalar λ is the eigenvalue (stretch factor) and v is the eigenvector marking an invariant axis."
            ),
            (
                "Linear Algebra Open Experience · Eigenvalues & Diagonalization (Page 2)\n\n"
                "2. Characteristic Equation & Diagonalization\n"
                "Rewriting A v = λ v as (A - λI) v = 0 demands a nontrivial nullspace, which holds if and only if "
                "A - λI is singular—giving the characteristic equation det(A - λI) = 0.\n\n"
                "When A admits n linearly independent eigenvectors placed as columns of invertible P, "
                "A factors cleanly into:\n"
                "    A = P Λ P^(-1)\n"
                "Switching into the eigenbasis turns A into pure independent scaling along each axis."
            ),
            (
                "Linear Algebra Open Experience · Eigenvalues & Diagonalization (Page 3)\n\n"
                "3. Matrix Powers & Failure Boundary\n"
                "Diagonalization reduces matrix powers to scalar arithmetic: A^k = P Λ^k P^(-1), "
                "powering Markov chain convergence and systems of linear ODEs.\n\n"
                "Counterexample: the 2x2 shear matrix A = [[1, 1], [0, 1]] has eigenvalue λ = 1 with algebraic multiplicity 2 "
                "but geometric multiplicity 1; this shear matrix lacks a full basis of linearly independent eigenvectors "
                "and therefore cannot be diagonalized."
            ),
        ],
        "questions": [
            {
                "question_id": "exp_linalg_eigen_q1",
                "locator": 1,
                "knowledge_point_id": "exp.linalg.eigen_intuition",
                "question": r"【体验微测】对于非零向量 $v$，等式 $Av = \lambda v$ 的几何含义是？",
                "question_en": "Geometrically, what does Av = λv mean for a nonzero vector v?",
                "question_type": "choice",
                "options": {
                    "A": "向量 $v$ 经变换后仍在原直线上，仅按 $\\lambda$ 缩放或反向",
                    "B": "向量 $v$ 必被旋转 90 度",
                    "C": "向量 $v$ 必变为零向量",
                    "D": "矩阵 $A$ 必为单位矩阵",
                },
                "options_en": {
                    "A": "v stays on its original line and scales by λ",
                    "B": "v always rotates by 90 degrees",
                    "C": "v always maps to zero",
                    "D": "A must be the identity matrix",
                },
                "correct_answer": "A",
                "explanation": r"$Av=\lambda v$ 表明输出向量与输入向量共线，只发生倍率 $\lambda$ 的伸缩。",
                "explanation_en": "Av = λv means Av is collinear with v, scaled by λ.",
            },
            {
                "question_id": "exp_linalg_eigen_q2",
                "locator": 2,
                "knowledge_point_id": "exp.linalg.char_eq",
                "question": r"【体验微测】为什么 $n$ 阶方阵 $A$ 能够相似对角化 $A = P\Lambda P^{-1}$ 的充要条件是？",
                "question_en": "What is the necessary and sufficient condition for an n x n matrix A to be diagonalizable?",
                "question_type": "choice",
                "options": {
                    "A": "存在 $n$ 个线性无关的特征向量",
                    "B": "所有元素都大于 0",
                    "C": "行列式必须等于 1",
                    "D": "矩阵必须是对角阵",
                },
                "options_en": {
                    "A": "A has n linearly independent eigenvectors",
                    "B": "All entries of A are positive",
                    "C": "det(A) must equal 1",
                    "D": "A is already diagonal",
                },
                "correct_answer": "A",
                "explanation": r"只有凑齐 $n$ 个线性无关的特征向量，拼成的变换矩阵 $P$ 才可逆，进而写成 $A=P\Lambda P^{-1}$。",
                "explanation_en": "Only n linearly independent eigenvectors form an invertible basis matrix P.",
            },
            {
                "question_id": "exp_linalg_eigen_q3",
                "locator": 3,
                "knowledge_point_id": "exp.linalg.shear_defective",
                "question": r"【体验微测】若矩阵 $A = P\Lambda P^{-1}$ 可对角化，那么 $A^{10}$ 可以化简为什么形式？",
                "question_en": "If A = PΛP⁻¹, what simplified expression equals A¹⁰?",
                "question_type": "short_answer",
                "options": {},
                "options_en": {},
                "correct_answer": "PΛ^10P^-1",
                "correct_answer_en": "PΛ^10P^-1",
                "explanation": r"相邻的 $P^{-1}P=I$ 全部抵消，故 $A^{10}=P\Lambda^{10}P^{-1}$。",
                "explanation_en": "Adjacent P⁻¹P pairs cancel, leaving A¹⁰ = PΛ¹⁰P⁻¹.",
            },
        ],
    },
    "prob_clt": {
        "pack_id": "prob_clt",
        "domain": "stem",
        "subject_slot": "u_prob",
        "subject_tag_zh": "概率论",
        "subject_tag_en": "Probability",
        "license_spdx": "CC-BY-4.0",
        "title_zh": "【体验章节】概率论 · 中心极限定理",
        "title_en": "[Sample] Probability · Central Limit Theorem",
        "collection_zh": "Lucern 体验章节 · 中心极限定理",
        "collection_en": "Lucern Experience · Central Limit Theorem",
        "summary_zh": "为什么掷骰子、偏态收入的样本均值都会汇聚成正态钟形？10 秒搞懂 √n 收敛率与柯西厚尾失效边界。",
        "summary_en": "Why sample means from skewed or discrete data converge to a bell curve, where √n comes from, and when CLT fails.",
        "filename": "Lucern_Sample_Prob_CLT.pdf",
        "page_count": 3,
        "starter_highlight_zh": (
            "无论单个样本原本服从均匀分布还是严重偏态分布，大量独立样本的均值直方图都会神奇地收敛到正态钟形曲线。",
            "体验提示：点击右侧预埋追问钩子，10 秒体验中心极限定理直觉与原文高亮。",
        ),
        "starter_highlight_en": (
            "No matter how skewed or flat the individual draws are, the histogram of their sample means converges to a bell curve.",
            "Experience tip: click a pre-seeded hook in the companion for instant intuition + amber anchors.",
        ),
        "quick_hooks_zh": [
            {
                "id": "clt-bell-shape",
                "label": "原分布不是正态，均值为什么会变钟形？",
                "prompt": "为什么原始分布明显不是正态（比如掷骰子或指数分布），样本均值的分布还是会逼近正态钟形？",
                "locator": 1,
                "highlight_quote": "大量独立样本的均值直方图都会神奇地收敛到正态钟形曲线",
            },
            {
                "id": "clt-sqrt-n",
                "label": r"分母里的 $\sqrt{n}$ 到底是怎么来的？",
                "prompt": "中心极限定理标准化公式里，分母为什么是 σ/√n 而不是 σ/n？",
                "locator": 2,
                "highlight_quote": "标准误差按 σ / √n 收缩",
            },
            {
                "id": "clt-failure",
                "label": "什么时候中心极限定理会失效？",
                "prompt": "中心极限定理在什么情况下会失效？厚尾柯西分布或强相关样本为什么不行？",
                "locator": 3,
                "highlight_quote": "柯西分布具有无穷方差",
            },
        ],
        "quick_hooks_en": [
            {
                "id": "clt-bell-shape",
                "label": "Why do sample means turn bell-shaped?",
                "prompt": "Why does the distribution of sample means approach a bell curve even when the raw distribution is skewed or uniform?",
                "locator": 1,
                "highlight_quote": "the histogram of their sample means converges to a bell curve",
            },
            {
                "id": "clt-sqrt-n",
                "label": r"Where does $\sqrt{n}$ in the denominator come from?",
                "prompt": "Why does the standardized sample mean divide by σ/√n rather than σ/n?",
                "locator": 2,
                "highlight_quote": "standard error shrinks at σ / √n",
            },
            {
                "id": "clt-failure",
                "label": "When does the Central Limit Theorem fail?",
                "prompt": "When does the Central Limit Theorem break down, such as with heavy-tailed Cauchy data or strong correlation?",
                "locator": 3,
                "highlight_quote": "Cauchy distribution has infinite variance",
            },
        ],
        "outline_zh": [
            {"title": "1. 钟形曲线的普遍涌现直觉", "locator": 1, "level": 1},
            {"title": "2. 林德伯格-列维定理与 √n 收敛率", "locator": 2, "level": 1},
            {"title": "3. 工程抽样与厚尾失效边界", "locator": 3, "level": 1},
        ],
        "outline_en": [
            {"title": "1. Universal Emergence of the Bell Curve", "locator": 1, "level": 1},
            {"title": "2. Lindeberg-Lévy CLT & √n Convergence", "locator": 2, "level": 1},
            {"title": "3. Sampling Practice & Heavy-Tail Failure", "locator": 3, "level": 1},
        ],
        "pages_zh": [
            (
                "概率论体验章节 · 中心极限定理（第 1 页）\n\n"
                "1. 为什么自然界和统计里到处都是正态分布？\n"
                "掷一枚均匀骰子，点数 1 到 6 概率完全平坦，毫无钟形痕迹。但若每次连掷 30 枚骰子并记录平均点数，"
                "重复上千次后，你会看到一幅高度对称的钟形直方图。\n\n"
                "无论单个样本原本服从均匀分布还是严重偏态分布，大量独立样本的均值直方图都会神奇地收敛到正态钟形曲线。\n\n"
                "原因来自组合抵消：偏高与偏低的随机涨落有海量方式在均值附近相互抵消，而全部同向偏离的组合微乎其微。"
            ),
            (
                "概率论体验章节 · 中心极限定理（第 2 页）\n\n"
                "2. 严格定理与 σ / √n 的来历\n"
                "设 X1, X2, ..., Xn 独立同分布（i.i.d.），期望为 μ，有限方差为 σ^2 > 0。"
                "令样本均值 M_n = (X1 + ... + Xn) / n。独立相加使总方差为 n σ^2，除以 n 后均值方差为 σ^2 / n，"
                "开方后标准误差按 σ / √n 收缩。\n\n"
                "标准化随机变量：\n"
                "    Z_n = (M_n - μ) / (σ / √n)  -->  N(0, 1)  (n -> ∞)\n"
                "这意味着：想让抽样误差缩小一半，样本量 n 必须扩大到原来的 4 倍。"
            ),
            (
                "概率论体验章节 · 中心极限定理（第 3 页）\n\n"
                "3. 实用经验法则与两大失效边界\n"
                "在工程与统计推断中，只要样本相互独立且总体不过度极端，n ≥ 30 时样本均值已十分接近正态，"
                "这正是置信区间与 A/B 测试检验的理论基石。\n\n"
                "失效边界一（无穷方差厚尾）：柯西分布具有无穷方差，单次极端离群值足以主导整批样本均值，"
                "无论 n 多大都不会收敛到正态。\n"
                "失效边界二（强相关性）：若样本彼此高度联动，随机误差无法相互抵消，收敛同样失效。"
            ),
        ],
        "pages_en": [
            (
                "Probability Open Experience · Central Limit Theorem (Page 1)\n\n"
                "1. Why the Bell Curve Appears Everywhere\n"
                "A single fair die has a completely flat distribution across 1 through 6. Yet averaging 30 dice repeatedly "
                "rapidly produces a crisp, symmetric bell-shaped histogram.\n\n"
                "No matter how skewed or flat the individual draws are, the histogram of their sample means converges to a bell curve.\n\n"
                "Intuitively, there are vastly more ways for independent high and low fluctuations to cancel near the center "
                "than for all draws to push simultaneously into an extreme tail."
            ),
            (
                "Probability Open Experience · Central Limit Theorem (Page 2)\n\n"
                "2. Lindeberg-Lévy Theorem & the √n Scale\n"
                "Let X1, ..., Xn be i.i.d. with mean μ and finite variance σ^2 > 0. "
                "Because independent variances add to n σ^2, dividing the sum by n gives sample-mean variance σ^2 / n, "
                "so the standard error shrinks at σ / √n.\n\n"
                "The standardized mean M_n = (X1 + ... + Xn) / n converges in distribution to the standard normal:\n"
                "    Z_n = (M_n - μ) / (σ / √n)  -->  N(0, 1)  (as n -> ∞)\n"
                "Halving estimation uncertainty therefore requires quadrupling the sample size."
            ),
            (
                "Probability Open Experience · Central Limit Theorem (Page 3)\n\n"
                "3. Practical Rule of Thumb & Failure Boundaries\n"
                "For moderately shaped distributions, n >= 30 already yields a reliable normal approximation for confidence "
                "intervals and A/B hypothesis testing.\n\n"
                "Failure boundary 1 (infinite variance): the Cauchy distribution has infinite variance, so a single extreme "
                "outlier can hijack the average regardless of n.\n"
                "Failure boundary 2 (strong dependence): strongly correlated samples fail to cancel fluctuations."
            ),
        ],
        "questions": [
            {
                "question_id": "exp_prob_clt_q1",
                "locator": 1,
                "knowledge_point_id": "exp.prob.clt_intuition",
                "question": "【体验微测】中心极限定理指出，当独立同分布样本量足够大时，下列哪一项的分布近似服从正态分布？",
                "question_en": "For a large i.i.d. sample with finite variance, which quantity approaches a normal distribution by the CLT?",
                "question_type": "choice",
                "options": {
                    "A": "样本均值 $\\bar{X}_n$（或样本总和）的抽样分布",
                    "B": "每一个原始个体样本 $X_i$ 的分布",
                    "C": "样本最大值的分布",
                    "D": "任何无穷方差分布的均值",
                },
                "options_en": {
                    "A": "The sampling distribution of the sample mean (or sum)",
                    "B": "Each individual raw draw Xi",
                    "C": "The sample maximum",
                    "D": "Means of infinite-variance distributions",
                },
                "correct_answer": "A",
                "explanation": "中心极限定理刻画的是「大量独立样本均值/总和」的抽样分布收敛到正态，而非改变单个原始样本分布。",
                "explanation_en": "CLT governs the sampling distribution of the mean/sum, not the shape of individual observations.",
            },
            {
                "question_id": "exp_prob_clt_q2",
                "locator": 2,
                "knowledge_point_id": "exp.prob.clt_sqrt_n",
                "question": r"【体验微测】为了把样本均值的标准误差 $\frac{\sigma}{\sqrt{n}}$ 缩小为原来的一半，独立样本量 $n$ 需要变为原来的多少倍？",
                "question_en": "To cut the standard error σ/√n in half, by what factor must the sample size n increase?",
                "question_type": "choice",
                "options": {
                    "A": "2 倍",
                    "B": "4 倍",
                    "C": "8 倍",
                    "D": "不变",
                },
                "options_en": {
                    "A": "2x",
                    "B": "4x",
                    "C": "8x",
                    "D": "No change",
                },
                "correct_answer": "B",
                "explanation": r"标准误差与 $\sqrt{n}$ 成反比，$\sqrt{4n}=2\sqrt{n}$，因此样本量需扩大为原来的 4 倍。",
                "explanation_en": "Because standard error scales as 1/√n, cutting it in half requires 4x as many samples.",
            },
            {
                "question_id": "exp_prob_clt_q3",
                "locator": 3,
                "knowledge_point_id": "exp.prob.clt_failure",
                "question": "【体验微测】为什么服从标准柯西分布的独立样本均值不满足经典中心极限定理？",
                "question_en": "Why does the classical CLT fail for i.i.d. draws from a Cauchy distribution?",
                "question_type": "short_answer",
                "options": {},
                "options_en": {},
                "correct_answer": "方差无穷",
                "correct_answer_en": "infinite variance",
                "explanation": "标准柯西分布厚尾过重，期望不存在且方差无穷大，不满足有限方差前提。",
                "explanation_en": "The Cauchy distribution has heavy tails with infinite variance (and undefined mean).",
            },
        ],
    },
}

SAMPLE_PACK_SPECS: dict[str, dict[str, Any]] = {
    "stem_math": {
        "pack_id": "stem_math",
        "domain": "stem",
        "title_zh": "【体验包】概率直觉与贝叶斯推断",
        "title_en": "[Sample] Probability & Bayesian Inference",
        "collection_zh": "Lucern 示例 · 概率直觉与贝叶斯推断",
        "collection_en": "Lucern Sample · Probability & Bayesian Inference",
        "summary_zh": "为什么 99% 准确的体检报告，阳性后真实患病率仍不足 10%？从真实医学筛查切入，循序渐进拆解条件概率与贝叶斯公式。",
        "summary_en": "Why a 99%-accurate test can still yield mostly false alarms — progressing from clinical intuition to Bayes' theorem.",
        "filename": "Lucern_Sample_Bayesian_Inference.pdf",
        "page_count": 3,
        "starter_highlight_zh": (
            "这位受检者真正患病的概率有多大？",
            "示例批注：先保留直觉疑惑，翻到第 2 页即可用框选工具拆解背后的贝叶斯公式。",
        ),
        "starter_highlight_en": (
            "Yet the true probability is under 10%.",
            "Sample note: hold this surprise and turn to Page 2 to unpack Bayes' theorem with the Snip tool.",
        ),
        "questions": [
            {
                "question_id": "sample_stem_q1",
                "locator": 1,
                "knowledge_point_id": "sample.prob.base_rate_intuition",
                "question": "【配套自测】一种罕见病在人群中的发病率为 0.1%（千分之一），筛查准确率为 99%（误报率 1%）。在 1,000 名普通受检者中，大约会出现多少例「健康人被误报为阳性」？",
                "question_type": "choice",
                "options": {
                    "A": "约 1 例",
                    "B": "约 10 例（999 名健康人 × 1% 误报率）",
                    "C": "约 99 例",
                    "D": "0 例，因为准确率高达 99%",
                },
                "correct_answer": "B",
                "explanation": "1,000 人里有约 999 名健康人，乘以 1% 误报率会产生约 10 例假阳性，远远多于仅有的 1 例真患者。",
            },
            {
                "question_id": "sample_stem_q2",
                "locator": 2,
                "knowledge_point_id": "sample.prob.bayes_denominator",
                "question": (
                    "【配套自测】在贝叶斯展开式：\n\n"
                    r"$$P(D \mid +) = \frac{P(+ \mid D)\,P(D)}{P(+ \mid D)\,P(D) + P(+ \mid \neg D)\,P(\neg D)}$$"
                    "\n\n"
                    r"其中，分母第二项 $P(+ \mid \neg D)\,P(\neg D)$ 对应体检案例中的哪一部分人？"
                ),
                "question_type": "choice",
                "options": {
                    "A": "真正患病且检测出阳性的人",
                    "B": "未患病但被检测误报为阳性（假阳性）的人",
                    "C": "真正患病但漏检的人",
                    "D": "所有测出阴性的人",
                },
                "correct_answer": "B",
                "explanation": r"$P(\neg D)$ 表示未患病（健康）人群比例，$P(+ \mid \neg D)$ 表示健康人测出阳性的误报率，两者相乘即全体受检者中的假阳性比例。",
            },
            {
                "question_id": "sample_stem_q3",
                "locator": 3,
                "knowledge_point_id": "sample.prob.bayesian_updating",
                "question": "【配套自测】当人们对罕见病阳性结果本能高估真实患病率、忽视了发病率千分之一这一背景基准时，这种统计直觉偏差称为什么效应？",
                "question_type": "short_answer",
                "options": {},
                "correct_answer": "基率效应",
                "explanation": r"基率效应（Base-Rate Effect / 基率谬误）指只盯着醒目的条件准确率，而忽略事件原本的先验基率 $P(D)$。",
            },
        ],
    },
    "humanities_reading": {
        "pack_id": "humanities_reading",
        "domain": "humanities",
        "title_zh": "【体验包】因果推断与实证思辨",
        "title_en": "[Sample] Causal Inference & Empirical Reasoning",
        "collection_zh": "Lucern 示例 · 因果推断与实证思辨",
        "collection_en": "Lucern Sample · Causal Inference & Empirical Reasoning",
        "summary_zh": "1949 年全美疯传「吃冰淇淋致小儿麻痹」——销量与病例曲线几乎重合，为何禁售冷饮毫无效果？从真实统计风波看懂因果推断。",
        "summary_en": "When ice cream sales track drownings — separating confounding variables from true causal mechanisms.",
        "filename": "Lucern_Sample_Causal_Inference.pdf",
        "page_count": 3,
        "starter_highlight_zh": (
            "相关系数高达 r = 0.89。",
            "示例批注：先别急着下结论，想想是什么幕后因素同时推高了两条曲线，再翻到第 2 页核对。",
        ),
        "starter_highlight_en": (
            "The data are real and the correlation is strong — so why does the policy conclusion collapse?",
            "Sample note: identify the hidden driver first, then turn to Page 2 for the causal formula.",
        ),
        "questions": [
            {
                "question_id": "sample_hum_q1",
                "locator": 1,
                "knowledge_point_id": "sample.causal.confounder",
                "question": r"【配套自测】1949 年纽约统计显示冰淇淋销量与小儿麻痹新增病例高度正相关（$r = 0.89$），但禁售冷饮并不能降低发病率，最核心的原因是什么？",
                "question_type": "choice",
                "options": {
                    "A": "统计数据一定存在伪造",
                    "B": "存在同时推高两者的共同上游混杂变量（夏季高温）",
                    "C": "相关系数低于 0.95 就没有意义",
                    "D": "禁售冷饮持续的时间还不够长",
                },
                "correct_answer": "B",
                "explanation": "夏季高温同时推高了冷饮销量与儿童外出游泳聚集的频率，形成伪相关；禁售冷饮不会改变气温和接触风险，因此无法降低发病率。",
            },
            {
                "question_id": "sample_hum_q2",
                "locator": 2,
                "knowledge_point_id": "sample.causal.do_operator",
                "question": (
                    "【配套自测】在 Judea Pearl 的后门调整公式：\n\n"
                    r"$$P(Y \mid \operatorname{do}(X)) = \sum_{z} P(Y \mid X, Z = z)\,P(Z = z)$$"
                    "\n\n"
                    r"其中，记号 $\operatorname{do}(X)$ 与普通条件概率 $P(Y \mid X)$ 的本质区别在于？"
                ),
                "question_type": "choice",
                "options": {
                    "A": r"$\operatorname{do}(X)$ 表示主动外部干预改变 $X$，而非被动观察到 $X$ 发生",
                    "B": r"$\operatorname{do}(X)$ 只是 $P(Y \mid X)$ 的另一种写法，含义完全相同",
                    "C": r"$\operatorname{do}(X)$ 只能用于物理学实验",
                    "D": r"$\operatorname{do}(X)$ 表示忽略所有混杂变量 $Z$",
                },
                "correct_answer": "A",
                "explanation": r"$P(Y \mid X)$ 描述被动观察时的伴随相关性，而 $P(Y \mid \operatorname{do}(X))$ 度量人为干预设定 $X$ 后对结果 $Y$ 产生的真实因果效应。",
            },
            {
                "question_id": "sample_hum_q3",
                "locator": 3,
                "knowledge_point_id": "sample.causal.confounder_term",
                "question": r"【配套自测】像「高温」这样同时影响候选原因 $X$ 与结果 $Y$、从而制造虚假相关性的第三方因素，在实证研究中称为什么变量？",
                "question_type": "short_answer",
                "options": {},
                "correct_answer": "混杂变量",
                "explanation": r"混杂变量（Confounder）同时位于 $X$ 与 $Y$ 的上游，必须通过分层控制或随机对照实验将其隔离，才能识别真实因果。",
            },
        ],
    },
    "exam_cert": {
        "pack_id": "exam_cert",
        "domain": "finance_law",
        "title_zh": "【体验包】边际决策与商业逻辑",
        "title_en": "[Sample] Marginal Decisions & Commercial Logic",
        "collection_zh": "Lucern 示例 · 边际决策与商业逻辑",
        "collection_en": "Lucern Sample · Marginal Decisions & Commercial Logic",
        "summary_zh": "均摊成本 800 元的航班临近起飞却甩卖 199 元，是血亏还是盈利？从真实定价案例切入，逐步拆解沉没成本与边际收益。",
        "summary_en": "Why airlines profitably sell $800-average seats for $199 before takeoff — from pricing intuition to marginal analysis.",
        "filename": "Lucern_Sample_Marginal_Decisions.pdf",
        "page_count": 3,
        "starter_highlight_zh": (
            "折算每个座位均摊成本 800 元。",
            "示例批注：区分「已固定的均摊成本」与「新增边际成本」，再翻到第 2 页看公式。",
        ),
        "starter_highlight_en": (
            "Everyday intuition says selling below $800 loses $601 per ticket",
            "Sample note: separate sunk average cost from marginal cost before turning to Page 2.",
        ),
        "questions": [
            {
                "question_id": "sample_cert_q1",
                "locator": 1,
                "knowledge_point_id": "sample.econ.marginal_profit",
                "question": "【配套自测】一趟平均每座成本 800 元的航班临近起飞还有空位，航空公司以 199 元售出（多载 1 人仅增 50 元配餐油耗），每卖一张票对本趟航班净收益的影响是？",
                "question_type": "choice",
                "options": {
                    "A": "净增加 149 元（199 元边际收入减去 50 元边际成本）",
                    "B": "净亏损 601 元（199 元减去 800 元平均成本）",
                    "C": "不赚不亏",
                    "D": "无法判断，必须知道机长薪水",
                },
                "correct_answer": "A",
                "explanation": "起飞前 16 万元总运营成本已经固定（沉没成本），卖出一张特价票只新增 50 元边际成本却带来 199 元新增收入，净收益增加 149 元。",
            },
            {
                "question_id": "sample_cert_q2",
                "locator": 2,
                "knowledge_point_id": "sample.econ.delta_fc",
                "question": (
                    "【配套自测】在增量利润公式：\n\n"
                    r"$$\Delta \Pi = (MR - MC) \cdot \Delta Q - \Delta FC > 0$$"
                    "\n\n"
                    r"临近起飞售卖已有航班的剩余空座时，为什么 $\Delta FC = 0$？"
                ),
                "question_type": "choice",
                "options": {
                    "A": "因为航班原本就要起飞，多载这几位乘客不会新增额外的固定起降费与机组成本",
                    "B": "因为航空公司不需要交税",
                    "C": "因为乘客不吃机餐",
                    "D": "因为所有行业固定成本永远为 0",
                },
                "correct_answer": "A",
                "explanation": r"$\Delta FC$ 代表本次决策引发的「固定成本变化量」。航班既定起飞，现有固定开支不随空座是否售出而改变，故 $\Delta FC = 0$。",
            },
            {
                "question_id": "sample_cert_q3",
                "locator": 3,
                "knowledge_point_id": "sample.econ.sunk_cost",
                "question": "【配套自测】经济学中，把已经发生、无法通过当前决策收回、因此不应左右未来增量选择的固定支出称为什么成本？",
                "question_type": "short_answer",
                "options": {},
                "correct_answer": "沉没成本",
                "explanation": "沉没成本（Sunk Cost）是无法改变的历史承诺；理性决策只需比较新方案带来的边际收益与边际成本。",
            },
        ],
    },
}


E5P1_BOOKPACK_CATALOG: dict[str, dict[str, Any]] = {
    "kuttler-linalg-ch1-3": {
        "pack_id": "kuttler-linalg-ch1-3",
        "file": "kuttler-linalg-ch1-3.bookpack.json",
        "domain": "textbook",
        "subject_slot": "u_linalg",
        "featured": True,
        "license_spdx": "CC-BY-4.0",
        "authors": ["Ken Kuttler"],
        "title_zh": "线性代数基础教程（第 1–3 章）",
        "title_en": "A First Course in Linear Algebra (Ch. 1–3)",
        "collection_zh": "Lucern 旗舰样书 · 线性代数（第 1–3 章）",
        "collection_en": "Lucern Flagship · Linear Algebra (Ch. 1–3)",
        "summary_zh": "开源经典数理教材节选，覆盖线性方程组、矩阵运算与行列式，含完整目录与 KaTeX 公式。",
        "summary_en": "Pre-indexed open linear algebra textbook excerpt covering linear systems, matrices, and determinants.",
        "bytes": 301412,
        "page_count": 48,
        "chunks_count": 77,
        "outline_count": 73,
        "bundle_content_sha256": "428f57483d67a43679d20a85548dc4e14a13aa35e7411b5cabb20d5eab203f1a",
        "starter_questions": [
            {
                "question_id": "e5p1_kuttler_q1",
                "locator": 15,
                "knowledge_point_id": "sample.e5p1.linalg.solution_types",
                "question": "【样书自测】两个二元一次方程所对应的平面直线，在解集上只可能出现哪三种情况？",
                "question_en": "For a system of two linear equations in two variables, what are the only three possible solution-set outcomes?",
                "question_type": "choice",
                "options": {
                    "A": "仅有一解、无穷多解或无解",
                    "B": "恰好两解或无解",
                    "C": "只有唯一解",
                    "D": "取决于系数是否为整数",
                },
                "options_en": {
                    "A": "Exactly one solution, infinitely many solutions, or no solution",
                    "B": "Exactly two solutions or no solution",
                    "C": "Always a unique solution",
                    "D": "Depends on integer coefficients",
                },
                "correct_answer": "A",
                "explanation": "平面内两直线只可能相交于一点（唯一解）、重合（无穷多解）或平行永不相交（无解）。",
                "explanation_en": "Two lines in a plane intersect at one point, coincide, or stay parallel.",
            },
        ],
    },
    "orcca-algebra-quadratics-ch7-9": {
        "pack_id": "orcca-algebra-quadratics-ch7-9",
        "file": "orcca-algebra-quadratics-ch7-9.bookpack.json",
        "domain": "textbook",
        "subject_slot": "h_math_j_math",
        "featured": True,
        "license_spdx": "CC-BY-4.0",
        "authors": [
            "Ann Cary",
            "Alex Jordan",
            "Ross Kouzes",
            "Scot Leavitt",
            "Cara Lee",
            "Carl Yao",
            "Ralf Youtz",
        ],
        "title_zh": "中学代数与二次函数（ORCCA 第 7、9 章）",
        "title_en": "ORCCA Algebra: Quadratics & Function Graphing (Ch. 7 & 9)",
        "collection_zh": "Lucern 旗舰样书 · 二次方程与函数图像",
        "collection_en": "Lucern Flagship · Quadratics & Function Graphing",
        "summary_zh": "CC-BY-4.0 开源代数教材节选，覆盖二次方程求解、配方法、求根公式与抛物线图像。",
        "summary_en": "Open CC-BY-4.0 algebra textbook excerpt covering quadratic equations, completing the square, and parabola graphing.",
        "bytes": 384013,
        "page_count": 54,
        "chunks_count": 102,
        "outline_count": 57,
        "bundle_content_sha256": "255f80256ed7860a01f49df20c2385fa97c204e6ff49a9c72eeff75bd3aa56a0",
        "starter_questions": [
            {
                "question_id": "s2a_orcca_q1",
                "locator": 1,
                "knowledge_point_id": "sample.s2a.algebra.discriminant",
                "question": r"【样书自测】对于一元二次方程 $ax^2 + bx + c = 0\ (a \neq 0)$，当判别式 $\Delta = b^2 - 4ac < 0$ 时，方程有几个实数解？",
                "question_en": r"For $ax^2 + bx + c = 0\ (a \neq 0)$, how many real solutions exist when $\Delta = b^2 - 4ac < 0$?",
                "question_type": "choice",
                "options": {
                    "A": "0 个实数解",
                    "B": "1 个实数解",
                    "C": "2 个实数解",
                    "D": "无穷多个实数解",
                },
                "options_en": {
                    "A": "0 real solutions",
                    "B": "1 real solution",
                    "C": "2 real solutions",
                    "D": "Infinitely many real solutions",
                },
                "correct_answer": "A",
                "explanation": "判别式小于 0 时平方根在实数域无定义，因此抛物线与 x 轴无交点，实数解个数为 0。",
                "explanation_en": "When the discriminant is negative, there is no real square root, so the parabola does not cross the x-axis.",
            },
        ],
    },
    "bergtrom-cell-biology-ch6-7": {
        "pack_id": "bergtrom-cell-biology-ch6-7",
        "file": "bergtrom-cell-biology-ch6-7.bookpack.json",
        "domain": "textbook",
        "subject_slot": "h_bio",
        "featured": False,
        "license_spdx": "CC-BY-4.0",
        "authors": ["Gerald Bergtrom"],
        "title_zh": "细胞与分子生物学（细胞呼吸、光合与 DNA）",
        "title_en": "Cell and Molecular Biology (Respiration, Photosynthesis & DNA)",
        "collection_zh": "Lucern 样书 · 细胞与分子生物学",
        "collection_en": "Lucern Sample · Cell & Molecular Biology",
        "summary_zh": "覆盖糖酵解、三羧酸循环、氧化磷酸化、光合作用与遗传物质结构的开源生物教材节选。",
        "summary_en": "Open CC-BY-4.0 biology excerpt covering glycolysis, Krebs cycle, oxidative phosphorylation, photosynthesis, and DNA.",
        "bytes": 369461,
        "page_count": 50,
        "chunks_count": 100,
        "outline_count": 57,
        "bundle_content_sha256": "abea3e03293e8058e5dd882620e850c163bc0cd74b65a97bb93be5817d1e27bc",
    },
    "favero-stats": {
        "pack_id": "favero-stats",
        "file": "favero-stats.bookpack.json",
        "domain": "textbook",
        "subject_slot": "u_prob_applied",
        "featured": False,
        "license_spdx": "CC-BY-4.0",
        "authors": ["Nathan Favero"],
        "title_zh": "应用统计学与回归建模导论",
        "title_en": "Statistics Minus The Math (Applied Modeling)",
        "collection_zh": "Lucern 样书 · 应用统计建模",
        "collection_en": "Lucern Sample · Applied Statistics",
        "summary_zh": "直观讲解概率分布、回归推断与假设检验的应用统计开源教材。",
        "summary_en": "Open textbook covering probability distributions, regression inference, and hypothesis testing.",
        "bytes": 321184,
        "page_count": 60,
        "chunks_count": 92,
        "outline_count": 71,
        "bundle_content_sha256": "2d381930149f01424e74448b60c4fcc6f622bfba4c4c30bd688eee689747d21f",
    },
    "lane-intro-stats-ch5-7": {
        "pack_id": "lane-intro-stats-ch5-7",
        "file": "lane-intro-stats-ch5-7.bookpack.json",
        "domain": "textbook",
        "subject_slot": "u_prob",
        "featured": False,
        "license_spdx": "CC0-1.0",
        "authors": [
            "David M. Lane",
            "David Scott",
            "Mikie Hebl",
            "Rudy Guerra",
            "Dan Osherson",
            "Heidi Ziemer",
        ],
        "title_zh": "概率论与正态分布（公有领域经典教材）",
        "title_en": "Online Statistics Education: Probability & Normal Distributions",
        "collection_zh": "Lucern 样书 · 概率与正态分布",
        "collection_en": "Lucern Sample · Probability & Normal Distributions",
        "summary_zh": "CC0 公有领域经典统计教材，精讲条件概率、二项分布与正态分布标准化。",
        "summary_en": "Public-domain (CC0-1.0) statistics textbook covering probability rules and normal distributions.",
        "bytes": 296828,
        "page_count": 54,
        "chunks_count": 84,
        "outline_count": 52,
        "bundle_content_sha256": "5884ad1b62af45d25e62a8f1cc83a6ccb108c6bcc6059701a1673b05c8d311ca",
    },
    "malik-general-chemistry-ch4-6": {
        "pack_id": "malik-general-chemistry-ch4-6",
        "file": "malik-general-chemistry-ch4-6.bookpack.json",
        "domain": "textbook",
        "subject_slot": "j_chem_h_chem",
        "featured": False,
        "license_spdx": "CC0-1.0",
        "authors": ["Muhammad Arif Malik"],
        "title_zh": "基础化学：化学计量与酸碱反应（第 4、6 章）",
        "title_en": "Introduction to General Chemistry (Stoichiometry & Acids/Bases)",
        "collection_zh": "Lucern 样书 · 基础化学与化学计量",
        "collection_en": "Lucern Sample · General Chemistry",
        "summary_zh": "CC0 公有领域化学教材节选，覆盖摩尔计算、化学方程式配平、氧化还原与酸碱平衡。",
        "summary_en": "Public-domain (CC0-1.0) chemistry excerpt covering stoichiometry, redox reactions, and acids and bases.",
        "bytes": 194508,
        "page_count": 40,
        "chunks_count": 52,
        "outline_count": 80,
        "bundle_content_sha256": "af7936aed5448551da13f3410617f232c56ca458011863321b134c9d48ae474b",
    },
    "shea-organic-synthesis": {
        "pack_id": "shea-organic-synthesis",
        "file": "shea-organic-synthesis.bookpack.json",
        "domain": "textbook",
        "subject_slot": "h_chem_organic",
        "featured": False,
        "license_spdx": "CC-BY-4.0",
        "authors": ["Kevin Shea"],
        "title_zh": "有机合成机理与路线设计（第 1–5 章）",
        "title_en": "Organic Synthesis & Reaction Mechanisms (Ch. 1–5)",
        "collection_zh": "Lucern 样书 · 有机合成",
        "collection_en": "Lucern Sample · Organic Synthesis",
        "summary_zh": "立体化学选择性、逆合成分析与关键有机反应机理。",
        "summary_en": "Stereoselectivity, retrosynthesis, and organic reaction pathways.",
        "bytes": 399572,
        "page_count": 38,
        "chunks_count": 106,
        "outline_count": 32,
        "bundle_content_sha256": "d5e9524a4f2120d2dc63c2231bcdb1c3330e6924b675509b32e21cb69a7e2c6c",
    },
    "siklos-step-math": {
        "pack_id": "siklos-step-math",
        "file": "siklos-step-math.bookpack.json",
        "domain": "textbook",
        "subject_slot": "h_math_u_calc",
        "featured": False,
        "license_spdx": "CC-BY-4.0",
        "authors": ["Stephen Siklos"],
        "title_zh": "剑桥 STEP 数学进阶问题集",
        "title_en": "Advanced Problems in Mathematics (STEP)",
        "collection_zh": "Lucern 样书 · STEP 高阶数学",
        "collection_en": "Lucern Sample · STEP Mathematics",
        "summary_zh": "涵盖微积分、不等式与组合证明的深度解题思考。",
        "summary_en": "Challenging problem-solving in calculus, inequalities, and proof.",
        "bytes": 450699,
        "page_count": 60,
        "chunks_count": 122,
        "outline_count": 98,
        "bundle_content_sha256": "bc3c57147954f9c32dbfbca37b06a1925e33453628ba41776b43dbc5c4b91360",
    },
    "sochi-calculus-vector-ch1-2": {
        "pack_id": "sochi-calculus-vector-ch1-2",
        "file": "sochi-calculus-vector-ch1-2.bookpack.json",
        "domain": "textbook",
        "subject_slot": "u_calc",
        "featured": False,
        "license_spdx": "CC-BY-4.0",
        "authors": ["Taha Sochi"],
        "title_zh": "向量分析与微积分基础（第 1–2 章）",
        "title_en": "Vector & Differential Calculus Foundations (Ch. 1–2)",
        "collection_zh": "Lucern 样书 · 微积分与向量分析",
        "collection_en": "Lucern Sample · Vector & Differential Calculus",
        "summary_zh": "覆盖多元微分、向量代数、梯度散度旋度与基础张量符号。",
        "summary_en": "Open CC-BY-4.0 excerpt covering multivariable calculus, vector algebra, and differential operators.",
        "bytes": 302107,
        "page_count": 50,
        "chunks_count": 83,
        "outline_count": 33,
        "bundle_content_sha256": "7b8ba272d4c6c8d8fb36e0beea2b8a88860ccce4f30f0af8fb776f7d40978134",
    },
    "wiggins-classical-mechanics-ch4-8": {
        "pack_id": "wiggins-classical-mechanics-ch4-8",
        "file": "wiggins-classical-mechanics-ch4-8.bookpack.json",
        "domain": "textbook",
        "subject_slot": "h_phys",
        "featured": False,
        "license_spdx": "CC-BY-4.0",
        "authors": ["Stephen Wiggins"],
        "title_zh": "经典力学基础：牛顿定律、功与动量守恒（第 4–8 章）",
        "title_en": "Elementary Classical Mechanics (Newton's Axioms, Energy & Momentum)",
        "collection_zh": "Lucern 样书 · 经典力学",
        "collection_en": "Lucern Sample · Classical Mechanics",
        "summary_zh": "覆盖牛顿运动定律、斜抛与摩擦动力学、功与功率、机械能守恒与动量守恒。",
        "summary_en": "Open CC-BY-4.0 physics excerpt covering Newton's laws, projectile motion, work-energy, and momentum.",
        "bytes": 306791,
        "page_count": 52,
        "chunks_count": 82,
        "outline_count": 12,
        "bundle_content_sha256": "ce57bed35054c2d17f527f23dca09c505379070188847abdd07c06e29523031a",
    },
}


def compute_bookpack_content_sha256(bookpack: Mapping[str, Any]) -> str:
    """Compute canonical SHA-256 matching ``flywheel_bookpack_worker.py``."""
    content_payload = {
        "pack_id": str(bookpack.get("pack_id") or ""),
        "pages": bookpack.get("pages") or [],
        "outline": bookpack.get("outline") or [],
        "chunks": bookpack.get("chunks") or [],
        "embeddings_i8s": bookpack.get("embeddings_i8s") or {},
    }
    encoded = json.dumps(
        content_payload,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def parse_e5p1_manifest(raw_manifest: Mapping[str, Any]) -> dict[str, dict[str, Any]]:
    """Parse and validate a versioned E5+.1 ``index.json`` manifest payload."""
    packs = raw_manifest.get("packs")
    if not isinstance(packs, list):
        raise ValueError("Invalid E5+.1 manifest: 'packs' must be a list.")
    parsed: dict[str, dict[str, Any]] = {}
    for row in packs:
        if not isinstance(row, Mapping):
            continue
        pid = str(row.get("pack_id") or "").strip()
        sha = str(row.get("bundle_content_sha256") or "").strip().lower()
        file_name = str(row.get("file") or f"{pid}.bookpack.json").strip()
        if not pid or not sha or len(sha) != 64:
            continue
        parsed[pid] = {
            "pack_id": pid,
            "file": file_name,
            "bytes": int(row.get("bytes") or 0),
            "pages": int(row.get("pages") or 0),
            "chunks": int(row.get("chunks") or 0),
            "outline": int(row.get("outline") or 0),
            "bundle_content_sha256": sha,
            "url": str(row.get("url") or "").strip(),
        }
    return parsed


def verify_bookpack_payload(
    bookpack: Mapping[str, Any],
    *,
    expected_sha256: str | None = None,
) -> dict[str, Any]:
    """Verify structural integrity and canonical SHA-256 digest of a downloaded/cached bookpack."""
    pack_id = str(bookpack.get("pack_id") or "").strip()
    if not pack_id:
        raise ValueError("Invalid bookpack: missing pack_id.")
    pages = bookpack.get("pages")
    if not isinstance(pages, list) or not pages:
        raise ValueError(f"Invalid bookpack {pack_id!r}: 'pages' must be a non-empty list.")
    declared_sha = str(bookpack.get("bundle_content_sha256") or "").strip().lower()
    computed_sha = compute_bookpack_content_sha256(bookpack)
    if declared_sha and declared_sha != computed_sha:
        raise ValueError(
            f"Bookpack {pack_id!r} bundle_content_sha256 mismatch: declared={declared_sha}, computed={computed_sha}"
        )
    if expected_sha256:
        clean_expected = expected_sha256.strip().lower()
        if computed_sha != clean_expected:
            raise ValueError(
                f"Bookpack {pack_id!r} SHA-256 verification failed: expected={clean_expected}, got={computed_sha}"
            )
    normalized = dict(bookpack)
    normalized["bundle_content_sha256"] = computed_sha
    return normalized


def _validate_bookpack_https_url(raw_url: str) -> str:
    return validate_outbound_url(
        raw_url,
        allowed_schemes=("https",),
        allow_private=False,
        resolve_dns=True,
        context="Bookpack manifest/bundle URL",
    )


def _fetch_bounded_json(
    url: str,
    *,
    max_bytes: int = MAX_BOOKPACK_BYTES,
    transport: httpx.BaseTransport | None = None,
) -> dict[str, Any]:
    safe_url = _validate_bookpack_https_url(url)
    with httpx.Client(timeout=20.0, follow_redirects=False, transport=transport) as client:
        with client.stream("GET", safe_url) as resp:
            if resp.status_code != 200:
                raise ValueError(
                    f"Remote bookpack fetch returned HTTP {resp.status_code} for {safe_url}."
                )
            content_len = resp.headers.get("content-length")
            if content_len and content_len.isdigit() and int(content_len) > max_bytes:
                raise ValueError(
                    f"Remote bookpack exceeds {max_bytes} byte ceiling ({content_len} bytes)."
                )
            chunks = bytearray()
            for part in resp.iter_bytes(65536):
                chunks.extend(part)
                if len(chunks) > max_bytes:
                    raise ValueError(f"Remote bookpack exceeds {max_bytes} byte ceiling.")
    parsed = json.loads(bytes(chunks).decode("utf-8"))
    if not isinstance(parsed, dict):
        raise ValueError("Remote bookpack JSON root must be an object.")
    return parsed


def _bookpack_cache_dir(reading_root: Path) -> Path:
    return reading_root / "_bookpack_cache"


def _load_or_fetch_bookpack(
    pack_id: str,
    *,
    reading_root: Path,
    bookpack_dir: Path | None = None,
    remote_base_url: str = "",
    transport: httpx.BaseTransport | None = None,
) -> dict[str, Any]:
    spec = E5P1_BOOKPACK_CATALOG.get(pack_id)
    if spec is None:
        raise ValueError(f"Unknown E5+.1 bookpack: {pack_id!r}")
    expected_sha = str(spec["bundle_content_sha256"])
    filename = str(spec.get("file") or f"{pack_id}.bookpack.json")

    candidate_dirs: list[Path] = []
    if bookpack_dir is not None:
        candidate_dirs.append(Path(bookpack_dir))
    env_dir = os.environ.get("LUCERN_BOOKPACK_DIR", "").strip()
    if env_dir:
        candidate_dirs.append(Path(env_dir))
    cache_dir = _bookpack_cache_dir(reading_root)
    candidate_dirs.append(cache_dir)
    if not (remote_base_url or os.environ.get("LUCERN_BOOKPACK_BASE_URL", "")).strip():
        candidate_dirs.append(Path(__file__).resolve().parent / "assets" / "stem_bookpacks_v1")

    for folder in candidate_dirs:
        if not folder.is_dir():
            continue
        index_path = folder / "index.json"
        folder_expected_sha = expected_sha
        if index_path.is_file():
            try:
                idx_data = json.loads(index_path.read_text(encoding="utf-8"))
                parsed_idx = parse_e5p1_manifest(idx_data)
                if pack_id in parsed_idx:
                    folder_expected_sha = parsed_idx[pack_id]["bundle_content_sha256"]
                    filename = parsed_idx[pack_id]["file"] or filename
            except Exception as exc:  # noqa: BLE001
                logger.debug("Skipping unreadable index.json in %s: %s", folder, exc)

        bundle_path = folder / filename
        if bundle_path.is_file():
            if bundle_path.stat().st_size > MAX_BOOKPACK_BYTES:
                raise ValueError(
                    f"Bookpack {pack_id!r} exceeds {MAX_BOOKPACK_BYTES} byte limit."
                )
            raw = json.loads(bundle_path.read_text(encoding="utf-8"))
            return verify_bookpack_payload(raw, expected_sha256=folder_expected_sha)

    base_url = (remote_base_url or os.environ.get("LUCERN_BOOKPACK_BASE_URL", "")).strip()
    if not base_url:
        raise ValueError(
            f"Bookpack {pack_id!r} is not cached locally and no LUCERN_BOOKPACK_BASE_URL is configured."
        )

    clean_base = base_url.rstrip("/")
    manifest_url = clean_base if clean_base.endswith(".json") else f"{clean_base}/index.json"
    remote_expected_sha = expected_sha
    bundle_url = f"{clean_base}/{filename}"
    try:
        manifest_raw = _fetch_bounded_json(manifest_url, max_bytes=512_000, transport=transport)
        parsed_manifest = parse_e5p1_manifest(manifest_raw)
        if pack_id in parsed_manifest:
            entry = parsed_manifest[pack_id]
            remote_expected_sha = entry["bundle_content_sha256"]
            if entry.get("url"):
                bundle_url = entry["url"]
            elif entry.get("file"):
                base_parent = clean_base.rsplit("/", 1)[0] if clean_base.endswith(".json") else clean_base
                bundle_url = f"{base_parent}/{entry['file']}"
    except ValueError:
        if clean_base.endswith(".json"):
            raise
    except Exception as exc:  # noqa: BLE001
        logger.debug("Optional remote index.json lookup failed for %s: %s", pack_id, exc)

    raw_bundle = _fetch_bounded_json(bundle_url, max_bytes=MAX_BOOKPACK_BYTES, transport=transport)
    verified = verify_bookpack_payload(raw_bundle, expected_sha256=remote_expected_sha)
    cache_dir.mkdir(parents=True, exist_ok=True)
    atomic_write_json(cache_dir / filename, verified)
    return verified


def _manifest_path(reading_root: Path) -> Path:
    return reading_root / _MANIFEST_NAME


def _read_manifest(reading_root: Path) -> dict[str, dict[str, Any]]:
    path = _manifest_path(reading_root)
    if not path.is_file():
        return {}
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
        return raw if isinstance(raw, dict) else {}
    except (OSError, ValueError):
        return {}


def _write_manifest(reading_root: Path, data: dict[str, dict[str, Any]]) -> None:
    reading_root.mkdir(parents=True, exist_ok=True)
    path = _manifest_path(reading_root)
    if not data:
        path.unlink(missing_ok=True)
        return
    atomic_write_json(path, data)


def _count_sample_questions(db_path: Path, pack_id: str) -> int:
    if not db_path.exists():
        return 0
    origin_ref = f"{SAMPLE_ORIGIN_PREFIX}{pack_id}"
    try:
        with open_sqlite(db_path, timeout=10) as conn:
            has_table = conn.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='notebook_entries'"
            ).fetchone()
            if not has_table:
                return 0
            row = conn.execute(
                "SELECT COUNT(*) FROM notebook_entries WHERE origin_ref = ?",
                (origin_ref,),
            ).fetchone()
            return int(row[0] or 0) if row else 0
    except sqlite3.Error:
        return 0


def _seed_starter_highlight(
    reading_store: Any,
    material_id: str,
    spec: dict[str, Any],
    *,
    zh: bool,
) -> None:
    """Seed one gentle Page-1 highlight so learners see annotations in action immediately."""
    try:
        from deeptutor.reading.models import Annotation, TextQuoteSelector

        pair = spec.get("starter_highlight_zh") if zh else spec.get("starter_highlight_en")
        if not pair or not isinstance(pair, tuple) or len(pair) != 2:
            return
        quote, note = pair
        ann = Annotation(
            annotation_id=f"sample-{spec['pack_id']}-starter-p1",
            locator=1,
            kind="highlight",
            color="yellow",
            quote=quote,
            note=note,
            selectors=(TextQuoteSelector(exact=quote),),
        )
        reading_store.save_annotation(material_id, ann)
    except Exception as exc:  # noqa: BLE001
        logger.debug("Starter highlight seed skipped for %s: %s", material_id, exc)


def get_sample_packs_status(
    db_path: Path,
    *,
    reading_store: Any,
    catalog: Any,
    language: str = "zh",
) -> dict[str, Any]:
    """Return available Day-1 sample packs and currently installed handles."""
    zh = (language or "zh").lower().startswith("zh")
    manifest = _read_manifest(reading_store.root)
    installed: list[dict[str, Any]] = []

    for storage_key, rec in manifest.items():
        pack_id = rec.get("pack_id") or storage_key
        spec = SAMPLE_PACK_SPECS.get(pack_id) or OPEN_EXPERIENCE_CHAPTERS.get(pack_id) or {}
        installed_language = rec.get("language") or (
            "en" if rec.get("title") == spec.get("title_en") else "zh"
        )
        material_id = str(rec.get("material_id") or "")
        workspace_id = str(rec.get("workspace_id") or "")
        mat_exists = bool(material_id and catalog.get_material(material_id) is not None)
        q_count = _count_sample_questions(db_path, storage_key)
        if not mat_exists and q_count == 0:
            continue
        read_href = (
            f"/learning/reading/{workspace_id}?material={material_id}&unit=1"
            if workspace_id and material_id
            else "/learning/reading/materials"
        )
        installed.append(
            {
                "pack_id": pack_id,
                "title": str(
                    rec.get("title")
                    or (spec.get("title_zh") if zh else spec.get("title_en"))
                    or pack_id
                ),
                "material_id": material_id if mat_exists else "",
                "workspace_id": workspace_id,
                "question_count": q_count,
                "read_href": read_href,
                "practice_href": "/learning/practice?autostart=daily&limit=3",
                "installed_at": float(rec.get("installed_at") or 0),
                "language": installed_language,
            }
        )

    requested_language = "zh" if zh else "en"
    installed.sort(key=lambda rec: rec["language"] != requested_language)
    packs_meta = [
        {
            "pack_id": spec["pack_id"],
            "domain": spec["domain"],
            "title": spec["title_zh"] if zh else spec["title_en"],
            "summary": spec["summary_zh"] if zh else spec["summary_en"],
            "page_count": int(spec.get("page_count") or 3),
            "question_count": len(spec["questions"]),
            "installed": any(
                i["pack_id"] == spec["pack_id"] and i["language"] == requested_language
                for i in installed
            ),
        }
        for spec in SAMPLE_PACK_SPECS.values()
    ]
    for spec in OPEN_EXPERIENCE_CHAPTERS.values():
        hooks = list(spec["quick_hooks_zh"] if zh else spec["quick_hooks_en"])
        packs_meta.append(
            {
                "pack_id": spec["pack_id"],
                "domain": spec["domain"],
                "source": "open_experience_chapter",
                "experience_chapter": True,
                "subject_slot": spec["subject_slot"],
                "subject_tag": spec["subject_tag_zh"] if zh else spec["subject_tag_en"],
                "license_spdx": spec.get("license_spdx", "CC-BY-4.0"),
                "title": spec["title_zh"] if zh else spec["title_en"],
                "summary": spec["summary_zh"] if zh else spec["summary_en"],
                "page_count": int(spec.get("page_count") or 3),
                "question_count": len(spec["questions"]),
                "quick_hooks": hooks,
                "installed": any(
                    i["pack_id"] == spec["pack_id"] and i["language"] == requested_language
                    for i in installed
                ),
            }
        )
    for spec in E5P1_BOOKPACK_CATALOG.values():
        packs_meta.append(
            {
                "pack_id": spec["pack_id"],
                "domain": spec["domain"],
                "source": "e5p1_bookpack",
                "manifest_version": E5P1_MANIFEST_VERSION,
                "featured": bool(spec.get("featured")),
                "license_spdx": spec.get("license_spdx", "CC-BY-4.0"),
                "authors": list(spec.get("authors") or []),
                "title": spec["title_zh"] if zh else spec["title_en"],
                "summary": spec["summary_zh"] if zh else spec["summary_en"],
                "page_count": int(spec.get("page_count") or 0),
                "chunks_count": int(spec.get("chunks_count") or 0),
                "outline_count": int(spec.get("outline_count") or 0),
                "bytes": int(spec.get("bytes") or 0),
                "bundle_content_sha256": spec["bundle_content_sha256"],
                "question_count": len(spec.get("starter_questions") or []),
                "installed": any(
                    i["pack_id"] == spec["pack_id"]
                    for i in installed
                ),
            }
        )
    return {"packs": packs_meta, "installed": installed}


async def install_sample_pack(
    pack_id: str,
    *,
    db_path: Path,
    reading_store: Any,
    catalog: Any,
    language: str = "zh",
    bookpack_dir: Path | None = None,
    remote_base_url: str = "",
    transport: httpx.BaseTransport | None = None,
) -> dict[str, Any]:
    """Install packaged materials without performing blocking I/O on the event loop."""

    def install():
        with material_lock(reading_store.root, "sample-packs"):
            return _install_sample_pack(
                pack_id,
                db_path,
                reading_store,
                catalog,
                language,
                bookpack_dir=bookpack_dir,
                remote_base_url=remote_base_url,
                transport=transport,
            )

    return await asyncio.to_thread(install)


def _install_sample_pack(
    pack_id: str,
    db_path: Path,
    reading_store: Any,
    catalog: Any,
    language: str,
    *,
    bookpack_dir: Path | None = None,
    remote_base_url: str = "",
    transport: httpx.BaseTransport | None = None,
) -> dict[str, Any]:
    if pack_id in OPEN_EXPERIENCE_CHAPTERS:
        return _install_open_experience_chapter(
            pack_id,
            db_path=db_path,
            reading_store=reading_store,
            catalog=catalog,
            language=language,
        )
    if pack_id in E5P1_BOOKPACK_CATALOG:
        return _install_e5p1_bookpack(
            pack_id,
            db_path=db_path,
            reading_store=reading_store,
            catalog=catalog,
            language=language,
            bookpack_dir=bookpack_dir,
            remote_base_url=remote_base_url,
            transport=transport,
        )

    from deeptutor.services.session.sqlite_store import SQLiteSessionStore

    from .sample_pack_questions import ENGLISH_QUESTIONS

    spec = SAMPLE_PACK_SPECS.get(pack_id)
    if spec is None:
        raise ValueError(f"Unknown sample pack: {pack_id!r}")

    zh = (language or "zh").lower().startswith("zh")
    title = spec["title_zh"] if zh else spec["title_en"]
    collection_title = spec["collection_zh"] if zh else spec["collection_en"]
    manifest_map = _read_manifest(reading_store.root)
    lang = "zh" if zh else "en"
    first = manifest_map.get(pack_id) or {}
    first_language = first.get("language") or (
        "en" if first.get("title") == spec["title_en"] else "zh"
    )
    storage_key = pack_id if not first or first_language == lang else f"{pack_id}:{lang}"
    existing = manifest_map.get(storage_key) or {}
    material_id = str(existing.get("material_id") or "")
    workspace_id = str(existing.get("workspace_id") or "")
    present = bool(material_id and catalog.get_material(material_id) is not None)
    current = int(existing.get("content_version") or 0) == SAMPLE_PACK_CONTENT_VERSION
    questions = spec["questions"]
    workspace = catalog.get_workspace(workspace_id) if workspace_id else None
    if (
        present
        and current
        and workspace
        and any(tab.material.material_id == material_id for tab in workspace.tabs)
    ):
        count = _count_sample_questions(db_path, storage_key)
        if count == len(questions):
            return _installed_pack(pack_id, title, lang, material_id, workspace_id, count)

    if not present:
        from .sample_pack_assets import prepared_workbook

        asset = Path(__file__).with_name("assets") / f"{pack_id}-{lang}.pdf"
        mat = reading_store.ingest(
            asset, filename=spec["filename"], prepared_pdf=prepared_workbook(asset)
        )
        catalog.upsert_material(
            content_id=mat.material_id,
            material_id=mat.material_id,
            filename=mat.filename,
            title=title,
            source_kind="file",
            mime=mat.mime,
            render_mode=mat.render_mode,
            status="ready",
        )
        material_id = mat.material_id
    if not present or not current:
        _seed_starter_highlight(reading_store, material_id, spec, zh=zh)

    if workspace is None:
        ws = catalog.create_workspace(collection_title, [material_id])
        workspace_id = ws.workspace_id
    else:
        try:
            catalog.add_material(workspace_id, material_id)
        except Exception as exc:  # noqa: BLE001
            logger.debug("sample_packs add_material fallback skipped: %s", exc)

    # 2. Seed 3 linked sample questions tagged cleanly with origin_ref
    origin_ref = f"{SAMPLE_ORIGIN_PREFIX}{storage_key}"
    session_store = SQLiteSessionStore(db_path)
    items = []
    for question in questions:
        q = question if zh else {**question, **ENGLISH_QUESTIONS[question["question_id"]]}
        items.append(
            {
                "origin_type": "external_import",
                "origin_ref": origin_ref,
                "question_id": q["question_id"],
                "question": q["question"],
                "question_type": q["question_type"],
                "options": q.get("options") or {},
                "correct_answer": q["correct_answer"],
                "explanation": q["explanation"],
                "is_correct": False,
                "result": "ungraded",
                "source": "sample_pack",
                "material_id": material_id,
                "material_title": title,
                "section_title": f"p.{q['locator']}",
                "knowledge_point_id": q["knowledge_point_id"],
            }
        )
    with session_store._connect() as conn:
        conn.execute("BEGIN IMMEDIATE")
        new_items = []
        for item in items:
            updated = conn.execute(
                """UPDATE notebook_entries SET question=?, options_json=?, correct_answer=?, explanation=?,
                   material_id=?,material_title=?,section_title=? WHERE origin_type='external_import'
                   AND origin_ref=? AND question_id=?""",
                (
                    item["question"],
                    json.dumps(item["options"], ensure_ascii=False),
                    item["correct_answer"],
                    item["explanation"],
                    material_id,
                    title,
                    item["section_title"],
                    origin_ref,
                    item["question_id"],
                ),
            )
            if not updated.rowcount:
                new_items.append(item)
        if new_items:
            session_store._upsert_notebook_entries_in_conn(conn, None, new_items)

    manifest_map[storage_key] = {
        "language": lang,
        "pack_id": pack_id,
        "title": title,
        "material_id": material_id,
        "workspace_id": workspace_id,
        "content_version": SAMPLE_PACK_CONTENT_VERSION,
        "installed_at": existing.get("installed_at") or time.time(),
    }
    _write_manifest(reading_store.root, manifest_map)

    count = _count_sample_questions(db_path, storage_key)
    return _installed_pack(pack_id, title, lang, material_id, workspace_id, count)


def _installed_pack(
    pack_id,
    title,
    lang,
    material_id,
    workspace_id,
    q_count,
    *,
    quick_hooks: list[dict[str, Any]] | None = None,
):
    read_href = f"/learning/reading/{workspace_id}?material={material_id}&unit=1"
    result = {
        "pack_id": pack_id,
        "language": lang,
        "title": title,
        "material_id": material_id,
        "workspace_id": workspace_id,
        "question_count": q_count,
        "read_href": read_href,
        "practice_href": "/learning/practice?autostart=daily&limit=3",
    }
    if quick_hooks is not None:
        result["quick_hooks"] = quick_hooks
    return result


def get_experience_chapter_hooks(pack_id: str, language: str = "zh") -> list[dict[str, Any]]:
    """Return pre-embedded high-frequency click-to-ask hooks for an open experience chapter."""
    spec = OPEN_EXPERIENCE_CHAPTERS.get(pack_id)
    if not spec:
        return []
    zh = (language or "zh").lower().startswith("zh")
    return [dict(item) for item in (spec["quick_hooks_zh"] if zh else spec["quick_hooks_en"])]


def _render_experience_chapter_pdf(spec: dict[str, Any], *, zh: bool) -> tuple[bytes, Any, str]:
    """Generate a crisp deterministic 3-page native vector PDF for an open experience chapter."""
    from reportlab.lib.pagesizes import A4
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.cidfonts import UnicodeCIDFont
    from reportlab.pdfgen import canvas

    from deeptutor.reading.extract import Extraction, PreparedPdf

    pages = list(spec["pages_zh"] if zh else spec["pages_en"])
    outline_rows = list(spec["outline_zh"] if zh else spec["outline_en"])
    title = str(spec["title_zh"] if zh else spec["title_en"])
    subject_tag = str(spec["subject_tag_zh"] if zh else spec["subject_tag_en"])

    font_name = "Helvetica"
    if zh:
        try:
            pdfmetrics.registerFont(UnicodeCIDFont("STSong-Light"))
            font_name = "STSong-Light"
        except Exception:
            font_name = "Helvetica"

    buf = io.BytesIO()
    width, height = A4
    c = canvas.Canvas(buf, pagesize=A4, invariant=1)
    c.setTitle(title)
    c.setAuthor("Lucern Open Experience")

    margin_x = 58.0
    max_chars = 34 if zh else 74

    for page_idx, page_text in enumerate(pages, start=1):
        # Warm editorial header bar
        c.setFillColorRGB(0.45, 0.36, 0.28)
        c.setFont(font_name, 9.5)
        c.drawString(margin_x, height - 46, f"Lucern · {subject_tag}")
        c.drawRightString(width - margin_x, height - 46, f"p.{page_idx} / {len(pages)}")
        c.setStrokeColorRGB(0.84, 0.80, 0.74)
        c.setLineWidth(0.6)
        c.line(margin_x, height - 54, width - margin_x, height - 54)

        y = height - 86
        paragraphs = page_text.split("\n")
        for p_idx, para in enumerate(paragraphs):
            clean = para.rstrip()
            if not clean:
                y -= 10
                continue
            is_title_line = p_idx == 0
            is_heading = (not is_title_line) and bool(clean[:2] in {"1.", "2.", "3."})
            is_formula = para.startswith("    ")
            if is_title_line:
                c.setFillColorRGB(0.14, 0.13, 0.12)
                c.setFont(font_name, 16)
                line_height = 24
                wrap_width = 26 if zh else 54
            elif is_heading:
                c.setFillColorRGB(0.18, 0.24, 0.33)
                c.setFont(font_name, 13)
                line_height = 21
                wrap_width = 30 if zh else 64
                y -= 4
            elif is_formula:
                c.setFillColorRGB(0.15, 0.22, 0.32)
                c.setFont(font_name, 12)
                line_height = 20
                wrap_width = 36 if zh else 70
            else:
                c.setFillColorRGB(0.20, 0.19, 0.18)
                c.setFont(font_name, 11.5)
                line_height = 19
                wrap_width = max_chars

            wrapped = textwrap.wrap(clean.strip(), width=wrap_width, break_long_words=zh)
            for wline in wrapped:
                if y < 64:
                    break
                x_pos = margin_x + (16.0 if is_formula else 0.0)
                c.drawString(x_pos, y, wline)
                y -= line_height
            y -= 4

        c.showPage()

    c.save()
    pdf_bytes = buf.getvalue()
    sha256 = hashlib.sha256(pdf_bytes).hexdigest()
    outline = tuple(
        OutlineEntry(
            title=str(row["title"]),
            locator=int(row["locator"]),
            level=int(row.get("level") or 1),
            synthesised=False,
        )
        for row in outline_rows
    )
    prepared = PreparedPdf(
        sha256,
        Extraction(
            units=tuple(pages),
            unit="page",
            extractor="lucern-open-experience",
            has_raw_view=True,
            render_mode="pdf",
            title=title,
            outline=outline,
            unit_refs=(),
            scan_empty_pages=(),
            garbled_text_pages=(),
            formula_review_pages=(),
        ),
    )
    return pdf_bytes, prepared, sha256


def _install_open_experience_chapter(
    pack_id: str,
    *,
    db_path: Path,
    reading_store: Any,
    catalog: Any,
    language: str,
) -> dict[str, Any]:
    from deeptutor.services.session.sqlite_store import SQLiteSessionStore

    spec = OPEN_EXPERIENCE_CHAPTERS[pack_id]
    zh = (language or "zh").lower().startswith("zh")
    lang = "zh" if zh else "en"
    title = str(spec["title_zh"] if zh else spec["title_en"])
    collection_title = str(spec["collection_zh"] if zh else spec["collection_en"])
    hooks = get_experience_chapter_hooks(pack_id, language=lang)

    manifest_map = _read_manifest(reading_store.root)
    first = manifest_map.get(pack_id) or {}
    first_language = first.get("language") or (
        "en" if first.get("title") == spec["title_en"] else "zh"
    )
    storage_key = pack_id if not first or first_language == lang else f"{pack_id}:{lang}"
    existing = manifest_map.get(storage_key) or {}
    material_id = str(existing.get("material_id") or "")
    workspace_id = str(existing.get("workspace_id") or "")
    present = bool(material_id and catalog.get_material(material_id) is not None)
    current = int(existing.get("content_version") or 0) == EXPERIENCE_CHAPTER_CONTENT_VERSION
    questions = list(spec["questions"])
    workspace = catalog.get_workspace(workspace_id) if workspace_id else None

    if (
        present
        and current
        and workspace is not None
        and any(tab.material.material_id == material_id for tab in workspace.tabs)
    ):
        count = _count_sample_questions(db_path, storage_key)
        if count == len(questions):
            return _installed_pack(
                pack_id, title, lang, material_id, workspace_id, count, quick_hooks=hooks
            )

    if not present:
        pdf_bytes, prepared, _ = _render_experience_chapter_pdf(spec, zh=zh)
        with tempfile.TemporaryDirectory(prefix="lucern-exp-") as tmpdir:
            pdf_path = Path(tmpdir) / f"{pack_id}-{lang}.pdf"
            pdf_path.write_bytes(pdf_bytes)
            mat = reading_store.ingest(
                pdf_path,
                filename=spec["filename"],
                prepared_pdf=prepared,
            )
        catalog.upsert_material(
            content_id=mat.material_id,
            material_id=mat.material_id,
            filename=mat.filename,
            title=title,
            source_kind="file",
            mime=mat.mime,
            render_mode=mat.render_mode,
            status="ready",
        )
        material_id = mat.material_id

    if not present or not current:
        _seed_starter_highlight(reading_store, material_id, spec, zh=zh)

    if workspace is None:
        ws = catalog.create_workspace(collection_title, [material_id])
        workspace_id = ws.workspace_id
    else:
        try:
            catalog.add_material(workspace_id, material_id)
        except Exception as exc:  # noqa: BLE001
            logger.debug("open experience add_material fallback skipped: %s", exc)

    origin_ref = f"{SAMPLE_ORIGIN_PREFIX}{storage_key}"
    session_store = SQLiteSessionStore(db_path)
    items = []
    for q in questions:
        items.append(
            {
                "origin_type": "external_import",
                "origin_ref": origin_ref,
                "question_id": q["question_id"],
                "question": q["question"] if zh else q.get("question_en", q["question"]),
                "question_type": q["question_type"],
                "options": (q.get("options") if zh else q.get("options_en")) or {},
                "correct_answer": (
                    q["correct_answer"] if zh else q.get("correct_answer_en", q["correct_answer"])
                ),
                "explanation": q["explanation"] if zh else q.get("explanation_en", q["explanation"]),
                "is_correct": False,
                "result": "ungraded",
                "source": "sample_pack",
                "material_id": material_id,
                "material_title": title,
                "section_title": f"p.{q['locator']}",
                "knowledge_point_id": q["knowledge_point_id"],
            }
        )
    with session_store._connect() as conn:
        conn.execute("BEGIN IMMEDIATE")
        new_items = []
        for item in items:
            updated = conn.execute(
                """UPDATE notebook_entries SET question=?, options_json=?, correct_answer=?, explanation=?,
                   material_id=?,material_title=?,section_title=? WHERE origin_type='external_import'
                   AND origin_ref=? AND question_id=?""",
                (
                    item["question"],
                    json.dumps(item["options"], ensure_ascii=False),
                    item["correct_answer"],
                    item["explanation"],
                    material_id,
                    title,
                    item["section_title"],
                    origin_ref,
                    item["question_id"],
                ),
            )
            if not updated.rowcount:
                new_items.append(item)
        if new_items:
            session_store._upsert_notebook_entries_in_conn(conn, None, new_items)

    manifest_map[storage_key] = {
        "language": lang,
        "pack_id": pack_id,
        "source": "open_experience_chapter",
        "title": title,
        "material_id": material_id,
        "workspace_id": workspace_id,
        "content_version": EXPERIENCE_CHAPTER_CONTENT_VERSION,
        "installed_at": existing.get("installed_at") or time.time(),
    }
    _write_manifest(reading_store.root, manifest_map)

    count = _count_sample_questions(db_path, storage_key)
    return _installed_pack(
        pack_id, title, lang, material_id, workspace_id, count, quick_hooks=hooks
    )


def _install_e5p1_bookpack(
    pack_id: str,
    *,
    db_path: Path,
    reading_store: Any,
    catalog: Any,
    language: str,
    bookpack_dir: Path | None = None,
    remote_base_url: str = "",
    transport: httpx.BaseTransport | None = None,
) -> dict[str, Any]:
    from deeptutor.services.session.sqlite_store import SQLiteSessionStore

    spec = E5P1_BOOKPACK_CATALOG[pack_id]
    zh = (language or "zh").lower().startswith("zh")
    lang = "zh" if zh else "en"
    title = str(spec["title_zh"] if zh else spec["title_en"])
    collection_title = str(spec["collection_zh"] if zh else spec["collection_en"])

    manifest_map = _read_manifest(reading_store.root)
    storage_key = pack_id
    existing = manifest_map.get(storage_key) or {}
    material_id = str(existing.get("material_id") or "")
    workspace_id = str(existing.get("workspace_id") or "")
    present = bool(material_id and catalog.get_material(material_id) is not None)
    workspace = catalog.get_workspace(workspace_id) if workspace_id else None
    questions = list(spec.get("starter_questions") or [])

    if (
        present
        and int(existing.get("content_version") or 0) == E5P1_MANIFEST_VERSION
        and workspace is not None
        and any(tab.material.material_id == material_id for tab in workspace.tabs)
    ):
        count = _count_sample_questions(db_path, storage_key)
        return _installed_pack(pack_id, title, lang, material_id, workspace_id, count)

    bookpack = _load_or_fetch_bookpack(
        pack_id,
        reading_root=reading_store.root,
        bookpack_dir=bookpack_dir,
        remote_base_url=remote_base_url,
        transport=transport,
    )
    verified_sha = str(bookpack["bundle_content_sha256"])
    material_id = verified_sha[:16]

    pages = sorted(bookpack["pages"], key=lambda row: int(row.get("page") or 0))
    units = [
        str(row.get("markdown") or "").strip()
        or f"*(Page {int(row.get('page') or idx + 1)})*"
        for idx, row in enumerate(pages)
    ]
    outline_entries = tuple(
        OutlineEntry(
            title=str(row["title"]).strip()[:140],
            locator=max(1, min(len(units), int(row.get("page") or 1))),
            level=max(1, min(6, int(row.get("level") or 1))),
            synthesised=False,
        )
        for row in (bookpack.get("outline") or [])
        if isinstance(row, Mapping) and str(row.get("title") or "").strip()
    )
    material_kind: Literal["general", "paper"] = (
        "paper" if (spec.get("domain") == "paper" or pack_id.startswith("arxiv")) else "general"
    )
    paper_meta = {
        "pack_id": pack_id,
        "authors": list(bookpack.get("authors") or spec.get("authors") or []),
        "year": bookpack.get("publication_year"),
        "license_spdx": str(bookpack.get("license_spdx") or spec.get("license_spdx") or "CC-BY-4.0"),
        "license_url": str(bookpack.get("license_url") or ""),
        "source_url": str(bookpack.get("source_url") or ""),
        "attribution_text": str(bookpack.get("attribution_text") or ""),
        "bundle_content_sha256": verified_sha,
    }

    if catalog.get_material(material_id) is None or not reading_store.exists(material_id):
        mat = reading_store.ingest_units(
            material_id,
            filename=f"{pack_id}.md",
            units=units,
            unit="page",
            title=str(bookpack.get("title") or title),
            mime="text/markdown",
            extractor="e5p1-bookpack",
            render_mode="text",
            outline=outline_entries,
            content_format="web_markdown",
            source_type="sample_pack",
            source_url=str(bookpack.get("source_url") or ""),
            material_kind=material_kind,
            classification_source="user",
            paper_meta=paper_meta,
        )
        catalog.upsert_material(
            content_id=mat.material_id,
            material_id=mat.material_id,
            filename=mat.filename,
            title=title,
            source_kind="file",
            source_url=str(bookpack.get("source_url") or ""),
            mime=mat.mime,
            render_mode=mat.render_mode,
            status="ready",
        )

    if workspace is None:
        ws = catalog.create_workspace(collection_title, [material_id])
        workspace_id = ws.workspace_id
    else:
        try:
            catalog.add_material(workspace_id, material_id)
        except Exception as exc:  # noqa: BLE001
            logger.debug("e5p1 add_material fallback skipped: %s", exc)

    origin_ref = f"{SAMPLE_ORIGIN_PREFIX}{storage_key}"
    if questions:
        session_store = SQLiteSessionStore(db_path)
        items = []
        for q in questions:
            items.append(
                {
                    "origin_type": "external_import",
                    "origin_ref": origin_ref,
                    "question_id": q["question_id"],
                    "question": q["question"] if zh else q.get("question_en", q["question"]),
                    "question_type": q["question_type"],
                    "options": (q.get("options") if zh else q.get("options_en")) or q.get("options") or {},
                    "correct_answer": q["correct_answer"],
                    "explanation": q["explanation"] if zh else q.get("explanation_en", q["explanation"]),
                    "is_correct": False,
                    "result": "ungraded",
                    "source": "sample_pack",
                    "material_id": material_id,
                    "material_title": title,
                    "section_title": f"p.{q['locator']}",
                    "knowledge_point_id": q["knowledge_point_id"],
                }
            )
        with session_store._connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            new_items = []
            for item in items:
                updated = conn.execute(
                    """UPDATE notebook_entries SET question=?, options_json=?, correct_answer=?, explanation=?,
                       material_id=?,material_title=?,section_title=? WHERE origin_type='external_import'
                       AND origin_ref=? AND question_id=?""",
                    (
                        item["question"],
                        json.dumps(item["options"], ensure_ascii=False),
                        item["correct_answer"],
                        item["explanation"],
                        material_id,
                        title,
                        item["section_title"],
                        origin_ref,
                        item["question_id"],
                    ),
                )
                if not updated.rowcount:
                    new_items.append(item)
            if new_items:
                session_store._upsert_notebook_entries_in_conn(conn, None, new_items)

    manifest_map[storage_key] = {
        "language": lang,
        "pack_id": pack_id,
        "source": "e5p1_bookpack",
        "title": title,
        "material_id": material_id,
        "workspace_id": workspace_id,
        "content_version": E5P1_MANIFEST_VERSION,
        "bundle_content_sha256": verified_sha,
        "installed_at": existing.get("installed_at") or time.time(),
    }
    _write_manifest(reading_store.root, manifest_map)

    count = _count_sample_questions(db_path, storage_key)
    return _installed_pack(pack_id, title, lang, material_id, workspace_id, count)


def remove_sample_packs(
    *,
    db_path: Path,
    reading_store: Any,
    catalog: Any,
    pack_id: str | None = None,
) -> dict[str, Any]:
    """Trace-free removal of sample pack PDFs, collections, and practice entries."""
    with material_lock(reading_store.root, "sample-packs"):
        return _remove_sample_packs(db_path, reading_store, catalog, pack_id)


def _remove_sample_packs(db_path, reading_store, catalog, pack_id):
    manifest_map = _read_manifest(reading_store.root)
    target_ids = [
        key
        for key, record in manifest_map.items()
        if not pack_id or record.get("pack_id", key) == pack_id
    ]
    if pack_id and pack_id not in target_ids:
        target_ids.append(pack_id)

    removed_questions = 0
    if db_path.exists():
        with open_sqlite(db_path, timeout=10) as conn:
            has_entries = conn.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='notebook_entries'"
            ).fetchone()
            if has_entries:
                if pack_id:
                    rows = conn.execute(
                        "SELECT id FROM notebook_entries WHERE origin_ref IN (SELECT value FROM json_each(?))",
                        (json.dumps([SAMPLE_ORIGIN_PREFIX + key for key in target_ids]),),
                    ).fetchall()
                else:
                    rows = conn.execute(
                        "SELECT id FROM notebook_entries WHERE origin_ref LIKE ?",
                        (f"{SAMPLE_ORIGIN_PREFIX}%",),
                    ).fetchall()
                entry_ids = [int(r[0]) for r in rows]
                if entry_ids:
                    selected = (json.dumps(entry_ids),)
                    has_state = conn.execute(
                        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='practice_review_state'"
                    ).fetchone()
                    if has_state:
                        conn.execute(
                            "DELETE FROM practice_review_state WHERE entry_id IN (SELECT value FROM json_each(?))",
                            selected,
                        )
                    from deeptutor.services.practice.sync_identity import record_card_deletions

                    rows = conn.execute(
                        "SELECT origin_ref, question_id, question, material_id FROM notebook_entries WHERE id IN (SELECT value FROM json_each(?))",
                        selected,
                    ).fetchall()
                    record_card_deletions(
                        conn,
                        (
                            dict(zip(("origin_ref", "question_id", "question", "material_id"), row))
                            for row in rows
                        ),
                    )
                    cur = conn.execute(
                        "DELETE FROM notebook_entries WHERE id IN (SELECT value FROM json_each(?))",
                        selected,
                    )
                    removed_questions = int(cur.rowcount or 0)
                conn.commit()

    removed_materials = 0
    removed_packs: list[str] = []
    for pid in target_ids:
        rec = manifest_map.pop(pid, None)
        if not rec:
            continue
        name = rec.get("pack_id") or pid
        if name not in removed_packs:
            removed_packs.append(name)
        ws_id = str(rec.get("workspace_id") or "")
        mat_id = str(rec.get("material_id") or "")
        if ws_id:
            try:
                catalog.detach_sample_workspace(ws_id, mat_id)
            except Exception as exc:  # noqa: BLE001
                logger.debug("sample_packs delete_workspace fallback skipped: %s", exc)
        if mat_id:
            try:
                record = catalog.get_material(mat_id)
                if record is not None:
                    shared = catalog.count_materials_for_content(record.content_id) > 1
                    if shared:
                        reading_store.delete_material_state(mat_id, content_id=record.content_id)
                        catalog.delete_material(mat_id)
                    else:
                        with reading_store.staged_delete(mat_id) as staged:
                            if staged:
                                catalog.delete_material(mat_id)
                        if catalog.get_material(mat_id) is not None:
                            catalog.delete_material(mat_id)
                    removed_materials += 1
            except Exception:  # noqa: BLE001
                logger.debug("Sample pack material cleanup skipped for %s", mat_id, exc_info=True)

    _write_manifest(reading_store.root, manifest_map)
    return {
        "removed_packs": removed_packs,
        "removed_questions": removed_questions,
        "removed_materials": removed_materials,
    }
