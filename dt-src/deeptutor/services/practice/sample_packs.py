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
import json
import logging
import os
from pathlib import Path
import sqlite3
import tempfile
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
EXPERIENCE_CHAPTER_CONTENT_VERSION = 2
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
        "license_spdx": "CC-BY-SA-3.0",
        "asset_pdf": "calculus_lagrange_mvt.pdf",
        "title_zh": "【体验章节】高等数学 · 拉格朗日中值定理（原版开源教材）",
        "title_en": "[Sample] Calculus · Mean Value Theorem (Open Textbook)",
        "collection_zh": "Lucern 体验章节 · 拉格朗日中值定理",
        "collection_en": "Lucern Experience · Mean Value Theorem",
        "summary_zh": "摘取开源教材 Contemporary Calculus（Dale Hoffman）第 3.2 节完整排版：30 mph 区间测速直觉、罗尔定理、中值定理证明框与平行切线几何图。",
        "summary_en": "Original open-textbook excerpt from Dale Hoffman's Contemporary Calculus §3.2 (CC-BY-SA-3.0): Rolle's Theorem, MVT proof box, and margin diagrams.",
        "filename": "Contemporary_Calculus_3_2_Mean_Value_Theorem.pdf",
        "page_count": 5,
        "starter_highlight_zh": (
            "If you averaged 30 miles per hour during a trip, then at some instant",
            "体验提示：原版教材 §3.2 开头用「平均 30 mph 必有某瞬时速度正好 30 mph」引入中值定理；点击右侧钩子体验双语伴读。",
        ),
        "starter_highlight_en": (
            "If you averaged 30 miles per hour during a trip, then at some instant",
            "Experience tip: §3.2 opens with the 30 mph speed intuition—click a quick hook in the companion for instant explanations.",
        ),
        "quick_hooks_zh": [
            {
                "id": "mvt-hypotheses",
                "label": "为什么中值定理切线一定平行于两端割线？",
                "prompt": "结合教材第 3 页中值定理定理框与几何图，解释为什么连续且内部可导就一定能找到平行切点 c？",
                "locator": 3,
                "highlight_quote": "line tangent to the graph of f at x = c is parallel to",
            },
            {
                "id": "mvt-auxiliary",
                "label": "证明里的辅助函数 h(x) = f(x) - g(x) 是怎么想出来的？",
                "prompt": "第 3 页证明中值定理时构造了 h(x) = f(x) - g(x)，它和罗尔定理之间的桥梁直觉是什么？",
                "locator": 3,
                "highlight_quote": "Define h(x) = f(x) − g(x) for a ≤ x ≤ b (see margin).",
            },
            {
                "id": "mvt-counterexample",
                "label": "为什么定理要求曲线不能有尖点（corners）？",
                "prompt": "第 1 页提到可导函数图像不能有尖点 corners 或垂直切线，举例说明尖点为什么会破坏中值定理？",
                "locator": 1,
                "highlight_quote": "their graphs can not have any “corners” or vertical tangents.",
            },
        ],
        "quick_hooks_en": [
            {
                "id": "mvt-hypotheses",
                "label": "Why must the tangent at c be parallel to the secant?",
                "prompt": "Using the Mean Value Theorem box on p. 3, explain why continuity on [a,b] and differentiability on (a,b) guarantee a parallel tangent.",
                "locator": 3,
                "highlight_quote": "line tangent to the graph of f at x = c is parallel to",
            },
            {
                "id": "mvt-auxiliary",
                "label": "How is h(x) = f(x) - g(x) constructed from Rolle's Theorem?",
                "prompt": "Explain the geometric intuition behind h(x) = f(x) - g(x) on p. 3 that reduces MVT to Rolle's Theorem.",
                "locator": 3,
                "highlight_quote": "Define h(x) = f(x) − g(x) for a ≤ x ≤ b (see margin).",
            },
            {
                "id": "mvt-counterexample",
                "label": "Why do sharp corners break the Mean Value Theorem?",
                "prompt": "P. 1 notes differentiable graphs cannot have corners or vertical tangents. Give an example where a corner breaks MVT.",
                "locator": 1,
                "highlight_quote": "their graphs can not have any “corners” or vertical tangents.",
            },
        ],
        "outline_zh": [
            {"title": "§3.2 平均速度直觉与罗尔定理", "locator": 1, "level": 1},
            {"title": "罗尔定理证明与经典例题", "locator": 2, "level": 1},
            {"title": "中值定理核心框与辅助函数 h(x)", "locator": 3, "level": 1},
            {"title": "平行切线插图与常数推论 Corollary 1", "locator": 4, "level": 1},
            {"title": "等导数函数推论 Corollary 2（积分铺垫）", "locator": 5, "level": 1},
        ],
        "outline_en": [
            {"title": "§3.2 Speed Intuition & Rolle's Theorem", "locator": 1, "level": 1},
            {"title": "Proof of Rolle's Theorem & Example", "locator": 2, "level": 1},
            {"title": "Mean Value Theorem & Proof via h(x)", "locator": 3, "level": 1},
            {"title": "Parallel Tangents Diagram & Corollary 1", "locator": 4, "level": 1},
            {"title": "Corollary 2 & Integral Family Intuition", "locator": 5, "level": 1},
        ],
        "pages_zh": [],
        "pages_en": [],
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
        "asset_pdf": "linalg_eigen_diag.pdf",
        "title_zh": "【体验章节】线性代数 · 特征值与对角化（原版开源教材）",
        "title_en": "[Sample] Linear Algebra · Eigenvalues & Diagonalization (Open Textbook)",
        "collection_zh": "Lucern 体验章节 · 特征值与对角化",
        "collection_en": "Lucern Experience · Eigenvalues & Diagonalization",
        "summary_zh": "摘取 Lyryx / Ken Kuttler 开源线代教材第 7 章原版 LaTeX 节选（CC-BY-4.0）：Definition 7.2 特征方程、P⁻¹AP=D 对角化与重根失效反例。",
        "summary_en": "Original CC-BY-4.0 excerpt from Kuttler's A First Course in Linear Algebra Ch. 7: AX = λX, det(λI - A) = 0, P⁻¹AP = D, and defective matrices.",
        "filename": "Kuttler_Linear_Algebra_Ch7_Eigenvalues_Diagonalization.pdf",
        "page_count": 5,
        "starter_highlight_zh": (
            "Spectral Theory refers to the study of eigenvalues and eigenvectors of a matrix.",
            "体验提示：Lyryx / Kuttler 开源线代第 7 章《谱理论》原版排版；点击右侧钩子可用双语/游戏类比直通 AX=λX 与特征方程。",
        ),
        "starter_highlight_en": (
            "Spectral Theory refers to the study of eigenvalues and eigenvectors of a matrix.",
            "Experience tip: open-textbook Chapter 7 (Spectral Theory)—click a quick hook in the companion for instant intuition.",
        ),
        "quick_hooks_zh": [
            {
                "id": "eigen-geometry",
                "label": "特征向量在几何上为什么「不拐弯」？",
                "prompt": "结合第 2 页 Definition 7.2，解释为什么说特征向量经过矩阵 A 相乘后只会同向或反向伸缩而不改变直线方向？",
                "locator": 2,
                "highlight_quote": "The eigenvectors of a matrix A are those vectors X for which multiplication by A",
            },
            {
                "id": "eigen-det",
                "label": r"为什么求特征值一定要算 $\det(\lambda I-A)=0$？",
                "prompt": "结合第 2 页反证推导，为什么一旦 λI - A 可逆就只剩零向量 X = 0，因此必须要求 det(λI - A) = 0？",
                "locator": 2,
                "highlight_quote": "det (λI −A) = 0",
            },
            {
                "id": "eigen-defective",
                "label": "什么样的矩阵不能相似对角化？看第 5 页反例",
                "prompt": "为什么第 5 页提到重数为 2 的特征值只找到一个基本特征向量时，P 不可逆导致矩阵无法相似对角化？",
                "locator": 5,
                "highlight_quote": "Hence this matrix cannot be diagonalized.",
            },
        ],
        "quick_hooks_en": [
            {
                "id": "eigen-geometry",
                "label": "Why don't eigenvectors rotate off their line?",
                "prompt": "Using Definition 7.2 on p. 2, explain why multiplying an eigenvector X by A keeps it in the same or opposite direction.",
                "locator": 2,
                "highlight_quote": "The eigenvectors of a matrix A are those vectors X for which multiplication by A",
            },
            {
                "id": "eigen-det",
                "label": r"Why must we solve $\det(\lambda I-A)=0$?",
                "prompt": "From the invertibility contradiction on p. 2, explain why a nonzero eigenvector forces det(λI - A) = 0.",
                "locator": 2,
                "highlight_quote": "det (λI −A) = 0",
            },
            {
                "id": "eigen-defective",
                "label": "When does diagonalization fail (p. 5)?",
                "prompt": "Why does having only one basic eigenvector for a multiplicity-2 eigenvalue make P non-invertible on p. 5?",
                "locator": 5,
                "highlight_quote": "Hence this matrix cannot be diagonalized.",
            },
        ],
        "outline_zh": [
            {"title": "§7.1 谱理论与引导矩阵乘法例 7.1", "locator": 1, "level": 1},
            {"title": "Definition 7.2 与特征方程 det(λI-A)=0", "locator": 2, "level": 1},
            {"title": "Theorem 7.3 存在性与特征多项式重数步骤", "locator": 3, "level": 1},
            {"title": "§7.2 相似对角化 P⁻¹AP=D 与 A¹⁰⁰ 幂次加速", "locator": 4, "level": 1},
            {"title": "不可对角化重根反例与维数充要条件", "locator": 5, "level": 1},
        ],
        "outline_en": [
            {"title": "§7.1 Spectral Theory & Example 7.1", "locator": 1, "level": 1},
            {"title": "Definition 7.2 & Characteristic Equation", "locator": 2, "level": 1},
            {"title": "Theorem 7.3 Existence & Multiplicity Steps", "locator": 3, "level": 1},
            {"title": "§7.2 Diagonalization P⁻¹AP=D & A^100 Motivation", "locator": 4, "level": 1},
            {"title": "Defective Counterexample & Dimension Criterion", "locator": 5, "level": 1},
        ],
        "pages_zh": [],
        "pages_en": [],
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
        "asset_pdf": "prob_clt.pdf",
        "title_zh": "【体验章节】概率论 · 中心极限定理（原版开源教材）",
        "title_en": "[Sample] Probability · Central Limit Theorem (Open Textbook)",
        "collection_zh": "Lucern 体验章节 · 中心极限定理",
        "collection_en": "Lucern Experience · Central Limit Theorem",
        "summary_zh": "摘取开源教材 Statistics Minus The Math（Nathan Favero, CC-BY-4.0）第 6.2 节：样本均值方差 σ²/n、标准误差公式与非正态抽样模拟直方图。",
        "summary_en": "Original CC-BY-4.0 excerpt from Favero's Statistics Minus The Math §6.2 (adapted from Lane): σ/√n standard error, CLT box, and simulation histograms.",
        "filename": "Favero_Statistics_6_2_Central_Limit_Theorem.pdf",
        "page_count": 3,
        "starter_highlight_zh": (
            "As we learned in the prior section, the sampling distribution of the mean refers to the probability",
            "体验提示：第 1–2 页用方差和律推导出 σ/√n，第 3 页附带均匀分布与强偏态抽样均值收敛对比图；点击右侧钩子一键细问。",
        ),
        "starter_highlight_en": (
            "As we learned in the prior section, the sampling distribution of the mean refers to the probability",
            "Experience tip: pp. 1–2 derive standard error σ/√n via the Variance Sum Law and p. 3 shows uniform & skewed CLT simulations.",
        ),
        "quick_hooks_zh": [
            {
                "id": "clt-bell-shape",
                "label": "原分布根本不是正态，均值为什么还是趋向钟形？",
                "prompt": "结合第 2 页 6.2.3 中心极限定理表述与第 3 页 Figure 6.5/6.6 模拟直方图，解释为什么非正态总体抽取样本均值也会逼近正态分布？",
                "locator": 2,
                "highlight_quote": "What is remarkable is that regardless of the shape of the parent population, the",
            },
            {
                "id": "clt-sqrt-n",
                "label": r"分母里的 $\sqrt{n}$ 与脚注里的方差和律怎么推导？",
                "prompt": "结合第 2 页标准误差公式和底部脚注 3（variance sum law），逐步解释为什么样本均值方差是 σ²/n、标准误差是 σ/√n？",
                "locator": 2,
                "highlight_quote": "That is, the variance of the sampling distribution of the mean is the population variance divided",
            },
            {
                "id": "clt-failure",
                "label": "图 6.6 双峰怪异总体需要更大 n 吗？厚尾无穷方差会怎样？",
                "prompt": "看第 3 页 Figure 6.6 的双峰强偏态总体，为什么偏态越大需要的 n 越大？如果是无限方差的柯西分布，中心极限定理为什么会彻底失效？",
                "locator": 3,
                "highlight_quote": "A simulation of a sampling distribution. The parent population is very non-normal.",
            },
        ],
        "quick_hooks_en": [
            {
                "id": "clt-bell-shape",
                "label": "Why do sample means turn bell-shaped?",
                "prompt": "Using §6.2.3 on p. 2 and Figures 6.5–6.6 on p. 3, explain why sample means approach a normal curve even from non-normal parents.",
                "locator": 2,
                "highlight_quote": "What is remarkable is that regardless of the shape of the parent population, the",
            },
            {
                "id": "clt-sqrt-n",
                "label": r"How does the variance sum law give $\sigma/\sqrt{n}$?",
                "prompt": "Walk through footnote 3 on p. 2 to show why averaging n draws scales variance by 1/n and standard error by σ/√n.",
                "locator": 2,
                "highlight_quote": "That is, the variance of the sampling distribution of the mean is the population variance divided",
            },
            {
                "id": "clt-failure",
                "label": "Why does skewness need larger n, and when does CLT fail?",
                "prompt": "Looking at Figure 6.6 on p. 3, why do skewed parents need larger n, and why does infinite-variance Cauchy break CLT?",
                "locator": 3,
                "highlight_quote": "A simulation of a sampling distribution. The parent population is very non-normal.",
            },
        ],
        "outline_zh": [
            {"title": "§6.2.1–6.2.2 样本均值的期望 μ 与方差公式", "locator": 1, "level": 1},
            {"title": "§6.2.3 标准误差 σ/√n、脚注推导与中心极限定理", "locator": 2, "level": 1},
            {"title": "Figure 6.5–6.6 均匀分布与强偏态抽样模拟图", "locator": 3, "level": 1},
        ],
        "outline_en": [
            {"title": "§6.2.1–6.2.2 Mean & Variance of the Sample Mean", "locator": 1, "level": 1},
            {
                "title": "§6.2.3 Standard Error σ/√n & Central Limit Theorem",
                "locator": 2,
                "level": 1,
            },
            {"title": "Figures 6.5–6.6 Uniform & Non-Normal Simulations", "locator": 3, "level": 1},
        ],
        "pages_zh": [],
        "pages_en": [],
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
        "summary_zh": "一次筛查呈阳性，该用哪一群人作分母？从计数理解贝叶斯公式。",
        "summary_en": "Which reports belong in the denominator? Use counts to understand Bayes’ theorem.",
        "filename": "Lucern_Sample_Bayesian_Inference.pdf",
        "page_count": 3,
        "starter_highlight_zh": (
            "这位受检者真正患病的概率有多大？",
            "示例批注：把所有阳性报告圈在一起，圈里有哪两组人？",
        ),
        "starter_highlight_en": (
            "How likely is a true case?",
            "Sample note: draw a circle for all the positive reports. Which two groups are inside it?",
        ),
        "questions": [
            {
                "question_id": "sample_stem_q1",
                "locator": 1,
                "knowledge_point_id": "sample.prob.base_rate_intuition",
                "question": "【配套自测】假设患病比例为 0.1%，未患病者的误报率为 1%。每 1,000 名受检者中，预计约有多少人未患病却收到阳性报告？",
                "question_type": "choice",
                "options": {
                    "A": "约 1 例",
                    "B": "约 10 例（999 名健康人 × 1% 误报率）",
                    "C": "约 99 例",
                    "D": "0 例，因为误报率很低",
                },
                "correct_answer": "B",
                "explanation": "约 999 人未患病。999 × 1% = 9.99，预计约有 10 份假阳性报告。",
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
                "question": "【配套自测】只注意检出率而忽略人群中千分之一的患病比例，这种判断偏差通常叫什么？",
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
        "summary_zh": "冰淇淋销量和海滩救援次数一起上升。这样的观察能支持什么结论？",
        "summary_en": "Ice cream sales and beach rescues rise together. What can this tell us about cause and effect?",
        "filename": "Lucern_Sample_Causal_Inference.pdf",
        "page_count": 3,
        "starter_highlight_zh": (
            "相关系数为 r = 0.89。",
            "示例批注：除了销量和救援次数，你还想记下哪个因素？",
        ),
        "starter_highlight_en": (
            "the correlation is r = 0.89.",
            "Sample note: which third variable would you add to the two daily counts?",
        ),
        "questions": [
            {
                "question_id": "sample_hum_q1",
                "locator": 1,
                "knowledge_point_id": "sample.causal.confounder",
                "question": "【配套自测】在海滨小城的模拟中，冰淇淋销量和救援次数同时上升。只改变销量，救援次数却没有变化。哪项最能解释这个结果？",
                "question_type": "choice",
                "options": {
                    "A": "统计数据一定存在伪造",
                    "B": "气温同时影响了销量和救援次数",
                    "C": "相关系数低于 0.95 就没有意义",
                    "D": "禁售冷饮持续的时间还不够长",
                },
                "correct_answer": "B",
                "explanation": "在这个模型中，高温使买冷饮和下海的人都增多。只改变销量，气温和下海人数保持不变。仅凭相关系数无法确定现实中的干预效果。",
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
                "explanation": "同时影响研究中的原因和结果，因而可能扭曲两者观察关系的因素叫混杂变量。气温就是本例中需要考虑的因素。",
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
        "summary_zh": "还有 12 个空座，该卖 199 元的候补票吗？用两张账单比较新增收入和成本。",
        "summary_en": "Twelve empty seats, one standby offer. Compare the changes in revenue and cost.",
        "filename": "Lucern_Sample_Marginal_Decisions.pdf",
        "page_count": 3,
        "starter_highlight_zh": (
            "折算每个座位均摊成本 800 元。",
            "示例批注：圈出两种方案里都要支付的费用，再看哪些数字改变了。",
        ),
        "starter_highlight_en": (
            "That averages $800 per seat.",
            "Sample note: mark the costs that appear on both bills. Which amounts change?",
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
                "explanation": "原有开支在两个方案中相同。多卖一张候补票，收入增加 199 元，成本增加 50 元，所以利润比空着飞多 149 元。",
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
                "explanation": "已经付出且无论如何都收不回的成本称为沉没成本。仍有机会收回的固定支出不在此列。",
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
                raise ValueError(f"Bookpack {pack_id!r} exceeds {MAX_BOOKPACK_BYTES} byte limit.")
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
                base_parent = (
                    clean_base.rsplit("/", 1)[0] if clean_base.endswith(".json") else clean_base
                )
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
                "installed": any(i["pack_id"] == spec["pack_id"] for i in installed),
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


def experience_chapter_view(root: Path, material_id: str, original: Path) -> Path:
    """Recover the display of empty chapter exports without changing content IDs or user files."""
    # v1.4.7 built an accurate search index from the textbook but saved a
    # metadata-only PDF. Only installed samples can use a bundled replacement.
    from deeptutor.reading.store import content_hash

    for record in _read_manifest(root).values():
        if (
            not isinstance(record, dict)
            or record.get("source") != "open_experience_chapter"
            or record.get("material_id") != material_id
        ):
            continue
        spec = OPEN_EXPERIENCE_CHAPTERS.get(str(record.get("pack_id")))
        if not spec:
            continue
        data = original.read_bytes()
        if (
            content_hash(data) != material_id
            or b"/Producer (pypdf)" not in data
            or b"/Count 0\n/Kids [ ]" not in data
        ):
            return original
        asset = Path(__file__).parent / "assets" / "experience_chapters" / spec["asset_pdf"]
        if asset.is_file():
            return asset
    return original


def _render_experience_chapter_pdf(spec: dict[str, Any], *, zh: bool) -> tuple[bytes, Any, str]:
    """Load an authentic open-source textbook PDF excerpt for an open experience chapter."""
    from dataclasses import replace as _dc_replace

    from deeptutor.reading.extract import PreparedPdf, extract_material
    from deeptutor.services.pdf_backend.pypdf_ops import copy_with_metadata

    asset_name = str(spec.get("asset_pdf") or f"{spec['pack_id']}.pdf")
    asset_path = Path(__file__).resolve().parent / "assets" / "experience_chapters" / asset_name
    if not asset_path.is_file():
        raise FileNotFoundError(f"Missing open-source experience chapter asset: {asset_path}")

    lang = "zh" if zh else "en"
    title = str(spec["title_zh"] if zh else spec["title_en"])
    outline_rows = list(spec["outline_zh"] if zh else spec["outline_en"])

    # Stamp localized PDF metadata cleanly so zh and en editions resolve to
    # independent ReadingStore material IDs while keeping pages byte-faithful.
    pdf_bytes = copy_with_metadata(asset_path, {"/Title": title, "/Subject": f"lucern:{lang}"})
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
    extracted = extract_material(asset_path)
    extraction = _dc_replace(
        extracted,
        title=title,
        outline=outline,
        has_raw_view=True,
        render_mode="pdf",
    )
    prepared = PreparedPdf(sha256, extraction)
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

    old_material_id = material_id
    if not present or not current:
        pdf_bytes, prepared, _ = _render_experience_chapter_pdf(spec, zh=zh)
        asset_name = str(spec.get("asset_pdf") or f"{pack_id}.pdf")
        with tempfile.TemporaryDirectory(prefix="lucern-exp-") as tmpdir:
            pdf_path = Path(tmpdir) / asset_name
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
        _seed_starter_highlight(reading_store, material_id, spec, zh=zh)

    if workspace is None:
        ws = catalog.create_workspace(collection_title, [material_id])
        workspace_id = ws.workspace_id
    else:
        try:
            catalog.add_material(workspace_id, material_id)
            if (
                old_material_id
                and old_material_id != material_id
                and hasattr(catalog, "remove_material")
            ):
                catalog.remove_material(workspace_id, old_material_id)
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
                "explanation": q["explanation"]
                if zh
                else q.get("explanation_en", q["explanation"]),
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
        str(row.get("markdown") or "").strip() or f"*(Page {int(row.get('page') or idx + 1)})*"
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
        "license_spdx": str(
            bookpack.get("license_spdx") or spec.get("license_spdx") or "CC-BY-4.0"
        ),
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
                    "options": (q.get("options") if zh else q.get("options_en"))
                    or q.get("options")
                    or {},
                    "correct_answer": q["correct_answer"],
                    "explanation": q["explanation"]
                    if zh
                    else q.get("explanation_en", q["explanation"]),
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
