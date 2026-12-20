"""Pure-stdlib English localization for Kit v2 HTML templates and ``lucern.geom.v1`` scenes.

Invariants:
- Pure stdlib only (``collections.abc``, ``copy``, ``re``, ``typing``).
- ``localize_kit_html`` translates ONLY visible HTML/SVG text nodes, ``aria-label``/``title``
  attributes, and safe JS UI string literals (never geometry attrs, CSS vars, IDs, ``data-*``,
  JS identifiers, or bridge nonce logic).
- ``localize_geom_scene`` strictly obeys ``geom_schema.py`` allowlists (zero unallowlisted keys).
"""

from __future__ import annotations

from collections.abc import Mapping
import copy
import re
from typing import Any, Final

_CJK_RE: Final[re.Pattern[str]] = re.compile(r"[\u4e00-\u9fff]")
_TAG_RE: Final[re.Pattern[str]] = re.compile(
    r"""<!--[\s\S]*?-->|<![A-Za-z][^>]*>|<(/?)([A-Za-z][A-Za-z0-9:-]*)((?:\s+[^<>\"']*(?:\"[^\"]*\"|'[^']*'))*\s*)(/?)>"""
)
_ATTR_RE: Final[re.Pattern[str]] = re.compile(
    r"""\b(aria-label|title)\s*=\s*(?:"([^"]*)"|'([^']*)')""",
    re.IGNORECASE,
)
_PUNCT_MAP: Final[dict[int, str]] = str.maketrans({
    "，": ", ", "。": ".", "；": "; ", "：": ": ", "、": ", ",
    "（": " (", "）": ")", "「": '"', "」": '"', "『": '"', "』": '"',
    "【": "[", "】": "]", "《": "<", "》": ">", "！": "!", "？": "?",
    "·": " · ", "—": "-", "−": "-", "×": " x ",
})
_EXACT_ZH_EN: Final[dict[str, str]] = {
    "在有限离散分布里，期望对应重心，方差描述质量围绕重心的分散程度；有限方差是使用切比雪夫上界的前提。切换到柯西分布，看看对称中心为什么也可能不是期望。": "For a finite distribution, the mean is the balance point and the variance measures spread around it. Chebyshev needs a finite variance. Try the Cauchy law to see why symmetry alone is insufficient.",
    "尾部概率": "Tail probability",
    "方差与变换": "Variance transform",
    "柯西分布：对称中心并不保证期望存在": "Cauchy law: symmetry does not imply a finite mean",
    "中位数 =": "Median =",
    "尺度 =": "Scale =",
    "阴影区间 μ ±": "Band: μ ±",
    "σ，σ 表示尺度": "σ (scale)",
    "两侧尾部的绝对一阶矩发散，不能使用切比雪夫上界": "No finite first absolute moment. Chebyshev does not apply.",
    "期望不存在": "No mean",
    "方差不存在": "No variance",
    "区间外概率": "Tail probability",
    "正态分布与切比雪夫上界 P(|X-μ|≥kσ) ≤ 1/k²": "Normal tails and Chebyshev: P(|X−μ|≥kσ) ≤ 1/k²",
    "曲线来自正态分布，上界只需要有限的正方差": "Normal curve. The bound holds for any finite positive variance.",
    "左柱为方差和，右柱为和的方差": "Sum of variances vs. variance of sum",
    "X 关于 0 对称，知道 X 就能确定 Y": "X is symmetric about zero. X determines Y.",
    "两变量等方差，相关系数 ρ =": "Equal variances, correlation ρ =",
    "方差等于二阶原点矩减去期望的平方": "Variance is the second moment minus the squared mean.",
    "二阶原点矩": "Second moment",
    "；有限方差是使用切比雪夫上界的前提。切换到柯西分布，看看对称中心为什么也可能不是期望。": ". Chebyshev requires finite variance. Try the Cauchy law to see how a symmetric distribution can lack a mean.",
    "取均值为零的正态变量": "Take a centered normal variable",
    "，令": "and set",
    "。这时 Cov(": ". Then Cov(",
    "&epsilon;&ndash;&delta; 量词顺序是": "&epsilon;&ndash;&delta; quantifier order is", "&gt; 1 且": "&gt; 1 and", "&gt; 1 完全合法。": "&gt; 1 is completely valid.",
    "&gt; 1 积分有上界收敛，": "&gt; 1 integral is bounded above and converges,", "&gt;1 递增、0&lt;": "&gt;1 increasing, 0&lt;", "&le; 1 发散。": "&le; 1 diverges.",
    "&lt; &infin;，无论原分布如何偏斜或离散，样本均值": "&lt; &infin;, regardless of population skewness or discreteness, the sample mean",
    "&lt; 1 上均匀分布，即使联合密度为常数 2，因支集不是矩形，": "&lt; 1 is uniform; even with constant joint density 2, since the support is non-rectangular,", "&lt;1 递减。": "&lt;1 decreasing.",
    "&minus;1) 含效应与误差，仅当 MS": "&minus;1) includes effect and error; only when MS", "&minus;1）均具相合性，而单点估计": "&minus;1) are consistent, whereas single-point estimator",
    "&plusmn; &epsilon; 由挑战者先锁定，控制半径 &delta; 必须使去心带内图像全部落入该水平带。": "&plusmn; &epsilon; is chosen first by the challenger; radius &delta; must keep the punctured-band graph inside this band.",
    "&rarr; 0 时割线极限即为导数切线。": "&rarr; 0, the secant limit becomes the tangent line.", "&rarr; 拉伸 &Sigma; &rarr; 旋转": "&rarr; stretch &Sigma; &rarr; rotate",
    "') 平面呈现螺旋收敛至原点或过阻尼单调趋零轨线。": "') plane spirals into the origin or decays monotonically when overdamped.", "(0,1) 具有更厚的尾部。": "(0,1) has heavier tails.", "(>1合法!)": "(>1 valid!)", "(x) 与 |R_": "(x) and |R",
    "(不可行)": "(infeasible)", "(交叉项半值):": "(half cross-term):", "(反定向)": "(reversed orientation)", "(域内收敛)": "(converges inside)", "(域外发散)": "(diverges outside)", "(左界外)": "(left of domain)", "(放缩圆)": "(scaled circle)",
    "(旋转圆)": "(rotated circle)", "(未单位化误算": "(unnormalized error", "(正向)": "(positive)", "(穿过区域!)": "(crosses region!)", "(自重叠! 柱壳重复计体)": "(self-overlap! double-counted shell)",
    "(过曲线外点可作多条)": "(multiple from exterior point)", ") &ge; 0（不能丢等号）。": ") &ge; 0 (do not drop equality).", ") &gt; 0 保持右手定向；det(": ") &gt; 0 preserves orientation; det(",
    ") &lt; 0 发生镜像翻转；|det(": ") &lt; 0 flips orientation; |det(", ") = 0 必有解。": ") = 0 always has a solution.", ") = 0 时平面坍缩降秩为直线。": ") = 0 collapses the plane into a line.",
    ") = 0 解唯一；行满秩（": ") = 0 gives a unique solution; full row rank (", ") = 0，但两变量存在完全确定的非线性函数关系！": ") = 0, yet the two variables follow a deterministic nonlinear relation!",
    ") = 1.5 缩放高度，总积分面积严格守恒。": ") = 1.5 scales height, conserving total integral area.", ") 与": ") and", ") 与速率无关。": ") is independent of speed.", ") 中可能出现 2": ") may exhibit 2", ") 值无关。": ") value.",
    ") 内绝对收敛，但左右端点必须逐一单独代入判敛。": ") converges absolutely, while both endpoints must be tested individually.", ") 切分单位正方形：罕见病中健康人群体基数极其庞大。": ") splits the unit square: healthy base dominates in rare diseases.",
    ") 后，须向左平移 &phi;/&omega;（而非 &phi;）才得 sin(&omega;": ") first, then shift left by &phi;/&omega; (not &phi;) to get sin(&omega;", ") 唯一；“过点": ") is unique; \"through-point",
    ") 在平面每点指定一根斜率短棍，": ") assigns a slope tick at each point,", ") 处使左右力矩和严格为零；柯西分布因尾积分发散而不存在期望。": ") balances left and right moments to zero; Cauchy has no mean due to divergent tails.", ") 方差为": ") has variance",
    ") 时提供向上支持力，": ") provides upward normal support,", ") 时提供向下拉力。": ") provides downward tension.", ") 时的水平特例，中值点处切线水平": ") horizontal special case; tangent is horizontal at &xi;",
    ") 是单位长度的概率密度而非概率，故": ") is probability density per unit length, not probability, so", ") 是否变号（如": ") changes sign (e.g.,", ") 是有向面积缩放倍率": ") is the signed area scaling factor",
    ") 是线性变换下的有向面积/体积缩放倍数": ") is the signed area/volume scale factor under linear maps", ") 求逆原位取逆；副对角阵求逆因左乘右乘错位，必须互换": ") inverts in place; anti-diagonal inversion swaps blocks due to product order",
    ") 的不可行解，而 MLE 始终落在可行域边界 max(": ") is infeasible, whereas MLE always sits on the boundary max(",
    ") 的麦克劳林级数受奇点限制仅在 (&minus;1, 1] 收敛，超出右墙": ") Maclaurin series is limited by its singularity to (&minus;1, 1]; past the right wall", ") 直接当成患病概率": ") directly with disease probability", ") 相比": ") compared to",
    ") 知仅改板距": ") shows changing spacing d alone", ") 离散柱图": ") discrete bars", ") 纠偏 MLE ((": ") bias-corrected MLE ((",
    ") 缩窄 &sigma; &lt; 0.39 或指数 E(&lambda;) 取 &lambda; &gt; 1 时，峰值": ") narrows with &sigma; &lt; 0.39 or Exp(&lambda;) with &lambda; &gt; 1, peak",
    ") 被改到高位圆点，但空心去心邻域内函数值仍趋于": ") is moved to a higher dot, yet the punctured neighborhood still approaches", ") 驱动，斜率比变为": ") drives the slope ratio to", ")=0 必须检验左右两侧": ")=0 requires checking both left and right",
    ")| &lt; 0.05 列线性相关坍缩。": ")| &lt; 0.05 indicates near-collinear rank collapse.", ")（设": ") (given", ")）时，极大值落在边界": ")) achieves its maximum on the boundary", ")，且 &Delta;": "), and &Delta;",
    ")，且满足正交性": "), satisfying orthogonality", ")，先核对物块加速位移是否超出带长": "), first check whether acceleration distance exceeds belt length", ")，其中": "), where", ")，周期": "), period",
    ")，如 2 阶阵放缩 2 倍面积变为 4 倍！": "), e.g., scaling a 2x2 matrix by 2 scales area by 4!", ")，定义式": "), defined as", ")，满足正规方程": "), satisfying the normal equations", ")，路端电压": "), terminal voltage", ")，轻杆": "), rigid rod",
    ")，远优于 2": "), far outperforming 2", ")：乘除可用 1 阶等价，": "): products/quotients allow 1st-order equivalence,", "+&phi;)，平移量为 -&phi;。": "+&phi;), shift is -&phi;.",
    "+&phi;/&omega;))，平移量必除以 &omega;。": "+&phi;/&omega;)), shift must divide by &omega;.", "+R=+1 (开)": "+R=+1 (open)", "+q (低电势 Ep 更低)": "+q (lower Ep at low V)", "+q (正)": "+q (pos)", "+极板": "+plate",
    "-1) 种。": "-1) outcomes.", "-R=-1 (闭)": "-R=-1 (closed)", "-q (低电势 Ep 更高)": "-q (higher Ep at low V)", "-q (负)": "-q (neg)", "-q (越低电势 Ep 越高)": "-q (higher Ep at lower V)", "-极板": "-plate",
    "/1.5 并按 &phi;'(": "/1.5 and scaled by &phi;'(", "/2) 拥有": "/2) has", "0 &lt; a &lt; 1: 两正根 1 &lt; 1/a": "0 &lt; a &lt; 1: two positive roots 1 &lt; 1/a", "0 (分两域!)": "0 (two branches!)",
    "0 < a < 1: 两根 1 < 1/a": "0 < a < 1: two roots 1 < 1/a", "0<a<1: 减区间 (1,": "0<a<1: decreasing on (1,", "1 (直角)": "1 (orthogonal)", "13x9 斜率方向场、等倾线与初值特解轨线": "13x9 slope field, isoclines & IVP solution curves",
    "1D直线": "1D line", "2D 有向面积": "2D signed area", "2D平面": "2D plane", "2X̄<max(Xi) MoM不可行!": "2X̄<max(Xi) MoM infeasible!", "2e_l(错!)": "2eₗ (wrong!)",
    "2×2 分块矩阵结构映射与副对角换位求逆可视化": "2x2 block matrix mapping & anti-diagonal swap inverse", "2阶 det(2A)=4det(A)": "2x2 det(2A)=4det(A)", "3D 体积倍率": "3D volume scale", "3D 立方体 det(kA)=k³": "3D cube det(kA)=k³",
    "3D/高维张成": "3D/high-dim span", "3×3 按行余子式展开": "3x3 cofactor expansion by row", "3阶 det(2A)=8det(A)!": "3x3 det(2A)=8det(A)!", "4×直角三角形 2ab": "4 right triangles = 2ab", "50 组覆盖命中率 =": "50-CI coverage =",
    "50 组覆盖命中率 = 47/50 (94%)": "50-CI coverage = 47/50 (94%)", "500 组经验标准差 = 0.31": "500-trial empirical SD = 0.31", ": 展开第": ": expand term", ": 捕得 x³/6 → 1/6 ✓": ": captures x³/6 → 1/6 ✓",
    ": 相消漏主部 → 假0!": ": cancellation loses leading term → false 0!", "= &minus;1 呈交错调和收敛（实心闭端），": "= &minus;1 gives alternating harmonic convergence (closed dot),",
    "= +1 退化为调和级数发散（空心开端）。": "= +1 reduces to divergent harmonic series (open dot).", "= 0 与": "= 0 and", "= 0 极小邻域贴合，阶数": "= 0 tight neighborhood fit; order",
    "= 1 为正项级数敛散分水岭：": "= 1 is the p-series convergence threshold:", "= 1 后多项式发散。": "= 1, polynomial diverges.", "= 1 处改变穿入/穿出边界，形成经典的三角形卷积密度。": "= 1 switches entry/exit bounds, forming the triangular convolution PDF.",
    "= 1 时样本均值直方图直接复刻母体分布本身的偏态、双峰或离散形态。": "= 1 replicates the raw population skewness, bimodality, or discreteness.", "= 2 两条平衡解渐近线。": "= 2 equilibrium asymptotes.",
    "= 2&pi;/&omega;，左侧单位圆半径与右侧振幅": "= 2&pi;/&omega;; left unit circle radius matches right amplitude", "=0 仅代表无线性相关。": "=0 only means zero linear correlation.", "=0 达最大。": "=0 reaches maximum.",
    "=0）两体共速，动能损失 &Delta;": "=0) equal final velocity, max KE loss &Delta;", "=0），轻撞重必反弹。": "=0), light hits heavy and rebounds.", "=200&Omega;）导致系统误差。": "=200&Omega;) causes systematic error.",
    "> 1 (合法!)": "> 1 (valid!)", "A 乘 B=[[0,1],[1,0]] 对调两列": "A times B=[[0,1],[1,0]] swaps columns", "AA* = A*A = |A|E 恒等式": "AA* = A*A = |A|I identity", "AC - B^2 判别式": "AC - B² Discriminant", "A右": "AR",
    "A左": "AL", "B (× 垂直入)": "B (into page)", "B(×) 感应电流逆时针": "B(in) CCW induced current", "CI 50组覆盖": "50-CI Coverage", "Col(A) 3D 张成子空间": "Col(A) 3D Span", "D盒半径 R": "Dee radius R",
    "E(X) 与分位面积守恒": "E(X) & Quantile Area", "F (F⊥N 最小)": "F (min when F⊥N)", "F (α=0° 最小)": "F (min at α=0°)", "FP (假阳)": "FP (False Pos)", "F_安(阻)": "Fmag(drag)",
    "Gilbert Strang 四大基本子空间对称图": "Gilbert Strang's Four Fundamental Subspaces", "Gram-Schmidt 正交化": "Gram-Schmidt",
    "Gram-Schmidt 正交化直角锁定与最小二乘残差向量 e⊥Col(A)": "Gram-Schmidt orthogonality & least-squares residual e⊥Col(A)", "H₀等均值": "H₀ equal means", "I = E/(R_外+r) · 大内偏大 小外偏小": "I = E/(Rext+r) · inner high, outer low",
    "I = E/(R_外+r) · 理想无偏": "I = E/(Rext+r) · ideal unbiased", "IQR 稳定性随样本分布收窄": "IQR stability narrows with sample size", "IQR 跨度=": "IQR span=", "Jordan 缺陷": "Jordan defective", "Logistic 增长": "Logistic growth",
    "Logistic 模型": "Logistic", "MSE = Var + Bias² 靶心与偏差权衡": "MSE = Var + Bias² bullseye tradeoff", "N (方向固定)": "N (fixed dir)", "N=0(离面!)": "N=0 (lift-off!)", "OLS 残差与正规方程": "OLS Residuals & Normal Eq.",
    "P(D̄) 非患病基数": "P(D̄) healthy base", "R = 60 | 圆心角 θ = 90° | t/T = 0.25": "R = 60 | Central angle θ = 90° | t/T = 0.25", "R = 70 | 圆心角 θ = 90° | t/T = 0.25": "R = 70 | Central angle θ = 90° | t/T = 0.25",
    "R = 75 | 圆心角 θ = 90° | t/T = 0.25": "R = 75 | Central angle θ = 90° | t/T = 0.25", "R = 80 | 圆心角 θ = 90° | t/T = 0.25": "R = 80 | Central angle θ = 90° | t/T = 0.25", "R=r 磁聚焦正交射出!": "R=r magnetic focusing exit!",
    "R^3 基底变换与过渡矩阵 [beta] = [alpha] P": "R³ Basis Change & Transition Matrix [beta] = [alpha] P", "SST=SSR+SSE 分解": "SST=SSR+SSE", "SVD 分解": "SVD",
    "Strang 四大基本子空间正交补与投影图": "Strang Four Subspaces Orthogonal Complements & Projections", "Strang 四空间": "Strang 4 Subspaces", "TP (真阳)": "TP (True Pos)", "T_n(x) 与 |R_n|": "Tₙ(x) & |Rₙ|",
    "Tab A 50 组清晰间距置信区间与覆盖率仪表；Tab B 双高斯密度曲线分色标 α、β 与功效 1-β": "Tab A: 50 CIs & coverage gauge; Tab B: dual-Gaussian α, β & power 1-β",
    "Tab A 中真值 &mu; = 0 竖线固定，50 条水平区间各自随机跳动，其中落空红线即为未覆盖样本。": "In Tab A, true &mu; = 0 is fixed while 50 random intervals fluctuate; red bars miss &mu;.",
    "Tab B 中临界线右移减小一类错误 &alpha;（拒真）时，左侧二类错误 &beta;（纳伪）同步增大。": "In Tab B, shifting the critical line right lowers Type I error &alpha; while increasing Type II error &beta;.",
    "U(0,θ) 边界似然峰值 max(Xi)": "U(0,θ) boundary likelihood peak max(Xi)", "U(0,θ): 边界 max(Xi) vs 2X̄": "U(0,θ): boundary max(Xi) vs 2X̄", "V(<E), r测=": "V(<E), rmeas=", "V(=E), r测=": "V(=E), rmeas=",
    "X-型区域沿竖直方向穿入下边界、穿出上边界；一旦上下边界公式切换则必须分域为": "Type-X regions integrate vertically from lower to upper curve; split when bounds switch at", "X-型竖条": "Type-X strip",
    "X̄_n 随 n 趋于正态 (1/√n)": "X̄ₙ approaches Normal (1/√n)", "Y-型横条": "Type-Y strip", "[A|E] 仅用初等行变换!": "[A|I] row ops only!", "[A|E]→[E|A⁻¹] 行求逆": "[A|I]→[I|A⁻¹] Row Inverse",
    "[A|b] 求解 (禁列变换)": "[A|b] Solve (row ops only)", "] 与求逆 [": "] and inverse [", "] 只做行变换化至 [": "] via row operations only to [", "] 只能做": "] allows only", "]，左半区一旦出现全零行即说明": "], a zero row on the left means",
    "a <= 0: 仅一正根 x=1": "a <= 0: single positive root x=1", "a = 1: 重根不变号无极值": "a = 1: repeated root, no extremum", "a > 1: 两根反转 1/a < 1": "a > 1: roots swap 1/a < 1",
    "a<=0: (0,1) 递增, (1,+oo) 递减": "a<=0: inc (0,1), dec (1,+oo)", "a=1: (x-1)²/x >=0 全域增且无极值": "a=1: (x-1)²/x >=0 increasing, no extremum", "a>1: 减区间 (": "a>1: decreasing (", "b 的第一分量": "1st component of b",
    "cos&theta; 判静/动摩擦。": "cos&theta; separates static vs kinetic friction.", "cos&theta; 的": "cos&theta; of", "cos&theta;，对比": "cos&theta;, comparing", "det = +1.00 (面积不变)": "det = +1.00 (area-preserving)",
    "dσ = r dr dθ (别漏 r!)": "dA = r dr dθ (keep r!)", "e=1 弹性碰撞 · e=0 损失最大": "e=1 elastic · e=0 max KE loss", "f 与 v 夹角": "Angle(f, v)",
    "f(0)=-3 < 0 且 f(1)=-1 < 0，同号不保证区间内有零点！": "f(0)=-3 < 0 and f(1)=-1 < 0: same sign gives no root guarantee!", "f(x) 与切线 T₁": "f(x) & tangent T₁", "f(x)=(x-1.5)³ 驻点不变号": "f(x)=(x-1.5)³ stationary no sign flip",
    "f滑=": "fkin=", "f静=": "fstat=", "kg·m/s | Q损 =": "kg·m/s | Qloss =", "k阶原点矩 A_k 与中心矩 B_k 对比": "k-th raw moment Aₖ vs central moment Bₖ", "m (向上)": "m (upward)", "m (向下)": "m (downward)",
    "m/s 时杆力反向": "m/s rod force reverses", "n=8 等分细分": "n=8 subdivisions", "n×n 抽样结果矩阵": "n x n sample outcome matrix", "p > 1: 积分有上界收敛": "p > 1: bounded integral converges", "p ≤ 1: 调和类级数发散": "p ≤ 1: p-series diverges",
    "p-级数积分判别": "p-Series & Integral Test", "p总 =": "ptot =", "p总 = 24.0": "ptot = 24.0", "p总 = 24.0 kg·m/s | 动能损失 Q损 = 0.0 J": "ptot = 24.0 kg·m/s | KE loss Q = 0.0 J", "q₁ (单位化)": "q₁ (unit)",
    "q₂ (单位化)": "q₂ (unit)", "r (极坐标)": "r (polar)", "r (极坐标必乘)": "r (polar Jacobian)", "s (匀速)": "s (uniform)", "s | x_块 =": "s | xblock =", "s-t 斜率 = v": "s-t slope = v", "sin&theta; 与": "sin&theta; and",
    "sin&theta; 与 &mu;": "sin&theta; and &mu;", "t_共 =": "tsync =", "t_共 = 3.00 s | x_块 = 9.00 m": "tsync = 3.00 s | xblock = 9.00 m", "v 与 Av 夹角": "Angle(v, Av)", "v 与 B 夹角": "Angle(v, B)",
    "v-t 面积 = 位移 s": "v-t area = displacement s", "v_共 = v₀ / 2": "vsync = v₀ / 2", "x 轴上方钴蓝(+), 下方朱砂(-)": "Above x-axis blue (+), below red (-)", "x-sin x 需保留 x³/6": "x-sin x needs x³/6 term",
    "x/2 中点 (tanθ=2tanα)": "x/2 midpoint (tanθ=2tanα)", "x=0.70 收敛": "x=0.70 converges", "x=10 时 aˣ": "at x=10, aˣ",
    "x=1⁻ 左极限为 2，但右段起点 f(1)=1 < 2，整条函数在 R 上不单调递增！": "Left limit at x=1 is 2, but right start f(1)=1 < 2, so f is not monotone!", "x=6 时 aˣ": "at x=6, aˣ", "x=8 时 aˣ": "at x=8, aˣ", "xOy 面投影圆半径": "xOy projection radius",
    "y=aˣ 与 y=logₐ(x) 对称": "y=aˣ & y=logₐ(x) symmetry", "z 分量 (hz=0 即共面)": "z component (hz=0 => coplanar)", "| &lt; &delta; 表明极限与": "| &lt; &delta; shows the limit ignores", "| 压缩后平移=": "| scaled shift=",
    "| 圆心角 θ=": "| central angle θ=", "| 尾部 α=": "| tail α=", "| 试探=": "| trial=", "|a×b| 面积": "Area |a×b|", "|，即最速下降方向。": "|, the steepest-descent direction.", "|，反复乘": "|, repeatedly multiplying by",
    "|；沿等高线切向（&phi; = 90&deg;）变化率为 0。": "|; along the contour tangent (&phi; = 90&deg;), rate of change is 0.", "· 离散度可控": "· controlled spread", "· 蓝区 β=": "· blue β=", "Ω < 真值 (电压表分流)": "Ω < true (voltmeter shunt)",
    "Ω > 真值 (电流表分压)": "Ω > true (ammeter drop)", "α/β 与功效": "α/β & Power", "α₂ (斜向量)": "α₂ (skew vector)", "λ=2 (二重,仅1根轴)": "λ=2 (repeated, 1 axis)", "λ=±i (无实特征轴)": "λ=±i (no real axis)",
    "λ₁=2, λ₂=1 (斜交)": "λ₁=2, λ₂=1 (oblique)", "λ₁=3, λ₂=1 (正交)": "λ₁=3, λ₂=1 (orthogonal)", "μ 固定, 随机波动的是区间 [L, U]": "μ fixed; interval [L, U] varies", "ρ=0 无线性相关但 Y=X² 相依": "ρ=0 uncorrelated yet Y=X² dependent",
    "ρ=0二次": "ρ=0 Quadratic", "σ 尾部面积对比": "σ Tail Area", "σ 带宽": "σ Bandwidth", "“在点": "\"At-point", "ℝ³ 张成基底": "ℝ³ spanning basis", "→ 上限": "→ upper", "⚠ 拉力致离面!": "⚠ Lift-off from pull!",
    "⚠ 未单位化虚高 2 倍!": "⚠ Unnormalized 2x overestimate!", "⚠ 柱壳自重叠 (并集真值)": "⚠ Shell self-overlap (true union)", "⚠ 离面 (N=0)": "⚠ Lift-off (N=0)", "⚠ 离面腾空 (N=0)": "⚠ Airborne lift-off (N=0)",
    "⚠ 离面警告: F sinα > mg cosθ (N=0)": "⚠ Lift-off: F sinα > mg cosθ (N=0)", "⚠ 自重叠多计 +": "⚠ Self-overlap excess +", "✓ 对齐特征方向!": "✓ Aligned with eigenvector!", "、厚 d": ", thickness d", "、高": ", height",
    "一元线性回归 OLS 与单因素方差分析实验室": "Simple Linear Regression (OLS) & One-Way ANOVA Lab", "一恒一方向定: F⊥N 最小": "Constant + fixed dir: min at F⊥N", "一类错误 &alpha;:": "Type I error &alpha;:", "一类错误 α =": "Type I error α =",
    "一类错误 α = 0.01": "Type I error α = 0.01", "一类错误 α = 0.05": "Type I error α = 0.05", "一维碰撞动量矢量与动能损失仪": "1D Collision Momentum & Kinetic Energy Loss Lab",
    "一维碰撞动量矢量条与动能损失堆叠图": "1D collision momentum bars & kinetic energy loss chart", "一维碰撞气垫导轨滑块与动量能量柱图": "1D air-track collision gliders & momentum-energy bars", "一般 AB ≠ BA (非交换)": "General AB ≠ BA (non-commutative)",
    "一般不等于": "generally does not equal", "一般合同 x = Cy": "Congruence x = Cy", "一般合同 x=Cy": "Congruence x=Cy", "一般合同变换": "Congruence", "一般斜特征轴": "Oblique eigen-axes", "一般斜轴": "Oblique Axes",
    "一阶切线仅在": "1st-order tangent fits only near", "一阶微分方程": "1st-Order ODE", "一阶线性": "1st-Order Linear", "一阶线性方程": "1st-order linear ODE",
    "七大常见概率分布曲线、密度峰值与分位数尾部图": "Seven probability distributions, density peaks & tail quantiles", "七大概率分布族 PMF/PDF 与临界分位数图": "Seven Probability Distributions: PMF/PDF & Quantiles",
    "七大概率分布族 PMF/PDF 与分位数探索器": "Seven Probability Distributions & Quantile Explorer", "三向量线性相关（共面 det=0）vs 线性无关（张成 R^3）": "Linear Dependence (Coplanar det=0) vs Independence (Span R³)",
    "三平面相交几何与线性方程组相容性 r(A)=r(A|b)": "Three-Plane Intersection & System Consistency r(A)=r(A|b)", "三维列向量线性组合 b = c1*a1 + c2*a2 与张成子空间": "3D Linear Combination b = c₁a₁ + c₂a₂ & Span",
    "三维安培力 F = BIL 左手定则正交矢量组": "3D Magnetic Force F = BIL & Left-Hand Orthogonal Triad", "三维空间旋转变换的一维不变旋转轴与二维不变平面": "3D Rotation: Invariant 1D Axis & 2D Plane",
    "三维线圈磁通量 Phi = B*S*cos(theta) 与有效投影面积": "3D Coil Magnetic Flux Φ = B·S·cos θ & Projected Area", "三角函数波形与相位平移仪": "Trigonometric Wave & Phase-Shift Lab", "三角形 0&lt;x&lt;y&lt;1": "Triangle 0&lt;x&lt;y&lt;1",
    "三角形 0<x<y<1 (非独立)": "Triangle 0<x<y<1 (dependent)", "三角形 0≤y≤x≤1": "Triangle 0≤y≤x≤1", "三角形域": "Triangle Domain", "三重积分先一后二（投影法）与先二后一（截面法）": "Triple Integral: Projection (1+2) vs Cross-Section (2+1)", "上一步": "Prev",
    "上一步消元": "Prev Step", "上下双联同步对齐垂直游标，f'(x)>0 淡绿 / f'(x)<0 淡红区间带与切线斜率三角": "Synced dual axes with f'(x)>0 green / f'(x)&lt;0 red bands and tangent slope triangle",
    "上下双联坐标直击 F(x) 斜率与 f(t) 累积面积微元 ΔA ≈ f(x)Δx 的等价性": "Dual-panel view linking F'(x) slope to accumulated area element ΔA ≈ f(x)Δx", "上侧 α 分位": "Upper α quantile", "上侧分位线": "Upper quantile",
    "上区母体分布密度填充，下区实时抽样直方图与理论高斯包络及 σ/√n 水平卡尺": "Top: population density; bottom: live sample-mean histogram with Normal envelope & σ/√n",
    "上区气垫导轨双滑块碰前碰后矢量速度箭，下区带符号动量矢量条与动能损失 ΔEk 条": "Top: air-track pre/post velocities; bottom: signed momentum vectors & KE loss ΔEk",
    "上图显示原函数曲线与垂直平移族，下图显示积分累积面积与微元增量薄条": "Top: antiderivative family F(x)+C; bottom: cumulative integral area & Δx strip",
    "上无实特征线（共轭复特征值 &plusmn;i），幂迭代只会不停旋转不收敛。": "has no real eigen-lines (complex &plusmn;i); power iteration rotates without converging.", "上滑 (f=μN)": "Sliding up (f=μN)", "上界=": "upper=",
    "上的绳子段数": "supporting rope segments", "上部演示部分和序列收敛或发散趋势，下部数轴标示幂级数收敛区间与左右端点开闭性": "Top: partial sums SN convergence; bottom: power series interval & endpoint behavior",
    "上部直道标尺显示小车频闪残影，下部并列 s-t 与 v-t 图像实时同步斜率与面积": "Top: stroboscopic track snapshots; bottom: synchronized s-t slope & v-t area plots", "上限": "Upper bound", "下一步": "Next", "下一步消元": "Next Step",
    "下滑 (f=μN)": "Sliding down (f=μN)", "下限": "Lower bound", "不变；负电荷电势能": "stays constant; negative charge Ep", "不可错写成 &pi;(": "never confuse with &pi;(", "不存在": "Does not exist", "不存在 (厚尾)": "Undefined (heavy tail)",
    "不定双曲线 (Δ₂<0)": "Indefinite hyperbola (Δ₂<0)", "不拒绝 H₀ (等均值)": "Fail to reject H₀ (equal means)", "不放回 n(n-1) =": "Without repl. n(n-1) =", "不足 (漏x³/6)": "Insufficient (misses x³/6)", "与": "and",
    "与上四分位": "and upper quartile", "与曲线相切；当": "is tangent to the curve; when", "与最速上升偏差 =": "Angle from steepest ascent =", "与理想拉力": "vs ideal force", "与电势变化反向。": "is opposite to potential change.",
    "与负特征值个数": "and negative eigenvalue count", "且": "and", "且标准误以": "and standard error scales as", "两向量正交时内积为零": "Orthogonal vectors have zero dot product", "两独立 U(0,1) 之和": "Sum of two ind. U(0,1)",
    "两类曲面积分联系：球面外侧单位法向量通量转化": "Surface Integrals: Outward Unit Normal Flux on a Sphere", "两线性方程组公共解空间（子空间交集）": "Common Solution Space of Two Linear Systems (Intersection)", "两车此刻相遇!": "Both cars meet now!",
    "严格同步投影。": "projected in strict sync.", "严格垂直于列空间。": "is strictly orthogonal to Col(A).", "中位数与四分位数必须先排序；不放回抽样分母为": "Median and quartiles require sorting first; without replacement uses denominator",
    "中值切斜率 f'(ξ) =": "MVT slope f'(ξ) =", "中值切斜率 f'(ξ) = 0.00": "MVT slope f'(ξ) = 0.00", "中值点 ξ =": "MVT point ξ =", "中值点 ξ = 0.00": "MVT point ξ = 0.00", "中减掉沿": "by subtracting projection along", "中心": "Center",
    "中心压力密度": "Center pressure", "中心极限定理与样本均值抽样分布收敛图": "Central Limit Theorem & Sampling Distribution Convergence", "中心极限定理与样本均值抽样模拟器": "Central Limit Theorem & Sample-Mean Simulator",
    "中心极限定理母体与样本均值直方图模拟": "CLT population density & sample-mean histogram simulation", "中心极限定理（CLT）：只要母体方差 &sigma;": "Central Limit Theorem (CLT): whenever population variance &sigma;", "中点": "midpoint",
    "中空正方形 (b−a)²": "Inner square (b-a)²", "中空正方形面积退化为 0": "Inner square shrinks to 0", "中间小正方形边长 |b−a|，故 c² = 4·(ab/2) + (b−a)² = a² + b²": "Inner square side is |b-a|, so c² = 4(ab/2) + (b-a)² = a² + b²",
    "中间波: y=sin(x+φ)": "Mid wave: y=sin(x+φ)", "中间波: y=sin(ωx)": "Mid wave: y=sin(ωx)", "中，在": ", on", "串联": "Series", "串联双杆焦耳热分配 Qₐ:Q_b = Rₐ:R_b": "Series rods Joule heat split Qa:Qb = Ra:Rb",
    "临界分位数": "Critical quantile", "临界分位数 =": "Critical quantile =", "临界分位数 = 1.645": "Critical quantile = 1.645", "临界判据 √(gR)": "Critical √(gR)", "临界判据: 未穿透右边界": "Boundary check: stays inside",
    "临界对比: √(gR) = 4.47 m/s": "Threshold: √(gR) = 4.47 m/s", "临界速度 √(gR) =": "Critical speed √(gR) =", "为半径的辅助圆。": "as its radius.", "为水平直线。": "is a horizontal line.", "为过原点倾斜直线，": "is a slanted line through origin,",
    "主元列: x₁, x₃ | 自由列: x₂": "Pivot cols: x₁, x₃ | Free col: x₂", "主元列: 第1,3列 | 自由列: 第2列": "Pivot cols: 1, 3 | Free col: 2", "主元已为 1": "Pivots scaled to 1", "主曲率系数 k": "Curvature coeff k", "主视": "Front",
    "乘以相对路程 &Delta;": "times relative slip &Delta;", "乘法次序与维度相容": "multiplication order & block compatibility",
    "二元函数驻点判别：AC - B^2 > 0 (极值) vs < 0 (鞍点)": "2D Stationary Point Test: AC - B² > 0 (Extremum) vs < 0 (Saddle)", "二分收缩 [1.2, 1.6]": "Bisection [1.2, 1.6]",
    "二次型 x^T A x 曲面与正交旋转主轴化简": "Quadratic Form xᵀ A x Surface & Principal Axes", "二次型主轴正交化与惯性指数分类": "Quadratic Forms: Principal Axes & Inertia Classification",
    "二次型主轴正交化与惯性指数分类器": "Quadratic Form Principal Axes & Inertia Classifier", "二次型等值曲线、主轴正交旋转与惯性指数图": "Quadratic form contours, orthogonal principal axes & inertia bar",
    "二次曲面家族（椭圆抛物面与双曲抛物面马鞍面）": "Quadric Surfaces: Elliptic Paraboloid & Hyperbolic Saddle", "二类错误 β =": "Type II error β =", "二类错误 β = 0.01": "Type II error β = 0.01",
    "二维联合支集切片与边缘/卷积密度图": "2D Joint Support Slices & Marginal/Convolution Density", "二维联合支集切片与边缘/卷积密度联动画板": "2D Joint Support Slices & Marginal/Convolution Lab", "二重积分定限口诀：": "Double integral bounds rule:",
    "二重积分换序穿入穿出与极坐标雅可比微元图": "Double integral limits, order swap & polar Jacobian element", "二重积分曲顶柱体代数体积与比较估值": "Double Integral Volume Under Surface & Comparison",
    "二重积分穿线定限与极坐标雅可比因子": "Double Integrals: Slice Bounds & Polar Jacobian", "二重积分穿线定限与极坐标雅可比微元仪": "Double Integral Slice Bounds & Polar Jacobian Lab", "二阶矩分解": "2nd Moment", "二阶矩拆解": "2nd-Moment Split",
    "二阶阻尼相图": "2nd-Order Damped Phase", "二阶阻尼系统相图在 (": "2nd-order damped phase portrait in (", "互为反函数且关于": "are inverses symmetric about",
    "交互演示期望力矩平衡、Var=E(X²)-[E(X)]²、柯西期望不收敛、切比雪夫不等式、零相关非独立与高阶矩": "Interactive torque-balance E(X), Var=E(X²)-[E(X)]², Cauchy divergence, Chebyshev bound, zero-corr dependence & moments", "交叉项 b": "Cross term b",
    "交点即相遇时刻。": "Intersection marks meeting time.", "交线高度 z = 0.35*r0^2": "Intersection z = 0.35r₀²", "交错余项 |R_N| ≤ |a_(N+1)|": "Alt. remainder |RN| ≤ |a(N+1)|", "交错级数余项": "Alternating Test",
    "仅作铅垂平移，同横坐标处的切线完全平行。": "shifts vertically only; tangents at matching x remain parallel.", "仅占右半平面": "occupies only the right half-plane", "介电常数 &epsilon;": "Dielectric constant &epsilon;",
    "仍不独立。": "still are not independent.", "从": "from", "令勾 a 与股 b 相等": "Set legs a = b",
    "以直角三角形 △ABE 与外大正方形 ABCD 为起点，绕中心 O 旋转拼出 4 个全等直角三角形（总面积 2ab）": "Rotate right triangle ABE around center O inside outer square ABCD to form 4 congruent triangles (area 2ab)",
    "以连线箭头高亮副对角分块阵求逆换位法则与 AA*=|A|E 伴随恒等式": "Highlights anti-diagonal block-swap inversion & adjugate identity AA*=|A|I",
    "以频闪残影小车同步驱动 s-t 斜率与 v-t 面积，消除运动图像混读误区": "Strobe car syncs s-t slope & v-t area to clarify kinematics graphs", "任何机械都": "Every real machine has", "任意": "any", "任意两条原函数曲线": "Any two antiderivative curves",
    "任意偏离 OLS 斜率/截距的试探直线（虚线）必使残差平方和 SSE 严格增大，且非线性预设提示须检查残差图而非盲信高": "Any deviation from OLS slope/intercept strictly increases SSE; nonlinear presets warn to inspect residuals instead of trusting high",
    "任意方阵恒成立 (含不可逆)": "Holds for all square A (even singular)", "仿射偏移高度 z": "Affine shift z", "伏安内接": "Ammeter Inner", "伏安内接 R_测=": "Inner Rmeas=", "伏安外接": "Voltmeter Outer", "伏安外接 R_测=": "Outer Rmeas=",
    "伏安法内外接与测E,r表阻开关": "Inner/outer meter & E,r wiring switch", "伏安法测电阻：大电阻用内接（": "Ammeter-voltmeter method: large R uses inner (", "会把结果凭空放大 2 倍！": "inflates the result by 2x!",
    "会改变特征值大小，但绝对不改变正特征值个数": "rescales eigenvalues without changing the positive inertia count", "会算出假 0，展开到 3 阶才捕得主部 1/6。": "yields a false 0; order >= 3 is needed to capture the leading 1/6.",
    "会自动滤除次要分量而向主特征向量对齐。": "filters minor modes and aligns with the dominant eigenvector.", "传送带与板块模型v-t双折线划痕面积": "Conveyor belt & block v-t relative slip area",
    "传送带与板块相对运动 v-t 划痕仪": "Conveyor Belt & Block Slip v-t Lab", "传送带与板块相对运动 v-t 划痕面积仪": "Conveyor Belt & Block Slip v-t Area Lab", "传送带速": "Belt speed", "伯努利": "Bernoulli", "伯努利 B(1,0.3)": "Bernoulli B(1,0.3)",
    "伴随矩阵 AA*=|A|E": "Adjugate AA*=|A|I", "伴随阵恒等式": "Adjugate Identity", "似然曲线 ℓ(θ)": "Log-likelihood ℓ(θ)", "位移 s =": "Disp. s =", "位移 s = 0.0 m": "Disp. s = 0.0 m", "位置。": "position.",
    "低轨近地点火加速": "Perigee burn to raise orbit", "体积微元因子 rho^2*sin(phi)": "Jacobian ρ² sin φ", "体积缩放 |det| =": "Vol scale |det| =", "体积缩放 |det| = 2.00": "Vol scale |det| = 2.00", "使残差": "making residual",
    "使残差向量": "making the residual vector", "保长变换 ||T(x)||": "Isometry ||T(x)||", "俯视": "Top", "倍。": "x.", "倍数": "factor", "倾角 &theta;:": "Incline &theta;:", "假阳 FP = P(D̄)·P(+|D̄)": "FP = P(D̄)·P(+|D̄)",
    "假阳 P(+|D̄):": "FPR P(+|D̄):", "偏向角 = 圆心角 θ =": "Deflection = central angle θ =", "偏向角 = 圆心角 θ = 90°": "Deflection = central angle θ = 90°", "偏大。": "overestimated.",
    "偏大），小电阻用外接（偏小）。": "high), small R uses outer (low).", "偏导 fx(x0,y0)": "Partial fx(x0,y0)", "偏导 fy(x0,y0)": "Partial fy(x0,y0)",
    "偏导数几何切线斜率与全微分切平面线性近似": "Partial Derivative Tangent Slopes & Tangent Plane Approximation", "偏度 γ₁=": "Skew γ₁=", "偏心圆": "Offset Circle", "偏心圆 2a·cosθ": "Offset circle 2a·cosθ",
    "偏心圆 θ∈[-π/2,π/2]": "Offset circle θ∈[-π/2,π/2]", "偏斜": "Skewed", "偏离角 theta": "Deflection theta", "充足 (留主部)": "Sufficient (captures leading)",
    "先任意给定 &epsilon; &gt; 0，再找依赖于 &epsilon; 的 &delta;(&epsilon;)": "Given any &epsilon; &gt; 0 first, find &delta;(&epsilon;) depending on &epsilon;",
    "先定水平误差带 L±ε 再寻竖直去心带 0&lt;|x-1|&lt;δ，展示挖洞点 f(1) 对极限无影响": "Lock L±ε first, then find punctured 0&lt;|x-1|&lt;δ; hole value f(1) leaves limit unchanged", "先验 P(D) =": "Prior P(D) =",
    "先验 P(D) = 1.0%": "Prior P(D) = 1.0%", "先验 P(D) = 10.0%": "Prior P(D) = 10.0%", "先验 P(D) = 15.0%": "Prior P(D) = 15.0%", "先验 P(D) = 20.0%": "Prior P(D) = 20.0%", "先验 P(D) = 25.0%": "Prior P(D) = 25.0%",
    "先验 P(D) = 33.3%": "Prior P(D) = 33.3%", "先验 P(D) = 5.0%": "Prior P(D) = 5.0%", "先验 P(D):": "Prior P(D):", "光源": "Source",
    "光滑二次型等高线族、旋转正交主轴与 (λ1, λ2) 惯性指数双色标尺": "Quadratic contours, rotated principal axes & (λ1, λ2) inertia bar", "入射角 &alpha;:": "Entry angle &alpha;:", "全概率": "Total Prob", "全概率 P(+) =": "Total P(+) =",
    "全概率 P(+) = 12.30%": "Total P(+) = 12.30%", "全概率 P(+) = 20.60%": "Total P(+) = 20.60%", "全概率 P(+) = 26.00%": "Total P(+) = 26.00%", "全概率 P(+) = 32.50%": "Total P(+) = 32.50%",
    "全概率 P(+) = 33.63%": "Total P(+) = 33.63%", "全概率 P(+) = 5.94%": "Total P(+) = 5.94%", "全概率 P(+) = 8.55%": "Total P(+) = 8.55%", "全焦耳热 Q = 0.5·m·v₀²": "Total Joule heat Q = 0.5·m·v₀²",
    "全部主元列 (满秩可逆)": "All pivot cols (full rank)", "公共解方向模长": "Common dir norm", "公垂距 |MN|": "Common perp |MN|", "共": "Total", "共线取等 (theta=0)": "Collinear eq (theta=0)", "共线坍缩降秩 (det≈0)": "Collinear collapse (det≈0)",
    "共速 / 滑出时间": "Sync / exit time", "共速 v_共 = v₀ / 2 (等质量)": "vsync = v₀ / 2 (equal mass)", "共速后摩擦力突变为零": "Friction drops to 0 at sync", "共速拐点 t=": "Sync kink t=",
    "关键动作: 副对角左右换位求逆": "Key move: swap anti-diag blocks & invert", "典型微元伪 3D 透视": "3D element perspective", "内": "inner", "内接: 电流表分压致 R_测 偏大": "Inner: ammeter drop overestimates Rmeas",
    "内积 &lt;β₁, β₂&gt; = 0.000": "Dot &lt;β₁, β₂&gt; = 0.000", "内积 <β₁, β₂> = 0.000": "Dot <β₁, β₂> = 0.000", "内积 [a,b]": "Dot [a,b]", "冲出误差带 ✗": "Outside ε-band ✗", "准、": "exact,", "准对角求逆": "Block-Diag Inverse",
    "准对角阵 diag(": "Block-diag matrix diag(", "准对角阵原位直接取逆": "Block-diag inverts in place", "减去投影后 &lt;β₁,β₂&gt; = 0": "After projection &lt;β₁,β₂&gt; = 0", "减去投影后 <β₁,β₂> = 0": "After projection <β₁,β₂> = 0",
    "减小单调损失，在完全非弹性": "decreases monotonically; at perfectly inelastic", "减速终距 x_max = mv₀R/(B²L²)": "Stopping dist xₘₐₓ = mv₀R/(B²L²)", "几何定向": "Orientation",
    "几何验证平抛速度反向延长线交水平位移中点、轻绳脱轨与轻杆支撑及变轨点火": "Projectile midpoint rule, string slack vs rod support & orbital transfer", "出现概率最大": "maximizes the likelihood",
    "函数极限 epsilon-delta 去心邻域交互图": "Epsilon-Delta Limit & Punctured Neighborhood Lab", "函数极限 ε-δ 去心邻域与偏差判定": "Function limit ε-δ punctured band & tolerance check",
    "函数极限 ε-δ 去心邻域与误差带模拟器": "Function Limit ε-δ Punctured-Neighborhood Simulator", "函数类型:": "Function:", "刀n": "Cut n", "分位尾部:": "Tail:", "分割数": "Subdivisions", "分割数 n =": "Subdivisions n =",
    "分割数 n = 12": "Subdivisions n = 12", "分割数 n = 16": "Subdivisions n = 16", "分割数 n = 8": "Subdivisions n = 8", "分块乘法": "Block Mult",
    "分块乘法要求左阵纵分块列数严格等于右阵横分块行数。": "Block multiplication requires left column blocks to match right row blocks.", "分块左行 × 右列维度相容": "Left row x right col block compatibility",
    "分块矩阵乘法、准对角/副对角求逆与伴随矩阵": "Block Matrix Multiplication, Block Inversion & Adjugate", "分块矩阵乘法、准对角求逆、副对角换位与伴随矩阵图解": "Block Matrix Multiplication, Block/Anti-Diagonal Inversion & Adjugate",
    "分块矩阵运算与普通标量类似但严守": "Block matrix algebra mirrors scalar ops while obeying", "分布族:": "Distribution:", "分支:": "Branch:",
    "分步呈现减去投影分量后内积归零的直角锁定，以及最小二乘残差 e ⊥ Col(A)": "Stepwise projection subtraction locking orthogonality & OLS residual e ⊥ Col(A)", "分步显示投影减法与单位化": "Stepwise projection subtraction & normalization",
    "分步高亮块映射关系": "Stepwise block-mapping highlight", "分段函数在 R 上整体单调的衔接点高低检验": "Piecewise Function Global Monotonicity Junction Check", "分界分支: 0 &lt; a &lt; 1": "Case: 0 &lt; a &lt; 1",
    "切勿将边缘积分限机械写成 (&minus;&infin;, +&infin;) 而忘记支集约束，导致算出的边缘密度大于 1 或不归一。": "Do not integrate marginals over (&minus;&infin;, +&infin;) ignoring support bounds, or the result will fail normalization.",
    "切换 50 组频率学派覆盖模拟与 α/β 两类错误跷跷板，体会样本量 n 的双降威力": "Toggle 50-CI coverage simulation vs α/β error seesaw and sample-size effect", "切换串并联": "Toggle series/parallel",
    "切换串并联与伏安内外接/测 E,r 表阻开关，定量观察系统误差": "Switch series/parallel & meter placement to inspect systematic bias",
    "切换二项/泊松/指数/正态/卡方/t/F 分布，实时计算期望方差、f_max&gt;1 与 α 分位线": "Switch Binom/Pois/Exp/Norm/χ²/t/F, inspect mean/var, fmax&gt;1 & α quantiles", "切换动态平衡三力封闭三角形": "Toggle dynamic force-triangle view",
    "切换区域与 X型/Y型/极坐标扫描次序，实时定位穿入穿出上下限": "Switch domain and Type-X/Y/polar integration order & entry/exit bounds", "切换单边/双边/圆形边界与放缩圆/旋转圆，攻克几何定圆心与 2 倍弦切角": "Switch single/parallel/circular B-field & scaled/rotated circles",
    "切换导数探究模式": "Switch derivative exploration mode", "切换平抛圆周与卫星变轨模型": "Switch projectile, circular motion & orbit model", "切换平移伸缩顺序": "Switch shift-vs-scale transform order",
    "切换恒 Q / 恒 U 实时联动 C, Q, U, E 四量柱图及正负试探电荷电势能变化": "Switch const-Q / const-U to link C, Q, U, E bars & test-charge Ep", "切换承担物重的有效绳段数 n": "Switch supporting rope segments n",
    "切换接电源或断开电源": "Switch battery connected vs disconnected", "切换放回与不放回总结果数，理解中位数排序与方差稳定性": "Toggle with/without replacement, sorted median & variance stability", "切换放回抽样": "Toggle with-replacement sampling",
    "切换放缩圆与旋转圆": "Switch scaled vs rotated circle", "切换未单位化向量误区": "Toggle unnormalized vector trap", "切换电容器与静电场模式": "Switch capacitor vs field mode", "切换电磁感应单双杆模型": "Switch single vs double-rod induction mode",
    "切换置信区间覆盖率与假设检验功效视图": "Switch CI coverage vs hypothesis-test power", "切换试探电荷正负": "Toggle test charge sign", "切比雪夫上界 1/": "Chebyshev bound 1/", "切比雪夫不等式 P(|X-μ|≥kσ) ≤ 1/k²": "Chebyshev P(|X-μ|≥kσ) ≤ 1/k²",
    "切比雪夫尾界": "Chebyshev Bound", "切点": "Tangent pt", "切点 x0": "Tangent x0", "切点 x₀": "Point x₀", "切点 y0": "Tangent y0", "切片坐标": "Slice coord", "切片坐标 x = 0.50": "Slice x = 0.50", "切片坐标:": "Slice:",
    "切线”斜率为": "tangent\" slope is", "切线”须设切点反解方程，常有多条。": "tangent\" solves for unknown tangency point, often yielding multiple lines.", "切线导数 x₀": "Tangent x₀", "切线斜率 y'(x₀) = 0.00": "Tangent slope y'(x₀) = 0.00",
    "切线方向与斜率场严格重合": "Tangents match the slope field everywhere", "切线条数": "Tangents", "划痕 Δs =": "Slip Δs =", "划痕 Δs = 9.00 m | Q = 18.0 J (m=1kg)": "Slip Δs = 9.00 m | Q = 18.0 J (m=1kg)",
    "划痕 Δs = |x带 - x块|": "Slip Δs = |xbelt - xblk|", "列数": "Cols", "列满秩（": "full column rank (", "则整体缩放": "scales overall by", "初值": "Initial", "初值点 (x₀, y₀) = (0.0, 0.50)": "Initial (x₀, y₀) = (0.0, 0.50)",
    "初值点 = (": "Initial = (", "初始 [A|E]": "Initial [A|I]", "初始 [A|b]": "Initial [A|b]", "初始边际价值": "Init marginal value", "初相 &phi;:": "Phase &phi;:", "初等变换:": "Row Op:", "初等变换: r₂ - 2r₁": "Row op: r₂ - 2r₁",
    "初等行变换": "row operations", "初速": "Init", "初速/顶速": "Init/Top", "初速减速": "Coast Down", "初速率 v0": "Init speed v0", "判定:": "Verdict:", "判定: 冲出误差带 ✗": "Verdict: Outside ε-band ✗", "判定: 收敛": "Verdict: Converges",
    "判定: 落入误差带 ✓": "Verdict: Inside ε-band ✓", "判断共速拐点": "Find sync kink", "刹车停稳: s_max =": "Braking stop: sₘₐₓ =", "前": "first",
    "前向消元将矩阵化为行阶梯形（REF），每个非零行首个非零元为主元，主元个数即秩": "Forward elimination gives REF; leading nonzeros are pivots, and pivot count equals rank", "剪切": "Shear", "剪切 r₂+k·r₁ 保持 det 恒定": "Shear r₂+k·r₁ preserves det",
    "剪切保体积": "Shear Volume", "剪切变换使顶边沿平行虚线滑移，底与高均未改变，因此 det 保持不变。": "Shearing slides the top edge along a parallel line, leaving base, height, and det invariant.", "副对角换位求逆": "Anti-Diag Swap Inv",
    "副对角求逆必交叉换位!": "Anti-diagonal inverse swaps blocks!", "副对角求逆必换位!": "Anti-diag inverse swaps!", "割线 Δf/Δg =": "Secant Δf/Δg =", "割线平行平移": "Parallel secant shift", "割线斜率": "Secant slope",
    "割线斜率 k_割 =": "Secant slope ksec =", "割线斜率 k_割 = 0.00": "Secant slope ksec = 0.00", "割线逼近切线：瞬时变化率 f'(x₀) 极限直观": "Secant Approaching Tangent: Instantaneous Rate f'(x₀)", "功效 1-β =": "Power 1-β =",
    "加减一旦抵消首项必须展到非零主部": "If leading terms cancel, expand to the next nonzero order", "动": "kinetic", "动作: A⁻¹ 与 B⁻¹ 交叉换位": "Move: swap A⁻¹ and B⁻¹", "动作: 主对角子块原位取逆": "Move: invert diagonal blocks in place",
    "动作: 伴随矩阵正交消元": "Move: adjugate cofactor cancellation", "动作: 子块按矩阵乘法展开": "Move: expand block row-by-column", "动态平衡三力封闭三角形": "Dynamic Equilibrium Force Triangle", "动态平衡三力封闭三角形：": "Dynamic equilibrium force triangle:",
    "动态渲染 y=aˣ 与 y=logₐ(x) 关于 y=x 镜像及 (0,1)/(1,0) 定点与渐近线": "Live mirror symmetry of y=aˣ & y=logₐ(x) across y=x with (0,1)/(1,0) & asymptotes", "动摩擦因数 &mu;:": "Friction &mu;:", "动滑轮": "Pulley", "动滑轮重": "Pulley wt",
    "动点": "Point", "动能 Ek =": "KE Ek =", "动能Ek": "KE Ek", "动量定理: BLq = m·v₀ (q=": "Impulse: BLq = m·v₀ (q=", "势能 Ep =": "PE Ep =", "势能Ep": "PE Ep", "勾 a": "Leg a", "匀加速 a=": "Const accel a=", "匀加速运动": "Uniform Accel",
    "匀加速运动频闪间距逐段拉开，": "Uniform acceleration shows growing strobe spacing;", "匀速直线运动": "Uniform Motion", "匀速直线运动频闪间距均匀，": "Uniform motion has equal strobe spacing;",
    "区分在点切线与过点切线": "Compare tangent AT a point vs THROUGH a point", "区间 [1, 2]": "Interval [1, 2]", "区间与检验对偶: 1-α": "CI-Test duality: 1-α", "区间内 x₀": "Point x₀",
    "升高显著拓宽逼近区间并压低残差带。": "widens the fit interval and shrinks the remainder band.", "半径 R": "Radius R", "半轴 a": "Semi-axis a", "半轴 b": "Semi-axis b", "协方差与相关": "Covariance & Corr",
    "协方差散点与组合方差 Var(X+Y)": "Covariance scatter & sum variance Var(X+Y)", "单位化校验: |e_l| = 1": "Unit check: |eₗ| = 1", "单位径向场通量 4*pi*R^2": "Radial flux 4πR²",
    "单位正方形面积切分与右侧放大阳性面积条，直击真阳 TP 与假阳 FP 面积差距": "Unit-square area split & zoomed positive bar contrasting TP vs FP", "单位球面瑞利商极值与 Hessian 主曲率曲面分类": "Rayleigh Quotient on Unit Sphere & Hessian Curvature",
    "单双杆动力学-电路-能量联动": "Single/Double-Rod Dynamics, Circuit & Energy", "单因素 ANOVA": "One-Way ANOVA", "单因素 ANOVA 与右尾 F 检验": "One-way ANOVA & right-tail F-test", "单因素 ANOVA 中组间均方 MS": "In one-way ANOVA, between-group MS",
    "单圈螺旋线弧长": "1-turn arc length", "单步追踪初等矩阵左乘、主元列/自由列识别与 [A|E]→[E|A⁻¹] 行求逆": "Stepwise elementary matrices, pivot/free columns & [A|I]→[I|A⁻¹]", "单调性": "Monotonicity",
    "单调性: 0 < a < 1 严格递减": "Monotone: strictly decreasing (0 < a < 1)", "单调性: a &gt; 1 严格递增": "Monotone: strictly increasing (a &gt; 1)", "单调性: a > 1 严格递增": "Monotone: strictly increasing (a > 1)", "单边直线": "Half-Plane",
    "卫星从低轨变高轨须在近/远地点点火加速（机械能增大），但高轨稳态线速度更小。": "Raising an orbit requires a burn (higher total energy) yet yields lower orbital speed.", "卫星变轨": "Orbital Transfer",
    "即便假阳性率只有 5%，乘以 99% 的健康基数后 FP 面积仍常常盖过 TP 面积！": "Even a 5% false-positive rate over a 99% healthy base makes FP exceed TP!", "即相对位移划痕 &Delta;": "equals the relative slip distance &Delta;",
    "卷积分段三角波 f_Z(z)": "Piecewise triangular convolution fZ(z)", "卷积参数 z =": "Conv param z =", "卷积扫描 x+y = z": "Conv scan x+y = z", "压缩两曲线宽度 &sigma;/&radic;": "narrows both curves by &sigma;/&radic;",
    "厚尾 1/(1+x²) 期望不存在": "Heavy tail 1/(1+x²): E(X) diverges", "原假设 H₀: μ=0": "Null H₀: μ=0", "原函数 F(x) 斜率与定积分累积面积 f(t) 双联坐标图": "Dual-axis antiderivative slope F'(x) & cumulative integral area f(t)",
    "原函数与导函数双联坐标系": "Dual f(x) & f'(x) Coordinate Planes", "原函数切线斜率": "Antiderivative slope", "原函数族 +C": "Antiderivative +C", "原函数族 F(x)+C 平行": "Parallel family F(x)+C",
    "原函数族上下联动与微积分基本定理面积增量图": "Antiderivative family & FTC area-increment diagram", "原函数族与微积分基本定理交互仪": "Antiderivative Family & Fundamental Theorem of Calculus Lab", "原始图形": "Base", "原点到平面距离": "Origin-plane dist",
    "原点峰值": "Origin peak", "原点矩与中心矩": "Raw & Central Moments", "去心半径 &delta;:": "Radius &delta;:", "去心带 0&lt;|x-1|&lt;δ": "Punctured 0&lt;|x-1|&lt;δ", "去心带 δ": "Punctured δ", "去心带内最大偏差 =": "Max deviation in δ =",
    "去心带内最大偏差 = 0.12": "Max deviation in δ = 0.12", "去心带内最大偏差 = 0.16": "Max deviation in δ = 0.16", "去心带内最大偏差 = 0.20": "Max deviation in δ = 0.20", "去心带内最大偏差 = 0.24": "Max deviation in δ = 0.24", "参数": "Param",
    "参数 1:": "Param 1:", "参数 2:": "Param 2:", "参数 k": "Param k", "双侧 [": "Two-sided [", "双侧临界 [": "Two-sided crit [", "双侧临界 ±": "Two-sided crit ±", "双偏小；电流表接电源内侧使": "both biased low; inner ammeter biases",
    "双尾": "Two-Tailed", "双峰": "Bimodal", "双峰对称分布": "Symmetric bimodal", "双折线": "v-t kink", "双曲马鞍面": "Hyperbolic Saddle", "双杆耦合": "Coupled Rods", "双杆间距": "Rod spacing",
    "双联坐标系同步呈现含参四分支、重根无极值与过点切线斜率": "Dual plots showing 4 parameter regimes, repeated roots & external tangents", "双车追及相遇": "Chase & Meet", "双边平行": "Parallel Strip",
    "反方向（&phi; = 180&deg;）取最小方向导数 &minus;|&nabla;": "opposite (&phi; = 180&deg;) gives minimum &minus;|&nabla;", "发散 ✗": "Diverges ✗", "变换类型": "Transform", "变换视图:": "View:",
    "变轨: 低轨→高轨必点火加速 (机械能增)": "Orbit raise: burn increases E", "叠加相消误差放大对比": "Subtraction cancellation test", "叠画理论 N(μ,σ²/n)": "Overlay N(μ,σ²/n)", "叠画理论正态分布曲线": "Overlay theoretical Normal curve",
    "只要 |&lambda;": "Whenever |&lambda;", "可分离与一阶线性方程中通解随初值": "In separable & 1st-order linear ODEs, curves vary smoothly with initial", "可分离变量": "Separable", "可去间断": "Removable", "可去间断点处": "At removable hole",
    "可双降两类错误。": "reduces both error types simultaneously.", "可唯一分解为": "uniquely decomposes into", "可逆条件: |A|≠0 且 |B|≠0": "Invertible iff |A|≠0 & |B|≠0", "可选": "optional", "右偏分布": "Right-skewed",
    "右偏指数 E(1)": "Right-skew Exp(1)", "右尾 α": "Right tail α", "右段截距 k": "Right intercept k", "右端": "right", "右端 x=+1 调和发散": "x=+1 harmonic diverges", "右端点": "Right b", "右端点 b": "Right b",
    "合速度方向反向延长过 x/2 =": "Back-extended v hits x/2 =", "同侧射出 (θ = 2×弦切角 =": "Same-side exit (θ = 2×chord-tan =", "同号区间反例 [0, 1]": "Same-sign [0, 1]", "同底": "same base",
    "同步展示上方滑块划痕长度与下方 v-t 图像共速拐点及相对位移三角形面积": "Syncs top block slip length with bottom v-t sync kink & slip-triangle area",
    "后积先定限，限内画穿线，先交为下限，后交为上限": "Set outer bounds first, draw scan ray inside: first hit = lower, second = upper", "后验 P(D|+) =": "Posterior P(D|+) =", "后验 P(D|+) = 16.7%": "Posterior P(D|+) = 16.7%",
    "后验 P(D|+) = 55.6%": "Posterior P(D|+) = 55.6%", "后验 P(D|+) = 65.4%": "Posterior P(D|+) = 65.4%", "后验 P(D|+) = 67.0%": "Posterior P(D|+) = 67.0%", "后验 P(D|+) = 69.2%": "Posterior P(D|+) = 69.2%",
    "后验 P(D|+) = 78.0%": "Posterior P(D|+) = 78.0%", "后验 P(D|+) = 98.0%": "Posterior P(D|+) = 98.0%", "向量夹角": "Vector angle", "向量夹角 &theta;:": "Angle &theta;:",
    "向量积 a×b 右手定则与平行四边形面积": "Cross Product a×b Right-Hand Rule & Area", "向量缺失": "Vector missing", "含参分界": "Param Regimes", "含容光滑导轨充电电流": "Capacitor-rail charging current",
    "含容匀加速 a = F/(m+CB²L²)": "Cap rail a = F/(m+CB²L²)", "含容导轨": "Capacitor Rail", "吸收全部平行分量，余项": "absorbs all parallel component; residual", "呈开口向上抛物线，": "opens upward as a parabola,", "周期": "Period",
    "周期 T = π | 实际平移 = -0.52": "Period T = π | Actual shift = -0.52", "周期 T=": "Period T=", "命中": "Hits", "命中 47/50 (94%)": "Hits 47/50 (94%)", "和分布卷积": "Sum Convolution", "唯一解": "unique",
    "四模式切换平抛推论、轻绳脱轨 vs 轻杆支持力及卫星变轨点火": "4-mode projectile, string vs rod vertical circle & orbital burn", "四模式切换恒力单杆、减速单杆、含容导轨与双杆耦合，打通 v-t 与热量电荷": "4-mode constant-force, coasting, capacitor-rail & double-rod induction",
    "四面体体积 (1/6)|[abc]|": "Tetra vol (1/6)|[abc]|", "回代并把主元化为 1 得唯一行最简形（RREF）：主元列为单位向量，其余列对应自由变量。": "Back-substitution & scaling pivots to 1 yields unique RREF: pivot cols are unit vectors.",
    "回旋加速器 D 形盒与粒子最大动能 Ekm = q^2 B^2 R^2 / 2m": "Cyclotron Dees & Max Kinetic Energy Ekm = q²B²R² / 2m", "回旋半径 R = mv sin(theta)/(qB)": "Cyclotron R = mv sin(theta)/(qB)", "围成面积": "enclosed area",
    "固定 x=": "Fixed x=", "固定 y=": "Fixed y=", "图像与时间轴围成的面积精确等于位移": "area under v-t equals displacement", "图像关系: v-t 面积 = s": "Graph: v-t area = s", "图像切线斜率对应瞬时速度": "tangent slope gives instantaneous velocity",
    "圆形磁场": "Circular Field", "圆形边界 θ = 2 arctan(r/R)": "Circular boundary θ = 2 arctan(r/R)", "圆心 O'": "Center O'", "圆心(-1,-1)": "Center(-1,-1)", "圆盘垫圈": "Disk / Washer",
    "圆锥容器抽水做功与变力做功微元 dW": "Conical Tank Pumping Work & Force Element dW", "圈数": "Turns", "在 13×9 方向场中积分求解特解轨线，直觉理解平衡解、渐近线与二阶阻尼相图": "Integrate IVP curves in a 13x9 slope field; explore equilibria & damped phase",
    "在三角形域 0 &lt;": "On triangle 0 &lt;", "在均匀分布": "For Uniform", "在方向场中从给定初值出发积分绘制特解曲线并对比平衡解渐近线": "Trace IVP solution curves through a slope field & equilibrium asymptotes", "在点切线斜率=": "At-pt slope=",
    "在超定方程": "For overdetermined", "场强": "Field", "场强 E": "Field E", "均值分布 (理论 σ/√n=": "Sample mean dist (theory σ/√n=", "均匀 U(0,θ)": "Uniform U(0,θ)",
    "均匀 × 磁场阵列、速度垂线辅助虚线自动锁定圆心与相切临界红光警报": "Uniform B-field array, normal-to-v center finder & tangency warning", "均匀U(0,1)": "Uniform U(0,1)", "均匀分布 U(0,1)": "Uniform U(0,1)",
    "均方误差分解 MSE = Var + Bias": "MSE decomposition MSE = Var + Bias", "块": "block", "块乘积项": "block product terms", "块维度匹配: 合格 (p+q)×(p+q)": "Block dims match: valid (p+q)×(p+q)",
    "垂直于旋转轴切片得圆盘/垫圈微元 d": "Slicing perpendicular to axis gives disk/washer d", "垂线": "Perp", "垃圾邮件 20%": "Spam 20%", "垫圈截面积 pi(R^2-r^2)": "Washer area π(R²-r²)", "垫圈法 n=": "Washer n=", "基向量数 =": "Basis count =",
    "基底张满输出空间 ℝ": "basis spans output space ℝ", "基旋转角": "Basis angle", "增大样本量": "Increasing sample size", "增大物重": "Increasing load", "增大而减小；恒": "increasing; under const", "增广阵禁止列变换!": "No column ops on [A|b]!",
    "增至 30 以上，样本均值直方图迅速对称钟形化，与虚线理论正态曲线严丝合缝。": "above 30 turns the sample-mean histogram into a tight Normal bell curve.", "增长速度必反超幂函数": "outgrows every power function",
    "处而非导数为零的驻点。": "rather than at an interior stationary point.", "备择 H₁: μ=": "Alt H₁: μ=", "备择 H₁: μ=δ": "Alt H₁: μ=δ", "备择偏移 &delta;:": "Effect &delta;:", "复合 AB vs BA": "Product AB vs BA",
    "复特征值旋转": "Complex rotation", "复特征旋转": "Complex Rotation", "外": "outer", "外力": "Force", "外半径 R": "Outer R", "外层 x =": "Outer x =", "外层 y =": "Outer y =", "外层坐标": "Outer coord",
    "外层坐标: θ = 0.00 rad": "Outer coord: θ = 0.00 rad", "外层扫掠进度:": "Outer scan:", "外接: 电压表分流致 R_测 偏小": "Outer: voltmeter shunt underestimates Rmeas",
    "多元函数路径依赖与连续性反例曲面 z = xy/(x^2+y^2+0.2)": "Multivariable Path Dependence & Continuity Counterexample", "大正方形 c²": "Outer square c²", "夹角": "Angle", "夹角 theta": "Angle theta", "夹角 φ": "Angle φ", "夹角 φ =": "Angle φ =",
    "夹角 φ = 0°": "Angle φ = 0°", "夹角差 |∠(v, Av)|": "Angle |∠(v, Av)|", "夹角差 |∠(v, Av)| =": "Angle |∠(v, Av)| =", "夹角差 |∠(v, Av)| = 0°": "Angle |∠(v, Av)| = 0°",
    "夹角趋近 0&deg; 或 180&deg;，即捕捉到一个实特征方向。": "approaches 0&deg; or 180&deg;, locking onto a real eigenvector.", "奇异不可逆。": "is singular (non-invertible).", "奇异值 sigma1": "Singular sigma1", "奇异值 sigma2": "Singular sigma2",
    "奇异值分解 SVD = U Sigma V^T（旋转-拉伸-旋转）与 PCA": "SVD = U Σ Vᵀ (Rotate-Stretch-Rotate) & PCA", "始终成立（反向取负号）；总动能随恢复系数": "always holds (signed v); total KE rises with restitution",
    "安全 (保留主部)": "Safe (keeps leading term)", "安培力大小 F": "Force F", "完全可以大于 1": "can exceed 1", "完全非弹性 (共速且损失最大)": "Perfectly inelastic (max loss)", "完全非弹性（": "perfectly inelastic (",
    "完成 RREF (特解+齐次)": "RREF complete (particular + null)", "完成 [E | A⁻¹]": "Complete [I | A⁻¹]", "定向:": "Orient:", "定向: 正向保定向": "Orient: Positive", "定向符号": "Orientation sign",
    "定积分微元法 dU：薄片微元与一阶近似几何直觉": "Differential Element Method dU: Thin Slice Approximation", "定积分是": "The definite integral is", "定积分黎曼和代数面积与垫圈/柱壳法微元": "Riemann Sums, Signed Area & Washer/Shell Revolution",
    "实中点": "True mid", "实对称正交": "Symmetric ortho", "实对称正交轴": "Symmetric Ortho", "实对称矩阵谱定理：三两两正交特征基 Q^T A Q = Lambda": "Spectral Theorem: Orthonormal Eigenbasis Qᵀ A Q = Λ",
    "实时追踪部分和 S_N 收敛/发散轨迹、交错余项边界与幂级数端点 [-1, 1) 闭开态": "Tracks partial sums SN, alternating error bounds & interval [-1, 1) endpoints", "实际尾=": "Tail=", "密度值 =": "Density =", "对 [": "for [", "对于 &Sigma;": "For &Sigma;",
    "对任意有限方差分布均成立，但通常比正态分布真实尾部更宽松。": "holds for any finite-variance distribution, though looser than Normal tails.", "对数似然函数 ℓ(θ) 与试探切线": "Log-likelihood ℓ(θ) & trial tangent",
    "对数函数过定点 (1, 0)，定义域真数必满足": "Logarithm passes through (1, 0) with domain", "对比": "Compare", "对比 (x-sin x)/x³ 相消": "Compare (x-sin x)/x³ cancellation", "对比/X₁": "vs X₁",
    "对比原函数 f(x)、1阶切线与 n 阶泰勒多项式 Tn(x) 的残差带 |Rn(x)|": "Compare f(x), tangent T1, and n-th Taylor polynomial Tn(x) remainder |Rn(x)|",
    "对比外电路串并联等效电阻、内阻分压及真实电流表电压表内阻引起的测量偏差": "Compare series/parallel Req, internal drop & real ammeter/voltmeter bias",
    "对比断开电源恒 Q 时改变 d 场强 E 不变与接通电源恒 U 规律，以及负电荷在低电势处电势能更高": "Compare const-Q (E invariant in d) vs const-U & negative charge potential energy",
    "对比有向代数面积、偏置旋转轴下圆盘垫圈法与柱壳法微元公式": "Compare signed area, washer vs cylindrical shell elements around shifted axis",
    "对比离散分布柱图与连续密度曲线，展示 f(x)&gt;1 合法性与三大抽样分布上侧 α 分位数": "Compare discrete PMF vs continuous PDF (f(x)&gt;1 valid) & α quantiles", "对称均衡": "Symmetric", "对称时 Cov(": "symmetric, Cov(", "对称点": "Sym pt",
    "对称；底数": "symmetric; base", "对齐特征方向!": "Aligned with eigdir!", "导体棒三维斜向切割磁感线 E = B*L*v*sin(theta)": "3D Moving Rod Cutting Magnetic Flux E = B·L·v·sin θ",
    "导数: 割线随 h→0 趋于切线": "Derivative: secant → tangent as h→0", "导数切线与三大微分中值定理几何实验室": "Derivatives & Mean Value Theorems (Rolle/Lagrange/Cauchy) Lab", "导数切线与微分中值定理实验室": "Derivatives & Mean Value Theorems Lab",
    "导数割线逼近": "Secant → Tangent", "导数极限割线与罗尔、拉格朗日、柯西中值定理几何联动": "Secant limit & Rolle, Lagrange, Cauchy Mean Value Theorems", "导数正负决定原函数单调性": "Sign of f'(x) governs monotonicity",
    "导数符号变号、含参分界与切线扫描仪": "Derivative Sign Regimes, Parameters & Tangent Scanner", "导数符号变号、含参分界与切线扫描双联坐标系": "Dual-Plot Derivative Sign, Parametric Regimes & Tangent Scanner",
    "导轨双杆电磁耦合动量守恒三维空间示意": "3D Coupled Double-Rod Electromagnetic Momentum Conservation", "导轨模式:": "Rail mode:", "封闭三角: F=": "Force triangle: F=", "封闭三角: F=0.50 mg | N=0.87 mg": "Force triangle: F=0.50 mg | N=0.87 mg",
    "封闭柱体体积 pi*r^2*h": "Cylinder vol πr²h", "将积分区间压缩为": "compresses integration limits to", "将连接端点": "tilts the chord joining", "尚未达成": "Not yet", "尺度": "scale", "尾概率": "tail",
    "尾界 1/k² = 0.250": "Bound 1/k² = 0.250", "局部多项式近似": "Local Polynomial Fit", "展开:": "Expand:", "展开函数:": "Function:", "展开式: T_3(x)": "Order: T₃(x)", "展开柱壳 2πRh·dx": "Unrolled shell 2πRh·dx", "展开行": "Row",
    "展开行 i =": "Expand row i =", "展开行 i = 1": "Expand row i = 1", "展开阶数 n": "Order n", "展示从斜向量减去投影分量得到精确正交基及目标向量向列空间正交投影": "Subtracts projections to form an orthonormal basis & projects onto Col(A)",
    "展示分块矩阵子块 A,B,C,D 在乘法、求逆换位与伴随缩放下的结构对应线": "Visualizes block A,B,C,D mappings under multiplication, inversion & adjugate",
    "展示割线平行平移至曲线相切的中值点与微元增量线性近似误差": "Shifts secant parallel to tangent point ξ & displays differential error",
    "展示单位正方形经矩阵 A 变换后的平行四边形面积与定向、AB与BA非交换性及奇异值分解椭圆": "Unit square mapped by A: signed det area, AB≠BA & SVD ellipse",
    "展示对数似然切线斜率、均匀分布边界极大值 max(Xi) 与 2X̄ 冲突、MSE=Var+Bias² 及 n-1 贝塞尔校正": "Log-likelihood slope, U(0,θ) max(Xi) vs 2X̄, MSE=Var+Bias² & n-1 Bessel correction",
    "展示最小二乘回归线与试探线对比、SST=SSR+SSE、高杠杆点双曲线预测区间及三组 ANOVA 右尾 F 检验": "OLS vs trial fit, SST=SSR+SSE, leverage prediction bands & 3-group ANOVA F-test",
    "展示重力 mg 沿斜面与垂直斜面正交分解、静滑动摩擦判别及三力封闭矢量三角形": "Resolves mg along/normal to incline, checks static vs kinetic friction & force triangle", "峰值 f_max =": "Peak fmax =", "峰值 f_max = 0.399": "Peak fmax = 0.399",
    "峰值 f_max=": "Peak fmax=", "峰值高度": "Peak height", "峰度 κ=": "Kurtosis κ=", "左乘初等阵 E_k": "Left-mult by Eₖ", "左乘校验: AA⁻¹=E, BB⁻¹=E": "Check: AA⁻¹=I, BB⁻¹=I",
    "左侧 35% 旋转单位圆矢量与右侧 65% 目标波形实时水平投影连线及相位平移标尺": "Left: rotating unit circle phasor; right: projected wave & phase-shift ruler",
    "左侧俯视导轨切割磁感线，右侧实时显示终速渐近线或双杆共速过程": "Left: top-down rails cutting B-field; right: terminal velocity / shared-v curve",
    "左侧展示二维联合分布支集与动态穿线，右侧同步绘制边缘密度 f_X/f_Y 或卷积三角波 f_Z(z)": "Left: 2D joint support & slice scan; right: marginal fX/fY or convolution fZ(z)",
    "左侧展示剪切与缩放下平行四边形/六面体的有向面积与符号翻转，右侧高亮 3x3 行列式按第 i 行展开余子式": "Left: signed area/volume under shear & scale; right: 3x3 cofactor expansion along row i",
    "左侧展示滑轮绕线/斜面/滚摆装置受力与运动，右侧展示有用功、额外功与机械能实时柱状分布": "Left: pulley/incline/pendulum apparatus; right: useful work, extra work & energy bars",
    "左侧钴蓝正面积/朱砂负面积，右侧伪 3D 等轴透视抽离垫圈与展开柱壳": "Left: signed blue/red area; right: pseudo-3D washer & unrolled cylindrical shell", "左尾": "Left-Tailed", "左尾临界": "Left critical", "左支": "Left branch",
    "左柱=独立和方差 | 右柱=含2Cov": "Left=indep sum | Right=with 2Cov", "左端": "left", "左端 x=-1 交错收敛": "x=-1 alternating converges", "左端点": "Left a", "左端点 a": "Left a",
    "左联带抖动散点与四分位距 IQR 渐变箱线图，右联 n×n 矩阵网格动态灰化对角线": "Left: jittered scatter & IQR boxplot; right: n x n outcome matrix", "左视": "Left", "已单位化: |e_l| = 1 ✓": "Normalized: |eₗ| = 1 ✓",
    "已知在区间递增求参数范围须列": "Monotone increasing on interval requires", "已脱轨 (v < √gR)!": "Slack / derailed (v < √gR)!", "带": "belt", "带电粒子斜射入匀强磁场做等螺距螺旋运动": "Charged Particle Helical Motion in Uniform Magnetic Field",
    "带符号的代数面积": "signed algebraic area", "带长": "Belt L", "常数": "Const", "常见错解：直接用非单位向量": "Common trap: using unnormalized", "幂级数 Σ xⁿ/n 收敛半径 R=1": "Power series Σ xⁿ/n has radius R=1", "幂级数收敛域": "Power Series",
    "幂迭代": "Power Iter", "幂迭代 Aᵏx₀ 收敛轨": "Power iter Aᵏx₀ path", "幂迭代步进加一": "Advance power iteration by 1 step", "干路电流 I": "Main current I", "平均速度 v̄ =": "Avg v̄ =", "平均速度 v̄ = 0.0 m/s": "Avg v̄ = 0.0 m/s",
    "平抛": "Projectile", "平抛 tanθ=2tanα": "Projectile tanθ=2tanα", "平抛偏向角与竖直圆周绳杆/变轨仪": "Projectile, Vertical Circle (String/Rod) & Orbital Transfer Lab",
    "平抛偏向角与竖直圆周绳杆及卫星变轨": "Projectile, Vertical Circle & Orbital Transfer", "平抛只受重力：水平": "Projectile under gravity: horizontal", "平抛落地: tanθ = 2tanα | t = 0.63 s": "Landing: tanθ = 2tanα | t = 0.63 s",
    "平抛运动": "Projectile", "平抛速度反向延长线必交水平位移中点（tan&theta;=2tan&alpha;）；轻绳最高点": "Back-extended projectile velocity bisects horizontal range (tan&theta;=2tan&alpha;); string top",
    "平移不改变任意区间定积分。": "shifting leaves definite integrals invariant.", "平行": "Parallel", "平行于旋转轴套筒得柱壳微元，展开为长 2&pi;": "Slicing parallel to axis yields a cylindrical shell of circumference 2&pi;",
    "平行板电容器动态沙箱与点电荷等势面": "Parallel-Plate Capacitor Sandbox & Point-Charge Equipotentials", "平衡原点 (0, 0)": "Equilibrium (0, 0)", "平衡原点 (0,0)": "Equilibrium (0,0)", "平衡稳态 y∞ = 2.00": "Equilibrium y∞ = 2.00",
    "平面图形面积的曲面高度切片直观": "Planar Area & Surface-Height Slice Intuition", "平面旋转角": "Plane angle", "并指向增长最快方向；方向导数": "and points along steepest ascent; directional derivative", "并联": "Parallel", "并联等效电阻": "Parallel Req",
    "广义变量替换与雅可比面积伸缩系数 |J| = ab*r": "Jacobian Area Scaling |J| = ab·r Under Change of Variables", "底数": "Base", "底数 a": "Base a", "底端": "Bottom", "度量": "Measure", "异行元素配代数余子式 = 0": "Alien-row cofactor sum = 0",
    "异面直线公垂距与空间角余弦统一计算": "Skew Lines Common Perpendicular Distance & Angle Cosine", "张成 dim =": "Span dim =", "弧长 r·dθ × 径厚 dr": "Arc r·dθ x dr", "弹性碰撞 (ΔEk = 0)": "Elastic (ΔEk = 0)", "弹性碰撞（": "elastic (", "当": "When",
    "当 a = b 时为等腰直角三角形，4 块拼满 c² = 2a²！": "When a = b, the triangles are isosceles right and fill c² = 2a²!", "当前 ε =": "Current ε =", "当前 ε = 0.20": "Current ε = 0.20", "当前 ε = 0.25": "Current ε = 0.25",
    "当前 ε = 0.30": "Current ε = 0.30", "当前 ε = 0.35": "Current ε = 0.35", "当前 ε = 0.40": "Current ε = 0.40", "当前:": "Current:", "当前: 并联": "Mode: Parallel", "当前增广矩阵 [A | E]": "Current [A | I]",
    "当前增广矩阵 [A | b]": "Current [A | b]", "当前模型": "Model", "当前模型: Logistic 增长": "Model: Logistic Growth", "当前步数 =": "Step =", "当前步数 = 1 / 5": "Step = 1 / 5", "当前步数 = 2 / 5": "Step = 2 / 5", "当前步数 = 3 / 5": "Step = 3 / 5",
    "当前高度 z(t)": "Height z(t)", "当行列发生翻转或负倍乘时，det 变为负值且图形切为朱砂色（反定向）。": "Row swaps or negative scaling flip det negative and shade the shape crimson.",
    "形成一族互不相交（满足 Lipschitz 条件）的积分曲线。": "forming non-intersecting integral curves (Lipschitz uniqueness).", "微元 &Delta;": "element &Delta;", "微元位置 z": "Slice z", "微元面积 S(z)": "Slice area S(z)",
    "微分方程斜率场与特解轨线实验室": "ODE Slope Field & Solution Trajectory Lab", "微分方程方向场斜率短棍与特解积分曲线": "ODE Slope Field & Particular Integral Curves", "微积分基本定理": "Fundamental Theorem of Calculus",
    "微积分基本定理将": "The Fundamental Theorem of Calculus connects", "必与之正交。": "must be orthogonal to it.", "必须交叉换位。": "must swap places.", "必须先将方向向量单位化": "must normalize the direction vector first",
    "必须对半拆成": "must split in half into", "总": "Total", "总功": "Wtot", "总数": "Total", "总电流 I:": "Total I:", "总电流 I: 4.00 A": "Total I: 4.00 A", "总面积 = 1 · f_max=": "Total area = 1 · fmax=", "恒": "Const", "恒Q": "Const Q",
    "恒Q (断开)": "Const Q (Open)", "恒Q: C=1.00 | Q=4.00 | U=4.00 | E=1.00": "Const Q: C=1.00 | Q=4.00 | U=4.00 | E=1.00", "恒Q改d: E=4πkQ/(εrS) 不变": "Const Q, vary d: E=4πkQ/(εrS) const",
    "恒Q改d: E=4πkQ/(εrS) 不随d变": "Const Q, vary d: E=4πkQ/(εrS) invariant", "恒U": "Const U", "恒U (接电源)": "Const U (Connected)", "恒U改d: E=U/d 反比变化": "Const U, vary d: E=U/d ~ 1/d", "恒力拉单杆": "Const Force Rod",
    "恒力拉单杆达终速时": "At terminal speed under constant F", "恒垂直于等高线": "is always normal to level contours", "恒定、": "constant,", "恒定，由": "constant; by", "恒小于任一支路；真实电表内阻（": "is less than every branch; real meter resistance (",
    "恒成立，故机械效率": "always holds, so efficiency", "恢复系数": "Restitution e", "惯性指数 (p=": "Inertia (p=", "惯性指数 (p=2, q=0)": "Inertia (p=2, q=0)", "截面面积 S(z)": "Section S(z)",
    "手数动滑轮有效承重绳段 n，实时对比拉力 F、绳端距离 s=nh 与机械效率 η": "Count supporting segments n; compare pull F, rope travel s=nh & efficiency η", "扫描次序:": "Scan order:", "投影 b̂=Ax̂": "Proj b̂=Ax̂", "投影向量": "projection vector",
    "投影残差夹角": "Proj-residual angle", "投影系数 k =": "Proj coeff k =", "投影系数 k = 0.00": "Proj coeff k = 0.00", "抛物柱面 (k=0)": "Parabolic cyl (k=0)", "抛物线 x²≤y≤x": "Parabola x²≤y≤x", "抛物线-直线": "Parabola-Line",
    "抽 1 次": "Draw 1", "抽取 1 组样本": "Draw 1 sample", "抽象向量组线性表出 B = AC 与 det(C) != 0 保无关": "Abstract Vector Representation B = AC & det(C) != 0", "拉力 F =": "Force F =", "拉力 F = 25.0 N": "Force F = 25.0 N",
    "拉力 T=": "Tension T=", "拉力偏角 &alpha;:": "Pull angle &alpha;:", "拉格朗日: 切线 // 割线": "Lagrange: tangent // secant", "拉格朗日中值": "Lagrange MVT", "拉格朗日中值定理将函数增量 &Delta;": "Lagrange MVT links increment &Delta;",
    "拒绝": "Reject", "拒绝 H₀ (均值不全等)": "Reject H₀ (means differ)", "拖动 a、b 使中空小正方形面积恰好等于 0，观察三角形形状": "Drag a, b until the inner square area equals 0 and observe the triangle",
    "拖动 ε 与 δ 观察可去间断、跳跃间断与量词先后顺序": "Drag ε and δ to inspect removable/jump gaps & quantifier order", "拖动倾角 θ、μ 与拉力偏角 α，联动正交分解与三力封闭矢量三角形": "Adjust θ, μ & pull angle α for force resolution & closed triangle",
    "拖动先验 P(D)、灵敏度 P(+|D) 与假阳率 P(+|D̄)，直观打破“基数谬误”": "Adjust prior P(D), TPR P(+|D) & FPR P(+|D̄) to defeat the base-rate fallacy",
    "括号矩阵排布、左乘初等阵连线、绿色主元列与琥珀色自由列底色标识": "Augmented brackets, elementary ops, green pivot cols & amber free cols", "指对互为反函数与幂增长对比仪": "Exponential-Logarithmic Inverse & Growth Race Lab", "指数": "Exp", "指数 p =": "Exp p =",
    "指数E(1)": "Exp(1)", "指数与对数函数互为反函数图像": "Exponential & Logarithmic Inverse Symmetry", "指数函数、对数函数对称与幂增长对比": "Exponential, Logarithm Symmetry & Growth Comparison",
    "指数函数过定点 (0, 1)，值域恒为 (0, +&infin;)。": "Exponential passes through (0, 1) with range (0, +&infin;).", "按比例示意": "Scaled for Display", "按行余子式展开": "Cofactor Expansion", "按零元最多的第": "expanding along the sparsest",
    "振幅": "Amplitude", "换元核 g(u) =": "Subst kernel g(u) =", "换元积分变量代换": "u-Substitution", "换元积分面积守恒:": "u-Sub area conserved:", "换元缩放 dx→du": "u-Sub dx→du", "接通电源 (恒U)": "Connect Battery (Const U)", "推导步进:": "Step:",
    "提 ω 再平移: ωx+φ = ω(x+φ/ω)": "Factor ω: ωx+φ = ω(x+φ/ω)", "提升高度 4-z": "Lift height 4-z", "提示": "Hint", "揭示伴随阵求逆与行列式放缩之间的本质联系。": "revealing the link between adjugate inversion and determinant scaling.",
    "摩擦因数 &mu;:": "Friction &mu;:", "摩擦生热 Q": "Friction heat Q", "撤销": "Undo", "支持力 N=": "Normal N=", "支点 μ=": "Fulcrum μ=", "支点 μ=0.00 | Σ(x-μ)p=0": "Fulcrum μ=0.00 | Σ(x-μ)p=0", "支点落在": "Fulcrum sits at",
    "支路电阻": "Branch R", "支集 D (非矩形必相关!)": "Support D (non-rect => dep!)", "收敛 ✓": "Converges ✓", "收敛半径 R = 1.00": "Radius R = 1.00", "收敛壁垒 x = ±1": "Conv. barrier x = ±1", "改": "Vary",
    "改变 α 观察封闭三角边长": "Vary α to inspect force triangle sides", "放回 n² =": "With repl. n² =", "放回抽样共": "With replacement gives", "放回抽样（勾选=放回，取消=不放回）": "With replacement (checked = with, unchecked = without)",
    "放大拆出「全阳性条 P(+)」": "Zoomed Total Positive Bar P(+)", "放大直至与对边相切。": "scales up until tangent to the exit edge.", "放缩圆": "Scaled Circles",
    "放缩圆（同向异速）：圆心在同一直线上，半径随": "Scaled circles (fixed direction, varying v): centers lie on a ray, radius grows with", "数学期望是概率质量的": "Expectation is the probability-mass",
    "数学期望重心、方差惯量与协方差数字特征实验室": "Expectation Balance, Variance Inertia & Covariance Lab", "数清直接连接在": "Count segments attached directly to", "斜二测": "Cavalier", "斜率 F'(x) =": "Slope F'(x) =",
    "斜率 F'(x) = 0.00": "Slope F'(x) = 0.00", "斜率 G'(u) =": "Slope G'(u) =", "斜率 dv/dy =": "Slope dv/dy =", "斜率 dv/dy ≈ ∞ (垂直)": "Slope dv/dy ≈ ∞ (vertical)", "斜率 y' =": "Slope y' =", "斜率 ℓ'=": "Slope ℓ'=",
    "斜面受力正交分解与动态平衡三力封闭三角形": "Incline Force Resolution & Dynamic 3-Force Equilibrium", "斜面省力与效率": "Incline Effort & η", "斜面长 L = 2h 省力推升": "Incline L = 2h effort reduction", "断开开关 (恒Q)": "Open Switch (Const Q)",
    "断开开关时": "When switch is open,", "新基矢角度": "New basis angle", "方位角 theta": "Azimuth theta", "方向固定，旋转": "is fixed in direction; rotating", "方向导数 =": "Dir. deriv =", "方向导数 D_e f": "Dir. deriv Dₑ f",
    "方向导数 D_e f = 2.88": "Dir. deriv Dₑ f = 2.88", "方向导数投影条": "Directional deriv bar", "方向的平行投影分量": "parallel projection component", "方向角 &alpha;:": "Angle &alpha;:",
    "方向角 alpha (0° 时为特征向量)": "Angle alpha (0° => eigenvector)", "方差 Var(X)": "Var(X)", "方差 Var(X) =": "Var(X) =", "方差 Var(X) = 1.00": "Var(X) = 1.00", "方差惯量与柯西": "Variance & Cauchy",
    "方差衡量波动大小：方差越小，数据散点越向箱体集中。": "Variance measures spread: smaller variance clusters points tighter around the median.", "方差越小越稳定 | 不放回删对角线": "Lower variance = tighter spread | No-repl drops diagonal",
    "方程": "equations", "施密特正交化 A = QR 逐步减投影直觉": "Gram-Schmidt QR Factorization: Stepwise Projection Subtraction", "施密特正交化核心思想是": "Gram-Schmidt works by",
    "施密特正交化过程与最小二乘正交投影": "Gram-Schmidt Orthogonalization & Least-Squares Projection", "施密特正交化逐步减投影与最小二乘垂直投影图": "Gram-Schmidt Stepwise Projection & Least-Squares Orthogonality", "旋转不收敛": "Rotates forever",
    "旋转体体积：圆盘法与垫圈法三维切片": "Volume of Revolution: Disk & Washer 3D Slices", "旋转单位圆 R=A": "Unit Circle R=A", "旋转单位圆与三角函数波形相位平移双路径对比": "Phasor Circle & Dual-Path Phase-Shift Wave Comparison",
    "旋转单位方向角 α 观察方向导数 D_e f = |∇f|cosφ 及未单位化倍增错误": "Rotate angle α to observe Dₑ f = |∇f|cosφ & unnormalized scaling error", "旋转圆": "Rotated Circles",
    "旋转圆（同速异向）：圆心轨迹是以入射点为圆心、": "Rotated circles (fixed speed, varying angle): centers trace a circle around entry with",
    "旋转方向向量 e_l 观察方向导数 D_e f = |∇f|cosφ 及未单位化向量导致两倍高估的错误": "Rotate direction eₗ to inspect Dₑ f = |∇f|cosφ & 2x unnormalized error", "旋转角 phi": "Angle phi", "旋转角 theta": "Angle theta", "旋转轴": "Rotated axes",
    "旋转输入单位向量 v 与输出 Av 重合以锁定特征值 λ，并观察多次迭代向主特征方向收敛": "Rotate unit vector v to align with Av for λ & watch power iterations converge",
    "旋转输入向量寻找 Av=λv 共线特征轴，对比正交、斜交、Jordan 缺陷与复旋转": "Rotate v to align Av=λv; compare orthogonal, oblique, Jordan & complex cases", "旋转输入向量角度": "Rotate input vector angle", "无偏 S²=": "Unbiased S²=",
    "无偏 n-1 / 纠偏": "Unbiased n-1", "无偏/有效靶图": "Bias/MSE Target", "无偏口径: S² (n-1)": "Unbiased: S² (n-1)", "无关。": "independent.", "无实特征轴 (旋转90°)": "No real eigen-axes (90° rot)", "无极值）。": "no extremum).",
    "无穷级数收敛判别与幂级数收敛域实验室": "Infinite Series Convergence & Power Series Domain Lab", "无穷级数部分和包络与幂级数收敛区间图": "Infinite Series Partial Sums & Power Series Convergence Interval", "无穷解": "infinitely many", "无解": "no solution",
    "无解时，最小二乘解": "when inconsistent, least-squares", "无解时，法方程": "when inconsistent, normal eq.", "时": "", "时交叉项系数 2": "cross-term 2", "时右尾拒绝": "right-tail rejects", "时拉力最小。": "minimizes pull force.",
    "时若只代 sin": "substituting only sin", "时间": "Time", "时降低 &alpha; 必使 &beta; 上升，唯增大": "lowering &alpha; raises &beta;; only increasing",
    "是刚体旋转，把倾斜椭圆/双曲线的对称轴旋正而不改变几何形状与特征值。": "is a rigid rotation aligning tilted axes while preserving shape & eigenvalues.", "是否存在有限极限": "whether a finite limit exists", "是总阳性面积；": "is total positive area;",
    "显式/隐式曲面法向量 (fx, fy, -1) 与切平面": "Surface Normal (fx, fy, -1) & Tangent Plane", "显示": "Show", "显示 x² 增长对比": "Show x² growth comparison", "显示 y=x 对称轴": "Show y=x symmetry line", "显著大于 MS": "significantly exceeds MS",
    "显著性": "Significance", "显著性 &alpha;:": "Significance &alpha;:", "曲线运动平抛偏角、竖直圆周绳杆双模型与卫星变轨": "Projectile Deflection, Vertical Circle (String/Rod) & Orbital Transfer", "曲面函数:": "Surface:",
    "曲面面积 dS、三维立体质心与转动惯量 Iz": "Surface Area dS, 3D Centroid & Moment of Inertia Iz", "最后将各正交向量除以自身模长即得标准正交基": "dividing each orthogonal vector by its norm yields the orthonormal basis", "最大。": "is maximized.",
    "最大动能比例 R^2": "Max KE ratio R²", "最小二乘 OLS 残差与正规方程": "OLS Residuals & Normal Equations", "最小二乘: e = b - Ax̂ ∈ Null(Aᵀ)": "Least squares: e = b - Ax̂ ∈ Null(Aᵀ)",
    "最小二乘: e = b - Ax̂ ⊥ Col(A)": "Least squares: e = b - Ax̂ ⊥ Col(A)", "最小二乘正交投影": "Least-Squares Proj", "最小二乘残差 e ⊥ 列空间 Col(A)": "OLS residual e ⊥ Col(A)",
    "最小二乘残差平方和、SST=SSR+SSE正交分解、预测带与单因素ANOVA交互仪": "OLS Residuals, SST=SSR+SSE Decomposition, Prediction Bands & One-Way ANOVA", "最小二乘直线恒过样本重心 (": "OLS line always passes through centroid (",
    "最高点临界: 轻绳 √gR | 轻杆 0": "Top threshold: string √gR | rod 0", "有偏 MLE n": "Biased MLE n", "有偏 Sn²=": "Biased Sn²=", "有偏 max(Xi)=": "Biased max(Xi)=", "有向面积/体积": "Signed Area/Vol", "有向面积与放缩律": "Signed Area & Scaling",
    "有序样本散点与 IQR 箱线图": "Sorted Scatter & IQR Boxplot", "有效/纠偏": "Criteria & Bias", "有效承重绳段 n =": "Supporting segments n =", "有效承重绳段 n = 3": "Supporting segments n = 3", "有用": "Useful", "有用功": "Useful W",
    "有用功 W_有 =": "Useful Wu =", "有用功 W_有 = 150 J": "Useful Wu = 150 J", "有界磁场定圆心放缩圆与旋转圆": "Bounded Magnetic Field: Center Finding, Scaled & Rotated Circles",
    "有界磁场带电粒子定圆心与临界轨迹": "Charged Particle in Bounded B-Field & Critical Trajectories", "有界磁场带电粒子定圆心与临界轨迹仪": "Bounded Magnetic Field Trajectory & Center-Finder Lab", "期望 E(X)": "Expectation E(X)", "期望 E(X) =": "E(X) =",
    "期望 E(X) = 0.00": "E(X) = 0.00", "期望 E(X) = 不存在(发散)": "E(X) = Undefined (diverges)", "期望重心、方差惯量与协方差数字特征实验室": "Expectation Balance, Variance Inertia & Covariance Lab",
    "期望重心平衡、方差惯量、切比雪夫上界与协方差矩结构交互仪": "Expectation Fulcrum, Variance Inertia, Chebyshev Bound & Covariance Lab", "期望重心平衡与方差转动惯量": "Expectation Fulcrum & Variance", "未共速已滑出末端 L!": "Slipped off end L before sync!",
    "未单位化 2e_l 误区": "Unnormalized 2eₗ Trap", "机械功、滑轮组绕线绳段数 n 与动能势能实时转化条形图": "Mechanical work, pulley segments n & live KE/PE energy bars", "机械效率 η =": "Efficiency η =", "机械效率 η = 80.0%": "Efficiency η = 80.0%",
    "机械能与效率分布": "Energy & Efficiency", "机械能守恒度": "Mech. energy ratio", "杆1位置 x1": "Rod 1 pos x1", "杆2位置 x2": "Rod 2 pos x2", "杠杆点": "Leverage pt",
    "条件概率本质是样本空间缩小到阳性矩形 (TP + FP)，真阳性占比即为贝叶斯后验": "Conditioning restricts the sample space to (TP + FP); TP's share gives the posterior", "板距": "Spacing",
    "极坐标与对称区域二重积分立体直观": "3D Double Integral over Polar & Symmetric Domains", "极坐标从原点射出射线，面积微元是曲边扇环，弧长带乘子": "Polar rays sweep sectors whose area element includes factor", "极坐标射线": "Polar Ray",
    "极坐标扇形微元与参数图形三维展示": "Polar Sector Element & Parametric 3D Visualization", "极大": "Max", "极大似然、矩估计边界对比、MSE靶图与相合性交互仪": "MLE, MoM Boundary Conflict, MSE Target & Consistency Lab",
    "极大似然估计、矩估计与点估计评价准则实验室": "MLE, Method of Moments & Point Estimator Criteria Lab", "极大似然估计（MLE）寻找使已观测样本": "MLE finds the parameter value making the observed sample", "极点P": "Pole P", "极角 phi": "Polar phi",
    "极角 θ =": "Polar θ =", "构造对称矩阵": "forming symmetric matrix", "查看要点说明": "Key Takeaways", "柯西-施瓦茨不等式 |[u,v]| <= ||u|| ||v|| 与共线取等条件": "Cauchy-Schwarz Inequality |[u,v]| <= ||u|| ||v|| & Equality",
    "柯西-施瓦茨不等式取等号当且仅当 u 与 v 线性相关（共线），非仅同向": "Equality holds iff u and v are collinear (linearly dependent), not merely same direction", "柯西: f′(ξ)/g′(ξ)=Δf/Δg": "Cauchy: f′(ξ)/g′(ξ)=Δf/Δg", "柯西中值": "Cauchy MVT",
    "柯西中值定理中自变量也由参数函数": "In Cauchy MVT the horizontal coordinate is parameterized by", "柯西分布 ∫|x|f(x)dx 发散": "Cauchy ∫|x|f(x)dx diverges", "柯西发散": "Cauchy Diverge", "柱壳体积元系数 2*pi*r*h": "Shell factor 2πrh",
    "柱壳半径 r": "Shell radius r", "柱壳法": "Shell", "柱壳法 2*pi*x*y*dx 与平行截面已知立体": "Cylindrical Shells 2πxy dx & Known Cross-Sections", "柱壳法 n=": "Shell n=", "柱面半径 r0": "Cylinder r0",
    "柱面坐标系 r dr dtheta dz 截抛物面立体": "Cylindrical Coordinates r dr dtheta dz & Paraboloid", "标准形:": "Canonical:", "标准形: 3.0y₁² + 1.0y₂²": "Canonical: 3.0y₁² + 1.0y₂²", "样本均值": "Sample mean", "样本总组合 =": "Total outcomes =",
    "样本总组合 = 12": "Total outcomes = 12", "样本总组合 = 16": "Total outcomes = 16", "样本总组合 = 20": "Total outcomes = 20", "样本总组合 = 25": "Total outcomes = 25", "样本总组合 = 30": "Total outcomes = 30",
    "样本总组合 = 36": "Total outcomes = 36", "样本总组合 = 6": "Total outcomes = 6", "样本总组合 = 9": "Total outcomes = 9", "样本方差 S² = 1.00": "Sample var S² = 1.00", "样本量": "Sample n", "样本量 n =": "Sample n =",
    "样本量 n = 10": "Sample n = 10", "样本量 n = 15": "Sample n = 15", "样本量 n = 20": "Sample n = 20", "样本量 n = 25": "Sample n = 25", "样本量 n = 30": "Sample n = 30", "核": "Nucleus", "核验 A·A⁻¹ = E": "Verify A·A⁻¹ = I",
    "梯度": "Gradient", "梯度 ∇f": "Gradient ∇f", "梯度 ∇f = (": "Grad ∇f = (", "梯度 ∇f = (1.60, 2.40)": "Grad ∇f = (1.60, 2.40)", "梯度向量与等高线正交性及拉格朗日乘数相切": "Gradient Orthogonality to Contours & Lagrange Tangency",
    "梯度模长 |grad f|": "Grad norm |grad f|", "梯度正交等高线与方向导数投影仪": "Gradient Contour Orthogonality & Directional Derivative Lab", "梯形 y<x+0.5 (非独立)": "Trapezoid y<x+0.5 (dependent)", "梯形非独立域": "Trapezoid Domain",
    "检验功效 1-β =": "Power 1-β =", "检验功效 1-β = 0.99": "Power 1-β = 0.99", "椭圆抛物面": "Elliptic Paraboloid", "椭圆抛物面 (k=1)": "Elliptic paraboloid (k=1)", "椭圆雅可比系数 a*b": "Ellipse Jacobian ab", "概率密度": "PDF", "模型:": "Model:",
    "模式:": "Mode:", "横向按先验": "Horizontally, prior", "次品 5%": "Defect 5%", "欧氏空间内积 [a,b] 与正交判据": "Euclidean Inner Product [a,b] & Orthogonality Criterion", "正交": "orthogonal", "正交余量 ||e||₂ =": "Ortho residual ||e||₂ =",
    "正交分解 SST = SSR + SSE": "Ortho split SST = SSR + SSE", "正交分解为": "orthogonally decomposes into", "正交化后夹角 <b1,b2>": "Ortho angle <b1,b2>", "正交取零 (theta=90)": "Orthogonal (theta=90)", "正交变换": "Orthogonal",
    "正交投影与最小二乘残差 e = b - p 垂直于 Col(A)": "Orthogonal Projection & Least-Squares Residual e perp Col(A)", "正交旋转 x = Qy": "Ortho rotation x = Qy", "正交旋转 x=Qy": "Ortho rotation x=Qy", "正交旋转变换": "Orthogonal Rotation",
    "正交检验: e ⊥ Col(A) (": "Ortho check: e ⊥ Col(A) (", "正交残差 e ⊥ Col(A)": "Ortho residual e ⊥ Col(A)", "正交角 <q1,q2>": "Ortho angle <q1,q2>", "正反对比:": "Sign contrast:", "正向保定向": "Positive orientation",
    "正向保定向 (det > 0)": "Positive orientation (det > 0)", "正定二次型碗形曲面（赫尔维茨判据 Delta_k > 0）": "Positive-Definite Quadratic Bowl (Sylvester Deltaₖ > 0)", "正定椭圆 (Δ₁&gt;0, Δ₂&gt;0)": "Pos-def ellipse (Δ₁&gt;0, Δ₂&gt;0)",
    "正定椭圆 (Δ₁>0, Δ₂>0)": "Pos-def ellipse (Δ₁>0, Δ₂>0)", "正弦型函数波形与相位平移变换": "Sinusoid Waveform & Phase-Shift Transform", "正态": "Normal", "正负面积抵消": "Signed-area cancellation", "步数:": "Step:",
    "步趋近主特征方向": "steps toward dominant eigdir", "步进": "Step", "步进 1→3:": "Step 1→3:", "步长": "Step h", "步长 Δx": "Step Δx", "残差 e⊥Col(A)": "Residual e⊥Col(A)", "残差 |R_n(x₀)|": "Residual |Rₙ(x₀)|",
    "残差 ||e||₂ = 0.00": "Residual ||e||₂ = 0.00", "母体 (μ=": "Pop (μ=", "母体 (μ=1.00, σ=1.00)": "Pop (μ=1.00, σ=1.00)", "母体:": "Population:", "母体分布 X (偏态/非正态)": "Population X (skewed / non-normal)",
    "气垫导轨双滑块碰前 / 碰后速度矢量": "Air-track pre/post collision velocities", "水层高度 z": "Water depth z", "水平传送带达共速后摩擦力立刻消失，匀速抵达终点。": "Once speeds match on a horizontal belt, friction vanishes and motion continues uniformly.",
    "水平带": "Horizontal band", "水平截面高度 z": "Slice height z", "水平轴 y =": "Horiz. axis y =", "永远小于 100%。": "strictly below 100%.", "求中位数、下四分位": "median, lower quartile", "求边缘 f_X(x)": "Marginal fX(x)",
    "求边缘 f_Y(y)": "Marginal fY(y)", "求边缘密度必须在": "Marginals must integrate within", "沿 y=x 路径值 (远)": "Value along y=x", "沿垂直方向积出穿入/穿出上下限；": "integrates vertically between entry and exit curves;",
    "沿斜分力:": "Parallel mg sinθ:", "沿斜分力: 0.50 mg": "Parallel mg sinθ: 0.50 mg", "沿斜线扫描天然分段！": "Diagonal scan splits naturally!", "沿斜面分力": "Parallel force",
    "沿梯度正方向（夹角 &phi; = 0&deg;）方向导数取最大值 |&nabla;": "along &nabla;f (&phi; = 0&deg;), directional derivative reaches max |&nabla;", "沿电场线电势降: 负电荷 Ep 升高": "Along E-field, V drops & -q Ep rises", "沿轴路径值": "Value along axis",
    "泊松": "Poisson", "法向定向 (+1上 / -1下)": "Normal (+1 up / -1 down)", "法向支持力:": "Normal N:", "法向支持力: 0.87 mg": "Normal N: 0.87 mg", "法向量 z 分量 (-1)": "Normal z (-1)",
    "注意分清母体标准差 &sigma; 与均值标准误 &sigma;/&radic;": "Distinguish population SD &sigma; from standard error &sigma;/&radic;", "泰勒多项式逼近与加减相消阶次检验图": "Taylor Polynomial Approximation & Cancellation Order Check",
    "泰勒逼近、收敛壁垒与加减相消检验仪": "Taylor Approximation, Convergence Barrier & Cancellation Lab", "泰勒高阶逼近、收敛壁垒与相消阶数判定": "Taylor Approximation, Singularity Wall & Cancellation Order",
    "洛伦兹力 f 始终垂直于速度 v（永不做功证明）": "Lorentz Force f Always Perpendicular to v (Zero Work Proof)", "洛伦兹力永不做功，只充当向心力：": "Lorentz force does zero work and acts purely as centripetal force:", "测": "Measure",
    "测E,r内接": "E,r Inner", "测E,r内接: E测=": "E,r Inner: Emeas=", "测E,r内接: E测准确, r测偏大": "E,r Inner: E exact, rmeas high", "测E,r外接": "E,r Outer", "测E,r外接: E测=": "E,r Outer: Emeas=",
    "测E,r外接: E测与r测双偏小": "E,r Outer: Emeas & rmeas low", "消费者剩余 CS 与经济贴现积分三维曲面": "Consumer Surplus & Discounted Cash-Flow 3D Integral",
    "混合积 [a b c] 与平行六面体/四面体体积": "Scalar Triple Product [a b c] & Parallelepiped Volume", "混用。": "confused.", "清空": "Clear", "渐近线 y=": "Asymptote y=", "渐近线:": "Asymptote:", "滑出时间": "Exit time",
    "滑动二维联合分布切片线": "Slide 2D joint slice line", "滑动切片线追踪穿入穿出积分限，比较非矩形相关性与卷积分段点": "Slide scan line to trace integration bounds, non-rectangular dependence & convolution kinks",
    "滑动时间 t 观测频闪轨迹与图像": "Scrub time t to observe strobe snapshots & motion plots", "滑轮组有效绳段计数、斜面效率与滚摆机械能条图": "Pulley rope segments, incline efficiency & pendulum energy bars",
    "滑轮组省力规律、机械效率与能量转化实验室": "Pulley Advantage, Mechanical Efficiency & Energy Conversion Lab", "滑轮组绕线 n=2..4": "Pulley Ropes n=2..4", "滚摆": "Pendulum", "滚摆下降 h =": "Pendulum drop h =",
    "滚摆下降过程重力势能转化为动能并伴随少许空气阻力热耗散，总机械能缓慢微降。": "As the pendulum descends, PE converts into KE with slight air-drag dissipation.", "滚摆动能势能转化": "Pendulum KE-PE conversion",
    "满足单调趋零的交错级数部分和在极限线上下交替逼近，截断误差严格不超过首被舍弃项 |": "Monotone alternating partial sums bracket the limit with error bounded by |",
    "演示 X型/Y型/极坐标射线穿入与穿出边界，偏心圆 θ∈[-π/2,π/2] 与面积微元 r dr dθ": "Type-X/Y/polar entry-exit bounds, offset circle θ∈[-π/2,π/2] & r dr dθ", "点": "point", "点 (1,1) 面积微元倍率": "Scale at (1,1)", "点乘 &nabla;": "dot &nabla;",
    "点电荷等势面": "Point-Charge Field", "热损耗": "Heat loss", "焦耳热 Q = F·x - 0.5·m·v_m²": "Joule heat Q = F·x - 0.5·m·vm²", "物": "object", "物块初速": "Block", "物理模型:": "Physics model:", "物重": "Load weight",
    "特征值 λ₁=": "Eigenvalues λ₁=", "特征值 λ₁=3.00, λ₂=1.00": "Eigenvalues λ₁=3.00, λ₂=1.00", "特征值:": "Eigenvalues:", "特征值: λ₁=3, λ₂=1": "Eigenvalues: λ₁=3, λ₂=1", "特征值谱": "Eigen-structure",
    "特征向量 Av = lambda*v 几何不变方向（非零铁律）": "Eigenvectors Av = λv: Invariant Directions (v ≠ 0)", "特征向量不变方向搜寻与幂迭代 Aᵏx₀ 轨迹": "Eigenvector Invariant Directions & Power Iteration Aᵏx₀", "特征向量满足": "Eigenvectors satisfy",
    "特征方向对齐与幂迭代收敛轨迹仪": "Eigenvector Alignment & Power Iteration Trajectory Lab", "特征方向对齐与幂迭代收敛轨迹图": "Eigenvector Alignment & Power Iteration Convergence",
    "特解曲线处处与所在处短棍相切": "Solution curve is tangent to every slope tick", "状态:": "Status:", "状态: 冲出误差带 (": "Status: Outside ε-band (", "状态: 滑动": "Status: Sliding", "状态: 满足极限误差带": "Status: Within ε-band",
    "状态: 满足误差带": "Status: Within ε-band", "独立矩形 [0,1]×[0,1]": "Indep. Square [0,1]x[0,1]", "独立矩形域": "Independent Square", "球半径 R": "Sphere R", "球径 rho": "Radius rho",
    "球面坐标系 (rho, phi, theta) 与锥截球体区域": "Spherical Coordinates (rho, phi, theta) & Cone-Sphere Cap", "理想电表": "Ideal Meters", "理想电表 (RA=0, RV=∞)": "Ideal meters (RA=0, RV=∞)", "理论最大 δ*(ε) =": "Max valid δ*(ε) =",
    "理论最大 δ*(ε) = 0.25": "Max valid δ*(ε) = 0.25", "理论最大 δ*(ε) = 0.31": "Max valid δ*(ε) = 0.31", "理论最大 δ*(ε) = 0.37": "Max valid δ*(ε) = 0.37", "理论最大 δ*(ε) = 0.44": "Max valid δ*(ε) = 0.44",
    "理论最大 δ*(ε) = 0.50": "Max valid δ*(ε) = 0.50", "理论标准误 σ/√n =": "Theoretical SE σ/√n =", "理论标准误 σ/√n = 0.316": "Theoretical SE σ/√n = 0.316", "瑞利商上界 lambda_max": "Rayleigh max λmax", "生热": "Heat",
    "生热 Q = f·Δs (非 f·x块)": "Heat Q = f·Δs (not f·xblk)", "电场线必垂直等势面指向低电势；正电荷顺电场线电势能降，负电荷顺电场线电势能升。": "Field lines cross equipotentials toward lower V; +q loses Ep while -q gains Ep.", "电容 C": "Capacitance C",
    "电容决定式": "Parallel-plate C", "电容器动态": "Capacitor Dynamics", "电容电荷 q=CBLv | 回路无稳定焦耳热": "Cap charge q=CBLv | no steady Joule heat", "电流 I": "Current I", "电源 E, r": "Source E, r",
    "电磁感应单双杆动力学与 v-t 曲线联动": "Single/Double-Rod Electromagnetic Induction & v-t Dynamics", "电磁感应单双杆动力学与能量电荷仪": "Electromagnetic Induction Rod Dynamics & Charge-Energy Lab",
    "电磁感应导轨模型与v-t渐近曲线": "Electromagnetic Rail Induction & v-t Asymptotes", "电荷量 q = NΔΦ / R总 (用平均值)": "Charge q = NΔΦ / Rtot (average)", "电荷量 q = ΔΦ/R | 焦耳热 Q = -W_安": "Charge q = ΔΦ/R | Heat Q = -Wmag",
    "电荷量守恒量": "Conserved charge", "电阻": "resistor", "的": "of", "的参数值；当支集边界依赖参数（如": "value; when support boundary depends on parameter (e.g.,", "的斜线扫描在": "diagonal scan at", "的落点；": "outcomes;",
    "的薄矩形。": "thin rectangles.", "的高杠杆点（最右端）对斜率具有强拉拽力，并使预测区间呈双曲线向外张开。": "high-leverage point (far right) strongly tilts the slope and flares the prediction band.", "目标 b": "Target b", "目标高": "Target y",
    "直线运动频闪追踪与 s-t / v-t 双图联动仪": "1D Stroboscopic Motion & Synced s-t / v-t Lab", "直观感受剪切等积不变性、负行列式定向翻转与 3×3 拉普拉斯按行展开": "Explore shear area invariance, negative-det flips & 3x3 cofactor expansion",
    "直觉图示（非证明）": "Intuition Diagram (Not a Proof)", "直角微元 dx × dy": "Cartesian dx x dy", "相似对角化 P^-1 A P = Lambda 与特征基伸缩": "Similarity Diagonalization P⁻¹ A P = Λ",
    "相位平移必提 &omega;": "Factor &omega; before shifting", "相关": "correlation", "相切/穿出右界警报!": "Tangency / exit alert!", "相合性 θ̂_n→θ 与 (n-1)/n 校正": "Consistency θ̂ₙ→θ & (n-1)/n", "相合性与 n-1": "Consistency",
    "相对划痕 Δs": "Relative slip Δs", "相对电动势 sin(theta)": "Rel. EMF sin(theta)", "相对磁通量 cos(theta)": "Rel. flux cos(theta)", "相对误差 =": "Rel. error =", "相对误差 = 0.0%": "Rel. error = 0.0%", "相平面阻尼螺旋轨线": "Damped phase spiral",
    "相消判定:": "Cancellation:", "相消判定: 阶数充足": "Cancellation: Sufficient order", "相消阶数判定": "Cancellation order", "省力必费距离": "Force gain trades distance", "真值": "True",
    "真值 θ=2.0 | 试探 θ_try=1.5": "True θ=2.0 | Trial θtry=1.5", "真值 μ = 0 (固定不变!)": "True μ = 0 (fixed!)", "真值=": "True=", "真实左移:": "True shift:", "真实平移: -0.52 rad": "True shift: -0.52 rad", "真实并集 V=": "True union V=",
    "真实并集体积 V =": "True union vol V =", "真实支集": "actual support", "真数须为正 · 指数反超幂函数": "Argument > 0 · Exp beats xⁿ", "真阳 P(+|D):": "TPR P(+|D):", "真阳 TP": "TP", "瞬时功率 P = f·v": "Power P = f·v", "瞬时速度 v =": "Inst. v =",
    "瞬时速度 v = 0.0 m/s": "Inst. v = 0.0 m/s", "矢量动量守恒": "Momentum conservation", "矩估计 2": "MoM 2", "矩估计 MoM 与极大似然 MLE 对比": "MoM vs MLE", "矩阵乘法": "Matrix mult", "矩阵元 a₁₂ (交叉项/2) =": "Entry a₁₂ (cross/2) =",
    "矩阵元 a₁₂ (交叉项/2) = 0.2": "Entry a₁₂ (cross/2) = 0.2", "矩阵元 a₁₂ (交叉项/2) = 0.5": "Entry a₁₂ (cross/2) = 0.5", "矩阵元 a₁₂ (交叉项/2) = 0.8": "Entry a₁₂ (cross/2) = 0.8", "矩阵元 a₁₂ (交叉项/2) = 1.0": "Entry a₁₂ (cross/2) = 1.0",
    "矩阵特征结构": "Eigen-preset", "矩阵秩 r(A)": "Rank r(A)", "矩阵第 1、2 列分别是基向量": "Columns 1 and 2 of A are images of basis vectors", "矩阵类型:": "Matrix type:",
    "矩阵线性变换、有向面积 det(A) 与 SVD 几何仪": "Matrix Transform, Signed det(A) Area & SVD Geometry Lab", "矩阵线性变换、有向面积 det(A) 与 SVD 几何图": "Matrix Transform, Signed Area det(A) & SVD Geometry",
    "矩阵高次幂 A^k x 收敛到马尔可夫稳态特征方向": "Matrix Powers Aᵏ x Converging to Markov Steady State", "确定研究对象物块与倾角 &theta;，画出竖直向下真实重力": "Isolate the block on incline &theta; and draw true vertical gravity", "碰前": "Pre-col",
    "碰前总动能 Ek": "Pre KE", "碰前总动量 p": "Pre p", "碰后": "Post-col", "碰后 Ek'+Q损": "Post Ek'+Q", "碰后: v1' = 2.00 m/s | v2' = 8.00 m/s": "Post: v1' = 2.00 m/s | v2' = 8.00 m/s", "碰后: v1\\' =": "Post: v1\\' =",
    "碰后总动量 p'": "Post p'", "磁场": "B-field", "磁感应强度 B": "B-field B", "禁点": "Forbidden", "离散临界 k=": "Discrete crit k=", "离散分布（二项/泊松）柱高之和为 1；连续分布（指数/正态/卡方/": "Discrete PMF heights sum to 1; continuous PDFs (Exp/Norm/χ²/",
    "离散近似和 S_n =": "Riemann sum Sₙ =", "离散近似和 S_n = 0.000": "Riemann sum Sₙ = 0.000", "离散重心平衡与力矩零和": "Discrete Fulcrum Balance", "离面 f=0": "Lift-off f=0",
    "种等可能结果，不放回删去对角线共": "equally likely outcomes; without replacement drops diagonal leaving", "秩": "Rank", "秩 r(A) =": "Rank r(A) =", "秩 r(A) = 2": "Rank r(A) = 2", "秩-零化度定理：输入维数": "Rank-Nullity: input dim",
    "积分上下限": "integration limits", "积分上限 =": "Upper limit =", "积分上限 = 1": "Upper limit = 1", "积分上限右移 &Delta;": "Shift upper limit by &Delta;", "积分下限 =": "Lower limit =", "积分下限 = x": "Lower limit = x",
    "积分函数 F(x) =": "Integral F(x) =", "积分函数 F(x) = 0.00": "Integral F(x) = 0.00", "积分域": "Domain", "积分域 D": "Domain D", "积分微元 dA = 0.5*r^2 dtheta": "Element dA = 0.5r² dθ", "积分限: [": "Limits: [",
    "移动测试点 x 检验端点收敛性": "Move test point x to inspect endpoint convergence", "稳态 y∞ =": "Steady y∞ =", "稳态圆轨: 高轨低速大周期 (v∝1/√r)": "Circular orbit: higher r => slower v, longer T", "稳态平衡 qE_H = qvB": "Balance qEH = qvB",
    "稳态平衡线": "Equilibrium", "空间向量的方向角与方向余弦平方和恒为 1": "3D Direction Angles & Sum of Squared Direction Cosines = 1", "空间平面点法式方程与直线对称式交点": "3D Plane Point-Normal Equation & Line Intersection",
    "空间曲线参数式与柱面投影柱面": "Parametric 3D Space Curve & Projecting Cylinder", "空间曲线弧长 ds 与旋转体侧面积微元 2*pi*y*ds": "Space Curve Arc Length ds & Surface Area 2πy ds", "空间曲线总弧长 L": "Total arc L", "穿入 / 穿出": "Entry / Exit",
    "穿入 → 穿出边界": "Entry → Exit bounds", "穿入→穿出定限": "Entry → Exit limits", "穿入下限 = 0": "Entry lower = 0", "穿入下限:": "Entry lower:", "穿出上限 = 2a·cosθ": "Exit upper = 2a·cosθ", "穿出上限:": "Exit upper:",
    "竖直圆周轻杆": "Vertical Rod", "竖直圆周轻绳": "Vertical String", "竖直轴 x =": "Vert. axis x =", "第": "Step", "第 2 步: 消去第 1 列下方": "Step 2: clear below col 1", "第0步: 增广阵 [A | E] 准备求逆": "Step 0: set up [A | I] for inversion",
    "第0步: 选 (1,1)=1 作首主元": "Step 0: pick (1,1)=1 as first pivot", "第1步: 化为上三角 REF": "Step 1: reduce to upper-triangular REF", "第1步: 消去第1列第2行": "Step 1: eliminate row 2 in col 1",
    "第2步: 右下主元恰为 1": "Step 2: lower-right pivot is 1", "第2步: 第2列全0,跳至第3列!": "Step 2: col 2 is zero, skip to col 3!", "第3步: 向上回代消去 2": "Step 3: back-substitute to clear 2",
    "第3步: 得 REF, 秩 r(A)=2": "Step 3: REF reached, rank r(A)=2", "第4步: 回代消去主元上方": "Step 4: clear above pivots", "第4步: 左侧已变为单位阵 E": "Step 4: left side is now identity I",
    "第5步: A⁻¹=[[3,-2],[-1,1]]": "Step 5: A⁻¹=[[3,-2],[-1,1]]", "第5步: x=(1,0,3)ᵀ+k(-2,1,0)ᵀ": "Step 5: x=(1,0,3)ᵀ+k(-2,1,0)ᵀ", "第一主成分能量占比": "PC1 variance share",
    "第一型曲面积分：一代二换三投影与曲面微元 dS": "Scalar Surface Integral & Area Element dS", "第一型空间曲线积分（对弧长 ds，无向性）": "Scalar Line Integral with Respect to Arc Length ds", "第一象限圆环": "Q1 Annulus", "第一象限圆环 1≤r≤2": "Q1 annulus 1≤r≤2",
    "第三平面高度": "Plane 3 height", "第二型曲面积分：有向曲面双侧定向与合一投影法": "Oriented Surface Flux Integral & Projection Method", "第二型空间曲线积分：有向路径与变力做功切向投影": "Vector Line Integral: Tangential Work Along Oriented Path",
    "等价于要求残差向量正交于列空间。": "is equivalent to requiring residual orthogonality to Col(A).", "等可能总数:": "Total outcomes:", "等可能总数: n(n-1) = 12": "Total outcomes: n(n-1) = 12",
    "等可能总数: n(n-1) = 20": "Total outcomes: n(n-1) = 20", "等可能总数: n(n-1) = 30": "Total outcomes: n(n-1) = 30", "等可能总数: n(n-1) = 6": "Total outcomes: n(n-1) = 6", "等可能总数: n² = 16": "Total outcomes: n² = 16",
    "等可能总数: n² = 25": "Total outcomes: n² = 25", "等可能总数: n² = 36": "Total outcomes: n² = 36", "等可能总数: n² = 9": "Total outcomes: n² = 9",
    "等宽光滑双杆合外力为零，动量守恒达共速后感应电流归零。": "Equal-width frictionless rods conserve total momentum; current vanishes at equal speed.", "等宽双杆动量守恒至共速": "Equal-width rods conserve p to sync", "等效 R_外:": "Rext:",
    "等效 R_外: 2.00 Ω": "Rext: 2.00 Ω", "等效外阻 R_外": "Equiv Rext", "等腰退化 (a=b)": "Isosceles (a=b)", "等轴透视垫圈 dx": "Isometric washer dx", "等高线梯度正交与方向导数投影仪": "Contour Gradient Orthogonality & Directional Derivative Lab",
    "等高线梯度正交与方向导数投影图": "Gradient Orthogonal to Contours & Directional Derivative", "算 (": "compute (", "类型:": "Type:", "类型: 实对称正交轴": "Type: Symmetric Ortho Axes",
    "精确化为微分斜率乘以区间宽，弓形区展示非线性弯曲带来的误差。": "to tangent slope times interval width; the shaded bow shows linearization error.", "精确积分 I =": "Exact I =", "精确积分 I = 0.637": "Exact I = 0.637",
    "精确等于上部直角三角形高 &Delta;": "equals the top right-triangle rise &Delta;", "系数 c": "Coeff c", "系数阵行列式 det(C)": "Det(C)", "累积面积变化率": "area accumulation rate", "纠偏 (n+1)/n·max=": "Unbiased (n+1)/n·max=",
    "纠偏 max·(n+1)/n=": "Unbiased max·(n+1)/n=", "红区 α=": "Red α=", "约束条件": "Constraints", "约束相切圆": "Constraint Circle", "级数是否收敛取决于": "convergence depends on", "纯旋转阵在实平面 ℝ": "Pure rotation in real plane ℝ",
    "线圈倾角 theta": "Coil tilt theta", "线性变换 Y=aX+b": "Linear Y=aX+b", "线性变换在基下的矩阵表示与核/值域几何": "Matrix of a Linear Map in a Basis & Kernel/Range Geometry",
    "线性变换矩阵列空间、行列式有向面积与 SVD 分解图": "Matrix Column Space, Signed Determinant Area & SVD Decomposition", "线性子空间交 W1 ∩ W2 与维数公式 dim(W1+W2)": "Subspace Intersection W1 ∩ W2 & Dimension Formula",
    "线性无关特征向量数": "Indep. eigenvectors", "线性纯净": "Clean Linear", "线性近似误差 |Δy-dy| =": "Approx error |Δy-dy| =", "线性近似误差 |Δy-dy| = 0.000": "Approx error |Δy-dy| = 0.000", "组": "groups",
    "组合 Var(X+Y) = 3.20": "Sum Var(X+Y) = 3.20", "组经验标准差 =": "trials empirical SD =", "组间差距": "Group gap", "终速 / 特征值": "Final v / λ", "终速 v_m = 8.00 m/s | a_0 = 4.00 m/s²": "Terminal vm = 8.00 m/s | a₀ = 4.00 m/s²",
    "终速 v_m = FR / (B²L²)": "Terminal vm = FR / (B²L²)", "终速 v_m = FR/(B²L²)": "Terminal vm = FR/(B²L²)", "终速 v_m=": "Term vm=", "经典 3-4-5": "Classic 3-4-5", "绕 x=": "around x=", "绕 y=": "around y=",
    "绝对误差 |R_n(x₀)| =": "Abs error |Rₙ(x₀)| =", "绝对误差 |R_n(x₀)| = 0.000": "Abs error |Rₙ(x₀)| = 0.000", "统一：": "Unify:", "统计四分位箱线图与放回/不放回概率矩阵": "Quartile Boxplot & With/Without-Replacement Outcome Matrix",
    "统计查表常用上侧 &alpha; 分位数（右尾面积为 &alpha;），双尾检验时单侧尾部面积为 &alpha;/2。": "Tables commonly use upper &alpha; quantiles (right tail = &alpha;); two-tailed tests put &alpha;/2 in each tail.",
    "统计箱线图与放回/不放回概率树": "Quartile Boxplot & Sampling Probability Matrix", "统计箱线图与概率列表格树状图": "Quartile Boxplot & Outcome Grid Lab", "绳段数": "Segments", "绳端/位移 s =": "Rope / disp s =",
    "绳端移动 s = nh = 7.5 m": "Rope travel s = nh = 7.5 m", "维无法到达": "dim is unreachable", "绿线=命中 · 红线=漏失": "Green=Hit · Red=Miss", "缩放": "Scale", "缺陷 Jordan 块": "Defective Jordan Block", "罕见病 1%": "Rare Disease 1%",
    "罗尔: f(a)=f(b) ⇒ f′(ξ)=0": "Rolle: f(a)=f(b) ⇒ f′(ξ)=0", "罗尔定理": "Rolle's Thm", "罗尔定理是拉格朗日中值定理在": "Rolle's theorem is Lagrange MVT in the",
    "置信区间覆盖率与假设检验 α/β 功效对偶仪": "Confidence Interval Coverage & α/β Hypothesis-Test Power Lab", "置信区间覆盖率与假设检验 α/β 功效对偶图": "CI Coverage & α/β Hypothesis-Testing Power Duality",
    "置信区间覆盖率频率学派解释与两类错误功效跷跷板图": "Frequentist CI Coverage & Type I/II Error Power Seesaw", "置信水平 95% 并非“真值有 95% 概率落在此区间”，而是": "95% confidence does NOT mean 95% chance the parameter lies in one realized interval; rather",
    "而不改变动滑轮重，额外功不变而有用功增大，机械效率": "without changing pulley weight keeps extra work fixed while useful work grows, raising efficiency", "耦合项 k (|k|<2 正定)": "Coupling k (|k|<2 PD)",
    "联动割线逼近、罗尔/拉格朗日/柯西中值切线平行与线性增量误差带": "Secant limit, Rolle/Lagrange/Cauchy parallel tangents & differential error",
    "联动力矩平衡、Var=E(X²)-[E(X)]²、柯西发散、切比雪夫上界与 ρ=0 二次相依": "Moment fulcrum, Var=E(X²)-[E(X)]², Cauchy divergence, Chebyshev & ρ=0 quadratic dependence",
    "联动对数似然斜率、U(0,θ) 边界极大值与 2X̄ 冲突、MSE 靶图及 n-1 贝塞尔校正": "Log-likelihood slope, U(0,θ) max(Xi) vs 2X̄, MSE target & n-1 Bessel correction",
    "联动残差最小化、SST=SSR+SSE、高杠杆预测带双曲线与单因素 ANOVA 右尾 F 检验": "Residual minimization, SST=SSR+SSE, leverage bands & one-way ANOVA F-test", "联合分布域:": "Joint domain:", "股 b": "Leg b", "自变量": "argument", "自由度 =": "df =",
    "自由系数 k": "Free coeff k", "至": "to", "范围切不可错写成 [0, 2&pi;] 或 [0, &pi;]，否则算出负半径。": "must not be written as [0, 2&pi;] or [0, &pi;], which would yield negative radii.",
    "莱布尼茨余项 |R_N| ≤ a_(N+1)": "Leibniz bound |RN| ≤ a(N+1)", "落入 Null(": "lies in Null(", "落入误差带 ✓": "Inside ε-band ✓", "蓝柱=原点矩 A_k | 橙柱=中心矩 B_k": "Blue=Raw Aₖ | Orange=Central Bₖ",
    "虚线: 单位方阵面积 = 1": "Dashed: unit square area = 1", "虚线: 基波 y=sin(x)": "Dashed: base y=sin(x)", "虚线为 N(0,1), t 尾更厚": "Dashed N(0,1); t has heavier tails",
    "虽无偏但方差不趋于零，故不相合。": "is unbiased yet its variance does not vanish, so it is inconsistent.", "螺旋半径 R": "Helix R", "螺距": "Pitch", "螺距 h": "Pitch h",
    "行作拉普拉斯展开，可最大限度消减 2&times;2 余子式计算量。": "row minimizes the number of 2x2 cofactor determinants.", "行列式": "Determinant", "行列式 det(A)": "Determinant det(A)",
    "行列式剪切等积变形与 3x3 拉普拉斯按行余子式展开": "Determinant Shear Invariance & 3x3 Cofactor Expansion", "行列式有向面积/体积、剪切不变性与余子式展开": "Determinants: Signed Area/Volume, Shear & Cofactors",
    "行列式有向面积、剪切不变性与按行余子式展开图": "Determinant Signed Area, Shear Invariance & Row Cofactor Expansion", "行数": "Rows", "衔接差 f(1⁺)−f(1⁻)": "Gap f(1+)-f(1-)", "衔接点断裂下降 (k=0)": "Jump down (k=0)", "补空间 dim =": "Complement dim =",
    "表阻误差:": "Meter bias:", "表阻误差: 理想电表 (RA=0, RV=∞)": "Meter bias: Ideal meters (RA=0, RV=∞)", "表阻误差模式:": "Meter mode:", "被积函数 f(x) =": "Integrand f(x) =", "被积函数 f(x) = 0.00": "Integrand f(x) = 0.00",
    "西尔维斯特惯性定理：正负惯性指数 (p, q) 合同不变量": "Sylvester's Law of Inertia: Congruence Invariant (p, q)", "要求左列分块 = 右行分块": "left col blocks = right row blocks", "覆盖率仪表": "Coverage Gauge", "视窗上限": "xmax", "视角预设": "View Presets",
    "角频率 &omega;:": "Freq &omega;:", "解方程组 [": "Solve [", "警告: 2X̄ < max(Xi) MoM不可行!": "Warn: 2X̄ < max(Xi) MoM infeasible!", "警告: v < √gR 绳松弛脱轨!": "Warn: v < √gR string goes slack!", "评估点": "Eval x₀", "试探": "Trial",
    "试探截距": "Trial int", "试探斜率": "Trial slope", "试探斜率 ℓ'(θ) =": "Trial slope ℓ'(θ) =", "试探斜率 ℓ'(θ) = 0.00": "Trial slope ℓ'(θ) = 0.00",
    "试探电荷 +q: 沿电场线移向低电势 Ep 减小 (W>0)": "Test +q: moving along E toward lower V lowers Ep (W>0)", "试探电荷 -q: 沿电场线移向低电势 Ep 增大 (W<0)": "Test -q: moving along E toward lower V raises Ep (W<0)",
    "试探电荷 -q: 沿电场线移向低电势时 Ep 增大 (电场力做负功)": "Test -q: moving along E toward lower V increases Ep (W<0)", "试探电荷:": "Test q:", "试探电荷: +q (正)": "Test q: +q (pos)", "试探电荷: -q (负)": "Test q: -q (neg)", "误差=": "err=",
    "误差噪声": "Noise", "误差带 &epsilon;:": "Band &epsilon;:", "误差带 ε": "Band ε", "误差带判定": "Band Check", "调和级数": "Harmonic", "调整 ANOVA 组间差距": "Adjust ANOVA between-group gap", "调整 p-级数幂指数 p": "Adjust p-series exponent p",
    "调整x轴视窗": "Adjust x-axis max", "调整一类错误概率 alpha": "Adjust Type I error alpha", "调整二次型系数 a11": "Adjust quadratic entry a11", "调整二次型系数 a22": "Adjust quadratic entry a22", "调整二阶阻尼比 zeta": "Adjust damping ratio zeta",
    "调整介电常数 εr": "Adjust dielectric constant εr", "调整传送带速度": "Adjust belt speed", "调整传送带长度": "Adjust belt length", "调整假阳性误报率": "Adjust false-positive rate", "调整先验概率百分比": "Adjust prior probability %",
    "调整入射角 α": "Adjust incidence angle α", "调整分割数 n": "Adjust subdivisions n", "调整分布中心参数 mu": "Adjust distribution mean mu", "调整分布主参数 p1": "Adjust distribution param p1", "调整分布副参数 p2": "Adjust distribution param p2",
    "调整切比雪夫倍数 k": "Adjust Chebyshev factor k", "调整切点 x0": "Adjust tangency point x0", "调整初始纵坐标 y0": "Adjust initial y0", "调整初速 v1": "Adjust initial speed v1", "调整初速 v2": "Adjust initial speed v2",
    "调整初速度 v0": "Adjust initial speed v0", "调整剪切或行分量系数 k": "Adjust shear/row factor k", "调整割线步长 h": "Adjust secant step h", "调整加速度或乙车速差": "Adjust acceleration or speed diff", "调整动态平衡拉力偏角": "Adjust pull angle alpha",
    "调整动摩擦因数": "Adjust kinetic friction mu", "调整动点 x0": "Adjust point x0", "调整原函数垂直平移常数 C": "Adjust vertical shift constant C", "调整原始斜向量夹角 theta": "Adjust skew vector angle theta", "调整参数 a": "Adjust parameter a",
    "调整右端点 b": "Adjust right endpoint b", "调整回路总电阻 R": "Adjust total resistance R", "调整基点横坐标 x0": "Adjust base x0", "调整基点纵坐标 y0": "Adjust base y0", "调整增长率或方程系数 k": "Adjust growth rate k",
    "调整备择假设真实效应量 delta": "Adjust alternative shift delta", "调整外层扫描坐标位置": "Adjust outer scan position", "调整尾部概率 alpha": "Adjust tail probability alpha", "调整左端点 a": "Adjust left endpoint a",
    "调整幂迭代步数 k": "Adjust power-iteration steps k", "调整底数 a": "Adjust base a", "调整总体真参数 theta_true": "Adjust true parameter θtrue", "调整总球数": "Adjust total count n", "调整恒定外力 F": "Adjust constant force F",
    "调整控制半径 delta": "Adjust radius delta", "调整提升高度或下落高度 h": "Adjust height h", "调整摩擦因数": "Adjust friction mu", "调整斜面倾角": "Adjust incline angle", "调整方向角 alpha": "Adjust direction angle alpha",
    "调整旋转轴位置 c": "Adjust rotation axis c", "调整显著性水平 alpha 百分比": "Adjust significance level alpha %", "调整最小二乘目标向量高度": "Adjust target vector height by", "调整末端增量微元宽度": "Adjust differential width dx",
    "调整样本容量 n": "Adjust sample size n", "调整样本量 n": "Adjust sample size n", "调整每组样本量 n": "Adjust group sample size n", "调整泰勒展开阶数 n": "Adjust Taylor order n", "调整灵敏度真阳性率": "Adjust true-positive rate",
    "调整物块初速": "Adjust block initial speed", "调整电容器板间距 d": "Adjust plate spacing d", "调整电阻R1": "Adjust resistor R1", "调整电阻R2": "Adjust resistor R2", "调整相关系数 rho": "Adjust correlation rho",
    "调整矩阵元素 a": "Adjust matrix entry a", "调整矩阵元素 b": "Adjust matrix entry b", "调整矩阵元素 c": "Adjust matrix entry c", "调整矩阵元素 d": "Adjust matrix entry d", "调整矩阵列数 n": "Adjust matrix columns n",
    "调整矩阵秩 r": "Adjust matrix rank r", "调整矩阵行数 m": "Adjust matrix rows m", "调整矩阵非对角元 a12": "Adjust off-diagonal a12", "调整碰撞恢复系数 e": "Adjust restitution e", "调整磁感应强度 B": "Adjust magnetic field B",
    "调整离散尺度 sigma": "Adjust scale sigma", "调整积分上限 x": "Adjust upper limit x", "调整粒子速率与半径 R": "Adjust particle speed/radius scale", "调整行倍乘系数 c": "Adjust row multiplier c", "调整评估点 x0": "Adjust evaluation point x0",
    "调整试探参数 theta_try": "Adjust trial parameter θtry", "调整试探回归截距": "Adjust trial intercept", "调整试探回归斜率": "Adjust trial slope", "调整误差半径 epsilon": "Adjust tolerance epsilon", "调整质量 m1": "Adjust mass m1",
    "调整质量 m2": "Adjust mass m2", "调整质量偏斜度 skew": "Adjust mass skewness", "调整速度 v": "Adjust speed v", "调整部分和截断项数 N": "Adjust partial-sum terms N", "调整重物重力大小": "Adjust load weight", "调整随机误差尺度": "Adjust noise scale",
    "调整额外功来源动滑轮重或摩擦": "Adjust pulley weight / extra work", "调整高度或半径": "Adjust height or radius", "调整高杠杆异常点偏移": "Adjust leverage outlier y",
    "调节 2×2 矩阵元素观察网格变形、行列式正负定向与 kⁿ 倍率定律": "Adjust 2x2 entries to inspect grid distortion, det orientation & kⁿ scaling", "调节 A, ω, φ 并对比先平移/先伸缩双路径，根治漏提 ω 误区": "Vary A, ω, φ and compare shift-first vs scale-first paths",
    "调节二次型矩阵元与非对角半值 a₁₂，对比正交旋转保特征值与合同变换保惯性指数": "Adjust matrix entries & a₁₂ to compare orthogonal rotation vs congruence", "调节初相 φ": "Adjust phase φ",
    "调节初速、带速、摩擦因数与带长，实时求解共速拐点与生热面积差": "Vary speeds, friction & length to compute sync kink & slip heat area",
    "调节展开阶数 n 与评估点 x₀，对比余项缩减、ln(1+x) 收敛半径与相消伪零陷阱": "Vary Taylor order n & x₀ to explore remainder decay & cancellation traps",
    "调节底数 a 与视窗上限，观察镜像对称、真数域与指数增长反超": "Vary base a & window to observe inverse symmetry, domain & growth race", "调节振幅 A": "Adjust amplitude A",
    "调节母体类型与样本量 n，观察样本均值直方图如何正态化并按 1/√n 收窄": "Vary population & sample size n to watch the sample mean converge via 1/√n",
    "调节矩阵维度 (m, n) 与秩 r，实时联动零空间、列空间维数与最小二乘残差": "Vary (m, n) & rank r to sync nullspace/column-space dims & OLS residuals", "调节角频率 ω": "Adjust angular freq ω",
    "调节质量、带符号速度与恢复系数 e，验证矢量动量守恒与动能损失极值": "Vary masses, signed velocities & restitution e to verify momentum & KE loss", "贝叶斯单位正方形面积占比与逆概率图": "Bayes Unit-Square Area & Inverse Probability",
    "贝叶斯单位正方形面积图与逆概率对比器": "Bayes Unit-Square & Inverse Probability Lab", "贝叶斯单位正方形马赛克与阳性拆条": "Bayes Unit-Square Mosaic & Positive Strip", "负定椭圆 (Δ₁<0, Δ₂>0)": "Neg-def ellipse (Δ₁<0, Δ₂>0)",
    "负相关对冲": "Negative-Corr Hedge", "质量": "Mass", "赫尔维茨正定判据：实对称阵正定当且仅当各阶顺序主子式全大于零（&Delta;": "Sylvester's criterion: symmetric A is positive definite iff all leading minors exceed 0 (&Delta;",
    "赵爽弦图与勾股面积恒等式": "Zhao Shuang Diagram & Pythagorean Area Identity", "足够大时，指数函数": "is large enough, exponential", "距稳态偏差": "Dist to steady state", "路径 A（先平移后伸缩）：sin": "Path A (shift then scale): sin",
    "路径 B（先伸缩后平移）：sin": "Path B (scale then shift): sin", "路径A: 先平移再伸缩": "Path A: Shift then Scale", "路径B: 先伸缩再平移": "Path B: Scale then Shift", "路径参数 t": "Path param t", "路端电压 U": "Terminal V U",
    "路端电压 U:": "Terminal U:", "路端电压 U: 8.00 V": "Terminal U: 8.00 V", "跳跃无解": "Jump Discont.", "跳跃间断": "Jump Gap",
    "跳跃间断左右差为 1.0，一旦 &epsilon; &lt; 0.5 无论如何缩小 &delta; 都会冲出误差带，故极限不存在。": "Jump discontinuity has gap 1.0; for &epsilon; &lt; 0.5 no &delta; keeps the band inside, so the limit DNE.", "车速差/加速度:": "Accel / dv:",
    "轨迹相位 phi": "Phase phi", "轨道半径": "Orbit r", "转动 θ 对齐特征线": "Rotate θ to eigen-line", "转动惯量": "Inertia", "转动输入角 &theta; 直到": "Rotate input angle &theta; until",
    "轴下方为负）；求旋转体体积须据微元垂直/平行于轴选垫圈法或柱壳法，偏置轴需加距离 |": "axis is negative); choose washer vs shell by element orientation to axis, shifting radius by |",
    "轴下方的矩形贡献负值，故净积分小于总几何面积。": "below the axis contributes negatively, making net integral less than total area.", "轴线": "axis", "轻杆 (v≥0)": "Rigid Rod (v≥0)", "轻杆在最高点当": "At top of rod, when",
    "轻杆提供向上支持力 N/m=": "Rod pushes up N/m=", "轻杆提供向下拉力 T/m=": "Rod pulls down T/m=", "轻杆最高点 v_min = 0 (临界 √gR=": "Rod top vmin = 0 (thresh √gR=", "轻绳 (v≥√gR)": "String (v≥√gR)",
    "轻绳最高点 v_min = √(gR) =": "String top vmin = √(gR) =", "轻绳通过最高点: T/m =": "String clears top: T/m =", "辅助线沙盒工具": "Auxiliary Construction Sandbox", "输入 ℝ": "Input ℝ",
    "输入 ℝⁿ 到输出 ℝᵐ 弧形映射箭、垂直正交角标与维度比例联动": "Input ℝⁿ to Output ℝᵐ mapping arcs, right-angle markers & dimension bars", "输入空间 ℝ³ (dim=3)": "Input ℝ³ (dim=3)", "输入角 &theta;:": "Input &theta;:", "输入角 θ =": "Input θ =",
    "输入角 θ = 20°": "Input θ = 20°", "输入角 θ = 25°": "Input θ = 25°", "输入角 θ = 30°": "Input θ = 30°", "输入角 θ = 35°": "Input θ = 35°", "输入角 θ = 40°": "Input θ = 40°", "输入角 θ = 45°": "Input θ = 45°",
    "输入角 θ = 60°": "Input θ = 60°", "输出 ℝ": "Output ℝ", "输出空间 ℝ³ (dim=3)": "Output ℝ³ (dim=3)", "边界 max=": "Bound max=", "边缘 / 卷积密度": "Marginal / Conv PDF", "边缘密度 = 1.00": "Marginal area = 1.00",
    "边缘密度 f_X(x)": "Marginal fX(x)", "边缘密度 f_Y(y)": "Marginal fY(y)", "边缘密度曲线": "Marginal curve", "边缘方向:": "Marginal:", "运动小车频闪直道与 s-t v-t 双图面积斜率联动": "Stroboscopic Track & Synced s-t / v-t Motion Lab",
    "远离均值": "far from mean", "连抽 500 组": "Draw 500", "连抽 500 组样本均值": "Draw 500 sample means", "连线": "Segment", "连续 f=x+1": "Cont. f=x+1", "连续密度 f_max 可大于 1!": "Continuous PDF fmax can exceed 1!",
    "迭代步数 k": "Iterations k", "迭代步进 +1": "Step +1", "追及问题中乙车从超前位置匀速出发，两车": "In a chase problem with car B starting ahead at constant speed, both", "追及间距 Δs =": "Gap Δs =", "退化半定/零阵": "Singular / semidefinite",
    "选定正方向，反向速度（包括轻撞重反弹）必带负号代入动量守恒。": "Fix a positive axis; reversed velocities (including rebounds) enter momentum conservation with minus signs.", "选择": "Select", "选择二元曲面与等高线族": "Select surface & contour family",
    "选择二维矩阵特征结构预设": "Select 2x2 eigen-structure preset", "选择二维联合分布支集形状": "Select 2D joint support shape", "选择二重积分区域形状": "Select double-integral region", "选择典型分布或反例预设": "Select distribution or counterexample",
    "选择分位数尾部方向": "Select quantile tail direction", "选择分块矩阵与伴随模式": "Select block matrix or adjugate mode", "选择功与机械能装置模式": "Select work-energy apparatus mode", "选择原函数与积分定理模式": "Select antiderivative / FTC mode",
    "选择四基本子空间或三维张成视图": "Select Four Subspaces or 3D span view", "选择回归分析与单因素方差分析模式": "Select OLS regression or ANOVA mode", "选择增广矩阵求解或伴随初等行求逆": "Select [A|b] solve or [A|I] inverse",
    "选择子区间样本点规则": "Select Riemann sample rule", "选择常微分方程类型": "Select ODE model", "选择微分与中值定理模式": "Select derivative / MVT mode", "选择总体分布模型": "Select population distribution",
    "选择拉普拉斯按行展开行号": "Select cofactor expansion row", "选择散点结构与均值实验预设": "Select scatter / ANOVA preset", "选择有界磁场边界形状": "Select magnetic field boundary", "选择期望方差与数字特征模式": "Select moment/covariance mode",
    "选择极限函数类型": "Select limit function type", "选择正交化与最小二乘模式": "Select Gram-Schmidt or OLS mode", "选择母体总体分布": "Select population family", "选择求边缘密度方向": "Select marginalization axis",
    "选择点估计与评价准则模式": "Select estimator criterion mode", "选择积分次序或极坐标": "Select integration order / polar", "选择纠偏与方差分母口径": "Select biased vs unbiased denominator", "选择级数判别模型": "Select series test mode",
    "选择线性变换与行列式视图": "Select linear transform / det view", "选择经典概率分布族": "Select probability distribution", "选择置信水平": "Select confidence level", "选择行列式几何与展开模式": "Select determinant / cofactor mode",
    "选择贝叶斯面积块经典场景": "Select Bayes scenario preset", "选择运动学图像模式": "Select kinematics mode", "选择高斯消元步骤": "Select Gaussian elimination step", "选择麦克劳林展开函数": "Select Maclaurin function",
    "选择黎曼和或旋转体微元模式": "Select Riemann sum or revolution mode", "透视/正交": "Persp/Ortho", "逐步趋近主特征轴 λ₁": "Converges to dominant axis λ₁", "递减 (0<a<1)": "Decreasing (0<a<1)", "递增 (a&gt;1)": "Increasing (a&gt;1)",
    "递增 (a>1)": "Increasing (a>1)", "通项 a_N =": "Term aN =", "通项 a_N = 0.000": "Term aN = 0.000", "速度与B夹角": "Angle(v, B)", "速度垂线定圆心": "Perp-to-v Center", "速度翻越 √(gR)=": "Clears top √(gR)=", "速率 v": "Speed v",
    "速率收窄。": "rate.", "部分和 S_N =": "Partial sum SN =", "部分和 S_N = 0.000": "Partial sum SN = 0.000", "部分和 S_N 轨迹、交错余项上界与收敛域端点状态": "Partial sums SN, alternating remainder bound & interval endpoints",
    "部分和数列": "Partial Sums", "配方法一般合同": "Congruence", "重复抽样构造区间约 95% 会覆盖真值": "under repeated sampling, ~95% of realized CIs cover the true mean", "重心": "center of mass", "重心力矩平衡": "Fulcrum Balance",
    "重抽 50 组": "Resample 50", "重新抽样 50 组置信区间": "Resample 50 confidence intervals", "重置": "Reset", "重置 Reset": "Reset", "错值": "Wrong", "镜像翻转(-)": "Reflected (-)", "镜像翻转定向 (det < 0)": "Reversed orientation (det < 0)",
    "闭区间 [−2, 3] 极值与端点值比对求全局最值": "Global Extrema on Closed Interval [-2, 3]: Interior vs Endpoints", "闭合电路串并联与伏安法测E,r表阻误差": "Series/Parallel Circuits & Meter Resistance Systematic Bias",
    "闭合电路欧姆定律与伏安法/测E,r表阻误差": "Ohm's Law & Meter-Resistance Systematic Error Lab", "闭合电路欧姆定律与伏安法表阻系统误差": "Closed-Circuit Ohm's Law & Meter Bias", "闭合电路：": "Circuit:", "阶数": "Order", "阶数 n =": "Order n =",
    "阶数 n = 3": "Order n = 3", "阶数 n = 4": "Order n = 4", "阶数 n = 5": "Order n = 5", "阶数 n = 6": "Order n = 6", "阶数不足 (会漏 x³/6)": "Order too low (misses x³/6)", "阶数充足": "Sufficient order",
    "阶方阵数乘满足 det(": "n x n scalar mult satisfies det(", "阶段:": "Stage:", "阶段: 2 / 4": "Stage: 2 / 4", "阶段: 3 / 3": "Stage: 3 / 3", "阻尼 &zeta;:": "Damping &zeta;:", "随": "varies with",
    "随 &theta; &rarr; 0 趋近 0；动态平衡三力封闭三角形中": "approaches 0 as &theta; &rarr; 0; in the closed force triangle,", "随之提高。": "increases accordingly.", "随机的是每次区间, μ=0 固定": "Interval varies randomly, μ=0 fixed",
    "雅可比因子": "Jacobian", "雅可比因子 =": "Jacobian =", "雅可比因子 = r": "Jacobian = r", "零点存在定理：连续 + 异号 (f(a)·f(b)<0) 至少一零点": "Intermediate Value Theorem: Continuous + Sign Change => Root", "零空间维数 n - r(A)": "Nullity n - r(A)",
    "需缩小 δ": "Shrink δ", "霍尔效应导体板三维载流子偏转与电势差 UH": "3D Hall Effect Carrier Deflection & Hall Voltage UH", "静止 (f=合外力)": "Static (f = net force)",
    "静水侧压力分布曲面与薄片质心三维模型": "Hydrostatic Pressure Distribution & 3D Lamina Centroid", "静电场等势面与平行板电容器动态沙箱": "Electrostatic Equipotentials & Capacitor Sandbox",
    "静电场等势面与平行板电容器恒 Q / 恒 U 沙箱": "Electrostatic Equipotentials & Const-Q / Const-U Capacitor Lab", "非弹性碰撞 (e =": "Inelastic (e =", "非矩形支集必然不独立": "Non-rectangular support implies dependence", "非线性陷阱": "Nonlinear Trap",
    "非齐次通解 x = eta* + Null(A) 仿射平移几何": "Nonhomogeneous Solution x = eta* + Null(A) Affine Shift", "面积 s =": "Area s =", "面积 s = 0.0 m": "Area s = 0.0 m", "面积为梯形。": "area is trapezoidal.", "面积增量 ΔA ≈": "Area inc ΔA ≈",
    "面积增量 ΔA ≈ f(x)Δx = 0.00": "Area inc ΔA ≈ f(x)Δx = 0.00", "面积守恒 ∫ =": "Conserved area ∫ =", "面积导数 F'(x) = f(x)": "Area deriv F'(x) = f(x)", "面积微元放大": "Element Zoom", "面积等价: ∫vdt =": "Area: ∫vdt =",
    "面积缩放 σ₁·σ₂ = |det| =": "Area scale σ₁·σ₂ = |det| =", "顶点": "Vertex", "顶点面积微元倍率": "Vertex area scale", "顶端": "Top", "顶面最大高": "Max roof z", "项:": "Terms:", "顺序主子式 Delta2": "Minor Delta2",
    "顺序主子式 Δ₁=": "Leading minors Δ₁=", "顺序主子式 Δ₁=2.0, Δ₂=2.75": "Leading minors Δ₁=2.0, Δ₂=2.75", "顺序主子式 Δ₁=2.0, Δ₂=3.00": "Leading minors Δ₁=2.0, Δ₂=3.00", "顺序主子式 Δ₁=2.0, Δ₂=3.36": "Leading minors Δ₁=2.0, Δ₂=3.36",
    "顺序主子式 Δ₁=2.5, Δ₂=2.75": "Leading minors Δ₁=2.5, Δ₂=2.75", "顺序主子式 Δ₁=2.8, Δ₂=1.08": "Leading minors Δ₁=2.8, Δ₂=1.08", "须先从小到大排序。": "must be sorted ascending first.",
    "频闪运动小车与 s-t 斜率、v-t 面积等价实时联动": "Strobe Car Motion Synced with s-t Slope & v-t Area", "频闪间隔 1.0 s": "Strobe dt = 1.0 s", "额外": "Extra", "额外功": "Extra W", "马鞍面 (k=-1)": "Saddle (k=-1)", "驻点": "Stationary",
    "驻点 x=1.5 左右导数皆 >=0 (无极值)": "At x=1.5 both sides have f'>=0 (no extremum)", "驻点不变号": "Stationary (No Flip)", "驻点左右不变号则不是极值点": "No sign change across stationary pt => not an extremum", "验证": "Verify",
    "高噪声": "High Noise", "高差 |z - 1.8|": "Gap |z - 1.8|", "高度": "Height", "高度/半径": "h / r", "高斯散度定理与斯托克斯旋度定理三维通量/环量直觉": "Gauss Divergence & Stokes Curl Theorems: 3D Flux & Circulation",
    "高斯消元 REF 到 RREF 步进矩阵图": "Gaussian Elimination Stepper: REF to RREF", "高斯消元与行最简形 RREF 步进器": "Gaussian Elimination & RREF Stepper", "高杠杆与双曲线预测带": "High Leverage & Hyperbolic Prediction Band",
    "高杠杆与预测带": "Leverage & Band", "高杠杆异常": "Leverage Outlier", "高轨低速大周期": "Higher orbit: slower & longer T", "黎曼和": "Riemann Sum", "黎曼和 n=": "Riemann n=",
    "黎曼和与旋转体微元剖视图": "Riemann Sums & Solids of Revolution Cross-Sections", "黎曼和细分与旋转体垫圈/柱壳微元视图": "Riemann Sum & Washer/Shell Revolution Elements",
    "齐次方程组 Ax=0 核空间（两平面交线 Null(A)）": "Homogeneous System Ax=0 Nullspace (Line of Two Planes)", "（不画下滑力）。": "(never draw a separate sliding force).", "（分母": "(denominator",
    "（只要求全积分等于 1）；": "(only total integral = 1 is required);", "（惯性定理）。": "(Sylvester's law of inertia).",
    "（方向不变只做伸缩）；实对称矩阵不同特征值对应的特征向量恒": "(fixed direction, scaled only); eigenvectors for distinct eigenvalues of a symmetric matrix are always", "（等价于左乘可逆阵": "(equivalent to left-multiplying by invertible",
    "）时 Null(": "), Null(", "）曲线下总面积恒为 1。": ") total area under curve equals 1.", "），严禁对列作线性组合。": "); never apply column operations.", "，下部浅色微元条面积": "; bottom shaded strip area",
    "，使 &alpha; 与 &beta; 同时下降，功效 1 &minus; &beta; 升高。": "lowers both &alpha; and &beta;, raising power 1 &minus; &beta;.", "，切忌把": "; never confuse", "，切忌把检测灵敏度": "; never equate test sensitivity",
    "，加速度减至 0。": ", dropping acceleration to 0.", "，动能变化量乘以对地位移": ", while ΔKE involves ground displacement", "，即可得": ", yielding", "，必在开区间内至少一处": ", at least one interior point has",
    "，总焦耳热由能量守恒求。": "; total Joule heat follows from energy conservation.", "，摩擦生热": ", friction heat", "，故必乘雅可比因子": ", requiring Jacobian factor", "，方差是绕重心的": ", while variance is the",
    "，极限照常存在。": ", the limit still exists.", "，构成 QR 分解矩阵": ", forming the QR matrix", "，棒做匀加速": ", rod accelerates uniformly", "，竖直": ", vertical",
    "，而缺陷阵只有 1 根特征线不能对角化。": ", whereas a defective matrix has only 1 eigen-line and cannot be diagonalized.", "，输出维数": ", output dim", "：先伸缩为 sin(&omega;": ": first scale to sin(&omega;",
    "：剪切变换保持底高与体积绝对不变，某行乘": ": shear preserves base, height & volume; scaling a row by",
    "：单边进出对称，偏向角严格等于圆心角 &theta;（弦切角的 2 倍），时间": ": straight-edge entry/exit symmetry makes deflection equal central angle &theta; (2x chord angle), time", "：安培力冲量": ": magnetic impulse",
    "：样本量翻 4 倍，离散度才减半！": ": 4x sample size halves the spread!", "：电压表接电源外侧使": ": outer voltmeter biases", "；任何实矩阵均可分解为旋转": "; any real matrix factors into rotation", "；偏心圆 (": "; offset circle (",
    "；切比雪夫不等式仅靠方差即给出全部分布通用的尾部上界，而相关系数": "; Chebyshev gives a universal tail bound from variance alone, while correlation", "；副对角分块阵求逆时，": "; for anti-diagonal block inversion,",
    "；单因素方差分析仅采用右尾": "; one-way ANOVA uses only the right-tail", "；卷积": "; convolution", "；去心条件 0 &lt; |": "; punctured condition 0 &lt; |", "；双车同速瞬间距离取极值。": "; extremum separation occurs at equal speeds.",
    "；含参求单调须比较两根大小及是否在定义域内。": "; parametric monotonicity must compare root order & domain.", "；固定": "; fixing", "；幂级数在 (-": "; power series on (-", "；最小二乘解": "; least-squares solution",
    "；正交旋转保留特征值，一般合同只保正负惯性指数 (": "; orthogonal rotation preserves eigenvalues, congruence preserves inertia (", "；行空间与零空间严格正交。": "; row space and nullspace are strictly orthogonal.",
    "等温": "Isothermal", "等压": "Isobaric", "等容": "Isochoric", "绝热": "Adiabatic", "卡诺循环": "Carnot Cycle", "p-V 曲线:": "p-V Curve:",
    "Q = ΔU + W外": "Q = ΔU + Wext", "吸热": "Heat in", "放热": "Heat out", "卡诺循环 (闭合环面积 = 净功 W)": "Carnot Cycle (Loop Area = Net Work W)",
    "内能 ΔU =": "Internal Energy ΔU =", "对外功 W =": "Work W =", "吸放热 Q =": "Heat Q =",
    "板块叠加临界 (aₘₐₓ=μg)": "Stacked-block threshold (aₘₐₓ=μg)", "刹车时间 t停 =": "Braking time tstop =", "共速时刻 t共 =": "Sync time tsync =",
    "定量计算共速最值、追及次数判别与刹车 t停 截断位移": "Compute sync separation extrema, chase meetings & braking cutoff tstop",
    "高能级向低能级跃迁辐射光子 hν = Eₘ - Eₙ": "Upper-to-lower level transitions emit photons hν = Eₘ - Eₙ", "上能级 E": "Upper level E",
    "测量值 R": "Measured R", "半偏法测表头内阻 (R": "Half-deflection ammeter R (", "半偏法测电流表内阻 (R测 < R真)": "Half-deflection ammeter R (Rmeas < Rtrue)",
    "半偏实测 R测 =": "Measured Rmeas =", "电桥平衡 IG = 0!": "Bridge balanced IG = 0!", "R内=": "Rint=",
    "多用电表欧姆档 (Rx = R内 时居中偏转)": "Ohmmeter dial (center at Rx = Rint)", "中值电阻 R中 = R内 =": "Mid-scale Rmid = Rint =", "中值电阻 R中 =": "Mid-scale Rmid =",
    "定量解析半偏法总电阻减小导致 R测 偏小、电桥 R1·Rx=R2·R3 平衡条件及欧姆表非线性中值刻度": "Analyze half-deflection bias (Rmeas < Rtrue), Wheatstone balance & ohmmeter mid-scale",
    "Nₐ 与 22.4 L/mol 陷阱": "Nₐ & 22.4 L/mol Trap", "气体/微粒: 22.4 L | 1.0 N": "Gas/Particles: 22.4 L | 1.0 N",
    "体积换算 V = n·V": "Volume V = n·V", "微粒数 N = n·N": "Particles N = n·N",
    "Nₐ 与 22.4 L/mol 双条件校验 (n=": "Nₐ & 22.4 L/mol Check (n=", "标况气态成立: V=n·22.4L 且 N=n·Nₐ": "STP gas holds: V=n·22.4L and N=n·Nₐ",
    "陷阱警示: 缺标况或非气态时禁用 22.4 L/mol": "Trap: 22.4 L/mol invalid off-STP or non-gas", "离子共存冲突矩阵与 Nₐ / 22.4 L/mol 陷阱仪": "Ion Coexistence Matrix & Nₐ / 22.4 L/mol Trap Lab",
    "静止 f_静=": "Static fstat=", "滑动 f_滑=15N": "Kinetic fkin=15N", "| p_水 =": "| pwater =", "水基准线 ρ_水 = 1.0 g/cm³": "Water ref ρwater = 1.0 g/cm³",
}

_GLOSSARY: Final[tuple[tuple[str, str], ...]] = (
    ("拉格朗日中值定理", "Lagrange MVT"), ("切比雪夫不等式", "Chebyshev's Inequality"), ("微积分基本定理", "Fundamental Theorem of Calculus"), ("中心极限定理", "Central Limit Theorem"), ("微分中值定理", "Mean Value Theorem"), ("极大似然估计", "MLE"),
    ("柯西中值定理", "Cauchy MVT"), ("初等行变换", "Row Operations"), ("奇异值分解", "SVD"), ("最小二乘法", "Least Squares"), ("最近核间距", "Nearest Distance"), ("机械能守恒", "Energy Conservation"), ("泰勒多项式", "Taylor Polynomial"),
    ("滑动摩擦力", "Kinetic Friction"), ("一类错误", "Type I Error"), ("二类错误", "Type II Error"), ("介电常数", "Dielectric Constant"), ("伴随矩阵", "Adjugate Matrix"), ("假设检验", "Hypothesis Test"), ("分块矩阵", "Block Matrix"),
    ("动能定理", "Work-Energy Theorem"), ("动量守恒", "Momentum Conservation"), ("单调递减", "Strictly Decreasing"), ("单调递增", "Strictly Increasing"), ("卷积密度", "Convolution Density"), ("去心邻域", "Punctured Neighborhood"),
    ("孤电子对", "Lone Pair"), ("惯性指数", "Inertia Index"), ("感应电流", "Induced Current"), ("收敛区间", "Interval of Convergence"), ("收敛半径", "Radius of Convergence"), ("方向导数", "Directional Derivative"), ("机械效率", "Efficiency"),
    ("样本均值", "Sample Mean"), ("样本方差", "Sample Variance"), ("检验功效", "Statistical Power"), ("概率密度", "PDF"), ("正交投影", "Orthogonal Projection"), ("洛伦兹力", "Lorentz Force"), ("特征向量", "Eigenvector"),
    ("电磁感应", "Electromagnetic Induction"), ("相关系数", "Correlation"), ("线性无关", "Linearly Independent"), ("线性相关", "Linearly Dependent"), ("置信区间", "Confidence Interval"), ("自由变量", "Free Variable"),
    ("路端电压", "Terminal Voltage"), ("边缘密度", "Marginal Density"), ("静摩擦力", "Static Friction"), ("不等式", "Inequality"), ("主元列", "Pivot Column"), ("二次型", "Quadratic Form"), ("凹凸性", "Concavity"), ("分位数", "Quantile"),
    ("分割数", "Subdivisions"), ("列空间", "Column Space"), ("利用率", "Packing Eff."), ("加速度", "Acceleration"), ("协方差", "Covariance"), ("单位化", "Normalization"), ("向心力", "Centripetal Force"), ("子空间", "Subspace"),
    ("安培力", "Magnetic Force"), ("对角线", "Diagonal"), ("平衡解", "Equilibrium"), ("支持力", "Normal Force"), ("斜率场", "Slope Field"), ("方向场", "Slope Field"), ("最简形", "RREF"), ("标准差", "Std Dev"), ("标准误", "Standard Error"),
    ("样本量", "Sample Size"), ("核间距", "Nuclear Distance"), ("正交化", "Orthogonalization"), ("渐近线", "Asymptote"), ("焦耳热", "Joule Heat"), ("特征值", "Eigenvalue"), ("电势能", "Potential Energy"), ("电场线", "Field Line"),
    ("电容器", "Capacitor"), ("等势面", "Equipotential"), ("自由度", "df"), ("行列式", "Determinant"), ("行空间", "Row Space"), ("误差带", "Tolerance Band"), ("配位数", "Coord No."), ("阶梯形", "REF"), ("零空间", "Nullspace"), ("上限", "Upper"),
    ("下限", "Lower"), ("主元", "Pivot"), ("位移", "Displacement"), ("体积", "Volume"), ("假设", "Hypothesis"), ("先验", "Prior"), ("公式", "Formula"), ("共线", "Collinear"), ("共速", "Sync Speed"), ("共面", "Coplanar"), ("内心", "Incenter"),
    ("函数", "Function"), ("切换", "Switch"), ("切线", "Tangent"), ("初值", "Initial"), ("初速", "Initial Speed"), ("判定", "Verdict"), ("割线", "Secant"), ("区域", "Region"), ("半径", "Radius"), ("原子", "Atom"), ("参数", "Parameter"),
    ("反例", "Counterexample"), ("发散", "Diverges"), ("变量", "Variable"), ("右端", "Right"), ("后验", "Posterior"), ("向量", "Vector"), ("周长", "Perimeter"), ("圆弧", "Arc"), ("圆心", "Center"), ("均方", "Mean Square"),
    ("垂心", "Orthocenter"), ("垂直", "Perpendicular"), ("外心", "Circumcenter"), ("夹角", "Angle"), ("定理", "Theorem"), ("实际", "Actual"), ("密度", "Density"), ("对比", "Compare"), ("导数", "Derivative"), ("左端", "Left"),
    ("常数", "Constant"), ("平行", "Parallel"), ("平面", "Plane"), ("弦长", "Chord Length"), ("弧度", "Radian"), ("弧长", "Arc Length"), ("当前", "Current"), ("微分", "Differential"), ("截距", "Intercept"), ("扇形", "Sector"),
    ("拐点", "Inflection Point"), ("拒绝", "Reject"), ("拖动", "Drag"), ("接受", "Accept"), ("支点", "Fulcrum"), ("收敛", "Converges"), ("斜率", "Slope"), ("斜边", "Hypotenuse"), ("方差", "Variance"), ("方程", "Equation"),
    ("无偏", "Unbiased"), ("显著", "Significant"), ("晶格", "Lattice"), ("晶胞", "Unit Cell"), ("曲线", "Curve"), ("最大", "Max"), ("最小", "Min"), ("最近", "Nearest"), ("有偏", "Biased"), ("期望", "Expectation"), ("杂化", "Hybrid"),
    ("条件", "Condition"), ("极值", "Extremum"), ("极限", "Limit"), ("校验", "Verify"), ("概率", "Probability"), ("正交", "Orthogonal"), ("步数", "Step"), ("残差", "Residual"), ("状态", "Status"), ("理论", "Theoretical"), ("电压", "Voltage"),
    ("电场", "E-Field"), ("电容", "Capacitance"), ("电流", "Current"), ("电荷", "Charge"), ("电阻", "Resistance"), ("直径", "Diameter"), ("直线", "Line"), ("直角", "Right Angle"), ("相合", "Consistent"), ("相对", "Relative"),
    ("真值", "True Value"), ("矩阵", "Matrix"), ("磁场", "B-Field"), ("积分", "Integral"), ("空间", "Space"), ("系数", "Coefficient"), ("终速", "Terminal Speed"), ("绝对", "Absolute"), ("观察", "Observe"), ("警告", "Warning"),
    ("证明", "Proof"), ("试探", "Trial"), ("误差", "Error"), ("调整", "Adjust"), ("调节", "Adjust"), ("质量", "Mass"), ("轨道", "Orbital"), ("边界", "Boundary"), ("边长", "Side Length"), ("连续", "Continuous"), ("选择", "Select"),
    ("递减", "Decreasing"), ("递增", "Increasing"), ("速度", "Velocity"), ("速率", "Speed"), ("重心", "Centroid"), ("重置", "Reset"), ("钝角", "Obtuse Angle"), ("锐角", "Acute Angle"), ("键角", "Bond Angle"), ("间距", "Spacing"),
    ("阶数", "Order"), ("阶段", "Stage"), ("面积", "Area"), ("驻点", "Stationary Point"), ("不", "not "), ("与", " and "), ("且", " and "), ("中", " in "), ("为", " is "), ("体", "Solid"), ("倍", "x"), ("值", "Val"), ("即", " = "),
    ("和", "Sum"), ("圆", "Circle"), ("在", " on "), ("宽", "Width"), ("差", "Diff"), ("度", "deg"), ("或", " or "), ("无", "no "), ("时", ""), ("有", "has "), ("步", "Step"), ("比", "Ratio"), ("的", " of "), ("等", "etc."),
    ("线", "Line"), ("组", "groups"), ("维", "dim"), ("至", " to "), ("角", "Angle"), ("边", "Side"), ("长", "Length"), ("非", "non-"), ("项", "terms"), ("高", "Height"),
)

def _translate_fallback(text: str, *, allow_caret: bool = False) -> str:
    out = text
    out = re.sub(r"^第\s*(\d+)\s*步", r"Step \1", out)
    out = re.sub(r"^阶段[:：]\s*(\d+\s*/\s*\d+)", r"Stage: \1", out)
    out = re.sub(r"^当前步数\s*=\s*(\d+\s*/\s*\d+)", r"Step = \1", out)
    out = re.sub(r"^分割数\s*n\s*=\s*(\d+)", r"Subdivisions n = \1", out)
    out = re.sub(r"^样本量\s*n\s*=\s*(\d+)", r"Sample n = \1", out)
    out = re.sub(r"^展开阶数\s*n\s*=\s*(\d+)", r"Order n = \1", out)
    out = re.sub(r"^阶数\s*n\s*=\s*(\d+)", r"Order n = \1", out)
    out = re.sub(r"^当前\s*([^=]+)=\s*(.+)$", r"Current \1= \2", out)
    out = re.sub(r"(\d+)\s*组覆盖命中率\s*=", r"\1-CI coverage =", out)
    out = re.sub(r"(\d+)\s*组经验标准差\s*=", r"\1-trial empirical SD =", out)
    out = re.sub(r"^顺序主子式\s*", "Leading minors ", out)
    for zh, en in _GLOSSARY:
        if zh in out:
            out = out.replace(zh, en)
    out = out.translate(_PUNCT_MAP)
    out = re.sub(r"[\u4e00-\u9fff]+", "", out)
    out = re.sub(r"\s{2,}", " ", out).strip()
    out = out.replace("$", "")
    if not allow_caret:
        out = out.replace("^", "")
    return out


def _translate_text(text: str, *, allow_caret: bool = False) -> str:
    if not text or not _CJK_RE.search(text):
        return text
    lead_len = len(text) - len(text.lstrip())
    trail_len = len(text) - len(text.rstrip())
    lead = text[:lead_len]
    trail = text[len(text) - trail_len:] if trail_len else ""
    core = text[lead_len:len(text) - trail_len if trail_len else len(text)]
    hit = _EXACT_ZH_EN.get(core)
    if hit is not None:
        res = hit
    else:
        res = _translate_fallback(core, allow_caret=allow_caret)
    if not allow_caret:
        res = res.replace("^", "")
    res = res.replace("$", "")
    return f"{lead}{res}{trail}"


def _translate_js_literal(raw_inner: str, quote: str) -> str:
    if not raw_inner or not _CJK_RE.search(raw_inner):
        return raw_inner
    translated = _translate_text(raw_inner, allow_caret=False)
    translated = translated.replace("\r", " ").replace("\n", " ")
    out_chars: list[str] = []
    escaped = False
    for ch in translated:
        if escaped:
            out_chars.append(ch)
            escaped = False
        elif ch == "\\":
            out_chars.append(ch)
            escaped = True
        elif ch == quote:
            out_chars.append("\\" + quote)
        else:
            out_chars.append(ch)
    if escaped:
        out_chars.append("\\")
    return "".join(out_chars)


def _localize_js(js: str) -> str:
    if not _CJK_RE.search(js):
        return js
    out: list[str] = []
    i = 0
    n = len(js)
    prev_tok = ""
    while i < n:
        c = js[i]
        if c in ("'", '"', "`"):
            q = c
            j = i + 1
            while j < n:
                ch = js[j]
                if ch == "\\":
                    j += 2
                    continue
                if ch == q:
                    break
                j += 1
            if j >= n:
                out.append(js[i:])
                break
            inner = js[i + 1:j]
            if _CJK_RE.search(inner):
                inner = _translate_js_literal(inner, q)
            out.append(q)
            out.append(inner)
            out.append(q)
            i = j + 1
            prev_tok = "STR"
        elif c == "/" and i + 1 < n and js[i + 1] == "/":
            nl = js.find("\n", i)
            end = n if nl == -1 else nl + 1
            out.append(js[i:end])
            i = end
        elif c == "/" and i + 1 < n and js[i + 1] == "*":
            end_idx = js.find("*/", i + 2)
            end = n if end_idx == -1 else end_idx + 2
            out.append(js[i:end])
            i = end
        elif c == "/" and prev_tok in ("", "(", "=", ",", ":", "[", "!", "&", "|", "?", ";", "{", "return"):
            j = i + 1
            in_cls = False
            while j < n:
                ch = js[j]
                if ch == "\\":
                    j += 2
                    continue
                if ch == "[":
                    in_cls = True
                elif ch == "]":
                    in_cls = False
                elif ch == "/" and not in_cls:
                    break
                j += 1
            end = min(n, j + 1)
            out.append(js[i:end])
            i = end
            prev_tok = "RE"
        elif c.isspace():
            out.append(c)
            i += 1
        elif c.isalnum() or c in "_$":
            j = i + 1
            while j < n and (js[j].isalnum() or js[j] in "_$"):
                j += 1
            tok = js[i:j]
            out.append(tok)
            prev_tok = tok
            i = j
        else:
            out.append(c)
            prev_tok = c
            i += 1
    return "".join(out)


def _localize_tag_attrs(tag_text: str) -> str:
    if not _CJK_RE.search(tag_text):
        return tag_text

    def _repl(m: re.Match[str]) -> str:
        attr_name = m.group(1)
        val = m.group(2) if m.group(2) is not None else (m.group(3) or "")
        quote = '"' if m.group(2) is not None else "'"
        if not _CJK_RE.search(val):
            return m.group(0)
        loc_val = _translate_text(val, allow_caret=False)
        if quote == '"':
            loc_val = loc_val.replace('"', "&quot;")
        else:
            loc_val = loc_val.replace("'", "&#39;")
        return f"{attr_name}={quote}{loc_val}{quote}"

    return _ATTR_RE.sub(_repl, tag_text)


def localize_kit_html(html: str, template_id: str = "") -> str:
    """Localize visible HTML/SVG text, ``aria-label``/``title`` attrs, and JS UI strings to English."""
    _ = template_id
    src = str(html or "")
    if not src:
        return ""
    src = src.replace('<html lang="zh-CN"', '<html lang="en"', 1)
    if not _CJK_RE.search(src):
        return src

    out: list[str] = []
    pos = 0
    in_raw: str | None = None
    for m in _TAG_RE.finditer(src):
        chunk = src[pos:m.start()]
        if chunk:
            if in_raw == "script":
                out.append(_localize_js(chunk))
            elif in_raw == "style":
                out.append(chunk)
            else:
                out.append(_translate_text(chunk, allow_caret=False))
        tag_raw = m.group(0)
        tag_name = m.group(2)
        if tag_name:
            tag_l = tag_name.lower()
            is_close = bool(m.group(1))
            self_close = bool(m.group(4))
            if not is_close and not self_close and tag_l in ("script", "style"):
                in_raw = tag_l
            elif is_close and tag_l == in_raw:
                in_raw = None
            elif not is_close and in_raw is None:
                tag_raw = _localize_tag_attrs(tag_raw)
        out.append(tag_raw)
        pos = m.end()

    tail = src[pos:]
    if tail:
        if in_raw == "script":
            out.append(_localize_js(tail))
        elif in_raw == "style":
            out.append(tail)
        else:
            out.append(_translate_text(tail, allow_caret=False))
    return "".join(out)


def _tr_scene_field(val: Any, *, max_len: int, fallback: str = "") -> str | None:
    if not isinstance(val, str) or not val.strip():
        return None
    tr = _translate_text(val.strip(), allow_caret=True) if _CJK_RE.search(val) else val.strip()
    if not tr:
        tr = fallback or "Item"
    if len(tr) > max_len:
        tr = tr[:max_len].rstrip()
    return tr or None


def _fill_en(obj: dict[str, Any], zh_key: str, en_key: str, *, max_len: int) -> None:
    existing = obj.get(en_key)
    if isinstance(existing, str) and existing.strip() and not _CJK_RE.search(existing):
        return
    src = existing if (isinstance(existing, str) and existing.strip()) else obj.get(zh_key)
    fb = str(obj.get("id") or obj.get("name") or obj.get("value") or "Item")
    tr = _tr_scene_field(src, max_len=max_len, fallback=fb)
    if tr:
        obj[en_key] = tr


def _translate_inplace(obj: dict[str, Any], key: str, *, max_len: int) -> None:
    val = obj.get(key)
    if isinstance(val, str) and _CJK_RE.search(val):
        fb = str(obj.get("id") or obj.get("name") or "Item")
        tr = _tr_scene_field(val, max_len=max_len, fallback=fb)
        if tr:
            obj[key] = tr


def localize_geom_scene(scene: Mapping[str, Any]) -> dict[str, Any]:
    """Deep-copy ``scene``, populate allowlisted ``*_en`` fields, and translate display fields in-place."""
    out: dict[str, Any] = copy.deepcopy(dict(scene))
    out["lang"] = "en"
    _fill_en(out, "title_zh", "title_en", max_len=120)
    _fill_en(out, "subtitle_zh", "subtitle_en", max_len=240)

    disp = out.get("display")
    if isinstance(disp, dict):
        _fill_en(disp, "proof_bridge_zh", "proof_bridge_en", max_len=300)

    for p in out.get("params") or ():
        if not isinstance(p, dict):
            continue
        _fill_en(p, "label_zh", "label_en", max_len=80)
        _translate_inplace(p, "unit", max_len=24)
        for opt in p.get("options") or ():
            if isinstance(opt, dict):
                _fill_en(opt, "label_zh", "label_en", max_len=80)

    for ro in out.get("readouts") or ():
        if not isinstance(ro, dict):
            continue
        _fill_en(ro, "label_zh", "label_en", max_len=80)
        _translate_inplace(ro, "unit", max_len=24)
        _translate_inplace(ro, "fallback_zh", max_len=160)

    for st in out.get("auxiliary_steps") or ():
        if isinstance(st, dict):
            _fill_en(st, "reason_zh", "reason_en", max_len=360)

    for nd in out.get("nodes") or ():
        if not isinstance(nd, dict):
            continue
        _translate_inplace(nd, "label", max_len=80)
        for at in nd.get("atoms") or ():
            if isinstance(at, dict):
                _translate_inplace(at, "label", max_len=32)

    for mk in out.get("marks") or ():
        if isinstance(mk, dict):
            _translate_inplace(mk, "prefix", max_len=40)
            _translate_inplace(mk, "unit", max_len=24)

    for grp in ("presets", "branches", "witness_family", "break_premise"):
        for item in out.get(grp) or ():
            if not isinstance(item, dict):
                continue
            _fill_en(item, "label_zh", "label_en", max_len=80)
            _translate_inplace(item, "note_zh", max_len=200)
            _translate_inplace(item, "condition_zh", max_len=160)
            _translate_inplace(item, "counterexample_zh", max_len=240)
            nov = item.get("node_overrides")
            if isinstance(nov, dict):
                for patch in nov.values():
                    if isinstance(patch, dict):
                        _translate_inplace(patch, "label", max_len=80)

    ch = out.get("challenge")
    if isinstance(ch, dict):
        _fill_en(ch, "prompt_zh", "prompt_en", max_len=240)
        _translate_inplace(ch, "hint_zh", max_len=240)
        _translate_inplace(ch, "success_zh", max_len=240)

    return out


__all__ = ["localize_geom_scene", "localize_kit_html"]
