"""R79 Batch 79.3 — Zero-Ops Public Curated Starter Packs (`.tarnpack` Catalog).

Eliminates Day-1 "Blank Slate Tax" by shipping 5 high-signal, original,
bilingual (``zh`` / ``en``) starter decks covering TARN's highest-retention
learner cohorts, plus optional remote static JSON manifest loading (zero
backend server cost):

1. ``calculus_core`` — Calculus Core Formulas & Mean Value Theorems
2. ``linear_algebra_eigen`` — Linear Algebra: Eigenvalues & Matrix Decompositions
3. ``probability_traps`` — Probability & Statistics High-Frequency Traps
4. ``cs408_os_net`` — CS Systems (408): OS & Networking Essentials
5. ``humanities_critical_arg`` — Critical Reading, Logic & Humanities Method

Every installed card is tagged cleanly with ``origin_ref = "tarn-curated-pack:<pack_id>"``
so install is 100% idempotent and 1-click uninstall never touches real learner notes.

Architectural boundary: belongs to TARN Core (``harvest`` domain) and MUST NOT
import ``deeptutor.api``.
"""

from __future__ import annotations

import ipaddress
import json
import logging
from pathlib import Path
import sqlite3
import time
from typing import Any
from urllib.parse import urlparse

import httpx

from deeptutor.services.storage.sqlite_conn import open_sqlite

logger = logging.getLogger(__name__)

CURATED_ORIGIN_PREFIX = "tarn-curated-pack:"

CURATED_STARTER_PACKS: tuple[dict[str, Any], ...] = (
    {
        "pack_id": "calculus_core",
        "category": "stem",
        "title_zh": "高等数学：中值定理与核心公式",
        "title_en": "Calculus: Mean Value Theorems & Core Formulas",
        "summary_zh": "覆盖罗尔/拉格朗日/柯西中值定理、泰勒展开防错、洛必达使用前提、分部积分与反常积分 p-判别法。",
        "summary_en": "Covers Rolle/Lagrange/Cauchy MVT, Taylor expansion traps, L'Hopital preconditions, integration by parts, and improper p-integrals.",
        "cards": [
            {
                "id": "calc_01",
                "kc": "math.calc.lagrange_mvt",
                "q_zh": "拉格朗日中值定理成立的两个必要条件是什么？其几何意义如何？",
                "q_en": "What are the two hypotheses of Lagrange's Mean Value Theorem, and what is its geometric meaning?",
                "a_zh": "条件：① $f(x)$ 在闭区间 $[a,b]$ 连续；② 在开区间 $(a,b)$ 可导。结论：存在 $c\\in(a,b)$ 使 $f'(c)=\\frac{f(b)-f(a)}{b-a}$（某点切线与端点割线平行）。",
                "a_en": "Hypotheses: (1) continuous on closed $[a,b]$, (2) differentiable on open $(a,b)$. Conclusion: $\\exists c\\in(a,b)$ with $f'(c)=\\frac{f(b)-f(a)}{b-a}$ (tangent parallel to secant).",
                "exp_zh": "常见陷阱：端点可导并非必需，但闭区间连续与开区间内任意一点不可导（如 $|x|$ 在 $0$ 处）都会破坏定理。",
                "exp_en": "Common trap: endpoint differentiability is not required, but a corner inside $(a,b)$ (like $|x|$ at 0) invalidates the theorem.",
            },
            {
                "id": "calc_02",
                "kc": "math.calc.lhopital_trap",
                "qtype": "single_choice",
                "q_zh": "使用洛必达法则求 $\\lim \\frac{f(x)}{g(x)}$ 时，若 $\\lim \\frac{f'(x)}{g'(x)}$ 振荡不存在，关于原极限的正确判断是？",
                "q_en": "When applying L'Hopital's rule, if $\\lim \\frac{f'(x)}{g'(x)}$ oscillates and fails to exist, what follows for the original limit?",
                "options_zh": {
                    "A": "原极限必定不存在",
                    "B": "不能断定原极限不存在，洛必达只是充分条件（需换其他方法）",
                    "C": "原极限必定等于 0",
                    "D": "再继续求导一次即可收敛",
                },
                "options_en": {
                    "A": "The original limit must fail to exist",
                    "B": "Inconclusive — L'Hopital's rule is sufficient, not necessary (use another method)",
                    "C": "The original limit must equal 0",
                    "D": "Differentiating one more time guarantees convergence",
                },
                "answer_key": "B",
                "a_zh": "不能！洛必达法则是充分条件而非必要条件。例如 $\\lim_{x\\to\\infty}\\frac{x+\\sin x}{x}=1$，但分子分母求导后的 $1+\\cos x$ 振荡无极限。",
                "a_en": "No! L'Hopital's rule is sufficient, not necessary. For example $\\lim_{x\\to\\infty}\\frac{x+\\sin x}{x}=1$, yet the ratio of derivatives $1+\\cos x$ oscillates.",
                "exp_zh": "洛必达法则是充分条件而非必要条件。例如 $\\lim_{x\\to\\infty}\\frac{x+\\sin x}{x}=1$，但求导后的 $1+\\cos x$ 振荡无极限；每步前也要复核 $0/0$ 或 $\\infty/\\infty$。",
                "exp_en": "L'Hopital is sufficient, not necessary: $\\lim_{x\\to\\infty}\\frac{x+\\sin x}{x}=1$ exists even though $1+\\cos x$ oscillates.",
            },
            {
                "id": "calc_03",
                "kc": "math.calc.taylor",
                "q_zh": "写出 $\\sin x$ 与 $\\ln(1+x)$ 在 $x=0$ 处的三阶麦克劳林展开（含佩亚诺余项）。",
                "q_en": "Write the 3rd-order Maclaurin expansions (with Peano remainder) of $\\sin x$ and $\\ln(1+x)$ around $x=0$.",
                "a_zh": "$\\sin x = x - \\frac{x^3}{6} + o(x^3)$；$\\ln(1+x) = x - \\frac{x^2}{2} + \\frac{x^3}{3} + o(x^3)$。",
                "a_en": "$\\sin x = x - \\frac{x^3}{6} + o(x^3)$ and $\\ln(1+x) = x - \\frac{x^2}{2} + \\frac{x^3}{3} + o(x^3)$.",
                "exp_zh": "记忆锚点：$\\sin x$ 仅含奇次项且系数带阶乘；$\\ln(1+x)$ 交错符号且分母为 $n$ 而非 $n!$。",
                "exp_en": "Anchor: $\\sin x$ has odd powers with factorials; $\\ln(1+x)$ alternates signs with $n$ (not $n!$) in denominators.",
            },
            {
                "id": "calc_04",
                "kc": "math.calc.improper_p",
                "qtype": "single_choice",
                "q_zh": "关于两类反常积分 $\\int_1^{+\\infty} \\frac{dx}{x^p}$ 与 $\\int_0^1 \\frac{dx}{x^p}$ 的 $p$-判别法，以下哪项完全正确？",
                "q_en": "Which statement accurately gives the $p$-test convergence conditions for $\\int_1^{+\\infty} \\frac{dx}{x^p}$ and $\\int_0^1 \\frac{dx}{x^p}$?",
                "options_zh": {
                    "A": "前者 $p>1$ 收敛，后者 $p<1$ 收敛，$p=1$ 均发散",
                    "B": "前者 $p<1$ 收敛，后者 $p>1$ 收敛",
                    "C": "二者均在 $p\\ge 1$ 时收敛",
                    "D": "前者 $p>0$ 收敛，后者 $p<2$ 收敛",
                },
                "options_en": {
                    "A": "First converges iff $p>1$, second iff $p<1$, both diverge at $p=1$",
                    "B": "First converges iff $p<1$, second iff $p>1$",
                    "C": "Both converge for all $p\\ge 1$",
                    "D": "First converges for $p>0$, second for $p<2$",
                },
                "answer_key": "A",
                "a_zh": "$\\int_1^{+\\infty} \\frac{dx}{x^p}$ 当且仅当 $p > 1$ 收敛；$\\int_0^1 \\frac{dx}{x^p}$ 当且仅当 $p < 1$ 收敛。二者在 $p=1$ 时均发散（对数发散）。",
                "a_en": "$\\int_1^{+\\infty} \\frac{dx}{x^p}$ converges iff $p > 1$; $\\int_0^1 \\frac{dx}{x^p}$ converges iff $p < 1$. Both diverge at $p=1$.",
                "exp_zh": "直觉：无穷远处需要衰减得足够快（$p>1$），零点瑕点处需要发散得足够慢（$p<1$），$p=1$ 对应 $\\ln x$ 在两端皆发散。",
                "exp_en": "Intuition: at $\\infty$ the tail must decay fast ($p>1$); near $0$ the singularity must blow up slowly ($p<1$). Both diverge logarithmically at $p=1$.",
            },
            {
                "id": "calc_05",
                "kc": "math.calc.ibp",
                "q_zh": "分部积分 $\\int u\\,dv = uv - \\int v\\,du$ 中，选择 $u$ 的经典优先级口诀（LIATE / 反对幂指三）是什么？",
                "q_en": "In integration by parts $\\int u\\,dv = uv - \\int v\\,du$, what is the LIATE priority rule for choosing $u$?",
                "a_zh": "按 **对数 (L) > 反三角 (I) > 幂函数/代数 (A) > 三角 (T) > 指数 (E)** 优先选作 $u$（中文常记“反对幂三指”将易于凑微分者放进 $dv$）。",
                "a_en": "Logarithmic > Inverse trig > Algebraic > Trigonometric > Exponential (put functions whose derivative simplifies as $u$).",
                "exp_zh": "例如 $\\int x e^x dx$ 选 $u=x, dv=e^x dx$；$\\int \\ln x\\,dx$ 选 $u=\\ln x, dv=dx$。",
                "exp_en": "Example: for $\\int x e^x dx$, pick $u=x, dv=e^x dx$; for $\\int \\ln x\\,dx$, pick $u=\\ln x, dv=dx$.",
            },
            {
                "id": "calc_06",
                "kc": "math.calc.var_limit_integral",
                "q_zh": "求变上限积分 $F(x)=\\int_{a(x)}^{b(x)} f(t)\\,dt$ 的导数公式（设 $f$ 连续，$a,b$ 可导）。",
                "q_en": "State the Leibniz derivative rule for $F(x)=\\int_{a(x)}^{b(x)} f(t)\\,dt$ (continuous $f$, differentiable $a,b$).",
                "a_zh": "$F'(x) = f(b(x))\\cdot b'(x) - f(a(x))\\cdot a'(x)$。",
                "a_en": "$F'(x) = f(b(x))b'(x) - f(a(x))a'(x)$.",
                "exp_zh": "防错点：若被积函数中含有 $x$（如 $\\int_0^x (x-t)f(t)dt$），必须先把 $x$ 提到积分号外或换元后再求导！",
                "exp_en": "Trap: if $x$ appears inside the integrand (e.g. $(x-t)f(t)$), factor $x$ out or substitute before differentiating!",
            },
        ],
    },
    {
        "pack_id": "linear_algebra_eigen",
        "category": "stem",
        "title_zh": "线性代数：特征值与矩阵分解",
        "title_en": "Linear Algebra: Eigenvalues & Matrix Decompositions",
        "summary_zh": "掌握可对角化充要条件、实对称矩阵正交对角化、正定矩阵判定、SVD 几何意义与秩-零度定理。",
        "summary_en": "Master diagonalizability criteria, spectral theorem for symmetric matrices, positive definiteness, SVD geometry, and rank-nullity.",
        "cards": [
            {
                "id": "la_01",
                "kc": "math.la.diag_criteria",
                "qtype": "single_choice",
                "q_zh": "$n$ 阶方阵 $A$ 可相似对角化（$P^{-1}AP=\\Lambda$）的充要条件是？",
                "q_en": "Which condition is BOTH necessary and sufficient for an $n\\times n$ matrix $A$ to be diagonalizable?",
                "options_zh": {
                    "A": "$A$ 有 $n$ 个互不相同的特征值",
                    "B": "$A$ 可逆（$\\det(A)\\neq 0$）",
                    "C": "$A$ 拥有 $n$ 个线性无关的特征向量（每个特征值几何重数 = 代数重数）",
                    "D": "$A$ 为对称矩阵",
                },
                "options_en": {
                    "A": "$A$ has $n$ distinct eigenvalues",
                    "B": "$A$ is invertible ($\\det(A)\\neq 0$)",
                    "C": "$A$ has $n$ linearly independent eigenvectors (geometric = algebraic multiplicity for each eigenvalue)",
                    "D": "$A$ is symmetric",
                },
                "answer_key": "C",
                "a_zh": "$A$ 拥有 $n$ 个线性无关的特征向量；等价于每个特征值 $\\lambda_i$ 的**几何重数等于代数重数**（$n - r(\\lambda_i I - A) = m_i$）。",
                "a_en": "$A$ has $n$ linearly independent eigenvectors; equivalently, geometric multiplicity equals algebraic multiplicity for every eigenvalue.",
                "exp_zh": "有 $n$ 个互异特征值或实对称只是充分条件而非必要条件（如单位阵 $I$ 有重根但可对角化）；奇异矩阵（如零矩阵）也可对角化。",
                "exp_en": "$n$ distinct eigenvalues and symmetry are sufficient, not necessary (e.g. $I_n$ has repeated eigenvalues; the zero matrix is singular yet diagonal).",
            },
            {
                "id": "la_02",
                "kc": "math.la.spectral",
                "q_zh": "实对称矩阵 $A=A^T$ 在特征值与特征向量上具备哪三条核心性质（谱定理）？",
                "q_en": "State the three core spectral properties of any real symmetric matrix $A=A^T$.",
                "a_zh": "① 特征值全为实数；② 不同特征值对应的特征向量必然正交；③ 必存在正交矩阵 $Q$（$Q^TQ=I$）使其正交对角化 $Q^TAQ=\\Lambda$。",
                "a_en": "(1) All eigenvalues are real; (2) eigenvectors of distinct eigenvalues are orthogonal; (3) there exists an orthogonal $Q$ with $Q^TAQ=\\Lambda$.",
                "exp_zh": "实对称矩阵永远可对角化，且同一重特征值空间内部只需做 Gram-Schmidt 正交单位化即可拼出 $Q$。",
                "exp_en": "Real symmetric matrices are always diagonalizable; orthonormalize within repeated eigenspaces via Gram-Schmidt.",
            },
            {
                "id": "la_03",
                "kc": "math.la.pos_def",
                "q_zh": "判断实对称矩阵 $A$ 正定（对任意 $x\\neq 0, x^TAx > 0$）最常用的 3 种等价方法？",
                "q_en": "List 3 equivalent criteria for a real symmetric matrix $A$ to be positive definite.",
                "a_zh": "① 所有特征值 $\\lambda_i > 0$；② 所有顺序主子式均大于 $0$（Sylvester 判别法）；③ 存在可逆矩阵 $C$ 使 $A=C^TC$（Cholesky 分解存在）。",
                "a_en": "(1) All eigenvalues $\\lambda_i > 0$; (2) all leading principal minors $> 0$ (Sylvester's criterion); (3) $A=C^TC$ for invertible $C$.",
                "exp_zh": "易错点：仅看 $|A|>0$ 和对角元 $>0$ 并不充分！必须检查全部顺序主子式。",
                "exp_en": "Trap: $\\det(A)>0$ and positive diagonal entries alone are NOT sufficient—check all leading principal minors.",
            },
            {
                "id": "la_04",
                "kc": "math.la.svd",
                "q_zh": "任意矩阵 $A\\in\\mathbb{R}^{m\\times n}$ 的奇异值分解 $A=U\\Sigma V^T$ 的几何意义是什么？奇异值与 $A^TA$ 有何关系？",
                "q_en": "What is the geometric meaning of SVD $A=U\\Sigma V^T$, and how do singular values relate to $A^TA$?",
                "a_zh": "几何上任意线性变换 = 正交旋转/反射 ($V^T$) → 沿坐标轴缩放 ($\\Sigma$) → 再次正交旋转/反射 ($U$)。非零奇异值 $\\sigma_i = \\sqrt{\\lambda_i(A^TA)}$。",
                "a_en": "Geometrically: rotate/reflect ($V^T$) -> scale along orthogonal axes ($\\Sigma$) -> rotate/reflect ($U$). Singular values satisfy $\\sigma_i = \\sqrt{\\lambda_i(A^TA)}$.",
                "exp_zh": "与特征值分解不同，SVD 适用于任意非方阵与不可对角化矩阵，也是低秩近似（Eckart-Young 定理）与 PCA 的核心。",
                "exp_en": "Unlike eigendecomposition, SVD exists for every rectangular matrix and underpins PCA and optimal low-rank approximation.",
            },
            {
                "id": "la_05",
                "kc": "math.la.rank_nullity",
                "q_zh": "写出秩-零度定理（Rank-Nullity Theorem），并说明齐次线性方程组 $Ax=0$ 基础解系含多少个向量。",
                "q_en": "State the Rank-Nullity Theorem and the dimension of the solution space of $Ax=0$.",
                "a_zh": "对 $A\\in\\mathbb{R}^{m\\times n}$，有 $\\operatorname{rank}(A) + \\dim(\\ker A) = n$。因此 $Ax=0$ 基础解系恰含 $n - r(A)$ 个线性无关解向量。",
                "a_en": "For $A\\in\\mathbb{R}^{m\\times n}$, $\\operatorname{rank}(A)+\\operatorname{nullity}(A)=n$, so $Ax=0$ has $n-r(A)$ basis vectors in its null space.",
                "exp_zh": "列满秩 ($r=n$) 等价于 $Ax=0$ 只有零解；行满秩 ($r=m$) 等价于对任意 $b$，$Ax=b$ 总有解。",
                "exp_en": "Full column rank ($r=n$) means trivial nullspace; full row rank ($r=m$) means $Ax=b$ is solvable for every $b$.",
            },
            {
                "id": "la_06",
                "kc": "math.la.trace_det",
                "qtype": "single_choice",
                "q_zh": "若 $3\\times 3$ 矩阵 $A$ 的特征值为 $2, -1, 4$，则 $\\operatorname{tr}(A)$ 与 $\\det(A)$ 分别是？",
                "q_en": "If a $3\\times 3$ matrix $A$ has eigenvalues $2, -1, 4$, what are $\\operatorname{tr}(A)$ and $\\det(A)$?",
                "options_zh": {
                    "A": "$\\operatorname{tr}(A)=5,\\;\\det(A)=-8$",
                    "B": "$\\operatorname{tr}(A)=-8,\\;\\det(A)=5$",
                    "C": "$\\operatorname{tr}(A)=7,\\;\\det(A)=8$",
                    "D": "无法仅由特征值确定",
                },
                "options_en": {
                    "A": "$\\operatorname{tr}(A)=5,\\;\\det(A)=-8$",
                    "B": "$\\operatorname{tr}(A)=-8,\\;\\det(A)=5$",
                    "C": "$\\operatorname{tr}(A)=7,\\;\\det(A)=8$",
                    "D": "Cannot be determined from eigenvalues alone",
                },
                "answer_key": "A",
                "a_zh": "$\\sum_{i=1}^n \\lambda_i = \\operatorname{tr}(A)$ 且 $\\prod_{i=1}^n \\lambda_i = \\det(A)$。",
                "a_en": "$\\sum_{i=1}^n \\lambda_i = \\operatorname{tr}(A)$ and $\\prod_{i=1}^n \\lambda_i = \\det(A)$.",
                "exp_zh": "特征值之和等于迹 $2+(-1)+4=5$，特征值之积等于行列式 $2\\times(-1)\\times 4=-8$，做题 1 秒验算神器。",
                "exp_en": "Trace equals the sum of eigenvalues ($2-1+4=5$); determinant equals their product ($2\\cdot(-1)\\cdot 4=-8$).",
            },
        ],
    },
    {
        "pack_id": "probability_traps",
        "category": "stem",
        "title_zh": "概率与统计：高频认知陷阱",
        "title_en": "Probability & Statistics: High-Frequency Traps",
        "summary_zh": "直击贝叶斯基率谬误、不相关与独立辨析、无偏方差 n-1、无记忆性、LLN vs CLT 以及 p 值常见误读。",
        "summary_en": "Tackles Bayes base-rate fallacy, uncorrelated vs independent, Bessel n-1, memorylessness, LLN vs CLT, and p-value misinterpretations.",
        "cards": [
            {
                "id": "prob_01",
                "kc": "math.prob.indep_uncorr",
                "q_zh": "随机变量“不相关（$\\operatorname{Cov}(X,Y)=0$）”与“相互独立”是什么关系？举一个不相关但不独立的反例。",
                "q_en": "How does zero covariance relate to independence? Give a counterexample that is uncorrelated yet dependent.",
                "a_zh": "独立必不相关，但**不相关不一定独立**（仅二维正态分布等价）。反例：$X\\sim U(-1,1), Y=X^2$，对称性使 $\\operatorname{Cov}(X,Y)=E[X^3]-0=0$，但 $Y$ 完全由 $X$ 决定。",
                "a_en": "Independence implies zero covariance, not vice versa (equivalent for bivariate normal). Counterexample: $X\\sim U(-1,1), Y=X^2$ has $\\operatorname{Cov}(X,Y)=0$ yet $Y$ is determined by $X$.",
                "exp_zh": "协方差只衡量**线性**相关性，捕捉不到对称的非线性函数关系。",
                "exp_en": "Covariance only measures linear association and misses symmetric nonlinear dependencies.",
            },
            {
                "id": "prob_02",
                "kc": "math.prob.bayes",
                "q_zh": "罕见病患病率 $0.1\\%$，检测灵敏度 $99\\%$、假阳性率 $5\\%$。阳性者真实患病概率为什么只有约 $2\\%$？",
                "q_en": "With $0.1\\%$ prevalence, $99\\%$ sensitivity, and $5\\%$ false-positive rate, why is $P(D|+)$ only ~2%?",
                "a_zh": "每 1000 人中约 1 名真患者检出阳性，但 999 名健康人里约有 50 人出现假阳性，故 $P(D|+)\\approx \\frac{0.99}{0.99+49.95}\\approx 1.94\\%$。",
                "a_en": "Out of 1,000 people, ~1 true case tests positive while ~50 healthy people produce false positives, so $P(D|+)\\approx 1.94\\%$.",
                "exp_zh": "混淆 $P(+|D)$ 与 $P(D|+)$ 是最经典的基率谬误（Prosecutor's Fallacy）。",
                "exp_en": "Equating $P(+|D)$ with $P(D|+)$ is the classic Base-Rate / Prosecutor's Fallacy.",
            },
            {
                "id": "prob_03",
                "kc": "math.prob.memoryless",
                "qtype": "single_choice",
                "q_zh": "以下哪一组（离散 + 连续）分布恰好都具有“无记忆性” $P(T > s+t \\mid T > s) = P(T > t)$？",
                "q_en": "Which pair (discrete + continuous) of distributions BOTH possess the memoryless property?",
                "options_zh": {
                    "A": "二项分布 + 正态分布",
                    "B": "泊松分布 + 均匀分布",
                    "C": "几何分布 + 指数分布",
                    "D": "超几何分布 + 卡方分布",
                },
                "options_en": {
                    "A": "Binomial + Normal",
                    "B": "Poisson + Uniform",
                    "C": "Geometric + Exponential",
                    "D": "Hypergeometric + Chi-square",
                },
                "answer_key": "C",
                "a_zh": "离散：**几何分布**（Geometric）；连续：**指数分布**（Exponential）。",
                "a_en": "Discrete: Geometric distribution; Continuous: Exponential distribution.",
                "exp_zh": "几何分布（离散）与指数分布（连续）是唯一具有无记忆性的经典分布：已经等了 10 分钟不影响接下来还需等待的分布。",
                "exp_en": "Geometric (discrete) and Exponential (continuous) are the unique memoryless distributions.",
            },
            {
                "id": "prob_04",
                "kc": "math.prob.lln_clt",
                "q_zh": "大数定律（LLN）与中心极限定理（CLT）分别刻画样本均值 $\\bar{X}_n$ 的什么性质？",
                "q_en": "What distinct properties of the sample mean $\\bar{X}_n$ are described by LLN vs CLT?",
                "a_zh": "**大数定律**说明 $\\bar{X}_n$ 依概率收敛于总体均值 $\\mu$（点收敛）；**中心极限定理**说明标准化后的 $\\frac{\\bar{X}_n-\\mu}{\\sigma/\\sqrt{n}}$ 依分布收敛于标准正态 $N(0,1)$（分布形状与误差尺度 $O(1/\\sqrt{n})$）。",
                "a_en": "LLN proves convergence of $\\bar{X}_n \\to \\mu$ (location); CLT proves $\\frac{\\bar{X}_n-\\mu}{\\sigma/\\sqrt{n}} \\xrightarrow{d} N(0,1)$ (asymptotic shape & $1/\\sqrt{n}$ error scale).",
                "exp_zh": "CLT 不要求单个样本服从正态分布，只要独立同分布且方差有限即可。",
                "exp_en": "CLT does not require individual samples to be normal—only i.i.d. with finite variance.",
            },
            {
                "id": "prob_05",
                "kc": "math.prob.bessel",
                "q_zh": "为什么样本方差 $s^2 = \\frac{1}{n-1}\\sum (x_i-\\bar{x})^2$ 除以 $n-1$ 才是 $\\sigma^2$ 的无偏估计？",
                "q_en": "Why must sample variance divide by $n-1$ instead of $n$ to be unbiased for $\\sigma^2$?",
                "a_zh": "因为 $\\bar{x}$ 是由样本自身算出的，恒有 $\\sum(x_i-\\bar{x})=0$，独立离差自由度降为 $n-1$；若除以 $n$ 则 $E[S_n^2]=\\frac{n-1}{n}\\sigma^2$ 系统偏小。",
                "a_en": "Using sample mean $\\bar{x}$ imposes $\\sum(x_i-\\bar{x})=0$, leaving $n-1$ degrees of freedom; dividing by $n$ yields biased expectation $\\frac{n-1}{n}\\sigma^2$.",
                "exp_zh": "若总体均值 $\\mu$ 已知，直接用 $\\frac{1}{n}\\sum(x_i-\\mu)^2$ 则是无偏的。",
                "exp_en": "If the true population mean $\\mu$ is known, dividing $\\sum(x_i-\\mu)^2$ by $n$ is unbiased.",
            },
            {
                "id": "prob_06",
                "kc": "math.prob.pvalue",
                "qtype": "single_choice",
                "q_zh": "假设检验得到 $p = 0.03$，下列哪种解读在统计学上是唯一正确的？",
                "q_en": "A hypothesis test yields $p = 0.03$. Which interpretation is statistically accurate?",
                "options_zh": {
                    "A": "原假设 $H_0$ 为真的概率是 3%",
                    "B": "备择假设 $H_1$ 为真的概率是 97%",
                    "C": "假定 $H_0$ 为真时，观测到当前样本或更极端结果的概率为 3%",
                    "D": "实验有 97% 的把握可以复现",
                },
                "options_en": {
                    "A": "There is a 3% probability that $H_0$ is true",
                    "B": "There is a 97% probability that $H_1$ is true",
                    "C": "Assuming $H_0$ is true, the probability of observing data this extreme or more is 3%",
                    "D": "The experiment has a 97% replication probability",
                },
                "answer_key": "C",
                "a_zh": "不能！$p$ 值是在**假定 $H_0$ 为真**的前提下，观测到当前样本或更极端结果的概率 $P(\\text{数据极端} \\mid H_0)$，而不是 $P(H_0 \\mid \\text{数据})$。",
                "a_en": "No! The $p$-value is $P(\\text{data this extreme} \\mid H_0)$, NOT the posterior probability $P(H_0 \\mid \\text{data})$.",
                "exp_zh": "频率学派检验不赋予 $H_0$ 先验概率；$p = P(\\text{数据极端} \\mid H_0)$，混淆为 $P(H_0 \\mid \\text{数据})$ 属于典型的条件概率反转谬误。",
                "exp_en": "Frequentist tests condition on $H_0$ ($P(\\text{data} \\mid H_0)$); reversing it to $P(H_0 \\mid \\text{data})$ is the prosecutor's fallacy.",
            },
        ],
    },
    {
        "pack_id": "cs408_os_net",
        "category": "stem",
        "title_zh": "计算机 408：操作系统与计网核心",
        "title_en": "CS Systems (408): OS & Networking Essentials",
        "summary_zh": "覆盖进程/线程切换开销、死锁四条件、虚拟内存 TLB 缺页流程、TCP 三次握手/TIME_WAIT、拥塞控制与 QUIC。",
        "summary_en": "Covers process vs thread switch cost, deadlock conditions, TLB/page-fault path, TCP handshake/TIME_WAIT, congestion control, and QUIC.",
        "cards": [
            {
                "id": "cs_01",
                "kc": "cs.os.process_thread",
                "q_zh": "为什么同进程内线程切换比跨进程切换快得多？核心差异在硬件的哪一步？",
                "q_en": "Why is an intra-process thread switch much faster than a process context switch at the hardware level?",
                "a_zh": "同进程线程共享同一虚拟地址空间，**无需切换页表基址寄存器（CR3）**，从而避免刷新 **TLB** 带来的大量缓存未命中；只需保存/恢复寄存器与内核栈。",
                "a_en": "Threads share one virtual address space, so switching avoids reloading the page-table base (CR3) and flushing the TLB—only CPU registers and stack pointers change.",
                "exp_zh": "进程是资源分配的基本单位，线程是 CPU 调度的基本单位。",
                "exp_en": "Processes own resources/address spaces; threads are the unit of CPU scheduling.",
            },
            {
                "id": "cs_02",
                "kc": "cs.os.deadlock",
                "qtype": "single_choice",
                "q_zh": "银行家算法（Banker's Algorithm）在操作系统中属于哪一类死锁处理策略？",
                "q_en": "Which deadlock-handling category does Dijkstra's Banker's Algorithm belong to?",
                "options_zh": {
                    "A": "死锁预防（静态破坏四个必要条件之一）",
                    "B": "死锁避免（动态检查安全序列后再分配资源）",
                    "C": "死锁检测与解除（事后终止进程）",
                    "D": "鸵鸟策略（忽略死锁）",
                },
                "options_en": {
                    "A": "Deadlock prevention (statically breaking one Coffman condition)",
                    "B": "Deadlock avoidance (dynamically verifying a safe sequence before granting)",
                    "C": "Deadlock detection and recovery",
                    "D": "Ostrich algorithm (ignoring deadlock)",
                },
                "answer_key": "B",
                "a_zh": "四条件：① 互斥；② 占有并等待；③ 非剥夺；④ 循环等待。银行家算法属于**死锁避免**（动态检查分配后系统是否仍存在安全序列）。",
                "a_en": "Mutual exclusion, hold and wait, no preemption, circular wait. Banker's algorithm is deadlock avoidance (checking for a safe sequence before granting).",
                "exp_zh": "死锁四条件为互斥、占有并等待、非剥夺、循环等待；银行家算法通过动态安全状态检测实现**死锁避免**，而非静态破坏条件的死锁预防。",
                "exp_en": "Distinguish prevention (statically breaking one of the 4 Coffman conditions) from avoidance (Banker's dynamic safe-state check).",
            },
            {
                "id": "cs_03",
                "kc": "cs.os.tlb_pagefault",
                "q_zh": "虚拟地址翻译中，TLB 缺失（TLB Miss）和缺页中断（Page Fault）有何本质区别？",
                "q_en": "What is the essential difference between a TLB miss and a page fault during virtual address translation?",
                "a_zh": "**TLB 缺失**只是快表没命中，页表项仍在内存中，查页表后填入 TLB 即可（几十纳秒）；**缺页中断**表示页面不在物理内存，需陷入内核触发磁盘 I/O 调页并可能引发页面置换（毫秒级）。",
                "a_en": "A TLB miss just walks the in-memory page table (~tens of ns); a page fault means the page is not in RAM, trapping to the OS for disk I/O (~ms).",
                "exp_zh": "TLB 缺失未必缺页，但缺页中断必定先经历 TLB 缺失。",
                "exp_en": "A TLB miss does not imply a page fault, whereas a page fault always misses the TLB first.",
            },
            {
                "id": "cs_04",
                "kc": "cs.net.tcp_timewait",
                "q_zh": "TCP 四次挥手中，主动关闭方为什么必须等待 `2MSL`（TIME_WAIT 状态）后才能彻底关闭？",
                "q_en": "Why must the active closer wait `2MSL` in TCP `TIME_WAIT` during connection teardown?",
                "a_zh": "① 确保最后一个 ACK 丢失时能收到对方重传的 FIN 并重发 ACK；② 让本连接在网络中残留的所有延迟报文全部自然消逝，防止污染后续复用同四元组的新连接。",
                "a_en": "(1) Handle retransmission if the final ACK is lost; (2) let all delayed packets from the old connection expire so they cannot corrupt a new connection reusing the same 4-tuple.",
                "exp_zh": "高并发短连接服务器大量 TIME_WAIT 会耗尽临时端口，常通过长连接复用缓解。",
                "exp_en": "High-churn servers mitigate TIME_WAIT port exhaustion via persistent keep-alive connections.",
            },
            {
                "id": "cs_05",
                "kc": "cs.net.tcp_congestion",
                "qtype": "single_choice",
                "q_zh": "在 TCP Reno 拥塞控制中，收到“3 个冗余 ACK”触发快重传/快恢复时，`cwnd` 的正确调整是？",
                "q_en": "In TCP Reno, when 3 duplicate ACKs trigger Fast Retransmit / Fast Recovery, how is `cwnd` updated?",
                "options_zh": {
                    "A": "`cwnd` 重置为 1 MSS 重新慢开始",
                    "B": "`ssthresh = cwnd / 2`，`cwnd = ssthresh` 进入拥塞避免",
                    "C": "`cwnd` 保持不变继续指数增长",
                    "D": "立即断开连接重做三次握手",
                },
                "options_en": {
                    "A": "Reset `cwnd = 1` MSS and restart slow start",
                    "B": "Set `ssthresh = cwnd / 2` and `cwnd = ssthresh` into congestion avoidance",
                    "C": "Keep `cwnd` unchanged and continue exponential growth",
                    "D": "Tear down and re-establish the TCP handshake",
                },
                "answer_key": "B",
                "a_zh": "**超时**：`ssthresh = cwnd/2`，`cwnd = 1` 重新慢开始；**3 个冗余 ACK（快重传/快恢复）**：`ssthresh = cwnd/2`，`cwnd = ssthresh` 直接进入拥塞避免。",
                "a_en": "Timeout: `ssthresh = cwnd/2`, `cwnd = 1` (slow start). 3 dup ACKs (Fast Recovery): `ssthresh = cwnd/2`, `cwnd = ssthresh` (congestion avoidance).",
                "exp_zh": "3 个冗余 ACK 证明后续分组仍在到达（轻度拥塞），因此减半后直接拥塞避免；只有**超时重传**才将 `cwnd` 降至 1 重新慢开始。",
                "exp_en": "3 duplicate ACKs show packets are still flowing (mild congestion -> halve `cwnd`); only a timeout drops `cwnd` to 1.",
            },
            {
                "id": "cs_06",
                "kc": "cs.net.http2_quic",
                "q_zh": "HTTP/2 已实现多路复用，为什么 HTTP/3 还要放弃 TCP 改用基于 UDP 的 QUIC？",
                "q_en": "HTTP/2 already multiplexes streams—why did HTTP/3 move from TCP to UDP-based QUIC?",
                "a_zh": "HTTP/2 虽解决了应用层队头阻塞，但所有流共享一条 TCP 连接，**底层任一 TCP 丢包仍会阻塞全部流**；QUIC 在 UDP 上为每个流独立编号与重传，彻底消除传输层队头阻塞并支持 0-RTT/连接迁移。",
                "a_en": "HTTP/2 shares one TCP byte stream, so a single lost TCP packet stalls all streams (transport-layer HOL blocking). QUIC gives each stream independent recovery over UDP plus 0-RTT & connection migration.",
                "exp_zh": "手机从 Wi-Fi 切到 5G 时，QUIC 靠 Connection ID 无缝保活而不必重连 TCP+TLS。",
                "exp_en": "QUIC's Connection ID survives Wi-Fi-to-5G IP switches without tearing down the session.",
            },
        ],
    },
    {
        "pack_id": "humanities_critical_arg",
        "category": "humanities",
        "title_zh": "人文社科：批判性阅读与论证逻辑",
        "title_en": "Humanities: Critical Reading & Argument Logic",
        "summary_zh": "训练一手史料互证、混杂变量与因果辨析、钢人论证、充分必要条件、幸存者偏差与结构/能动性分析框架。",
        "summary_en": "Trains primary source corroboration, confounding vs causation, steelmanning, necessary/sufficient logic, survivorship bias, and structure vs agency.",
        "cards": [
            {
                "id": "hum_01",
                "kc": "hum.method.corroboration",
                "q_zh": "史料分析中，为何单凭一份生动详实的“一手亲历者回忆录”仍不足以直接定论？应如何交叉验证？",
                "q_en": "Why is a single vivid primary-source eyewitness memoir insufficient as conclusive historical proof, and how should it be corroborated?",
                "a_zh": "亲历者受立场、事后记忆重构与信息视野局限。需与**独立生成的非叙事档案**（如税册、港口账簿、法庭卷宗或对立阵营文献）交叉互证。",
                "a_en": "Memoirs suffer from hindsight bias, partial perspective, and self-interest. Cross-check against independent administrative records (tax rolls, court dockets, opposing accounts).",
                "exp_zh": "“一手”不等于“客观”，史料价值取决于生成语境与独立互证。",
                "exp_en": "Primary does not automatically mean objective—reliability depends on provenance and independent corroboration.",
            },
            {
                "id": "hum_02",
                "kc": "hum.logic.confounder",
                "q_zh": "用“混杂变量（Confounder）”解释为什么“冰淇淋销量与溺水人数高度正相关”不能推出吃冰淇淋导致溺水。",
                "q_en": "Use the concept of a confounding variable to explain why ice-cream sales correlating with drownings does not prove causation.",
                "a_zh": "第三变量**夏季高温**同时推高了冰淇淋消费和下水游泳人数。控制气温后，二者相关性消失。",
                "a_en": "A third variable (summer heat) drives both ice-cream consumption and swimming frequency; conditioning on temperature eliminates the correlation.",
                "exp_zh": "阅读社科论文或政策申论时，永远先问：是否存在未控制的混杂因素或反向因果？",
                "exp_en": "Always check observational arguments for omitted confounders or reverse causality.",
            },
            {
                "id": "hum_03",
                "kc": "hum.logic.steelman",
                "q_zh": "什么是“稻草人谬误（Strawman）”与“钢人论证（Steelman）”？为什么学术写作必须采用后者？",
                "q_en": "Contrast Strawman vs Steelman arguments, and explain why strong academic essays require Steelmanning.",
                "a_zh": "稻草人是歪曲并攻击对手最弱版本；**钢人论证**是先把反对立场重构为其**最强、最合理形态**再加以回应。只有击穿对手最强论点，己方结论才具说服力。",
                "a_en": "Strawmanning attacks a weakened caricature; Steelmanning reconstructs the strongest form of an opposing view before refuting it—making your own thesis far more durable.",
                "exp_zh": "考场议论文/法学案例分析中，主动写出反方最强理由并限定边界是拉分利器。",
                "exp_en": "Addressing the strongest counter-argument and scoping your claim elevates analytical essays.",
            },
            {
                "id": "hum_04",
                "kc": "hum.logic.nec_suff",
                "qtype": "single_choice",
                "q_zh": "与命题“若 $P$ 则 $Q$”（$P \\to Q$）在逻辑上恒等价的命题是哪一项？",
                "q_en": "Which proposition is logically equivalent to 'If $P$ then $Q$' ($P \\to Q$)?",
                "options_zh": {
                    "A": "逆命题 $Q \\to P$",
                    "B": "否命题 $\\neg P \\to \\neg Q$",
                    "C": "逆否命题 $\\neg Q \\to \\neg P$",
                    "D": "合取命题 $P \\land Q$",
                },
                "options_en": {
                    "A": "Converse ($Q \\to P$)",
                    "B": "Inverse ($\\neg P \\to \\neg Q$)",
                    "C": "Contrapositive ($\\neg Q \\to \\neg P$)",
                    "D": "Conjunction ($P \\land Q$)",
                },
                "answer_key": "C",
                "a_zh": "$P$ 是 $Q$ 的**充分条件**，$Q$ 是 $P$ 的**必要条件**。等价逆否命题为 $\\neg Q \\to \\neg P$（注意：否命题 $\\neg P\\to\\neg Q$ 与逆命题 $Q\\to P$ 均不等价！）。",
                "a_en": "$P$ is sufficient for $Q$; $Q$ is necessary for $P$. The logically equivalent contrapositive is $\\neg Q \\to \\neg P$ (neither inverse nor converse is equivalent).",
                "exp_zh": "$P$ 是 $Q$ 的充分条件、$Q$ 是 $P$ 的必要条件；只有逆否命题 $\\neg Q \\to \\neg P$ 与原命题等价，“只有 A 才 B”写作 $B \\to A$。",
                "exp_en": "Only the contrapositive $\\neg Q \\to \\neg P$ is logically equivalent to $P \\to Q$; inverse and converse are common exam traps.",
            },
            {
                "id": "hum_05",
                "kc": "hum.logic.survivorship",
                "qtype": "single_choice",
                "q_zh": "二战返航轰炸机机翼布满弹孔、发动机却几乎无弹孔。统计学家瓦尔德据“幸存者偏差”给出的正确建议是？",
                "q_en": "Returning WWII bombers had bullet holes on wings but almost none on engines. Applying survivorship bias, what did Abraham Wald advise?",
                "options_zh": {
                    "A": "重点加固弹孔最多的机翼部位",
                    "B": "加固返航机身上几乎没有弹孔的发动机部位",
                    "C": "在机身各处平均增加装甲",
                    "D": "减少发动机防护以减轻重量",
                },
                "options_en": {
                    "A": "Reinforce the heavily perforated wings",
                    "B": "Reinforce the undamaged engine areas on returning planes",
                    "C": "Add uniform armor everywhere",
                    "D": "Remove engine armor to save weight",
                },
                "answer_key": "B",
                "a_zh": "只观察通过筛选留存下来的样本而忽略沉默的失败样本。瓦尔德指出**应加固返航机身上没有弹孔的发动机部位**，因为击中那里的飞机根本没能飞回来。",
                "a_en": "Drawing conclusions only from surviving observations while ignoring invisible failures. Wald advised armoring undamaged engine areas on returning planes because hits there were fatal.",
                "exp_zh": "返航样本忽略了被击落沉默的失败分母：发动机中弹的轰炸机根本没能飞回基地，因此无弹孔区恰是致命弱点。",
                "exp_en": "Returning planes exclude the silent denominator of downed aircraft—engine hits were fatal, so undamaged spots on survivors needed armor.",
            },
            {
                "id": "hum_06",
                "kc": "hum.theory.structure_agency",
                "q_zh": "社科与历史分析中的“结构（Structure）”与“能动性（Agency）”框架如何避免单一决定论？",
                "q_en": "How does balancing Structure and Agency prevent monocausal determinism in social science and history?",
                "a_zh": "**结构**指制度、经济与地理等宏观约束，**能动性**指个体或群体的策略选择。优质分析阐明“结构如何划定可行集合，而行动者如何在约束缝隙中触发变迁”。",
                "a_en": "Structure captures macro institutional/economic constraints; agency captures actor choices. Rigorous analysis shows how structure bounds possibilities while actors drive change within constraints.",
                "exp_zh": "避免陷入“纯英雄史观”（只讲个人）或“纯宿命论”（忽视行动者博弈）。",
                "exp_en": "Avoids both 'great-man' reductionism and rigid structural fatalism.",
            },
        ],
    },
)


def _validate_manifest_url(raw_url: str) -> str:
    from deeptutor.utils.net_guard import validate_outbound_url

    return validate_outbound_url(
        raw_url,
        allowed_schemes=("https",),
        allow_private=False,
        resolve_dns=True,
        context="Remote pack manifest URL",
    )


def _count_installed_cards(db_path: Path, pack_id: str) -> int:
    if not db_path.exists():
        return 0
    origin_ref = f"{CURATED_ORIGIN_PREFIX}{pack_id}"
    try:
        with open_sqlite(db_path, timeout=10) as conn:
            has_tbl = conn.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='notebook_entries'"
            ).fetchone()
            if not has_tbl:
                return 0
            row = conn.execute(
                "SELECT COUNT(*) FROM notebook_entries WHERE origin_ref = ?",
                (origin_ref,),
            ).fetchone()
            return int(row[0] or 0) if row else 0
    except sqlite3.Error:
        return 0


def _merge_remote_packs(
    remote_manifest_url: str,
    *,
    transport: httpx.BaseTransport | None = None,
) -> list[dict[str, Any]]:
    if not (remote_manifest_url or "").strip():
        return []
    url = _validate_manifest_url(remote_manifest_url)
    try:
        with httpx.Client(timeout=8.0, follow_redirects=False, transport=transport) as client:
            resp = client.get(url)
        if resp.status_code != 200:
            return []
        data = resp.json()
        packs = data.get("packs") if isinstance(data, dict) else (data if isinstance(data, list) else [])
        valid: list[dict[str, Any]] = []
        for item in packs[:25]:
            if (
                isinstance(item, dict)
                and str(item.get("pack_id") or "").strip()
                and isinstance(item.get("cards"), list)
                and len(item["cards"]) > 0
            ):
                valid.append(item)
        return valid
    except Exception as exc:  # noqa: BLE001
        logger.debug("Remote curated pack manifest skipped: %s", exc)
        return []


def list_curated_packs(
    db_path: Path,
    *,
    language: str = "zh",
    remote_manifest_url: str = "",
    transport: httpx.BaseTransport | None = None,
) -> dict[str, Any]:
    """Return all built-in + optional remote curated packs with installation status."""
    zh = (language or "zh").lower().startswith("zh")
    all_specs: dict[str, dict[str, Any]] = {p["pack_id"]: p for p in CURATED_STARTER_PACKS}
    for remote in _merge_remote_packs(remote_manifest_url, transport=transport):
        pid = str(remote["pack_id"]).strip()
        if pid and pid not in all_specs:
            all_specs[pid] = remote

    packs_out: list[dict[str, Any]] = []
    for spec in all_specs.values():
        pid = str(spec["pack_id"])
        installed_count = _count_installed_cards(db_path, pid)
        packs_out.append(
            {
                "pack_id": pid,
                "category": str(spec.get("category") or "stem"),
                "title": str(spec.get("title_zh") if zh else spec.get("title_en") or spec.get("title") or pid),
                "summary": str(spec.get("summary_zh") if zh else spec.get("summary_en") or spec.get("summary") or ""),
                "card_count": len(spec.get("cards") or []),
                "installed": installed_count > 0,
                "installed_count": installed_count,
                "source": "builtin" if any(p["pack_id"] == pid for p in CURATED_STARTER_PACKS) else "remote",
            }
        )
    return {"packs": packs_out, "total": len(packs_out)}


async def install_curated_pack(
    db_path: Path,
    pack_id: str,
    *,
    language: str = "zh",
    remote_manifest_url: str = "",
    transport: httpx.BaseTransport | None = None,
) -> dict[str, Any]:
    """Install a curated starter pack idempotently into FSRS Practice queue."""
    from deeptutor.services.session.sqlite_store import SQLiteSessionStore
    from .storage import PracticeStore, initialize_practice

    pid = (pack_id or "").strip()
    spec_map: dict[str, dict[str, Any]] = {p["pack_id"]: p for p in CURATED_STARTER_PACKS}
    if pid not in spec_map and remote_manifest_url:
        for r in _merge_remote_packs(remote_manifest_url, transport=transport):
            spec_map[str(r["pack_id"]).strip()] = r
    spec = spec_map.get(pid)
    if spec is None:
        raise ValueError(f"Unknown curated pack: {pid!r}")

    zh = (language or "zh").lower().startswith("zh")
    pack_title = str(spec.get("title_zh") if zh else spec.get("title_en") or spec.get("title") or pid)
    origin_ref = f"{CURATED_ORIGIN_PREFIX}{pid}"

    items: list[dict[str, Any]] = []
    for idx, c in enumerate(spec.get("cards") or [], start=1):
        cid = str(c.get("id") or f"{pid}_{idx:02d}")
        q = str(c.get("q_zh") if zh else c.get("q_en") or c.get("question") or "").strip()
        qtype = str(c.get("qtype") or c.get("question_type") or "short_answer").strip() or "short_answer"
        raw_opts = (c.get("options_zh") if zh else c.get("options_en")) or c.get("options") or {}
        options = raw_opts if isinstance(raw_opts, dict) else {}
        if qtype == "single_choice" and options and str(c.get("answer_key") or "").strip():
            a = str(c["answer_key"]).strip().upper()
        else:
            qtype = "short_answer"
            options = {}
            a = str(c.get("a_zh") if zh else c.get("a_en") or c.get("answer") or "").strip()
        exp = str(c.get("exp_zh") if zh else c.get("exp_en") or c.get("explanation") or a).strip()
        if not q or not a:
            continue
        items.append(
            {
                "origin_type": "external_import",
                "origin_ref": origin_ref,
                "question_id": f"curated_{cid}",
                "question": q,
                "question_type": qtype,
                "options": options,
                "correct_answer": a,
                "explanation": exp,
                "is_correct": False,
                "result": "incorrect",
                "source": "import",
                "material_title": pack_title,
                "section_title": pack_title,
                "knowledge_point_id": str(c.get("kc") or f"curated.{pid}.{idx}"),
            }
        )

    session_store = SQLiteSessionStore(db_path)
    await session_store.upsert_notebook_entries(None, items)

    # Seed practice_review_state rows so cards are immediately available in Today's Practice queue
    now_ts = time.time()
    pstore = PracticeStore(db_path)
    with pstore.connect() as conn:
        initialize_practice(conn)
        rows = conn.execute(
            "SELECT id FROM notebook_entries WHERE origin_ref = ?",
            (origin_ref,),
        ).fetchall()
        for row in rows:
            eid = int(row["id"])
            exists = conn.execute(
                "SELECT 1 FROM practice_review_state WHERE entry_id = ?",
                (eid,),
            ).fetchone()
            if exists is None:
                conn.execute(
                    """
                    INSERT INTO practice_review_state (
                        entry_id, is_mistake, first_wrong_at, due_at, interval_days,
                        ease, card_state, streak, lapses, review_count, version, suspended
                    ) VALUES (?, 1, ?, ?, 1.0, 2.5, 'new', 0, 0, 0, 1, 0)
                    """,
                    (eid, now_ts, now_ts),
                )
        conn.commit()

    try:
        from .background_scheduler import notify_practice_mutated

        notify_practice_mutated(db_path)
    except Exception as exc:  # noqa: BLE001
        logger.debug("curated_packs:L721 fallback skipped: %s", exc)

    return {
        "ok": True,
        "pack_id": pid,
        "title": pack_title,
        "installed_count": _count_installed_cards(db_path, pid),
        "practice_href": "/learning/practice",
    }


def remove_curated_pack(db_path: Path, pack_id: str) -> dict[str, Any]:
    """Remove only cards belonging to ``pack_id`` without touching any real user entries."""
    pid = (pack_id or "").strip()
    if not pid:
        raise ValueError("pack_id is required")
    origin_ref = f"{CURATED_ORIGIN_PREFIX}{pid}"
    removed = 0
    if db_path.exists():
        with open_sqlite(db_path, timeout=10) as conn:
            has_ne = conn.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='notebook_entries'"
            ).fetchone()
            if has_ne:
                ids = [
                    int(r[0])
                    for r in conn.execute(
                        "SELECT id FROM notebook_entries WHERE origin_ref = ?",
                        (origin_ref,),
                    ).fetchall()
                ]
                if ids:
                    selected = (json.dumps(ids),)
                    tables = {
                        row[0]
                        for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")
                    }
                    if "practice_review_events" in tables:
                        conn.execute(
                            "DELETE FROM practice_review_events WHERE entry_id IN (SELECT value FROM json_each(?))",
                            selected,
                        )
                    if "practice_review_state" in tables:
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
                    conn.execute(
                        "DELETE FROM notebook_entries WHERE id IN (SELECT value FROM json_each(?))",
                        selected,
                    )
                    conn.commit()
                    removed = len(ids)
    return {"ok": True, "pack_id": pid, "removed_count": removed}


__all__ = [
    "CURATED_ORIGIN_PREFIX",
    "CURATED_STARTER_PACKS",
    "list_curated_packs",
    "install_curated_pack",
    "remove_curated_pack",
]
