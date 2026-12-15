"""Top 50 Golden Cognitive Analogy Skeleton Library (v1.3.0).

Deterministic, zero-LLM, <1ms structural lookup library grounded in Gentner's
Structure-Mapping Theory. Each entry captures:
  1. ``relational_core``: the domain-invariant operator / variable / constraint
     structure (never surface-level label slapping).
  2. ``domain_anchors``: domain-tailored relational mappings for familiar
     learner domains (game systems, music/acoustics, sports tactics,
     photography/optics, software architecture, cooking/everyday physics,
     finance/strategy) plus a universal structural fallback.
  3. ``breakdown_boundary``: the exact mathematical / physical divergence point
     where the analogy stops holding and formal axioms take over.
"""

from __future__ import annotations

from dataclasses import dataclass
import re
from typing import Literal

SkeletonCategory = Literal[
    "calculus",
    "linear_algebra",
    "probability",
    "physics",
    "cs_ml",
]


@dataclass(frozen=True, slots=True)
class GoldenAnalogySkeleton:
    """Verified structural analogy skeleton with explicit breakdown boundary."""

    concept_id: str
    category: SkeletonCategory
    title_zh: str
    title_en: str
    pattern: re.Pattern[str]
    relational_core_zh: str
    relational_core_en: str
    domain_anchors_zh: dict[str, str]
    domain_anchors_en: dict[str, str]
    breakdown_boundary_zh: str
    breakdown_boundary_en: str


def _c(expr: str) -> re.Pattern[str]:
    return re.compile(expr, re.IGNORECASE)


def _sk(
    concept_id: str,
    category: SkeletonCategory,
    title_zh: str,
    title_en: str,
    pattern_expr: str,
    relational_core_zh: str,
    relational_core_en: str,
    anchors_zh: dict[str, str],
    anchors_en: dict[str, str],
    boundary_zh: str,
    boundary_en: str,
) -> GoldenAnalogySkeleton:
    return GoldenAnalogySkeleton(
        concept_id=concept_id,
        category=category,
        title_zh=title_zh,
        title_en=title_en,
        pattern=_c(pattern_expr),
        relational_core_zh=relational_core_zh,
        relational_core_en=relational_core_en,
        domain_anchors_zh=anchors_zh,
        domain_anchors_en=anchors_en,
        breakdown_boundary_zh=boundary_zh,
        breakdown_boundary_en=boundary_en,
    )


# ---------------------------------------------------------------------------
# Exactly 50 canonical STEM structural concepts (12 + 10 + 10 + 10 + 8 = 50)
# Ordered from more specific compound concepts to broader single-token concepts
# so lookup never shadows e.g. "directional_derivative" with "derivative".
# ---------------------------------------------------------------------------

GOLDEN_ANALOGY_SKELETONS: tuple[GoldenAnalogySkeleton, ...] = (
    # =======================================================================
    # I. Calculus, Analysis & Transforms (12)
    # =======================================================================
    _sk(
        "directional_derivative",
        "calculus",
        "方向导数",
        "Directional Derivative",
        r"方向导数|\bdirectional\s+derivative\b",
        "标量场沿单位方向向量 u 的瞬时变化率 = 梯度与 u 的点积",
        "instantaneous rate of change along unit vector u equals grad(f)·u",
        {
            "game_systems": "地图坡度固定，沿不同朝向走一步的海拔增幅取决于朝向与最陡坡向的夹角余弦",
            "sports_tactics": "防守密度梯度既定，沿不同切入方向推进的阻力变化率是总梯度在该方向上的投影",
            "default": "同一山坡上朝不同方位迈出单位步长，海拔抬升快慢由最陡方向向量在所选方向上的投影决定",
        },
        {
            "game_systems": "stepping 1 unit on a heightmap changes elevation by the dot product of your heading with the steepest slope",
            "sports_tactics": "pressure growth along a cut direction equals the projection of the defensive gradient onto that path",
            "default": "rate of elevation gain along a chosen compass heading equals the steepest-slope vector projected onto that unit heading",
        },
        "方向导数只在可微点才等于梯度点积，且必须用单位方向向量（非单位向量会放大数值）",
        "grad(f)·u requires differentiability and a unit-length u; unnormalized vectors artificially scale the rate",
    ),
    _sk(
        "gradient",
        "calculus",
        "梯度与梯度下降",
        "Gradient & Gradient Descent",
        r"梯度(?:下降)?|\bgradient(?:\s+descent)?\b",
        "多元标量场在当前点上升最快的方向与速率向量；负梯度给出局部最速下降方向",
        "vector pointing in the steepest local ascent direction with magnitude equal to max slope",
        {
            "game_systems": "多属性配装的 DPS 增益向量，各分量是单属性边际收益，合成方向是收益涨最快的加点配比",
            "photography_visual": "对焦锐度或曝光评分曲面上，同时微调光圈与快门使画质提升最快的联合方向",
            "cooking_everyday": "锅底温度场中热量上升最快的空间方向，热流沿其反方向传导",
            "software_architecture": "多参数调优面板里各指标灵敏度组成的局部方向向量，沿负方向小步更新以压低误差",
            "finance_strategy": "多资产权重微调的组合收益边际灵敏度向量，指向局部收益上升最快的再平衡方向",
            "default": "多变量曲面上的局部最陡上坡指针，各偏导数给出每个坐标轴上的独立坡度分量",
        },
        {
            "game_systems": "marginal DPS gain vector across stats; moving along it improves output fastest locally",
            "photography_visual": "joint adjustment direction across aperture/shutter/ISO that raises sharpness score fastest locally",
            "cooking_everyday": "spatial vector pointing toward the hottest spot in a pan; heat flows along its negative",
            "software_architecture": "local sensitivity vector across tuning knobs; stepping along its negative reduces loss locally",
            "finance_strategy": "marginal sensitivity vector of portfolio return to asset weights pointing to steepest local gain",
            "default": "local steepest-uphill arrow whose components are partial slopes along each coordinate axis",
        },
        "梯度只刻画一阶局部线性方向，不保证指向全局最优，且步长过大或遇鞍点/非光滑尖点会震荡失效",
        "the gradient is strictly a first-order local direction: it can stall at saddle points or overshoot with large steps",
    ),
    _sk(
        "lagrange_multipliers",
        "calculus",
        "拉格朗日乘数法",
        "Lagrange Multipliers",
        r"拉格朗日乘(?:数|子)|\blagrange\s+multipliers?\b|\blagrangian\b",
        "约束极值点处目标函数等高线与约束曲线相切，故两者梯度共线（∇f = λ∇g）",
        "at a constrained extremum, level sets of f and constraint g are tangent so grad(f) = lambda * grad(g)",
        {
            "game_systems": "总费用/体力预算锁死时，最优配装恰好落在「每花 1 点预算换来的各属性边际收益全部相等」的切点",
            "finance_strategy": "资金预算线与效用等高线相切：任何预算内的微调若还能提升效用，就说明还未到极值，λ 即影子价格",
            "sports_tactics": "薪资帽约束下补强阵容，最优分配要求各位置每多花 1 单位薪资的胜场边际增益相等",
            "cooking_everyday": "总热量或预算固定时配菜，风味等高线与预算线相切处无法靠微调配比再提味",
            "default": "在限定轨道上爬山，只有当山坡最陡方向与轨道完全垂直（无沿轨分量）时才到局部最高点",
        },
        {
            "game_systems": "under a fixed skill-point budget, optimal allocation equates marginal DPS per point across all skills; lambda is the budget shadow value",
            "finance_strategy": "utility contour tangent to the budget line: no budget-feasible trade improves utility, and lambda is the shadow price",
            "sports_tactics": "under a salary cap, optimal roster spend equalizes marginal wins per dollar across positions",
            "cooking_everyday": "maximizing flavor on a fixed calorie/cost budget reaches optimality when contours touch tangentially",
            "default": "hiking along a fixed trail reaches a local peak only when the uphill gradient is perpendicular to the trail",
        },
        "∇f = λ∇g 只是必要条件（可能为极小值或鞍点），且当约束梯度退化 ∇g=0（不满足 LICQ）或边界不等式约束时需升级为 KKT 条件",
        "grad(f)=lambda*grad(g) is only a necessary first-order condition, fails when grad(g)=0 (CQ failure), and needs KKT for inequalities",
    ),
    _sk(
        "taylor_expansion",
        "calculus",
        "泰勒展开",
        "Taylor Series & Expansion",
        r"泰勒(?:展开|级数|公式)|\btaylor\s+(?:series|expansion|polynomial)\b",
        "用锚点处的函数值、斜率、曲率等各阶导数逐级逼近局部光滑函数",
        "approximating a smooth function locally by matching value, slope, curvature, and higher derivatives at an anchor",
        {
            "game_systems": "预测移动目标落点：0 阶看当前位置，1 阶加速度直线外推，2 阶再补加速度拐弯修正",
            "photography_visual": "镜头畸变曲线在中心附近逐阶用线性、抛物线、三次项拟合，越远离中心高阶项误差越显著",
            "finance_strategy": "债券价格对利率变动的久期（一阶）+ 凸性（二阶）局部近似",
            "software_architecture": "复杂非线性函数在热点工作点附近用低次多项式查表近似，换取极低算力开销",
            "default": "用锚点处的位置、速度、加速度依次叠加修正项，在邻域内用多项式拼出原曲线",
        },
        {
            "game_systems": "projectile prediction: 0th-order position, 1st-order velocity lead, 2nd-order acceleration curvature correction",
            "photography_visual": "approximating lens distortion near center with progressive linear, quadratic, and cubic terms",
            "finance_strategy": "bond price approximation via duration (1st-order slope) plus convexity (2nd-order curvature)",
            "software_architecture": "replacing an expensive smooth curve near an operating point with a cheap low-degree polynomial",
            "default": "matching position, velocity, and acceleration at a base point to reconstruct the nearby curve",
        },
        "并非所有无穷次可微函数都等于其泰勒级数（如 e^(-1/x^2)），且仅在收敛半径内有效、远离展开点误差会急剧发散",
        "smoothness alone does not imply analyticity (e.g. exp(-1/x^2)), and validity is strictly bounded by the radius of convergence",
    ),
    _sk(
        "fundamental_theorem_calculus",
        "calculus",
        "微积分基本定理",
        "Fundamental Theorem of Calculus",
        r"微积分基本定理|牛顿[-—]?莱布尼茨|\bfundamental\s+theorem\s+of\s+calculus\b",
        "瞬时变化率的累积总量等于净状态改变量（微分与积分互为逆运算）",
        "accumulating instantaneous rates over [a,b] equals the net change F(b)-F(a)",
        {
            "game_systems": "每秒回血速率曲线下的总面积，严格等于战斗首尾时刻的净血量差",
            "finance_strategy": "连续现金流速率在区间内的累计积分，正好等于账户期末与期初净余额之差",
            "cooking_everyday": "水龙头瞬时流速随时间累积出的总水量，只看最终液位减去初始液位即可",
            "default": "把每一瞬间的微小增量逐段相加，相邻中间状态两两抵消，最终只剩终点减起点",
        },
        {
            "game_systems": "total HP gained by integrating heal-per-second equals exact ending HP minus starting HP",
            "finance_strategy": "integrating continuous cash-flow rate over a quarter equals ending balance minus starting balance",
            "cooking_everyday": "accumulating instantaneous flow rate into a tank equals final volume minus initial volume",
            "default": "summing infinitesimal increments telescopes all interior values, leaving only endpoint difference F(b)-F(a)",
        },
        "要求被积函数连续（或满足绝对连续性），遇到不可积奇点或跳跃间断不能直接机械套用 F(b)-F(a)",
        "requires continuity / absolute continuity of the antiderivative; singularities or jump discontinuities invalidate naive F(b)-F(a)",
    ),
    _sk(
        "riemann_integral",
        "calculus",
        "黎曼积分与定积分",
        "Riemann Integral",
        r"黎曼积分|定积分(?:的)?(?:几何|物理|直观|意义|本质)|\briemann\s+integral\b|\bdefinite\s+integral\b",
        "无限细分微元、局部化曲为直求和再取分割趋零的极限总量",
        "partitioning a domain into vanishing slices, summing locally constant contributions, and taking the mesh limit",
        {
            "photography_visual": "把连续亮度分布切成极细像素条求和得到总进光量，切片越细阶梯锯齿越趋近真实曲线",
            "music_acoustics": "把连续声压包络按极短时间帧切片累算总声能，采样步长趋零收敛到连续能量",
            "game_systems": "把变动 DPS 按每帧伤害切片累加，帧间隔趋于零时总伤害收敛到面积积分",
            "default": "先切碎再以直代曲求和，只要最大切片宽度趋零时上下和收敛到同一极限，即为精确总量",
        },
        {
            "photography_visual": "summing ultra-thin pixel strips of an intensity curve to compute total light energy as strip width shrinks to zero",
            "music_acoustics": "summing acoustic power over vanishing time frames to recover continuous signal energy",
            "game_systems": "accumulating frame-by-frame damage from a varying DPS curve as frame duration approaches zero",
            "default": "slicing into vanishing widths where upper and lower rectangular sums converge to one exact total",
        },
        "定积分带正负号（x 轴下方贡献负值），不等于无符号几何面积，且对剧烈震荡函数（如狄利克雷函数）黎曼不可积",
        "definite integrals are signed (not raw area) and fail on pathological everywhere-discontinuous functions like Dirichlet's",
    ),
    _sk(
        "divergence",
        "calculus",
        "散度",
        "Divergence",
        r"散度|\bdivergence\b",
        "向量场在一点处单位体积的净向外通量密度（源强或汇强）",
        "net outward flux per unit volume of a vector field at a point (local source or sink density)",
        {
            "software_architecture": "微服务节点在稳态下的净流量差：流出请求率减流入请求率，正值代表该节点在本地生成流量（源），负值代表消化/丢弃（汇）",
            "cooking_everyday": "水面某微元处单位时间内向外流出的净水量，正值像泉眼冒水，负值像排水口吸水",
            "default": "在极小封闭盒子表面统计「净流出量 ÷ 盒体积」，正为源、负为汇、零为不可压缩穿过",
        },
        {
            "software_architecture": "net request outflow minus inflow at a node: positive means locally generating traffic (source), negative means absorbing/dropping (sink)",
            "cooking_everyday": "net water leaving a tiny patch per second: positive behaves like a faucet/source, negative like a drain/sink",
            "default": "net outward flow across a shrinking closed box divided by its volume: positive source, negative sink, zero incompressible",
        },
        "散度是标量场而非方向向量，且高散度不代表该点流速很大（静止源心流速可为零而散度很大）",
        "divergence is a scalar, not a vector, and a point can have huge divergence even where field velocity itself is zero",
    ),
    _sk(
        "curl",
        "calculus",
        "旋度",
        "Curl",
        r"旋度|\bcurl\b",
        "向量场在一点处单位面积的最大环量密度与旋转轴方向（右手定则）",
        "local circulation per unit area of a vector field, oriented along the axis of maximum spin",
        {
            "cooking_everyday": "在汤面放一只极小叶轮：如果相邻水流速度差让叶轮原地自转，转轴方向和转速就对应旋度",
            "sports_tactics": "传控局部形成顺/逆时针环流拉扯防线，围绕小区域的净环向切线分量刻画局部旋转强度",
            "default": "把微型风车放入场中，推动它自转的局部剪切涡旋强度与转轴方向即旋度",
        },
        {
            "cooking_everyday": "a tiny paddlewheel placed in a simmering pot spins if adjacent currents shear past it; its spin axis and rate encode curl",
            "sports_tactics": "net rotational circulation of passing lanes around a pocket captures local swirling intensity",
            "default": "local microscopic paddlewheel spin axis and angular tendency driven by velocity shear",
        },
        "流线看起来是直的也可能有非零旋度（速度梯度剪切），流线弯曲也未必有旋度（如无旋点涡 r^-1）",
        "straight parallel streamlines with speed shear still have nonzero curl, while curved streamlines (like a 1/r vortex away from origin) can be curl-free",
    ),
    _sk(
        "fourier_transform",
        "calculus",
        "傅里叶变换",
        "Fourier Transform",
        r"傅里叶(?:变换|级数|分析)|\bfourier\s+(?:transform|series|analysis)\b",
        "将时域/空域信号正交分解为不同频率正弦复指数基的幅值与相位谱",
        "orthogonal decomposition of a time/space signal into complex sinusoid frequencies with amplitude and phase",
        {
            "music_acoustics": "把一段复杂和弦录音拆成每个音高（频率）各占多大音量与起始相位，和声混响在频域一目了然",
            "photography_visual": "把图像拆成低频大色块轮廓与高频锐利边缘/噪点，模糊滤镜即压低高频分量",
            "software_architecture": "把周期性混叠的流量波动按不同周期频率拆开，迅速定位每小时/每天定时任务尖峰",
            "default": "把复杂波动按不同频率纯波做正交内积投影，读出每个频率成分的配比与相位",
        },
        {
            "music_acoustics": "unpacking a chord recording into exact volume and phase per pitch frequency, revealing harmonics directly",
            "photography_visual": "splitting an image into low-frequency smooth shading and high-frequency sharp edges/noise",
            "software_architecture": "decomposing mixed server traffic waves into distinct periodic frequencies to isolate cron spikes",
            "default": "projecting a complex waveform onto orthogonal pure-frequency basis waves to measure amplitude and phase",
        },
        "标准傅里叶变换把信号摊到全体时间上积分，丢失了「某频率在何时出现」的时间局域性，且受时频不确定性原理制约",
        "the global Fourier transform loses time localization of transient frequencies and obeys the time-frequency uncertainty bound",
    ),
    _sk(
        "laplace_transform",
        "calculus",
        "拉普拉斯变换",
        "Laplace Transform",
        r"拉普拉斯变换|\blaplace\s+transform\b",
        "乘以衰减因子 e^(-σt) 后做频域变换，把微分方程化为复频域 s 的代数方程",
        "multiplying by exponential damping exp(-sigma*t) to convert linear ODEs into algebraic equations in complex s",
        {
            "music_acoustics": "不仅拆出振动的音高频率 ω，还同时刻画声音起振或衰减的阻尼快慢 σ（s = σ + jω）",
            "software_architecture": "把随时间耦合的微分状态演化转译成复频域传递函数代数运算，并自带初始状态入口",
            "default": "给傅里叶变换加上指数衰减调节阀 e^(-σt)，既能让发散信号收敛，又能把求导直接变成乘以 s",
        },
        {
            "music_acoustics": "generalizing pitch frequency omega with decay/growth damping sigma (s = sigma + j*omega) to capture transients",
            "software_architecture": "compiling coupled time-domain differential dynamics into algebraic transfer functions with initial conditions baked in",
            "default": "adding exponential damping exp(-sigma*t) so growing signals converge and differentiation becomes multiplication by s",
        },
        "拉普拉斯变换必须标明收敛域（ROC）；同一个有理式 F(s) 对应不同收敛域会反演出因果或反因果完全不同的时域信号",
        "an algebraic F(s) is ambiguous without its Region of Convergence (ROC), which determines causality and stability",
    ),
    _sk(
        "convolution",
        "calculus",
        "卷积",
        "Convolution",
        r"卷积|\bconvolution\b",
        "翻转平移系统冲激响应核并与输入加权叠加，刻画线性时不变系统的历史记忆累积",
        "flipping, sliding, and integrating an impulse kernel over past inputs to compute an LTI system's accumulated memory",
        {
            "photography_visual": "相机失焦模糊：画面上每个真实光点按镜头点扩散核（PSF）散开，所有邻近光点的弥散圆叠加成最终像素",
            "music_acoustics": "大厅混响：每一声拍手触发固定回声衰减尾音，连续演奏的输出是历次声波与大厅冲激响应的叠加",
            "cooking_everyday": "连续往锅里分批加温，当前火候效果是过去每一刻加热量按热量散失曲线衰减后的叠加",
            "default": "当前输出不是只看此刻输入，而是过去所有时刻的输入按「距离现在的延迟权重核」加权叠加",
        },
        {
            "photography_visual": "optical blur: every true point spreads via the lens point-spread kernel, and each pixel sums overlapping blurs",
            "music_acoustics": "concert hall reverb: every note triggers the room's impulse echo tail, and output sums all overlapping tails",
            "cooking_everyday": "current pan temperature sums past heat inputs weighted by how much heat survives after each delay",
            "default": "weighted sum of past inputs through a fixed delay-response kernel encoding system memory",
        },
        "卷积公式只适用于线性时不变（LTI）系统；若系统随时间变化或非线性饱和，不能直接用单一核卷积描述",
        "convolution strictly models linear time-invariant (LTI) systems; time-varying or nonlinear saturation breaks kernel superposition",
    ),
    _sk(
        "derivative_differential",
        "calculus",
        "导数与微分",
        "Derivative & Differential",
        r"导数(?:的)?(?:几何|物理|直观)?(?:意义|本质|概念)|什么是导数|导数是|导数(?:和|与)微分|为什么导数|\bwhat\s+is\s+a\s+derivative\b|\bderivative\s+(?:and\s+differential|intuition|meaning|interpretation)\b",
        "局部最佳线性逼近的斜率：自变量微扰 dx 引起的函数线性主部增量 dy = f'(x)dx",
        "local best linear approximation slope mapping infinitesimal input change dx to principal linear change dy = f'(x)dx",
        {
            "game_systems": "面板瞬时攻速/伤害成长率：当前等级再升 1 微小格时属性曲线的切线增长斜率",
            "finance_strategy": "边际成本或边际收益：在当前产量上再多生产极微小增量时的单位成本变化率",
            "sports_tactics": "冲刺过程中的瞬时速度：把测速时间窗缩到极短时，位移变化量与时间窗之比的极限",
            "default": "把弯曲曲线在某一点不断放大到几乎成直线，那条切线的斜率即导数，线性增量即微分",
        },
        {
            "game_systems": "instantaneous marginal stat scaling at your current level — the tangent slope per tiny upgrade step",
            "finance_strategy": "marginal cost/revenue: instantaneous rate of change for an infinitesimal output increment",
            "sports_tactics": "instantaneous sprint speed as the measurement window shrinks toward zero",
            "default": "zooming into a smooth curve until it looks straight: that tangent's slope is the derivative",
        },
        "存在导数不代表离散步长 Δx=1 时增量严格等于 f'(x)·1；忽略高阶余项 o(dx) 仅在无穷小邻域成立，且尖点处不可导",
        "f'(x)*dx ignores higher-order remainder o(dx) so finite steps carry curvature error, and sharp corners have no derivative",
    ),

    # =======================================================================
    # II. Linear Algebra (10)
    # =======================================================================
    _sk(
        "eigenvalue_eigenvector",
        "linear_algebra",
        "特征值与特征向量",
        "Eigenvalues & Eigenvectors",
        r"特征值|特征向量|\beigenvalues?\b|\beigenvectors?\b",
        "在线性变换 A 作用下方向保持不变、仅发生纯伸缩（倍数 λ）的本征轴",
        "invariant directions under linear operator A that only scale by factor lambda without rotating",
        {
            "game_systems": "状态转移或属性迭代矩阵的稳定配比方向：每一轮迭代后各属性比例不变，整体只按 λ 倍缩放",
            "music_acoustics": "琴弦的各阶本征驻波模态：振动形状不变，仅整体按固有频率振幅规律伸缩",
            "photography_visual": "拉伸变形画面时，绝大多数线条都会偏转角度，唯独沿主拉伸轴的线条方向不变只被拉长或压短 λ 倍",
            "software_architecture": "图扩散或 PageRank 迭代中的不动方向：每轮传播只按 λ 倍放缩，最大特征值决定稳态收敛速率",
            "default": "空间做线性揉捏变换时，绝大多数向量都会转偏方向，唯独特征向量守住原直线只伸缩 λ 倍",
        },
        {
            "game_systems": "invariant stat/state ratio under a transition matrix: each tick preserves direction and scales purely by lambda",
            "music_acoustics": "normal vibrational modes of a string whose spatial shape stays invariant while scaling in time",
            "photography_visual": "axes that stay unrotated under an affine stretch, changing only in length by factor lambda",
            "software_architecture": "invariant directions of graph propagation / PageRank where each hop scales cleanly by lambda",
            "default": "special axes that never rotate under matrix transformation A, only stretch or flip by lambda",
        },
        "实矩阵在实数域未必有足够实特征向量（如平面旋转对应复特征值），且非对称矩阵存在不可对角化的亏损情形（需约当块）",
        "real matrices can have complex eigenvalues (pure rotations) or defective eigenspaces requiring Jordan blocks instead of diagonalization",
    ),
    _sk(
        "svd",
        "linear_algebra",
        "奇异值分解 SVD",
        "Singular Value Decomposition (SVD)",
        r"奇异值|\bsvd\b|\bsingular\s+value",
        "任意矩阵变换 = 输入空间正交旋转 Vᵀ → 沿主轴非负伸缩 Σ → 输出空间正交旋转 U",
        "any matrix factors into orthogonal input rotation V^T, non-negative axis scaling Sigma, and orthogonal output rotation U",
        {
            "photography_visual": "任何复杂图像线性映射都能拆成「找最正交纹理基 → 按清晰度权重逐轴缩放 → 旋回输出画面」，丢掉小奇异值即无损感压缩",
            "music_acoustics": "把多轨混音矩阵分解为正交主声部、各声部能量权重 Σ 和输出声道混合方向",
            "software_architecture": "推荐系统把庞大用户-物品矩阵拆成正交隐因子，按奇异值能量排序保留前 k 个主因子降维",
            "default": "把任意 m×n 矩阵拆成「旋转-纯拉伸-再旋转」三步，奇异值大小精准排序各正交方向的能量贡献",
        },
        {
            "photography_visual": "factoring an image matrix into orthogonal patterns scaled by importance Sigma; dropping tiny singular values compresses cleanly",
            "music_acoustics": "splitting a multi-track mix into orthogonal stem directions, loudness weights Sigma, and channel projections",
            "software_architecture": "factoring a user-item matrix into ranked orthogonal latent factors where top-k captures dominant signal",
            "default": "decomposing any m-by-n linear map into rotate (V^T), stretch along perpendicular axes (Sigma), and rotate (U)",
        },
        "SVD 奇异值非负且总存在，但截断前 k 项只在 Frobenius/谱范数意义下最优，不自动保证稀疏性或非负可解释性",
        "SVD exists for all matrices, but top-k truncation is optimal only under L2/Frobenius norms and does not preserve sparsity or non-negativity",
    ),
    _sk(
        "pca",
        "linear_algebra",
        "主成分分析 PCA",
        "Principal Component Analysis (PCA)",
        r"\bpca\b|主成分分析|\bprincipal\s+component",
        "旋转坐标系对齐数据协方差矩阵的特征轴，使前几个正交轴捕获最大方差信息",
        "rotating coordinates to the covariance matrix eigenvectors so leading orthogonal axes retain maximum variance",
        {
            "photography_visual": "给一团三维点云找最能看清全貌的拍照机位：先选展开最宽的水平轴，再选垂直于它的次宽轴",
            "sports_tactics": "把几十项冗余球员数据旋转压缩成「进攻产出」与「防守覆盖」等少数正交综合主轴",
            "finance_strategy": "把众多高度相关股票波动拆成市场整体因子、行业因子等互不相关的主波动轴",
            "default": "换一组正交视角观察数据云，第一轴对准数据最分散的方向，后续轴依次正交且方差递减",
        },
        {
            "photography_visual": "choosing the camera angle that reveals the widest spread of a 3D point cloud, then perpendicular next-widest axes",
            "sports_tactics": "rotating dozens of correlated player stats into a few uncorrelated composite performance axes",
            "finance_strategy": "re-expressing correlated asset returns into orthogonal market and sector variance factors",
            "default": "rotating axes to align with maximum data spread first, with each subsequent axis orthogonal",
        },
        "PCA 只捕捉线性相关与最大方差，大方差未必等于高分类区分度（噪声方差大时反而会把信号丢掉），且对特征量纲敏感需先标准化",
        "PCA captures linear variance only: high-variance noise can swamp class-discriminative signal, and unscaled units distort axes",
    ),
    _sk(
        "orthogonal_projection",
        "linear_algebra",
        "正交投影与最小二乘",
        "Orthogonal Projection & Least Squares",
        r"正交投影|最小二乘|\borthogonal\s+projection\b|\bleast\s+squares\b",
        "在子空间内寻找距目标向量欧氏距离最近的影子，充要条件是误差向量与整个子空间垂直",
        "closest approximation inside a subspace occurs uniquely when the residual error is orthogonal to the entire subspace",
        {
            "photography_visual": "太阳垂直照在桌面上，空中木棍在桌面投出的影子就是桌面内离木棍最近的向量，连线垂直于桌面",
            "software_architecture": "线性回归用可用特征子空间去逼近真实标签，残差必须与所有特征列正交才无可榨取的线性信息",
            "default": "点到平面的最短路径必然垂直于平面：投影残差与子空间中任意基向量内积都为零",
        },
        {
            "photography_visual": "an overhead shadow on a flat tabletop gives the closest point in the plane, with the drop line strictly perpendicular",
            "software_architecture": "linear regression projects targets onto the feature column space so residuals are perpendicular to every feature",
            "default": "shortest distance from a point to a subspace drops perpendicularly so residual has zero dot product with all basis vectors",
        },
        "正交投影在欧氏 L2 范数下唯一最优，但对极端离群点平方放大敏感（不如 L1 稳健），且基向量共线时正规方程病态",
        "orthogonal projection minimizes L2 error only (sensitive to outliers vs L1) and normal equations turn ill-conditioned under collinearity",
    ),
    _sk(
        "linear_transformation",
        "linear_algebra",
        "线性变换与矩阵",
        "Linear Transformation & Matrices",
        r"线性变换|矩阵(?:的)?(?:几何|本质|意义)|\blinear\s+transformation\b",
        "保持原点不动、网格平行且等距的空间映射；矩阵的各列就是基向量变换后的新落点",
        "origin-preserving map keeping grid lines parallel and evenly spaced; matrix columns record where basis vectors land",
        {
            "game_systems": "3D 引擎里的缩放/旋转/错切矩阵：只要记录单位坐标轴 i,j,k 被搬到哪里，整张地图所有顶点位置随之唯一确定",
            "photography_visual": "仿射拉伸或旋转图层，网格线保持笔直平行，三个角点新坐标即定死全图变换",
            "default": "矩阵不是死数字表，而是「动作指令」：第 k 列直接告诉你第 k 根单位基向量变换后落在哪",
        },
        {
            "game_systems": "transform matrix in a game engine: tracking where unit axes i,j,k land uniquely moves every vertex on the mesh",
            "photography_visual": "linear shear/rotation of a canvas keeps straight parallel grid lines straight and evenly spaced",
            "default": "a matrix encodes an action: column k literally records the new landing coordinates of the k-th unit basis vector",
        },
        "线性变换严禁平移（必须保持 T(0)=0）和弯曲变形；包含平移的仿射变换需升维用齐次坐标矩阵表达",
        "strict linear maps must fix the origin T(0)=0 and cannot translate or curve space; translation requires affine/homogeneous coordinates",
    ),
    _sk(
        "matrix_rank",
        "linear_algebra",
        "矩阵的秩",
        "Matrix Rank",
        r"矩阵的?秩|秩的(?:意义|含义|本质)|\bmatrix\s+rank\b|\brank\s+of\s+a\s+matrix\b",
        "线性变换输出像空间的真实有效维度（独立信息条数，扣除可被线性凑出的冗余行/列）",
        "true effective dimension of the output column space after discarding linearly redundant rows/columns",
        {
            "software_architecture": "表面有 10 个特征列，但其中 4 列可由另 6 列线性算出，真正承载独立信息的自由度（秩）只有 6",
            "photography_visual": "把三维物体压扁投影到二维照片甚至一维细线上，变换后存活下来的真实空间维度就是秩",
            "finance_strategy": "表面买了 10 种衍生品，但若收益都由 3 个底层因子线性组合决定，实际独立风险维度只有 3",
            "default": "剔除所有「能靠别人凑出来」的重复方程/特征后，真正剩下的独立维度数",
        },
        {
            "software_architecture": "10 table columns where 4 are linear formulas of the other 6 carry only 6 independent degrees of freedom (rank 6)",
            "photography_visual": "effective spatial dimension surviving after squashing a 3D scene onto a 2D plane or 1D line",
            "finance_strategy": "10 securities spanned by 3 underlying linear risk factors yield only rank-3 independent exposure",
            "default": "count of genuinely independent directions surviving after redundant combinations are removed",
        },
        "秩只衡量线性独立性，不代表非线性独立；数值计算中微小噪声会让理论低秩矩阵变成满秩，需用奇异值阈值判断有效数值秩",
        "rank detects linear redundancy only, and tiny floating-point noise makes theoretically rank-deficient matrices look full-rank without SVD thresholding",
    ),
    _sk(
        "null_space",
        "linear_algebra",
        "零空间与核空间",
        "Null Space / Kernel",
        r"零空间|核空间|\bnull\s*space\b|\bkernel\s+of\s+(?:a\s+)?(?:matrix|linear)",
        "被线性变换压扁为零向量的全部输入集合，刻画系统的「盲区」与齐次解自由度",
        "set of all inputs crushed to zero by A, capturing the transform's blind spot and homogeneous solution freedom",
        {
            "photography_visual": "沿相机视线纵深方向移动物体（理想正交投影下）画面像素毫无变化，视线方向就是该投影的零空间盲区",
            "software_architecture": "两套配置差值若落在指标映射的零空间内，则对外输出完全不可区分；秩 + 零度 = 总输入维度",
            "default": "所有被矩阵「吞掉变成 0」的非零输入方向，决定了方程 Ax=b 的解能否加上这些自由分量而保持不变",
        },
        {
            "photography_visual": "moving along an orthographic camera's depth ray produces zero image change — that blind direction is the null space",
            "software_architecture": "parameter changes inside the map's blind spot yield zero observable output delta; rank + nullity = input dim",
            "default": "all input directions crushed to zero by A, determining the free degrees of freedom added to any particular solution",
        },
        "零空间一定包含零向量且是子空间，但非齐次方程 Ax=b 的解集是平移后的仿射空间（x_p + Null(A)），本身不再是线性子空间",
        "Null(A) is always a subspace containing 0, whereas solutions to Ax=b (b!=0) form a shifted affine set x_p + Null(A), not a subspace",
    ),
    _sk(
        "determinant",
        "linear_algebra",
        "行列式",
        "Determinant",
        r"行列式(?:的)?(?:几何|直观|本质|意义)|什么是行列式|\bdeterminant\s+(?:intuition|meaning|geometry|volume)\b|\bwhat\s+is\s+a\s+determinant\b",
        "线性变换对单位面积/体积的有向缩放倍率；等于 0 表示空间被压扁降维且不可逆",
        "signed scaling factor of unit area/volume under a linear map; zero means collapse to lower dimension and non-invertibility",
        {
            "photography_visual": "把 1×1 方格图层做拉伸错切后新平行四边形的面积倍率；面积压成 0（一条线）就再也复原不回来了，负号代表左右镜像翻转",
            "game_systems": "网格变形矩阵的体积缩放系数，负值意味着模型内外翻转（法线倒置），0 意味着模型压成纸片不可逆",
            "default": "单位方块经矩阵变换后的有向体积倍数：绝对值是缩放倍数，正负号看是否翻转定向，0 表示维度塌缩不可逆",
        },
        {
            "photography_visual": "signed area multiplier of a unit square under canvas warp: negative flips orientation (mirroring), zero flattens irreversibly",
            "game_systems": "signed mesh volume scale factor: negative turns normals inside-out, zero collapses volume so no inverse exists",
            "default": "signed volume scaling factor of the unit cube; |det| scales volume, sign flips orientation, 0 signals dimensional collapse",
        },
        "行列式只对可逆性给定性判据，数值上 det 很小并不等价于矩阵接近奇异（把单位阵乘 0.1 的 100 次方 det 极小却条件数完美为 1）",
        "determinant magnitude is a poor numerical conditioning test: 0.1*I_100 has det=10^-100 yet a perfect condition number of 1",
    ),
    _sk(
        "jacobian",
        "linear_algebra",
        "雅可比矩阵",
        "Jacobian Matrix",
        r"雅可比|\bjacobian\b",
        "多元向量函数在一点处的最佳局部线性近似矩阵；其行列式刻画坐标换元时的局部微元体积拉伸比",
        "best local linear approximation matrix of a vector-valued map; its determinant gives local volume distortion under coordinate change",
        {
            "photography_visual": "广角鱼眼畸变局部放大看像一块倾斜拉伸的小网格，雅可比矩阵就是该像素邻域的局部仿射变形矩阵",
            "game_systems": "机械臂/角色骨骼关节角微调到末端手部三维位移的局部灵敏度矩阵",
            "default": "把弯曲的多维映射在局部一点展平为线性矩阵，多重积分换元时用 |det J| 补回拉伸掉的微元面积",
        },
        {
            "photography_visual": "zooming into a fisheye lens warp reveals a local affine grid stretch encoded by the Jacobian matrix",
            "game_systems": "local sensitivity matrix linking tiny joint-angle tweaks to 3D hand-effector velocity in inverse kinematics",
            "default": "local linearization of a curved multidimensional map, with |det J| compensating area/volume distortion in change of variables",
        },
        "雅可比只在无穷小邻域线性有效；det J = 0 的奇异点不代表函数不连续，但局部坐标反演会失效（如极坐标原点）",
        "Jacobian linearization holds only infinitesimally, and points with det(J)=0 break local invertibility (e.g., polar origin)",
    ),
    _sk(
        "hessian_positive_definite",
        "linear_algebra",
        "海森矩阵与正定性",
        "Hessian & Positive Definiteness",
        r"海森矩阵|黑塞矩阵|正定矩阵|二次型|\bhessian\b|\bpositive\s+definite\b|\bquadratic\s+form\b",
        "多元函数的局部二阶曲率张量；正定意味着沿所有方向都向上弯曲（局部严格碗底极小值）",
        "local second-order curvature matrix; positive definiteness means upward bowl curvature along every direction",
        {
            "game_systems": "地形曲率雷达：海森正定=四面皆上坡的纯碗底，负定=山顶，不定=马鞍口（某方向上坡、另一方向下坡）",
            "finance_strategy": "协方差矩阵正定保证任意非零资产组合权重都存在严格为正的组合方差，无免费无风险套利退化",
            "default": "二阶导数向高维的推广：正定像全方向朝上的碗底，不定则像马鞍（梯度为零却非极值）",
        },
        {
            "game_systems": "terrain curvature check: positive definite = bowl valley in all directions, indefinite = saddle pass",
            "finance_strategy": "positive-definite covariance guarantees strictly positive variance for every non-zero portfolio allocation",
            "default": "multivariate second curvature: positive definite curves upward like a bowl along every ray, indefinite forms a saddle",
        },
        "半正定（存在零特征值）时二阶判别法失效，需考察三阶及以上高阶项才能确定是极值还是拐点",
        "positive semidefiniteness (zero eigenvalues) is inconclusive for extrema and requires higher-order derivative inspection",
    ),

    # =======================================================================
    # III. Probability, Statistics & Information Theory (10)
    # =======================================================================
    _sk(
        "bayes_theorem",
        "probability",
        "贝叶斯定理",
        "Bayes' Theorem",
        r"贝叶斯|先验(?:概率)?|后验(?:概率)?|似然(?:函数)?|\bbayes(?:ian)?\b|\bposterior\b|\blikelihood\b",
        "用新观测证据的似然比把先验信念更新为后验概率：后验 ∝ 先验 × 似然",
        "updating prior belief into posterior probability by weighting hypotheses with the likelihood of observed evidence",
        {
            "game_systems": "对手露出一记可疑操作后更新他「藏大招」的胜率判断：先验常规出装率 × 该操作在不同套路下的出现概率，按比例重归一化",
            "sports_tactics": "结合球队赛季基础实力（先验）与上半场射正表现（似然），动态重估实时夺冠/赢球概率",
            "finance_strategy": "综合行业基础违约率（先验）与最新财报异常信号（似然）更新违约风险，避免忽略基率谬误",
            "software_architecture": "垃圾邮件/告警判别：结合基础故障发生率与观测特征触发率反推真实根因概率",
            "default": "在「符合新证据的样本空间」里重新切蛋糕：罕见病即使检测准确率 99%，基率极低时假阳性仍可能占多数",
        },
        {
            "game_systems": "updating suspicion of an opponent's hidden build by multiplying baseline pick rate (prior) by how often that play happens under each build (likelihood)",
            "sports_tactics": "combining pre-match team strength (prior) with first-half shot quality (likelihood) to re-normalize win probability",
            "finance_strategy": "combining base default rate (prior) with an earnings warning signal (likelihood) to avoid base-rate neglect",
            "software_architecture": "weighing incident base rate against alert trigger likelihood to rank true root causes",
            "default": "restricting the sample space to cases consistent with observed evidence and re-normalizing prior x likelihood",
        },
        "切勿混淆 P(A|B) 与 P(B|A)（检察官谬误）；若先验假设严重偏离真实基率且证据样本很少，后验仍会被错误先验主导",
        "never confuse P(A|B) with P(B|A) (prosecutor's fallacy); under sparse data, a badly misspecified prior dominates the posterior",
    ),
    _sk(
        "conditional_probability",
        "probability",
        "条件概率",
        "Conditional Probability",
        r"条件概率|\bconditional\s+probability\b",
        "在已知事件 B 发生后，把样本空间缩减到 B 内部并重新归一化 A∩B 的占比",
        "shrinking the sample universe to event B and rescaling the overlap A∩B by P(B)",
        {
            "game_systems": "已知抽卡已触发保底金光池，只在这个缩小后的子池里重新算抽到目标角色的比例",
            "sports_tactics": "只筛选「客场且主力中锋缺阵」的比赛子集，在该子集内重新计算赢球占比",
            "default": "先删掉所有与已知条件 B 矛盾的世界，再把剩下世界里的目标份额除以新总面积 P(B)",
        },
        {
            "game_systems": "once a rare loot tier triggers, re-compute your target drop rate strictly inside that reduced sub-pool",
            "sports_tactics": "filtering the schedule down to away games without a starter and recomputing win fraction inside that subset",
            "default": "discarding all outcomes outside B and re-normalizing the surviving A-and-B share by P(B)",
        },
        "条件概率依赖 P(B)>0，且统计相关性 P(A|B)>P(A) 不等价于 B 是 A 的因果原因（可能存在混杂因子）",
        "requires P(B)>0, and statistical dependence P(A|B)>P(A) never by itself proves B causes A (confounders)",
    ),
    _sk(
        "law_of_large_numbers",
        "probability",
        "大数定律",
        "Law of Large Numbers",
        r"大数定律|\blaw\s+of\s+large\s+numbers\b",
        "大量独立同分布样本的算术平均随样本量增大依概率收敛到理论期望 μ（方差按 1/n 摊薄）",
        "sample mean of many i.i.d. trials converges to expectation mu as variance shrinks like sigma^2/n",
        {
            "game_systems": "暴击率 30% 时打 5 刀可能全暴或全不暴，但打 10,000 刀后平均暴击占比稳定贴近 30%（靠大基数摊平方差，而非系统暗中补偿）",
            "finance_strategy": "保险公司对单人出险无法预知，但汇集十万独立保单后单均赔付额稳定收敛到精算期望",
            "sports_tactics": "单场投篮手感起伏大，但整季上千次出手后的真实命中率收敛到球员稳定实力水平",
            "default": "单次结果始终随机，靠海量独立重复把偶然偏差除以 n 稀释掉，而不是靠「后面故意反着补偿」",
        },
        {
            "game_systems": "a 30% crit rate fluctuates wildly over 5 hits, but over 10,000 independent hits the average settles near 30% via dilution, not karma",
            "finance_strategy": "an insurer cannot predict one claim, yet across 100,000 independent policies mean payout converges tightly to expectation",
            "sports_tactics": "single-game shooting swings wash out over a full season of attempts as sample average converges",
            "default": "averaging over n independent trials dilutes deviation by 1/n rather than forcing past streaks to 'compensate'",
        },
        "绝不能滑向赌徒谬误（独立事件不会互相补偿）；且要求期望存在（如柯西分布样本均值永不收敛）以及样本不强相关",
        "independent trials never compensate past streaks (gambler's fallacy), and convergence fails when expectation does not exist (e.g. Cauchy)",
    ),
    _sk(
        "central_limit_theorem",
        "probability",
        "中心极限定理",
        "Central Limit Theorem",
        r"中心极限定理|\bcentral\s+limit\s+theorem\b",
        "大量独立同分布随机误差（有限方差）叠加标准化后，无论单次分布多奇特，其和的形状都趋近正态钟形",
        "standardized sum of many independent finite-variance variables approaches a Gaussian bell curve regardless of individual shapes",
        {
            "game_systems": "单次随机伤害可能是均匀方块分布，但连打 50 下的总伤害分布会自然汇成中间高两边低的钟形曲线",
            "photography_visual": "传感器成千上万独立微弱电子热扰动叠加在一起，宏观上呈现标准高斯噪点分布",
            "cooking_everyday": "批次原料微差、火候波动、计时偏差等几十个独立小误差叠加，成品重量自然呈钟形分布",
            "default": "无数彼此独立的小随机推力朝左朝右随机相加，极端全同向的概率极低，互相抵消汇成正态钟形",
        },
        {
            "game_systems": "uniform per-hit damage rolls become a smooth bell curve once summed across 50 independent attacks",
            "photography_visual": "thousands of independent tiny thermal sensor fluctuations aggregate into Gaussian readout noise",
            "cooking_everyday": "dozens of independent tiny timing and ingredient variations sum into a bell-shaped loaf weight distribution",
            "default": "summing many independent small random nudges concentrates around the middle into a Gaussian shape",
        },
        "要求有限方差且弱相依；重尾幂律（如极端金融崩盘）或强正相关冲击会破坏正态近似，且小样本偏态分布收敛较慢",
        "requires finite variance and weak dependence; heavy-tailed power laws or correlated shocks violate Gaussianity, and skewed small samples converge slowly",
    ),
    _sk(
        "markov_chain",
        "probability",
        "马尔可夫链与平稳分布",
        "Markov Chain & Stationary Distribution",
        r"马尔可夫(?:链|过程|性)|平稳分布|转移矩阵|\bmarkov\s+chain\b|\bstationary\s+distribution\b",
        "未来状态概率只依赖当前状态而与历史路径无关（无记忆性）；长期占比收敛到转移矩阵左特征向量 πP=π",
        "future transition depends only on current state (memoryless); long-run occupancy satisfies pi*P = pi",
        {
            "game_systems": "大富翁掷骰子走格：下一步落哪只看现在站在哪格，不管之前绕过哪条路；跑极多回合后各格停留频率趋于稳态 π",
            "software_architecture": "网页随机游走 / 服务状态机（健康/降级/熔断）：仅由当前态与转移概率决定下步，稳态分布对应长期资源占比",
            "sports_tactics": "网球平分/占先的比分状态机：下一球后状态只取决于当前比分节点，与前面打过多少拍无关",
            "default": "每一步只看「现在在哪」按固定概率跳转，长期运行后流入每格的概率流量等于流出流量即达平稳分布",
        },
        {
            "game_systems": "board-game movement depends only on your current tile, not how you got there; long-run visit rates converge to stationary pi",
            "software_architecture": "service health state machine (OK/Degraded/Down) whose next state depends solely on current state; steady state gives uptime share",
            "sports_tactics": "tennis deuce/advantage transitions depend only on the current score node, not prior rally history",
            "default": "memoryless state-to-state hopping where long-run inflow balances outflow at stationary distribution pi*P = pi",
        },
        "平稳分布存在且唯一收敛需满足不可约与非周期（遍历性）；存在吸收态或周期振荡时不会从任意初态收敛到唯一平稳分布",
        "unique convergence requires irreducibility and aperiodicity (ergodicity); absorbing states or periodic cycles break convergence",
    ),
    _sk(
        "expected_value",
        "probability",
        "数学期望",
        "Expected Value",
        r"期望(?:值)?|数学期望|\bexpected\s+value\b",
        "随机变量各可能取值按概率质量/密度加权的重心位置，刻画长期平均回报而非单次必得值",
        "probability-weighted center of mass of outcomes representing long-run average, not a guaranteed single outcome",
        {
            "game_systems": "技能期望伤害 = 暴击率×暴击伤害 + 非暴击率×普通伤害，代表连放千次的平均每发伤害，单发未必恰好等于它",
            "finance_strategy": "投资组合各情景收益按发生概率加权的平均回报，但高期望可能伴随破产尾部风险",
            "sports_tactics": "预期进球值（xG）：同类位置射门长期平均能换回的进球贡献，单脚射门结果仍只能是 0 或 1",
            "default": "把概率当重量挂在数轴各取值点上，杠杆恰好平衡的支点就是数学期望",
        },
        {
            "game_systems": "expected skill damage weights crit and non-crit hits by probability — a long-run average that no single hit may literally equal",
            "finance_strategy": "probability-weighted average scenario payoff, which hides ruinous downside risk if viewed alone",
            "sports_tactics": "expected goals (xG): long-run average goal yield from a shot location, even though one shot yields only 0 or 1",
            "default": "the balance fulcrum (center of mass) of probability weights placed along the number line",
        },
        "期望未必是可能取到的合法值（掷骰子期望 3.5），且单次高风险决策不能只看期望（圣彼得堡悖论/凯利破产风险）",
        "expectation need not be a realizable outcome (3.5 on a die) and ignores variance/ruin risk in finite-bankroll decisions",
    ),
    _sk(
        "variance_covariance",
        "probability",
        "方差与协方差",
        "Variance & Covariance",
        r"方差|协方差|相关系数|相关性|\bvariance\b|\bcovariance\b|\bcorrelation\b",
        "方差度量围绕均值的离散波动平方均度；协方差度量两个变量同向/反向联动的线性趋势",
        "variance measures squared spread around the mean; covariance measures joint linear co-movement of two variables",
        {
            "finance_strategy": "单只股票的波动剧烈度是方差；两只股票「同涨同跌还是跷跷板对冲」看协方差，负协方差能压低组合总方差",
            "sports_tactics": "两位射手场均得分相同，但一个场场稳定 20 分（低方差）、一个忽高忽低 5–35 分（高方差）",
            "photography_visual": "画面亮度直方图展开宽窄对应对比度方差，RGB 通道协方差反映色彩联动方向",
            "default": "方差看单变量离中心晃得多厉害，协方差看两变量偏离各自均值时是同号携手还是异号相消",
        },
        {
            "finance_strategy": "variance gauges one asset's volatility; negative covariance lets two assets hedge each other to cut total portfolio risk",
            "sports_tactics": "two scorers average 20 pts: one scores 19–21 nightly (low variance), the other swings 5–35 (high variance)",
            "photography_visual": "histogram spread reflects luminance variance; channel covariance captures color co-variation",
            "default": "variance measures spread around the mean; covariance tracks whether two deviations move together or opposite",
        },
        "协方差为零仅表示无线性相关，完全可能存在强非线性依赖（如 Y=X^2 在对称分布上 Cov=0 却严格决定）",
        "zero covariance implies only zero linear correlation — variables can remain deterministically linked nonlinearly (e.g. Y = X^2)",
    ),
    _sk(
        "hypothesis_testing",
        "probability",
        "假设检验与 p 值",
        "Hypothesis Testing & p-value",
        r"假设检验|显著性检验|\bp\s*值|\bhypothesis\s+test(?:ing)?\b|\bp[-\s]?value\b",
        "在原假设 H0 为真的前提下，计算观测到当前或更极端数据的概率 p，用来判断是否足以拒斥 H0",
        "computing the probability p of data at least this extreme assuming H0 holds, to decide whether evidence rejects H0",
        {
            "software_architecture": "A/B 测试检验新按钮是否真提转化：先假定「毫无作用（H0）」，算出纯靠随机波动撞出这么大涨幅的概率 p",
            "game_systems": "怀疑抽卡池暗改概率：先按官方标称概率（H0）计算连歪这么多次有多罕见，极罕见才拒斥官方声称",
            "default": "类似反证法的概率版：先假设「没变化/纯巧合」，看手上证据在纯巧合下是否离谱到小于显著性阈值 α",
        },
        {
            "software_architecture": "A/B testing assumes 'no real lift (H0)' and computes how likely pure noise could produce a jump this large",
            "game_systems": "testing a suspected rigged drop table by computing how rare your bad streak would be under the official rate H0",
            "default": "probabilistic proof by contradiction: assume no effect (H0) and ask how extreme your observed data would be by chance",
        },
        "p 值绝不是「H0 为真的概率」，也不是效应大小；海量样本下微小无实际意义的差异也能轻易做到 p<0.01，且多次窥探会推高假阳性",
        "p-value is NOT P(H0 is true) nor effect size; huge samples make tiny trivial effects p<0.01, and peeking inflates false positives",
    ),
    _sk(
        "information_entropy",
        "probability",
        "信息熵",
        "Information Entropy",
        r"信息熵|香农熵|\b(?:information|shannon)\s+entropy\b",
        "随机事件平均消除的不确定度，等价于无损最优编码所需的最小平均比特数 H = -∑p log p",
        "average uncertainty resolved by an outcome, equal to minimum average bits needed for lossless optimal coding",
        {
            "game_systems": "猜对手出招：若对手 99% 只出固定一招，几乎无悬念（低熵）；若四招完全等概率，平均要问满 2 个是非题才能猜中（高熵）",
            "software_architecture": "无损压缩算法的理论极限：重复度高、分布集中的日志文本熵低极易压小，纯随机密文熵满几乎压不动",
            "default": "衡量「平均需要问多少个最优是非题」才能消除悬念，分布越均匀不确定性（熵）越大",
        },
        {
            "game_systems": "if an opponent uses one move 99% of the time, uncertainty is near zero (low entropy); 4 equally likely moves need 2 yes/no bits (high entropy)",
            "software_architecture": "theoretical floor for lossless compression: repetitive logs have low entropy and shrink well; uniform random bytes cannot compress",
            "default": "minimum average yes/no questions needed to identify an outcome; uniform distributions maximize entropy",
        },
        "香农信息熵只度量符号分布的统计不确定性，不管内容是否「有语义价值」（纯白噪声信息熵最高但毫无语义）",
        "Shannon entropy measures statistical unpredictability, not semantic value (pure white noise has maximal entropy yet zero meaning)",
    ),
    _sk(
        "kl_cross_entropy",
        "probability",
        "交叉熵与 KL 散度",
        "Cross-Entropy & KL Divergence",
        r"交叉熵|相对熵|\bkl\s*散度|\bcross[-\s]?entropy\b|\bkl\s+divergence\b|\bmutual\s+information\b|互信息",
        "用近似分布 Q 去编码真实分布 P 时付出的平均比特数（交叉熵），超出的额外浪费即为 KL(P||Q)",
        "average code length when encoding true distribution P using code optimized for Q; extra wasted bits equal KL(P||Q)",
        {
            "software_architecture": "按预测词频表 Q 给真实语料 P 分配短/长编码：Q 越贴近 P 浪费越少，KL 散度就是因模型猜偏多花的平均比特代价",
            "finance_strategy": "按错估的市场概率 Q 押注凯利仓位，相对真实概率 P 损失的长期对数增长率恰好等于 KL(P||Q)",
            "default": "用「别人的预期分布 Q」给「真实世界 P」打包：交叉熵是总打包成本，减去 P 自身底线熵后多出来的浪费就是 KL 散度",
        },
        {
            "software_architecture": "building a compression table for model Q and applying it to real traffic P wastes exactly KL(P||Q) extra bits on average",
            "finance_strategy": "betting Kelly fractions with a misspecified model Q sacrifices exactly KL(P||Q) in long-run log growth rate",
            "default": "cross-entropy is total bits spent using Q's code on P's events; subtracting P's irreducible entropy leaves KL waste",
        },
        "KL 散度不是严格数学距离：它不对称 KL(P||Q) ≠ KL(Q||P) 且不满足三角不等式，若 Q=0 而 P>0 则发散为无穷大",
        "KL divergence is NOT a true metric: it is asymmetric KL(P||Q) != KL(Q||P), violates triangle inequality, and blows up if Q=0 where P>0",
    ),

    # =======================================================================
    # IV. Physics, Control & Chemistry (10)
    # =======================================================================
    _sk(
        "feedback_pid",
        "physics",
        "负反馈与 PID 控制",
        "Feedback Control & PID",
        r"反馈控制|\bpid\b|负反馈|正反馈|\bfeedback\s+control\b",
        "实时测量输出与目标的误差：P 按当前误差纠正、I 消除累计稳态静差、D 按变化趋势提前刹车防超调",
        "closed-loop error correction: P reacts to present error, I eliminates accumulated steady-state offset, D brakes on rate of change",
        {
            "cooking_everyday": "淋浴调水温：离目标越远拧越猛（P）、一直微凉就慢慢多开一点消残差（I）、发现水温飙升太快就提前回拧免烫手（D）",
            "game_systems": "赛车自动巡航贴弯心：偏离车道越多打方向越狠（P）、侧风持续吹偏时补常驻修正角（I）、快回中线时提前回正防画龙（D）",
            "software_architecture": "自动限流/扩缩容控制器：按当前延迟差调并发（P）、消长期负载漂移（I）、见斜率陡升提前预刹车（D）",
            "default": "实时比对「现在值与目标值」的偏差：看当下（P）、算历史总账（I）、预判变化趋势刹车（D）",
        },
        {
            "cooking_everyday": "shower temperature tuning: big turn for big gap (P), slow nudge to remove lingering chill (I), backing off early as heat surges (D)",
            "game_systems": "auto-steering lane keep: steer proportional to offset (P), trim for steady crosswind (I), counter-steer as you snap back to avoid fishtailing (D)",
            "software_architecture": "autoscaler/concurrency controller reacting to current latency error (P), persistent drift (I), and sharp spike slope (D)",
            "default": "error-driven closed loop balancing present gap (P), accumulated offset (I), and braking against rapid swings (D)",
        },
        "回路存在显著测量/执行延迟时，增益过大或 D 项放大高频噪声会反而把负反馈变成自激振荡失稳；执行器饱和还会引发积分饱和",
        "loop delay turns high-gain feedback unstable, D amplifies sensor noise, and actuator limits cause integral windup",
    ),
    _sk(
        "resonance_damping",
        "physics",
        "共振与阻尼",
        "Resonance & Damping",
        r"共振|谐振|阻尼|\bresonance\b|\bdamping\b",
        "外驱频率贴近系统固有频率时能量持续同相注入使振幅剧增，而阻尼项按速度耗散能量封顶振幅",
        "external driving near natural frequency injects energy in phase to amplify oscillation until velocity-proportional damping balances it",
        {
            "music_acoustics": "音箱共鸣箱与吉他弦：拨动频率贴合琴腔固有频率时能量高效叠加放大，按弦吸能（阻尼）决定余音衰减快慢",
            "sports_tactics": "推秋千踩准摆动固有节拍，每次轻推都同相叠加越荡越高；空气与摩擦阻力决定最高振幅上限",
            "default": "外力节拍与系统固有节拍对齐时，每周期都在同方向加力累积能量，阻尼负责把机械能泄出控峰",
        },
        {
            "music_acoustics": "matching a guitar body's natural mode builds loud sustained tone, while string damping controls decay time",
            "sports_tactics": "pushing a swing in phase with its natural rhythm compounds amplitude until drag caps the peak",
            "default": "in-phase periodic driving pumps energy into the natural mode while damping dissipates energy to bound peak amplitude",
        },
        "真实非线性系统在大振幅时固有频率会漂移（硬/软弹簧效应），阻尼使共振峰频率略低于无阻尼固有频率 ω0",
        "large amplitudes shift natural frequency via nonlinearity, and damping shifts the peak response slightly below undamped omega_0",
    ),
    _sk(
        "conservation_laws",
        "physics",
        "守恒定律",
        "Conservation Laws",
        r"守恒定律|能量守恒|动量守恒|\bconservation\s+law",
        "在封闭/对称系统内，状态可跨形式转移但总量严格不变，允许跳过复杂中间过程直连初末态",
        "in isolated/symmetric systems, a total invariant stays constant across form conversions, linking initial and final states directly",
        {
            "finance_strategy": "封闭账户体系内部任意转账（能量/动量转移）不改变总资金余额，核算初末总账即可绕过中间流水",
            "game_systems": "封闭竞技场内无外部刷币时，玩家间击杀转移的金币总池恒定，初末总额相等",
            "default": "封闭系统像只做内部搬运的账本：形式可变、局部可增减，但只要边界无净输入输出，总量始终锁死",
        },
        {
            "finance_strategy": "internal transfers across closed accounts rearrange balances while leaving total balance invariant",
            "game_systems": "in a zero-faucet arena, gold moves between players while the total pool remains fixed",
            "default": "a closed ledger: quantities convert forms internally while their sum stays invariant across any path",
        },
        "守恒定律严格依赖系统边界条件（如机械能守恒要求无非保守耗散力做功、动量守恒要求外合冲量为零），开放系统必须计入边界通量",
        "conservation strictly requires isolation/symmetry (no non-conservative dissipation for mechanical energy; zero net external impulse for momentum)",
    ),
    _sk(
        "thermodynamic_entropy",
        "physics",
        "热力学熵与卡诺效率",
        "Thermodynamic Entropy & Carnot Limit",
        r"热力学|卡诺|热寂|\bthermodynamic(?:s|\s+entropy)?\b|\bcarnot\b",
        "微观可行状态数的对数度量能量品质的不可逆退化；热机效率受高低温热源温差比 1 - Tc/Th 硬封顶",
        "log count of accessible microstates measuring irreversible energy dispersal; heat-engine efficiency is hard-capped at 1 - Tc/Th",
        {
            "cooking_everyday": "热水与冷水倒进同一杯自发混合变温水（高熵），却绝不会自发分回一半开水一半冰水；温差越大才越容易做功",
            "software_architecture": "计算耗散成废热不可免费回收，系统只能在消耗外部有序能量做功的前提下维持局部低熵有序",
            "default": "能量总量守恒但「可用集中度」会单向耗散，热机效率极限只由高温源与低温汇的绝对温度比决定",
        },
        {
            "cooking_everyday": "hot and cold water spontaneously mix into lukewarm (higher entropy) and never unmix on their own; work requires a temperature gradient",
            "software_architecture": "maintaining local low-entropy order requires exporting greater heat entropy to the environment",
            "default": "energy is conserved in quantity but degrades in usable quality; maximum conversion fraction depends only on 1 - Tc/Th",
        },
        "局部系统完全可以熵减（如冰箱制冷、生命成长），第二定律约束的是「系统 + 环境」总孤立宇宙的熵不减，且温标必须用开尔文 K",
        "local entropy can decrease (refrigerators, life) as long as total isolated universe entropy rises, and Carnot requires absolute Kelvin temperatures",
    ),
    _sk(
        "le_chatelier_equilibrium",
        "physics",
        "化学平衡与勒夏特列原理",
        "Chemical Equilibrium & Le Chatelier",
        r"化学平衡|勒夏特列|\ble\s+chatelier\b|\bchemical\s+equilibrium\b",
        "正逆反应速率相等的动态稳态；施加外部微扰时平衡朝「部分抵消该微扰」的方向移动",
        "dynamic steady state where forward and reverse rates match; external perturbations shift balance to partially counteract the change",
        {
            "game_systems": "双阵营匹配池人数动态平衡：某阵营突然拥堵（浓度升高），系统奖励把玩家推向另一侧缓解拥堵，但无法完全回到零排队",
            "finance_strategy": "供需均衡价格：外部供给冲击抬高价格后，需求缩减与替代供给增加会部分缓和涨幅，但形成新均衡",
            "default": "动态平衡不是反应停止而是来回速度打平；你往天平哪头加压，系统就顺势朝泄压方向偏移一部分",
        },
        {
            "game_systems": "matchmaking queue balance: spiking players on one side triggers incentives shifting flow the other way to partially relieve congestion",
            "finance_strategy": "market equilibrium: a supply shock raises price, which induces demand pullback and new entry to partially offset the shock",
            "default": "dynamic balance where forward equals reverse rate; perturbing pressure/concentration shifts equilibrium to partially oppose the stress",
        },
        "勒夏特列只是定性趋势原则且只能「部分削弱」而非完全抵消；改变压强对气体摩尔数相等的反应无效，且催化剂只加速不改平衡位置",
        "Le Chatelier is qualitative and only partially offsets stress; catalysts speed both directions equally without shifting equilibrium",
    ),
    _sk(
        "impedance_rlc",
        "physics",
        "阻抗与电容电感相位",
        "Impedance & RLC Phase",
        r"阻抗|电感|电容(?:与|和)?电感|\brlc\b|\bimpedance\b",
        "交流电路中复数广义阻力 Z = R + j(ωL - 1/ωC)，同时决定幅值衰减与电压电流的相位超前/滞后",
        "complex AC resistance Z = R + j(wL - 1/wC) encoding both amplitude opposition and voltage-current phase shift",
        {
            "music_acoustics": "均衡器分频滤波：低频容易过电感（像重物怕高频剧变）、高频容易过电容（像弹性膜通高频），谐振频率处感抗容抗抵消最通畅",
            "default": "电阻直接耗能无相移，电感抵抗电流突变（高频阻大），电容抵抗电压突变（低频阻大），复平面相位合算总阻力",
        },
        {
            "music_acoustics": "audio crossover filtering: inductors pass bass/block treble while capacitors pass treble/block bass, cancelling at resonance",
            "default": "resistors dissipate in phase, inductors oppose fast current swings (high-freq), capacitors oppose slow voltage buildup (low-freq)",
        },
        "复阻抗相量法仅适用于线性元件的单一频率正弦稳态，对瞬态开关冲击或非线性二极管不能直接用代数 Z 求解",
        "complex phasor impedance strictly applies to linear sinusoidal steady-state; transients and nonlinear devices require differential equations",
    ),
    _sk(
        "phase_transition",
        "physics",
        "相变与临界点",
        "Phase Transition & Critical Point",
        r"相变|临界点|\bphase\s+transition\b|\bcritical\s+point\b",
        "控制参数连续微调跨越阈值时，系统宏观序参量发生突变或导数奇异（对称性破缺）",
        "smoothly tuning a control parameter past a threshold triggers a qualitative jump or singularity in macroscopic order",
        {
            "cooking_everyday": "持续给冰水加热，到 0°C 融化或 100°C 沸腾时，继续吸热温度却卡住不动，能量全用来打碎分子结构完成质变",
            "software_architecture": "队列到达率接近服务率 ρ→1 时，微小流量增量会让排队延迟呈非线性雪崩式跃升",
            "default": "微观相互作用竞争达到临界门槛时，量变突然引发宏观组织结构彻底重排",
        },
        {
            "cooking_everyday": "heating ice smoothly hits 0°C where added heat breaks lattice order instead of raising temperature, switching macroscopic state",
            "software_architecture": "pushing queue utilization toward 1 causes a sharp transition from bounded latency to runaway backlog",
            "default": "microscopic competing forces hit a threshold where smooth parameter change triggers sudden macroscopic reorganization",
        },
        "一级相变伴随潜热与不连续跳跃，二级连续相变无潜热但关联长度发散；有限尺寸系统不会出现数学上的严格发散奇点",
        "first-order transitions have latent heat/jumps while second-order ones diverge smoothly in correlation length; finite systems round sharp singularities",
    ),
    _sk(
        "standing_wave",
        "physics",
        "驻波与本征模态",
        "Standing Waves & Normal Modes",
        r"驻波|本征模态|\bstanding\s+wave\b|\bnormal\s+modes?\b",
        "两列反向等幅同频行波在边界反射干涉叠加，形成空间波节固定不动、仅原地振荡的离散谐波",
        "superposition of opposing equal waves constrained by boundaries, creating fixed spatial nodes and quantized harmonic modes",
        {
            "music_acoustics": "吉他弦两端锁死，只有半波长整数倍能稳稳卡在弦上发声（基音与泛音），波节处弦纹丝不动",
            "default": "波在边界来回反射叠加，只有满足边界零点条件的特定离散频率才能自我强化存活下来",
        },
        {
            "music_acoustics": "a guitar string fixed at both ends sustains only integer half-wavelengths (fundamental + overtones) with stationary nodes",
            "default": "boundary reflections cancel most frequencies and reinforce only quantized wavelengths matching the boundary constraints",
        },
        "理想驻波没有净能量沿空间传播（能量仅在波腹动能与势能间原地互换），且边界不完全刚性时会出现泄漏与频偏",
        "ideal standing waves carry zero net energy flux along space, and imperfect/lossy boundaries leak energy and broaden discrete peaks",
    ),
    _sk(
        "torque_angular_momentum",
        "physics",
        "力矩与角动量",
        "Torque & Angular Momentum",
        r"力矩|角动量|转动惯量|\btorque\b|\bangular\s+momentum\b|\bmoment\s+of\s+inertia\b",
        "旋转世界里的力与动量对应物：离轴力臂越长撬动效应越大（τ = r×F），外力矩为零时收缩半径必加快转速",
        "rotational analogues of force and momentum: lever arm amplifies turning effect (tau = r x F), and shrinking radius speeds spin when net torque is zero",
        {
            "sports_tactics": "花样滑冰旋转时收紧双臂缩小转动惯量 I，因冰面外力矩近似为零，角动量 L=Iω 守恒迫使转速 ω 骤增",
            "default": "推门远离合页更省力（力臂 r 放大力矩），旋转物体把质量往转轴中心收拢就会越转越快",
        },
        {
            "sports_tactics": "a figure skater pulling arms inward cuts moment of inertia I, forcing angular speed omega up to conserve L = I*omega",
            "default": "pushing a door far from the hinge maximizes lever torque; pulling mass toward the spin axis accelerates rotation",
        },
        "角动量是依赖参考原点选取的矢量，且三维刚体转动惯量是张量而非标量（主轴不对齐时会产生进动与章动）",
        "angular momentum depends on the chosen origin, and 3D rotational inertia is a tensor whose off-axis spin causes precession",
    ),
    _sk(
        "electric_potential_field",
        "physics",
        "电势与电场梯度",
        "Electric Potential & Field Gradient",
        r"电势|电位|电场(?:强度|梯度)|\belectric\s+potential\b|\belectric\s+field\b",
        "电势是单位正电荷的能量海拔，静电场是电势下降最陡的坡度方向（E = -∇V）",
        "electric potential is energy elevation per unit charge, and electrostatic field points down its steepest slope (E = -grad V)",
        {
            "game_systems": "地图等高线海拔高度是电势 V，球放在斜坡上滚下去的推力方向和大小就是电场 E = -∇V",
            "cooking_everyday": "等温线/海拔图：高度本身决定势能高低，但让水流动的不是绝对高度而是两地之间的坡度落差",
            "default": "电势是标量「高度」，电场是矢量「坡度」：正电荷总顺着电势最陡下坡方向受力",
        },
        {
            "game_systems": "potential V is map elevation while field E = -grad(V) is the downhill push vector acting on a unit ball",
            "cooking_everyday": "flow is driven not by absolute height but by the steepness of height drop between adjacent points",
            "default": "potential is scalar elevation and field is its negative slope vector pushing positive charge downhill",
        },
        "E = -∇V 仅对静电场（无时变磁场）严格成立；磁场变化会产生非保守涡旋感生电场，此时不能只用单一标量电势描述",
        "E = -grad(V) holds only for electrostatics; time-varying magnetic fields induce non-conservative curl E requiring vector potential A",
    ),

    # =======================================================================
    # V. Computer Science, ML & Discrete Systems (8)
    # =======================================================================
    _sk(
        "backpropagation",
        "cs_ml",
        "反向传播与链式法则",
        "Backpropagation & Chain Rule",
        r"反向传播|\bbackprop(?:agation)?\b",
        "把最终损失误差按计算图自尾向头复用局部雅可比乘积，高效分摊给每个参数的梯度责任",
        "reusing intermediate chain-rule sensitivities backward through a computation graph to assign exact gradient credit to every weight",
        {
            "cooking_everyday": "一道菜太咸了，从出锅味觉误差往回逐工序追责：最后淋酱占多少责任、腌制环节占多少责任，复用前段结果避免从头重复试菜",
            "software_architecture": "在有向无环计算图上做一次动态规划缓存：前向存中间值，反向一遍 O(E) 算出全部参数偏导",
            "finance_strategy": "从组合最终盈亏沿多层嵌套持仓结构自顶向下做敏感度链式分解，一次算出所有底层标的敞口",
            "default": "从最终误差倒推回去逐层乘以局部灵敏度，并缓存上游梯度避免对每个参数重复算整条链",
        },
        {
            "cooking_everyday": "tracing an overly salty dish backward step-by-step to assign exact responsibility to glazing vs marinating without re-cooking per ingredient",
            "software_architecture": "dynamic programming on a DAG: cache forward activations, then one backward pass computes all parameter gradients in O(E)",
            "finance_strategy": "propagating portfolio P&L sensitivity backward through nested holdings via chain-rule derivatives in one sweep",
            "default": "multiplying local sensitivities backward from output loss while caching shared upstream gradients",
        },
        "反向传播只是高效求一阶梯度的算法，本身不解决深层连乘导致的梯度消失/爆炸，也不直接给出最优更新步长",
        "backprop only computes exact first-order gradients efficiently; it does not by itself prevent vanishing/exploding chains or choose step sizes",
    ),
    _sk(
        "regularization_overfitting",
        "cs_ml",
        "正则化与过拟合",
        "Regularization & Overfitting",
        r"正则化|过拟合|\bregularization\b|\boverfitting\b",
        "模型容量过大背下训练噪声而非规律；正则化给参数复杂度加惩罚项以换取未见数据的泛化能力",
        "over-parameterized models memorize training noise; regularization adds a complexity penalty to preserve generalization",
        {
            "game_systems": "只背熟某一张训练图的固定背板走位（过拟合），换图就崩；正则化相当于限制走位套路复杂度，逼你学通用身法",
            "photography_visual": "强行把每个噪点都当成真实细节锐化（过拟合）；平滑约束惩罚剧烈像素抖动以保真实轮廓",
            "finance_strategy": "用几十个参数把历史 K 线回测拟合到 100% 胜率，实盘立刻失效；权重衰减限制仓位极端押注",
            "default": "在「贴紧已知样本」和「保持模型简洁光滑」之间做拉格朗日权衡，拒绝为了迁就噪声扭曲曲线",
        },
        {
            "game_systems": "memorizing exact scripted timings for one map (overfitting) fails on new maps; complexity limits force generalizable mechanics",
            "photography_visual": "treating every random sensor noise speck as real edge detail; smoothness regularization keeps true contours clean",
            "finance_strategy": "curve-fitting 20 indicators to past charts yields 100% backtest and live ruin; weight penalties curb extreme bets",
            "default": "trading off training fit against model complexity so the curve ignores random sample noise",
        },
        "正则化系数 λ 过大会引发欠拟合（连真规律也压平）；L1 促使稀疏归零而 L2 均匀收缩，两者几何约束球形不同",
        "excessive regularization causes underfitting; L1 induces exact sparsity (diamond ball) while L2 shrinks weights smoothly (sphere)",
    ),
    _sk(
        "bias_variance_tradeoff",
        "cs_ml",
        "偏差-方差权衡",
        "Bias-Variance Trade-off",
        r"偏差[-—\s]?方差|\bbias[-\s]variance\b",
        "均方泛化误差 = 欠拟合系统偏差² + 对抽样波动的敏感方差 + 不可约噪声",
        "expected squared error decomposes into systematic bias^2 (underfitting), sampling sensitivity variance, and irreducible noise",
        {
            "sports_tactics": "射箭打靶：箭簇紧聚但全偏左上角是高偏差低方差；箭群围绕靶心却满靶乱飞是低偏差高方差",
            "photography_visual": "测光固定偏暗一档但张张稳定（高偏差低方差）vs 平均曝光准但每张忽明忽暗（低偏差高方差）",
            "default": "模型太死板会稳定偏离真相（高偏差），模型太敏感会随训练样本换批剧烈摇摆（高方差）",
        },
        {
            "sports_tactics": "archery grouping: tight cluster off-center = high bias / low variance; wide scatter centered on bullseye = low bias / high variance",
            "photography_visual": "consistently 1-stop underexposed (high bias) vs wildly fluctuating exposure centered on neutral (high variance)",
            "default": "overly rigid models miss systematically (bias), while overly flexible ones swing wildly across training draws (variance)",
        },
        "在现代过参数化深度学习中存在双下降（double descent）现象，经典单 U 型复杂度曲线并非对所有插值模型无条件成立",
        "modern over-parameterized neural nets can exhibit double descent, modifying the classic single U-shaped capacity curve",
    ),
    _sk(
        "attention_mechanism",
        "cs_ml",
        "注意力机制 Q/K/V",
        "Attention Mechanism (Q/K/V)",
        r"注意力机制|自注意力|\b(?:self[-\s]?)?attention\s+mechanism\b",
        "用当前查询向量 Q 与各位置键 K 做缩放点积匹配并 softmax 归一化权重，再对值 V 动态加权聚合",
        "matching query Q against all keys K via scaled dot-product softmax weights to dynamically aggregate values V",
        {
            "software_architecture": "软哈希字典查询：传统哈希只精确命中 1 个键，注意力按 Q·K 相似度给所有键分配概率权重并混合读出对应 V",
            "music_acoustics": "多轨调音台按当前乐句需求（Q）实时识别各乐器声部匹配度（K），动态推拉推子混出当前聚焦声场（V）",
            "default": "拿着当前问题（Q）扫视全部条目索引（K），按相关性权重把对应内容（V）加权汇聚成上下文表示",
        },
        {
            "software_architecture": "soft differentiable dictionary lookup: instead of one hard key hit, softmax(Q·K/sqrt(d)) blends all values V by match score",
            "music_acoustics": "a dynamic mixing console adjusting faders across tracks (V) based on how each instrument's cue (K) matches the current phrase (Q)",
            "default": "comparing a query Q against every key K to compute normalized relevance weights that blend values V",
        },
        "注意力权重高不自动等价于因果归因或可解释性，且标准全注意力计算与显存开销随序列长度 N 呈 O(N²) 平方增长",
        "high attention weight does not strictly equal causal explanation, and standard full attention scales quadratically O(N^2) in sequence length",
    ),
    _sk(
        "dynamic_programming",
        "cs_ml",
        "动态规划与最优子结构",
        "Dynamic Programming",
        r"动态规划|最优子结构|\bdynamic\s+programming\b",
        "将重叠子问题按无后效性状态拆解并记忆化复用，把指数级重复穷举压成多项式查表",
        "memoizing overlapping subproblems with optimal substructure and no aftereffect to collapse exponential search into polynomial table fills",
        {
            "game_systems": "通关迷宫找最少血量路线：走到某格的最优剩血只取决于该格本身，存表复用避免每条岔路反复重算后半程",
            "finance_strategy": "多期资产动态配置：从期末倒推，每一期的最优策略只看当前资金状态，缓存子期最优值避免重复展开决策树",
            "default": "把大难题切成会反复撞见的子难题，每个状态只算一次并记账查表，靠状态转移方程一步步垒到终点",
        },
        {
            "game_systems": "minimum-HP dungeon path: best survival from any room depends only on that room state, so caching prevents re-solving tails",
            "finance_strategy": "multi-period allocation solved backward: optimal choice depends only on current wealth state, caching sub-horizon values",
            "default": "splitting a problem into overlapping subproblems, solving each state once, and building upward via recurrence",
        },
        "动态规划严格要求「最优子结构」与「无后效性」；若未来收益受历史具体路径纠缠或状态空间维数过高（维数灾难），查表法会失效",
        "DP strictly needs optimal substructure and Markovian states; path-dependent payoffs or high-dimensional state spaces trigger the curse of dimensionality",
    ),
    _sk(
        "hash_table_collision",
        "cs_ml",
        "哈希表与冲突探测",
        "Hash Table & Collisions",
        r"哈希(?:表|冲突)?|散列表|\bhash\s*(?:table|map|collision)\b",
        "用确定性散列函数把任意键均匀映射到有限桶数组实现均摊 O(1) 存取，并用链地址或探测化解鸽巢冲突",
        "mapping arbitrary keys uniformly into fixed buckets for amortized O(1) lookup, resolving pigeonhole collisions via chaining or probing",
        {
            "cooking_everyday": "按菜名首字母把海量菜谱分格放进抽屉，直接直奔对应格子拿取；同格挤进多张时再在格内短链表翻找",
            "software_architecture": "把超大键空间折进紧凑数组下标，负载因子过高时需扩容重散列以守住均摊常数查询",
            "default": "用固定公式直接算出存放柜号免去逐个翻找，但键远多于柜子时必有撞柜（冲突），靠挂链或顺延空柜化解",
        },
        {
            "cooking_everyday": "filing recipes into labeled drawers by title code for direct grab, using a small stack inside a drawer when two share a slot",
            "software_architecture": "folding an unbounded key space into array slots and rehashing before load factor degrades O(1) lookup",
            "default": "computing slot address directly from the key while handling inevitable pigeonhole collisions via chaining or probing",
        },
        "哈希表 O(1) 是期望均摊时间而非最坏保证：恶意构造全冲突键（HashDoS）或差哈希函数会退化到 O(n)，且哈希表不保序",
        "O(1) is amortized expected time only: adversarial collisions (HashDoS) degrade lookups to O(n), and hash tables do not maintain sorted order",
    ),
    _sk(
        "cache_locality",
        "cs_ml",
        "缓存局部性",
        "Cache Locality",
        r"缓存局部性|空间局部性|时间局部性|\bcache\s+locality\b",
        "刚访问过的数据（时间局部性）及其紧邻内存块（空间局部性）大概率很快再用，借高速近端小缓存掩盖主存慢速",
        "recently used items (temporal) and adjacent memory blocks (spatial) are likely reused soon, letting small fast caches hide RAM latency",
        {
            "cooking_everyday": "灶台边只摆当下最常拿的油盐酱醋（L1 缓存），顺手一次把同盘配菜端过来（空间局部性），免得每加一勺都跑回远端储藏室（主存）",
            "game_systems": "把同帧批量更新的粒子坐标紧挨着连续排成数组（SoA），一次预取整条缓存行免去指针乱跳卡顿",
            "default": "把高频热点与紧邻数据提前搬到伸手可及的小工作台，顺着连续内存扫描远快于满仓库随机跳跃",
        },
        {
            "cooking_everyday": "keeping salt/oil right by the stove (L1 cache) and bringing the whole prep tray at once (spatial locality) avoids walking to the pantry every second",
            "game_systems": "storing particle coordinates contiguously in arrays lets hardware prefetch whole cache lines instead of stalling on random pointer chases",
            "default": "staging hot and neighboring items on a tiny fast workbench; sequential sweeps crush random jumps",
        },
        "局部性是统计规律而非数学保证：完全随机访存、步长撞到缓存组相联冲突（cache thrashing）或工作集超容量时缓存命中率会断崖下跌",
        "locality is a workload property, not guaranteed: random access, power-of-two stride thrashing, or oversized working sets collapse hit rates",
    ),
    _sk(
        "queue_backpressure_deadlock",
        "cs_ml",
        "队列背压与死锁",
        "Queue Backpressure & Deadlock",
        r"背压|死锁|队列拥塞|\bbackpressure\b|\bdeadlock\b",
        "生产速率持续高于消费速率时，有界队列向上游反传限速信号防内存撑爆（背压）；循环互持彼此所需锁则全员永久僵死（死锁）",
        "bounded queues signal upstream producers to slow down when inflow exceeds drain (backpressure); circular resource waiting halts all actors (deadlock)",
        {
            "cooking_everyday": "出餐台放满就立刻喊前台暂停接单免得食材堆烂（背压）；两位厨师各自攥着对方急需的锅和铲都不撒手，结果两道菜永远出不了锅（死锁）",
            "sports_tactics": "后场出球节奏被前场接应上限倒逼减速（背压）；双人互等对方先跑位才传球导致进攻卡死（死锁）",
            "default": "下游消化不过来时及时向上游传「慢点发」的硬信号叫背压；多个参与者彼此攥着对方下一步要的资源互不相让叫死锁",
        },
        {
            "cooking_everyday": "a full kitchen pass tells waiters to pause orders so food doesn't pile up (backpressure); two chefs each clutching the pan/spatula the other needs freeze forever (deadlock)",
            "sports_tactics": "buildup tempo throttled by receiver availability (backpressure); two players each waiting for the other to cut first stalls the play (deadlock)",
            "default": "signaling upstream to throttle when buffers saturate is backpressure; circular mutual resource waiting freezes everyone in deadlock",
        },
        "无界队列看似消除了拒绝报错，实则只是把背压延迟为内存 OOM 崩溃；打破死锁只需破坏互斥/占有等待/非抢占/循环等待四必要条件之一",
        "unbounded queues hide backpressure until OOM crash; breaking any one of the four Coffman conditions (e.g. lock ordering) prevents deadlock",
    ),
)

assert len(GOLDEN_ANALOGY_SKELETONS) == 50, (
    f"Expected exactly 50 golden analogy skeletons, got {len(GOLDEN_ANALOGY_SKELETONS)}"
)

_SKELETON_BY_ID: dict[str, GoldenAnalogySkeleton] = {
    sk.concept_id: sk for sk in GOLDEN_ANALOGY_SKELETONS
}
assert len(_SKELETON_BY_ID) == 50, "Duplicate concept_id in GOLDEN_ANALOGY_SKELETONS"


def match_golden_skeleton(user_text: str) -> GoldenAnalogySkeleton | None:
    """Match a learner query against the Top 50 verified structural skeletons in <1ms.

    Ranks candidate matches by specificity (longest matched phrase first, then
    earliest position in the query) so broad terms like "梯度" or "方差" never
    shadow compound concepts like "拉格朗日乘数法", "电场梯度", or "偏差-方差".
    """
    text = str(user_text or "").strip()
    if not text:
        return None
    window = (text[:600] + "\n" + text[-240:]) if len(text) > 840 else text
    best_skeleton: GoldenAnalogySkeleton | None = None
    best_key: tuple[int, int] = (-1, 0)
    for skeleton in GOLDEN_ANALOGY_SKELETONS:
        m = skeleton.pattern.search(window)
        if m is None:
            continue
        key = (m.end() - m.start(), -m.start())
        if key > best_key:
            best_key = key
            best_skeleton = skeleton
    return best_skeleton


def get_golden_skeleton(concept_id: str) -> GoldenAnalogySkeleton | None:
    """Lookup a verified golden skeleton by canonical ``concept_id``."""
    return _SKELETON_BY_ID.get(str(concept_id or "").strip())


def format_golden_skeleton_hint(
    skeleton: GoldenAnalogySkeleton,
    *,
    selected_domains: list[str] | tuple[str, ...] = (),
    language: str = "zh",
) -> str:
    """Render a compact, cache-friendly 2-line structural anchor + breakdown boundary."""
    zh = str(language or "zh").lower().startswith("zh")
    anchors = skeleton.domain_anchors_zh if zh else skeleton.domain_anchors_en

    picked_anchor = ""
    for dom in selected_domains:
        if dom in anchors:
            picked_anchor = anchors[dom]
            break
    if not picked_anchor:
        picked_anchor = anchors["default"]

    if zh:
        return (
            f"SKELETON[{skeleton.concept_id}]: 关系核={skeleton.relational_core_zh}；"
            f"参考映射={picked_anchor}\n"
            f"BOUNDARY: 失效边界={skeleton.breakdown_boundary_zh}"
        )
    return (
        f"SKELETON[{skeleton.concept_id}]: core={skeleton.relational_core_en}; "
        f"mapping={picked_anchor}\n"
        f"BOUNDARY: breakdown={skeleton.breakdown_boundary_en}"
    )


__all__ = [
    "GOLDEN_ANALOGY_SKELETONS",
    "GoldenAnalogySkeleton",
    "SkeletonCategory",
    "format_golden_skeleton_hint",
    "get_golden_skeleton",
    "match_golden_skeleton",
]
