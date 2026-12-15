"""Deterministic zero-LLM LaTeX formula normalizer & interactive symbol tokenizer.

Splits a LaTeX expression into clickable semantic tokens (e.g. ``\\nabla f``,
``\\lambda``, ``\\sigma``, ``\\int_a^b``) with exact non-overlapping character spans
inside ``normalized_latex`` so the frontend can highlight every occurrence in the
rendered hero formula without fragility.
"""

from __future__ import annotations

from dataclasses import dataclass
import re
from typing import Literal

from .schemas import FormulaSpan, FormulaSymbolItem

SymbolRole = Literal[
    "operator",
    "variable",
    "parameter",
    "constant",
    "function",
    "bound",
    "relation",
]


@dataclass(frozen=True, slots=True)
class _SymbolProfile:
    role: SymbolRole
    name_zh: str
    name_en: str
    intuition_zh: str
    intuition_en: str
    scope_zh: str
    scope_en: str
    misconception_zh: str
    misconception_en: str


# Curated STEM symbol knowledge base covering Calculus, Linear Algebra,
# Probability/Statistics, Physics, and Signals & Systems.
_SYMBOL_KB: dict[str, _SymbolProfile] = {
    r"\nabla": _SymbolProfile(
        role="operator",
        name_zh="梯度 / Nabla 算子 ∇",
        name_en="Gradient / Nabla Operator ∇",
        intuition_zh="指向标量场增长最快的方向，其模长等于该方向上的最大变化率。",
        intuition_en="Points in the direction of steepest ascent of a scalar field; its magnitude is the maximum directional rate of change.",
        scope_zh="作用于可微标量/向量场，量纲为 [被作用量] / 长度（m⁻¹）。",
        scope_en="Acts on differentiable fields; dimension is [field] / length (m⁻¹).",
        misconception_zh="误把 ∇ 当作普通向量随意交换顺序：∇·v 是散度（标量），v·∇ 是方向导数算子。",
        misconception_en="Treating ∇ as an ordinary commutative vector: ∇·v is divergence (scalar), while v·∇ is a directional derivative operator.",
    ),
    r"\int": _SymbolProfile(
        role="operator",
        name_zh="积分算子 ∫",
        name_en="Integral Operator ∫",
        intuition_zh="把无穷多个微元局部贡献连续累加，几何上对应有向面积、体积或总量。",
        intuition_en="Continuously accumulates infinitesimal local contributions; geometrically gives signed area, flux, or total quantity.",
        scope_zh="作用于可积函数，结果量纲为 [被积函数] × [积分变量]。",
        scope_en="Acts on integrable functions; output dimension is [integrand] × [variable of integration].",
        misconception_zh="忽略上下限顺序或忘记换元时同步变换微元 dx 与积分限。",
        misconception_en="Forgetting to transform both the differential dx and integration limits during substitution.",
    ),
    r"\oint": _SymbolProfile(
        role="operator",
        name_zh="闭合路径/曲面积分 ∮",
        name_en="Closed-Loop / Surface Integral ∮",
        intuition_zh="沿闭合回路或闭合曲面累积环量或通量，用来探测场内部的源或旋涡。",
        intuition_en="Accumulates circulation or flux over a closed boundary to probe interior sources or vortices.",
        scope_zh="定义在定向闭合曲线/曲面上，需满足右手定向约定。",
        scope_en="Defined on an oriented closed contour or surface following the right-hand rule.",
        misconception_zh="误以为闭合积分永远为 0；只有保守场/无源区域内部才恒为 0。",
        misconception_en="Assuming every closed integral vanishes; it vanishes only when the enclosed region is conservative or source-free.",
    ),
    r"\sum": _SymbolProfile(
        role="operator",
        name_zh="离散求和算子 Σ",
        name_en="Summation Operator Σ",
        intuition_zh="把索引范围内的离散项逐一相加，是积分的离散版本。",
        intuition_en="Adds discrete terms across an index range—the discrete counterpart of integration.",
        scope_zh="索引为整数，结果的量纲与单个加数项相同。",
        scope_en="Runs over integer indices; output shares the dimension of each summand.",
        misconception_zh="在无限级数中未先检验收敛性就随意交换求和顺序或拆项。",
        misconception_en="Reordering or splitting an infinite series before verifying convergence.",
    ),
    r"\prod": _SymbolProfile(
        role="operator",
        name_zh="连乘算子 Π",
        name_en="Product Operator Π",
        intuition_zh="将各独立因子连续相乘，常见于独立事件联合概率与多项式因式分解。",
        intuition_en="Multiplies factors across an index range, common in independent joint probabilities and factorizations.",
        scope_zh="空乘积按约定等于 1；对数变换可将其转化为求和。",
        scope_en="Empty product equals 1 by convention; taking logs converts it to a sum.",
        misconception_zh="忽略零因子会导致整条连乘坍缩为 0，或直接连乘导致浮点下溢。",
        misconception_en="Forgetting a single zero collapses the product, or multiplying small probabilities directly causes underflow.",
    ),
    r"\lim": _SymbolProfile(
        role="operator",
        name_zh="极限算子 lim",
        name_en="Limit Operator lim",
        intuition_zh="刻画自变量无限逼近目标点时函数值的趋近趋势，而不要求在该点本身有定义。",
        intuition_en="Captures the value a function approaches near a target point, independent of its value at the point itself.",
        scope_zh="要求左右极限（或多维各路径极限）一致存在。",
        scope_en="Requires agreement across left/right approaches (or all paths in higher dimensions).",
        misconception_zh="把极限值等同于直接代入的函数值，忽略 0/0 或间断点的存在。",
        misconception_en="Confusing the limit with direct evaluation at the point, overlooking removable holes or 0/0 indeterminate forms.",
    ),
    r"\partial": _SymbolProfile(
        role="operator",
        name_zh="偏微分算子 ∂",
        name_en="Partial Derivative ∂",
        intuition_zh="冻结其余自变量不动，只沿单个坐标轴方向测量函数的局部变化率。",
        intuition_en="Measures local rate of change along one coordinate axis while holding all other independent variables fixed.",
        scope_zh="作用于多元函数，量纲为 [因变量] / [偏导变量]。",
        scope_en="Acts on multivariable functions; dimension is [output] / [differentiated variable].",
        misconception_zh="误把 ∂y/∂x 当作普通分数直接约分，忽略隐式依赖变量。",
        misconception_en="Canceling ∂ symbols like ordinary fractions when variables have hidden dependencies.",
    ),
    r"\lambda": _SymbolProfile(
        role="parameter",
        name_zh="特征值 / 乘子 / 波长 λ",
        name_en="Eigenvalue / Multiplier / Wavelength λ",
        intuition_zh="在线代中刻画特征方向上的伸缩倍率；在优化中度量约束松紧的影子价格；在波动中表示空间周期。",
        intuition_en="Scaling factor along an eigenvector in linear algebra, shadow price of a constraint in optimization, or spatial period in waves.",
        scope_zh="实数或复数标量（线代无量纲伸缩因子；泊松分布速率 > 0；波长单位 m）。",
        scope_en="Real or complex scalar (dimensionless scale factor, Poisson rate > 0, or wavelength in meters).",
        misconception_zh="认为所有实矩阵的特征值 λ 必为实数；非对称矩阵完全可能出现共轭复特征值。",
        misconception_en="Assuming real matrices only have real eigenvalues; non-symmetric real matrices often have complex conjugate pairs.",
    ),
    r"\sigma": _SymbolProfile(
        role="parameter",
        name_zh="标准差 / 奇异值 σ",
        name_en="Standard Deviation / Singular Value σ",
        intuition_zh="衡量数据围绕均值的典型离散幅度（与原数据同量纲），或在 SVD 中度量主轴拉伸强度。",
        intuition_en="Measures typical spread around the mean in original units, or principal stretching strength in SVD.",
        scope_zh="非负实数 σ ≥ 0（概率分布中通常要求 σ > 0），与随机变量同量纲。",
        scope_en="Non-negative real σ ≥ 0 (typically σ > 0 for densities); shares the units of the random variable.",
        misconception_zh="把标准差 σ 与方差 σ² 混用，或在独立变量相加时直接把 σ 相加（应相加 σ²）。",
        misconception_en="Confusing σ with variance σ², or adding σ directly for independent sums instead of adding σ².",
    ),
    r"\mu": _SymbolProfile(
        role="parameter",
        name_zh="均值 / 期望位置参数 μ",
        name_en="Mean / Location Parameter μ",
        intuition_zh="分布的重心与平衡支点，决定分布沿数轴的整体左右平移位置。",
        intuition_en="Center of mass of a distribution; shifts the entire distribution left or right along the axis.",
        scope_zh="实数 μ ∈ ℝ，与随机变量或物理量同量纲。",
        scope_en="Real number μ ∈ ℝ, sharing the units of the underlying quantity.",
        misconception_zh="误以为样本均值一定等于总体均值 μ，或忽视极端离群值对均值的拉偏。",
        misconception_en="Equating sample mean with population μ, or overlooking sensitivity to heavy tails and outliers.",
    ),
    r"\omega": _SymbolProfile(
        role="variable",
        name_zh="角频率 ω",
        name_en="Angular Frequency ω",
        intuition_zh="每秒扫过的相位弧度数（ω = 2πf），决定了振荡或复指数旋转的快慢。",
        intuition_en="Phase angle swept per second (ω = 2πf), controlling how fast a sinusoid or complex phasor rotates.",
        scope_zh="实数 ω ∈ ℝ，量纲为 rad/s（T⁻¹）。",
        scope_en="Real ω ∈ ℝ, dimension rad/s (T⁻¹).",
        misconception_zh="混淆角频率 ω (rad/s) 与普通频率 f (Hz)，导致公式里漏乘或重复乘 2π。",
        misconception_en="Confusing angular frequency ω (rad/s) with cyclic frequency f (Hz), dropping or doubling the 2π factor.",
    ),
    r"\theta": _SymbolProfile(
        role="variable",
        name_zh="角度 / 参数向量 θ",
        name_en="Angle / Parameter θ",
        intuition_zh="几何上表示旋转或夹角；统计与机器学习中常代表待估计的模型参数集合。",
        intuition_en="Geometric rotation or included angle; in statistics/ML often denotes model parameters to be estimated.",
        scope_zh="角度取弧度（无量纲，周期 2π）；参数取参数空间 Θ。",
        scope_en="Radians (dimensionless, period 2π) for angles, or parameter space Θ in estimation.",
        misconception_zh="在微积分三角函数求导/泰勒展开中用角度制而非弧度制。",
        misconception_en="Plugging degrees instead of radians into calculus derivatives or Taylor expansions.",
    ),
    r"\pi": _SymbolProfile(
        role="constant",
        name_zh="圆周率常数 π",
        name_en="Constant π",
        intuition_zh="圆周长与直径之比（≈ 3.14159），把旋转周期、高斯归一化与频域尺度统一起来。",
        intuition_en="Ratio of circumference to diameter (≈ 3.14159), linking rotational geometry, Gaussian normalization, and frequency scaling.",
        scope_zh="无量纲超越常数。",
        scope_en="Dimensionless transcendental constant.",
        misconception_zh="在频域变换中漏掉 2π 归一化因子，导致能量守恒（Parseval）差一个常数倍。",
        misconception_en="Omitting 2π normalization factors in Fourier pairs, breaking Parseval energy scaling.",
    ),
    r"\Delta": _SymbolProfile(
        role="operator",
        name_zh="有限差分 / 判别式 / 拉普拉斯 Δ",
        name_en="Finite Change / Laplacian Δ",
        intuition_zh="表示两个状态之间的有限差值（终态减初态），或在偏微分方程中度量局部与邻域均值的偏离。",
        intuition_en="Represents finite difference (final minus initial), or in PDEs measures how a point deviates from its neighborhood average.",
        scope_zh="与被差分物理量同量纲（拉普拉斯算子量纲为 L⁻²）。",
        scope_en="Same dimension as the differenced quantity (or L⁻² for the Laplacian operator).",
        misconception_zh="把有限差分 Δx 与无穷小微分 dx 混用，忽视高阶截断误差。",
        misconception_en="Conflating finite Δx with infinitesimal dx and ignoring higher-order truncation terms.",
    ),
    r"\varepsilon": _SymbolProfile(
        role="parameter",
        name_zh="极小正容差 / 介电常数 ε",
        name_en="Small Tolerance / Permittivity ε",
        intuition_zh="在分析中代表任意小的正误差门槛；在电磁学中刻画介质储存电场能量的能力。",
        intuition_en="Arbitrarily small positive tolerance in analysis, or electric field storage capacity of a medium in electromagnetism.",
        scope_zh="分析中 ε > 0；真空介电常数 ε₀ ≈ 8.854×10⁻¹² F/m。",
        scope_en="ε > 0 in analysis; vacuum permittivity ε₀ ≈ 8.854×10⁻¹² F/m.",
        misconception_zh="把 ε 当成固定小数字（如 0.001），而忽视“对任意 ε > 0 都成立”的全称量词。",
        misconception_en="Treating ε as one fixed small number instead of a universally quantified positive threshold.",
    ),
    r"\epsilon": _SymbolProfile(
        role="parameter",
        name_zh="极小正容差 / 误差项 ε",
        name_en="Small Tolerance / Error Term ε",
        intuition_zh="刻画允许的逼近精度或随机观测噪声项。",
        intuition_en="Represents an error tolerance or random observation noise term.",
        scope_zh="分析中 ε > 0；回归模型中通常假设均值 0、同方差。",
        scope_en="ε > 0 in analysis; typically zero-mean noise in statistical models.",
        misconception_zh="误把随机误差 ε 当作可观测残差 e，忽略两者自由度差异。",
        misconception_en="Confusing unobservable true error ε with empirical residual e.",
    ),
    r"\rho": _SymbolProfile(
        role="variable",
        name_zh="密度 / 相关系数 ρ",
        name_en="Density / Correlation ρ",
        intuition_zh="物理中表示单位体积内的质量或电荷集中程度；统计中刻画两变量线性同步程度。",
        intuition_en="Mass or charge per unit volume in physics, or linear co-movement strength in statistics.",
        scope_zh="电荷密度 C/m³、质量密度 kg/m³；相关系数无量纲 ρ ∈ [-1, 1]。",
        scope_en="C/m³ or kg/m³ in physics; dimensionless ρ ∈ [-1, 1] for correlation.",
        misconception_zh="把相关系数 ρ = 0 误读为“两变量完全独立”（仅说明无线性相关）。",
        misconception_en="Interpreting ρ = 0 as independence when it only rules out linear correlation.",
    ),
    r"\infty": _SymbolProfile(
        role="bound",
        name_zh="无穷大 ∞",
        name_en="Infinity ∞",
        intuition_zh="表示无界增长的极限趋势而非一个具体实数，用于描述广义积分或全局频域范围。",
        intuition_en="Represents unbounded growth as a limit process rather than a real number.",
        scope_zh="广义实数界限，必须通过极限过程定义运算。",
        scope_en="Extended real boundary; operations must be interpreted through limits.",
        misconception_zh="把 ∞ 当成实数做 ∞ - ∞ = 0 或 ∞ / ∞ = 1 的代数约分。",
        misconception_en="Doing ordinary algebra like ∞ - ∞ = 0 or ∞/∞ = 1 without taking limits.",
    ),
    r"\mathbb{E}": _SymbolProfile(
        role="operator",
        name_zh="数学期望算子 E[·]",
        name_en="Expectation Operator E[·]",
        intuition_zh="按概率权重加权平均后的长期稳定中心值，核心性质是无条件线性性。",
        intuition_en="Probability-weighted long-run average; its superpower is unconditional linearity.",
        scope_zh="作用于随机变量，量纲与内部随机变量一致。",
        scope_en="Acts on random variables; output shares the units of the inner variable.",
        misconception_zh="误以为 E[XY] = E[X]E[Y] 恒成立（需要不相关/独立）或 E[g(X)] = g(E[X])（非线性函数一般不成立）。",
        misconception_en="Assuming E[XY] = E[X]E[Y] without uncorrelatedness, or E[g(X)] = g(E[X]) for nonlinear g.",
    ),
    "P": _SymbolProfile(
        role="function",
        name_zh="概率测度 P(·)",
        name_en="Probability Measure P(·)",
        intuition_zh="量化事件在给定样本空间或条件信息下的发生可能性占比。",
        intuition_en="Quantifies the proportion of likelihood assigned to an event under a sample space or condition.",
        scope_zh="无量纲实数，满足 0 ≤ P(·) ≤ 1 与规范性 P(Ω) = 1。",
        scope_en="Dimensionless real in [0, 1] with P(Ω) = 1.",
        misconception_zh="混淆条件概率 P(A|B) 与反向条件概率 P(B|A)（检察官谬误）。",
        misconception_en="Confusing P(A|B) with the inverse conditional probability P(B|A) (prosecutor's fallacy).",
    ),
    "F": _SymbolProfile(
        role="variable",
        name_zh="合力 / 累积分布 F",
        name_en="Net Force / CDF F",
        intuition_zh="力学中表示驱动物体动量变化率的外界净作用；概率中常表示累积分布函数。",
        intuition_en="External net interaction changing momentum in mechanics, or cumulative distribution function in probability.",
        scope_zh="力学量纲 N = kg·m·s⁻²（向量）；概率 CDF 取值 [0, 1]。",
        scope_en="Newtons (kg·m·s⁻², vector) in mechanics; dimensionless [0, 1] for a CDF.",
        misconception_zh="代入单个分力而非矢量合力，或忽略牛顿第二定律需要惯性参考系。",
        misconception_en="Using a single component force instead of net vector force, or forgetting the inertial-frame requirement.",
    ),
    "m": _SymbolProfile(
        role="parameter",
        name_zh="质量 m",
        name_en="Mass m",
        intuition_zh="物体抵抗速度改变的惯性度量，也是质能等价中的静能量载体。",
        intuition_en="Measure of inertia resisting acceleration, and rest-energy content in relativity.",
        scope_zh="正标量 m > 0，SI 单位 kg（量纲 M）。",
        scope_en="Positive scalar m > 0, SI unit kg (dimension M).",
        misconception_zh="在变质量系统（如火箭喷气）中直接套用 F = ma 而忽略 dp/dt = m dv/dt + v dm/dt。",
        misconception_en="Applying F = ma to variable-mass systems instead of F = dp/dt.",
    ),
    "a": _SymbolProfile(
        role="variable",
        name_zh="加速度 / 积分下限 a",
        name_en="Acceleration / Lower Bound a",
        intuition_zh="力学中刻画速度矢量随时间的瞬时变化率；积分中标定区间起点。",
        intuition_en="Instantaneous time rate of change of velocity vector in mechanics, or interval start in calculus.",
        scope_zh="力学单位 m/s²（L·T⁻²）；积分区间端点数。",
        scope_en="m/s² (L·T⁻²) in mechanics; real boundary constant in integrals.",
        misconception_zh="误以为速率不变就没有加速度；匀速圆周运动因速度方向变化仍有向心加速度。",
        misconception_en="Assuming constant speed means zero acceleration; changing direction produces centripetal acceleration.",
    ),
    "E": _SymbolProfile(
        role="variable",
        name_zh="能量 / 电场强度 E",
        name_en="Energy / Electric Field E",
        intuition_zh="衡量系统做功能力（标量守恒量），或在电磁学中度量单位正电荷所受电力（向量场）。",
        intuition_en="Capacity to do work (conserved scalar) or force per unit positive charge (vector field).",
        scope_zh="能量单位 J = kg·m²·s⁻²；电场单位 N/C = V/m。",
        scope_en="Joules (kg·m²·s⁻²) for energy; V/m or N/C for electric field.",
        misconception_zh="把静止质能 E = mc² 直接用于动量不为 0 的运动粒子（完整式为 E² = (pc)² + (mc²)²）。",
        misconception_en="Applying rest-energy E = mc² directly to moving particles instead of E² = (pc)² + (mc²)².",
    ),
    "c": _SymbolProfile(
        role="constant",
        name_zh="真空光速 / 常数 c",
        name_en="Speed of Light / Constant c",
        intuition_zh="宇宙中因果传播的上限速度，将质量尺度换算为巨大能量的换算因子。",
        intuition_en="Universal causal speed limit and conversion factor linking mass to energy.",
        scope_zh="真空光速 c ≈ 2.998×10⁸ m/s（量纲 L·T⁻¹）。",
        scope_en="Vacuum speed of light c ≈ 2.998×10⁸ m/s (dimension L·T⁻¹).",
        misconception_zh="漏掉平方项 c² 导致量纲不守恒（m·c 是动量量纲而非能量量纲）。",
        misconception_en="Dropping the square on c² breaks dimensional consistency (mc is momentum, not energy).",
    ),
    "A": _SymbolProfile(
        role="variable",
        name_zh="矩阵 / 线性变换 / 事件 A",
        name_en="Matrix / Linear Operator / Event A",
        intuition_zh="线性代数中代表对整个空间施加旋转、剪切与缩放的映射机器。",
        intuition_en="In linear algebra, a linear map that rotates, shears, and scales the entire vector space.",
        scope_zh="m × n 矩阵（特征值方程要求 n × n 方阵）；概率中表示样本空间子集。",
        scope_en="m × n matrix (must be square n × n for eigenvalues); event subset in probability.",
        misconception_zh="假设矩阵乘法满足交换律 AB = BA，或对非方阵强行求特征值/逆矩阵。",
        misconception_en="Assuming AB = BA or attempting eigenvalues/inverses on non-square matrices.",
    ),
    "v": _SymbolProfile(
        role="variable",
        name_zh="特征向量 / 速度 v",
        name_en="Eigenvector / Velocity v",
        intuition_zh="线代中是经变换 A 后保持方向不变的“不动主轴”；物理中是位置对时间的变化率。",
        intuition_en="Invariant principal direction preserved up to scaling under A, or rate of change of position in physics.",
        scope_zh="特征向量必须非零 v ≠ 0；物理速度单位 m/s。",
        scope_en="Must be nonzero (v ≠ 0) as an eigenvector; m/s for velocity.",
        misconception_zh="把零向量 v = 0 当作特征向量（Av = λv 对任意 λ 都成立，因此定义严格排除零向量）。",
        misconception_en="Counting the zero vector v = 0 as an eigenvector (excluded by definition since A·0 = λ·0 trivially).",
    ),
    "e": _SymbolProfile(
        role="constant",
        name_zh="自然常数 e",
        name_en="Euler's Number e",
        intuition_zh="连续复利增长的唯一自然底数：eˣ 的导数恰好等于它自身，e^{iθ} 在复平面匀速绕单位圆旋转。",
        intuition_en="Unique base whose exponential equals its own derivative; e^{iθ} traces uniform rotation on the unit circle.",
        scope_zh="无量纲超越常数 e ≈ 2.71828；指数参数必须无量纲。",
        scope_en="Dimensionless transcendental constant e ≈ 2.71828; its exponent must be dimensionless.",
        misconception_zh="在物理/信号指数项 e^{-t/τ} 中把有量纲的 t 直接放进指数而漏除以时间常数 τ。",
        misconception_en="Putting a dimensional quantity directly into an exponent without normalizing by a characteristic scale.",
    ),
    "j": _SymbolProfile(
        role="constant",
        name_zh="虚数单位 j（信号与电路）",
        name_en="Imaginary Unit j (Signals & Circuits)",
        intuition_zh="满足 j² = -1，几何上等价于将复平面相位逆时针旋转 90°（区分于电流符号 i）。",
        intuition_en="Satisfies j² = -1, geometrically rotating phase by +90° in the complex plane (used instead of i to avoid current clash).",
        scope_zh="无量纲复数单位。",
        scope_en="Dimensionless imaginary unit.",
        misconception_zh="忘记 1/j = -j 或把复频域幅值直接当作实部相加而不取模 |H(jω)|。",
        misconception_en="Forgetting 1/j = -j or taking only the real part instead of the complex magnitude |H(jω)|.",
    ),
    "i": _SymbolProfile(
        role="constant",
        name_zh="虚数单位 / 索引 i",
        name_en="Imaginary Unit / Index i",
        intuition_zh="在复分析中代表逆时针 90° 相位旋转（i² = -1）；在求和/矩阵中代表离散下标索引。",
        intuition_en="Represents a +90° phase rotation (i² = -1) in complex math, or a discrete index in sums and matrices.",
        scope_zh="无量纲复单位或整数下标。",
        scope_en="Dimensionless imaginary unit or integer index.",
        misconception_zh="在复数幂与欧拉公式中漏掉虚数单位，混淆实指数衰减与复指数振荡。",
        misconception_en="Dropping i in Euler's formula, confusing real exponential decay with complex oscillation.",
    ),
    "t": _SymbolProfile(
        role="variable",
        name_zh="时间变量 t",
        name_en="Time Variable t",
        intuition_zh="描述系统演化进程的自变量，是时域信号与动力学方程的基准轴。",
        intuition_en="Independent evolution axis for dynamical systems and time-domain signals.",
        scope_zh="实数（因果系统常限定 t ≥ 0），SI 单位 s（量纲 T）。",
        scope_en="Real number (often t ≥ 0 for causal systems), SI unit s (dimension T).",
        misconception_zh="在卷积与傅里叶积分中混淆外层观察时间 t 与内部哑积分变量 τ。",
        misconception_en="Confusing external observation time t with the dummy integration variable τ in convolution.",
    ),
    "x": _SymbolProfile(
        role="variable",
        name_zh="自变量 / 状态变量 x",
        name_en="Independent / State Variable x",
        intuition_zh="输入空间中的坐标或状态取值，用来索引函数输出或随机观测。",
        intuition_en="Input coordinate, spatial position, or observed state value.",
        scope_zh="定义域内的实数、向量或随机取值。",
        scope_en="Real scalar, vector, or realization inside the domain.",
        misconception_zh="忽视函数定义域限制（如对数要求 x > 0、分母不为 0）。",
        misconception_en="Ignoring domain restrictions such as x > 0 for logs or nonzero denominators.",
    ),
    "f": _SymbolProfile(
        role="function",
        name_zh="函数 / 标量场 / 频率 f",
        name_en="Function / Scalar Field / Frequency f",
        intuition_zh="建立输入到输出的确定映射关系；在信号物理中也表示每秒周期数（Hz）。",
        intuition_en="Deterministic input-to-output mapping; in signals/physics also denotes cyclic frequency in Hz.",
        scope_zh="需满足连续/可微/可积等前提；频率单位 Hz = s⁻¹。",
        scope_en="Subject to continuity/differentiability/integrability assumptions; Hz = s⁻¹ for frequency.",
        misconception_zh="默认所有函数都可导或光滑，忽略拐点、尖点与间断点。",
        misconception_en="Assuming every function is smooth/differentiable everywhere, ignoring corners or discontinuities.",
    ),
    "H": _SymbolProfile(
        role="function",
        name_zh="频率响应 / 信息熵 / 哈密顿量 H",
        name_en="Transfer Function / Entropy / Hamiltonian H",
        intuition_zh="在信号系统中刻画系统对各频率正弦波的放大倍数与相移；在信息论中度量平均不确定性。",
        intuition_en="Characterizes per-frequency gain and phase shift of an LTI system, or average uncertainty in information theory.",
        scope_zh="复值频率响应 H(jω)；信息熵 ≥ 0（单位 bit 或 nat）。",
        scope_en="Complex-valued frequency response H(jω); non-negative entropy in bits or nats.",
        misconception_zh="把频率响应的模 |H(jω)| 当作完整系统特性，忽略相位响应对波形失真的影响。",
        misconception_en="Looking only at magnitude |H(jω)| and ignoring phase response distortion.",
    ),
    "R": _SymbolProfile(
        role="parameter",
        name_zh="电阻 / 半径 / 气体常数 R",
        name_en="Resistance / Radius / Gas Constant R",
        intuition_zh="电路中阻碍电流通过并将电能耗散为热的比例系数。",
        intuition_en="Proportionality factor opposing electric current and dissipating energy as heat.",
        scope_zh="正实数 R > 0，电阻单位 Ω = V/A。",
        scope_en="Positive real R > 0, unit Ω = V/A.",
        misconception_zh="把欧姆定律 V = IR 套用于非线性器件（如二极管）而不区分动态电阻 dV/dI。",
        misconception_en="Applying constant-R Ohm's law to nonlinear devices instead of dynamic resistance dV/dI.",
    ),
    "C": _SymbolProfile(
        role="parameter",
        name_zh="电容 / 积分常数 C",
        name_en="Capacitance / Integration Constant C",
        intuition_zh="电路中衡量单位电压下储存电荷的能力，与 R 共同决定 RC 滤波器的时间常数 τ = RC。",
        intuition_en="Charge stored per unit voltage; together with R sets the RC filter time constant τ = RC.",
        scope_zh="电容 C > 0（单位 F = s/Ω）；不定积分中为任意常数。",
        scope_en="C > 0 (Farads = s/Ω) in circuits; arbitrary constant in indefinite integrals.",
        misconception_zh="不定积分忘记加常数 C，或误以为电容能瞬间跳变电压。",
        misconception_en="Omitting +C in indefinite integrals or assuming capacitor voltage can jump instantaneously.",
    ),
    r"\sin": _SymbolProfile(
        role="function",
        name_zh="正弦函数 sin",
        name_en="Sine Function sin",
        intuition_zh="单位圆上旋转角对应的纵坐标投影，刻画周期振荡的垂直分量。",
        intuition_en="Vertical coordinate projection on the unit circle, modeling periodic oscillation.",
        scope_zh="无量纲，实自变量取弧度，值域 [-1, 1]，周期 2π。",
        scope_en="Dimensionless; takes radians on ℝ with range [-1, 1] and period 2π.",
        misconception_zh="在求导或小角近似 sin θ ≈ θ 中误用角度制而非弧度制。",
        misconception_en="Using degrees instead of radians in derivatives or the small-angle approximation sin θ ≈ θ.",
    ),
    r"\cos": _SymbolProfile(
        role="function",
        name_zh="余弦函数 cos",
        name_en="Cosine Function cos",
        intuition_zh="单位圆上旋转角对应的横坐标投影，也度量两个向量的方向对齐程度。",
        intuition_en="Horizontal coordinate projection on the unit circle; also measures directional alignment between vectors.",
        scope_zh="无量纲，实自变量取弧度，值域 [-1, 1]，偶函数。",
        scope_en="Dimensionless; takes radians on ℝ with range [-1, 1], even function.",
        misconception_zh="把 cos(-x) 误记为 -cos(x)（余弦是偶函数，cos(-x) = cos(x)）。",
        misconception_en="Treating cos as odd (cos(-x) = cos(x), not -cos(x)).",
    ),
    r"\det": _SymbolProfile(
        role="operator",
        name_zh="行列式算子 det",
        name_en="Determinant Operator det",
        intuition_zh="度量线性变换对空间有向体积（面积）的缩放倍率；为 0 意味着空间被压扁降维。",
        intuition_en="Measures signed volume scaling factor of a linear map; zero means the space collapses to lower dimension.",
        scope_zh="仅定义于 n × n 方阵，输出实数或复数标量。",
        scope_en="Defined only on square n × n matrices, returning a real or complex scalar.",
        misconception_zh="误以为 det(A + B) = det(A) + det(B)（行列式满足乘性 det(AB) = det(A)det(B)，但不满足加性）。",
        misconception_en="Assuming det(A + B) = det(A) + det(B) instead of multiplicativity det(AB) = det(A)det(B).",
    ),
    r"\exp": _SymbolProfile(
        role="function",
        name_zh="指数函数 exp",
        name_en="Exponential Function exp",
        intuition_zh="变化率与当前值严格成正比的自然增长/衰减曲线，将加法映射到乘法。",
        intuition_en="Natural growth/decay whose rate equals its own value, turning addition into multiplication.",
        scope_zh="输入量必须无量纲；实数输入恒有 exp(x) > 0。",
        scope_en="Requires a dimensionless argument; strictly positive exp(x) > 0 for all real x.",
        misconception_zh="误把 exp(a + b) 拆成 exp(a) + exp(b)（正确应为 exp(a)·exp(b)）。",
        misconception_en="Splitting exp(a + b) into exp(a) + exp(b) instead of exp(a)·exp(b).",
    ),
    r"\ln": _SymbolProfile(
        role="function",
        name_zh="自然对数 ln",
        name_en="Natural Logarithm ln",
        intuition_zh="指数函数的反函数：回答“e 需要自乘多少次才能得到该数”，将乘法化为加法。",
        intuition_en="Inverse of exp: turns multiplicative scaling and probabilities into additive log-scale steps.",
        scope_zh="实数域要求真数严格大于 0（x > 0），输出无量纲实数。",
        scope_en="Requires strictly positive argument x > 0 over the reals; dimensionless output.",
        misconception_zh="误写 ln(a + b) = ln(a) + ln(b) 或忽略定义域 x > 0。",
        misconception_en="Writing ln(a + b) = ln(a) + ln(b) or ignoring the domain x > 0.",
    ),
    "I": _SymbolProfile(
        role="constant",
        name_zh="单位矩阵 / 电流 I",
        name_en="Identity Matrix / Current I",
        intuition_zh="线代中保持任意向量不变的单位变换；电路中表示单位时间内通过截面的电荷量。",
        intuition_en="Identity linear map leaving every vector unchanged, or electric charge flow per second in circuits.",
        scope_zh="n × n 对角全 1 方阵；电路电流 SI 单位安培 A。",
        scope_en="n × n diagonal matrix of ones; or electric current in amperes (A).",
        misconception_zh="矩阵方程中把常数 λ 直接减矩阵 A（必须乘以同维单位矩阵 λI 后才能相减）。",
        misconception_en="Subtracting a scalar λ directly from matrix A without multiplying by identity matrix I.",
    ),
}

# Ordered compound + simple LaTeX token patterns.
# Longer compound patterns MUST come before single-symbol patterns.
_TOKEN_PATTERNS: tuple[tuple[str, str], ...] = (
    # Big operators with both bounds or single bound: \int_a^b, \int_{-\infty}^{\infty}, \sum_{i=1}^{n}
    (
        "big_op",
        r"\\(?:oint|iint|iiint|int|sum|prod|lim)"
        r"(?:\s*_(?:\{[^{}]*\}|\\[A-Za-z]+|[A-Za-z0-9+\-]))?"
        r"(?:\s*\^(?:\{[^{}]*\}|\\[A-Za-z]+|[A-Za-z0-9+\-]))?",
    ),
    # Gradient / divergence / curl with target: \nabla \cdot \mathbf{E}, \nabla f
    (
        "nabla_op",
        r"\\nabla(?:\s*\\(?:cdot|times)\s*(?:\\(?:mathbf|vec|boldsymbol)\{[A-Za-z0-9_]+\}|[A-Za-z])|\s+(?:\\(?:mathbf|vec)\{[A-Za-z0-9_]+\}|[A-Za-z]))?",
    ),
    # Partial derivative token \partial f or \partial x or lone \partial
    (
        "partial_op",
        r"\\partial(?:\s*[A-Za-z])?",
    ),
    # Probability notation P(A|B), P(B|A), P(A), P(B)
    (
        "prob_expr",
        r"(?<![A-Za-z\\])P\s*\([A-Za-z0-9,\s|\\]+\)",
    ),
    # Expectation / Variance operator \mathbb{E}, \mathrm{Var}
    (
        "stat_op",
        r"\\mathbb\{[A-Z]\}|\\(?:mathrm|operatorname)\{(?:Var|Cov|det|tr|rank|diag)\}",
    ),
    # Styled vectors / matrices / estimators: \mathbf{A}, \vec{F}, \hat{\theta}, \boldsymbol{\sigma}, \vec{\omega}
    (
        "styled_sym",
        r"\\(?:mathbf|vec|boldsymbol|hat|bar|tilde|mathcal)\{(?:\\[A-Za-z]+|[A-Za-z0-9_]+)\}",
    ),
    # Greek symbols with optional simple subscript: \lambda_i, \sigma_x, \varepsilon_0
    (
        "greek_sym",
        r"\\(?:alpha|beta|gamma|delta|epsilon|varepsilon|zeta|eta|theta|vartheta|iota|kappa|"
        r"lambda|mu|nu|xi|pi|rho|sigma|tau|upsilon|phi|varphi|chi|psi|omega|"
        r"Gamma|Delta|Theta|Lambda|Xi|Pi|Sigma|Phi|Psi|Omega|infty)"
        r"(?![A-Za-z])(?:_(?:\{[A-Za-z0-9+\-]+\}|[A-Za-z0-9]))?",
    ),
    # Named math functions with optional argument: \sin, \cos, \exp, \ln, \log
    (
        "named_fn",
        r"\\(?:sin|cos|tan|exp|ln|log|det)(?![A-Za-z])",
    ),
    # Function call with simple variable like f'(x), f(x), H(j\omega), X(\omega), x(t)
    (
        "fn_call",
        r"(?<![A-Za-z\\])[A-Za-z]'?\(\s*(?:j\\omega|\\omega|[a-zA-Z])\s*\)",
    ),
    # Subscripted single letter variable: x_i, x_0, a_{ij}, k_B
    (
        "sub_var",
        r"(?<![A-Za-z\\])[A-Za-z]_(?:\{[A-Za-z0-9,]+\}|[A-Za-z0-9])",
    ),
    # Standalone math letter (excluding commands like \frac, \cdot, \text, and differentials dx handled softly)
    (
        "bare_var",
        r"(?<![A-Za-z\\])[A-Za-z](?![A-Za-z])",
    ),
)

_IGNORED_BARE_LETTERS = frozenset({"d"})
_DIFFERENTIAL_GREEK_RE = re.compile(
    r"^\\(?:alpha|beta|gamma|delta|epsilon|varepsilon|zeta|eta|theta|vartheta|iota|kappa|"
    r"lambda|mu|nu|xi|pi|rho|sigma|tau|upsilon|phi|varphi|chi|psi|omega)(?![A-Za-z])"
)
_TEX_COMMAND_ARG_SKIP_RE = re.compile(
    r"\\(?:text|mathrm|operatorname|begin|end|color|textcolor|colorbox|fcolorbox)\{[^{}]*\}"
)


def normalize_formula_latex(raw: str) -> str:
    """Strip outer math delimiters and normalize spacing while keeping valid KaTeX/LaTeX."""
    s = str(raw or "").strip()
    if not s:
        return ""
    for left, right in (("$$", "$$"), (r"\[", r"\]"), (r"\(", r"\)"), ("$", "$")):
        if s.startswith(left) and s.endswith(right) and len(s) > len(left) + len(right):
            s = s[len(left) : -len(right)].strip()
    s = s.replace("\r\n", "\n").strip()
    # Collapse runs of spaces/tabs while preserving explicit LaTeX line breaks
    s = re.sub(r"[ \t]+", " ", s)
    return s


def _lookup_symbol_profile(token: str) -> tuple[str, _SymbolProfile | None]:
    """Resolve a raw matched LaTeX token to its canonical key in `_SYMBOL_KB`."""
    cleaned = token.strip()
    # Direct Greek / operator command prefix
    for prefix in (
        r"\nabla",
        r"\oint",
        r"\int",
        r"\sum",
        r"\prod",
        r"\lim",
        r"\partial",
        r"\mathbb{E}",
        r"\lambda",
        r"\sigma",
        r"\mu",
        r"\omega",
        r"\theta",
        r"\pi",
        r"\Delta",
        r"\varepsilon",
        r"\epsilon",
        r"\rho",
        r"\infty",
    ):
        if cleaned == prefix or cleaned.startswith(prefix + "_") or cleaned.startswith(prefix + "^") or cleaned.startswith(prefix + " "):
            return prefix, _SYMBOL_KB.get(prefix)

    # Probability expressions P(...)
    if cleaned.startswith("P(") or cleaned.startswith("P ("):
        return "P", _SYMBOL_KB["P"]

    # Unwrap styling commands like \mathbf{A} -> A or \hat{\theta} -> \theta
    m_style = re.fullmatch(
        r"\\(?:mathbf|vec|boldsymbol|hat|bar|tilde|mathcal)\{(\\[A-Za-z]+|[A-Za-z0-9_]+)\}",
        cleaned,
    )
    if m_style:
        inner = m_style.group(1)
        base = inner if inner.startswith("\\") else inner.split("_")[0]
        if base in _SYMBOL_KB:
            return base, _SYMBOL_KB[base]

    # Function calls like f(x), H(j\omega), x(t)
    m_fn = re.match(r"^([A-Za-z])'?\(", cleaned)
    if m_fn:
        base = m_fn.group(1)
        if base in _SYMBOL_KB:
            return base, _SYMBOL_KB[base]

    # Subscripted letter like x_i, v_0
    m_sub = re.match(r"^([A-Za-z])_", cleaned)
    if m_sub:
        base = m_sub.group(1)
        if base in _SYMBOL_KB:
            return base, _SYMBOL_KB[base]

    if cleaned in _SYMBOL_KB:
        return cleaned, _SYMBOL_KB[cleaned]

    return cleaned, None


def _default_profile_for_token(token: str, kind: str, locale: Literal["zh", "en"]) -> tuple[SymbolRole, str, str, str, str]:
    is_zh = locale == "zh"
    math_label = f"${token}$"
    if kind in ("big_op", "nabla_op", "partial_op", "stat_op"):
        role: SymbolRole = "operator"
        if is_zh:
            return (
                role,
                f"算子 {math_label}",
                "对后续表达式施加特定的微积分、线性或统计变换操作。",
                "作用于满足正则性条件的函数、向量或随机变量。",
                "注意算子的作用范围（括号边界）以及是否与常数/其他算子可交换。",
            )
        return (
            role,
            f"Operator {math_label}",
            "Applies a calculus, linear, or statistical transformation to its operand.",
            "Acts on functions, vectors, or random variables satisfying regularity conditions.",
            "Watch operator scope (parentheses) and whether it commutes with neighboring terms.",
        )
    if kind in ("named_fn", "fn_call", "prob_expr"):
        role = "function"
        if is_zh:
            return (
                role,
                f"函数项 {math_label}",
                "表达输入量到输出值的结构映射或局部响应。",
                "取值受函数定义域与参数约束范围限制。",
                "区分函数整体映射关系与在某一点的特定函数值。",
            )
        return (
            role,
            f"Function {math_label}",
            "Represents a structured mapping or system response from input to output.",
            "Constrained by the function's valid domain and parameter range.",
            "Distinguish the function mapping itself from a point evaluation.",
        )
    if kind == "greek_sym":
        role = "parameter"
        if is_zh:
            return (
                role,
                f"参数 {math_label}",
                "刻画系统特征尺度、比例权重或分布形状的关键参数。",
                "实数或复数标量，量纲由所在方程两端的量纲一致性决定。",
                "注意该符号在不同学科语境下含义可能不同，应先核对本页定义。",
            )
        return (
            role,
            f"Parameter {math_label}",
            "Key parameter controlling scale, weight, or shape in the relation.",
            "Real or complex scalar whose dimension follows dimensional consistency.",
            "Greek symbols are overloaded across fields—always verify the local definition.",
        )
    role = "variable"
    if is_zh:
        return (
            role,
            f"符号 {math_label}",
            "公式中参与数量约束或变换的核心变量/量。",
            "标量、向量或矩阵（依具体学科上下文与上下标约定）。",
            "注意区分当前式中的自由自变量、固定参数与哑变量。",
        )
    return (
        role,
        f"Symbol {math_label}",
        "Core variable or quantity participating in the formula's structural relation.",
        "Scalar, vector, or matrix depending on context and subscript conventions.",
        "Distinguish free independent variables from fixed parameters and dummy indices.",
    )


def _overlaps(start: int, end: int, occupied: list[tuple[int, int]]) -> bool:
    return any(not (end <= s or start >= e) for s, e in occupied)


def _is_inside_tex_command_name(latex: str, pos: int) -> bool:
    """Return True if `pos` sits inside a TeX control sequence like `\\frac` or `\\cdot`."""
    i = pos - 1
    while i >= 0 and latex[i].isalpha():
        i -= 1
    return i >= 0 and latex[i] == "\\"


def extract_formula_tokens(
    normalized_latex: str,
    *,
    locale: Literal["zh", "en"] = "zh",
    max_tokens: int = 10,
) -> list[FormulaSymbolItem]:
    """Extract deduplicated interactive symbol tokens with exact highlight spans."""
    if not normalized_latex:
        return []

    # Regions we should never tokenize as math variables (e.g., prose inside \text{...}, \begin{aligned})
    skip_regions: list[tuple[int, int]] = [
        (m.start(), m.end()) for m in _TEX_COMMAND_ARG_SKIP_RE.finditer(normalized_latex)
    ]

    occupied: list[tuple[int, int]] = []
    raw_matches: list[tuple[int, int, str, str]] = []

    for kind, pattern in _TOKEN_PATTERNS:
        for m in re.finditer(pattern, normalized_latex):
            start, end = m.span()
            token = m.group(0).strip()
            if not token:
                continue
            if _overlaps(start, end, skip_regions) or _overlaps(start, end, occupied):
                continue
            if kind == "bare_var":
                if token in _IGNORED_BARE_LETTERS:
                    # Skip differential `d` ONLY when immediately followed by a single math
                    # variable (`dx`, `dt`, `d x`) or a Greek variable (`d\theta`), NOT TeX
                    # structural commands like `\end`, `\right`, `\cdot`, `\\`.
                    after_full = normalized_latex[end : end + 20]
                    after = after_full.lstrip(" ")
                    is_single_letter_diff = (
                        len(after) >= 1
                        and after[0].isalpha()
                        and (len(after) == 1 or not after[1].isalpha())
                    )
                    is_greek_diff = bool(_DIFFERENTIAL_GREEK_RE.match(after))
                    if is_single_letter_diff or is_greek_diff:
                        continue
                if _is_inside_tex_command_name(normalized_latex, start):
                    continue
                # Skip lone 'e' when part of \exp or scientific notation
                if start > 0 and normalized_latex[start - 1].isdigit():
                    continue
            occupied.append((start, end))
            raw_matches.append((start, end, token, kind))

    raw_matches.sort(key=lambda item: item[0])

    # Deduplicate identical tokens while merging all occurrence spans
    grouped: dict[str, tuple[str, str, list[FormulaSpan]]] = {}
    order: list[str] = []
    for start, end, token, kind in raw_matches:
        key = re.sub(r"\s+", " ", token)
        if key not in grouped:
            grouped[key] = (token, kind, [FormulaSpan(start=start, end=end)])
            order.append(key)
        else:
            grouped[key][2].append(FormulaSpan(start=start, end=end))

    is_zh = locale == "zh"
    items: list[FormulaSymbolItem] = []
    for idx, key in enumerate(order[:max_tokens]):
        token, kind, spans = grouped[key]
        _, profile = _lookup_symbol_profile(token)
        if profile is not None:
            role = profile.role
            display_name = profile.name_zh if is_zh else profile.name_en
            intuition = profile.intuition_zh if is_zh else profile.intuition_en
            scope = profile.scope_zh if is_zh else profile.scope_en
            misconception = profile.misconception_zh if is_zh else profile.misconception_en
        else:
            role, display_name, intuition, scope, misconception = _default_profile_for_token(
                token, kind, locale
            )
        items.append(
            FormulaSymbolItem(
                id=f"sym_{idx}",
                token_latex=token,
                display_name=display_name,
                role=role,
                intuition=intuition,
                dimension_or_scope=scope,
                common_misconception=misconception,
                match_spans=spans,
            )
        )
    return items


__all__ = [
    "extract_formula_tokens",
    "normalize_formula_latex",
]
