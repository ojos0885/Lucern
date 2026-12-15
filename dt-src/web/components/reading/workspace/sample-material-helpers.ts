export const SAMPLE_ENABLE_SNIP_EVENT = "lucern:enable-reader-snip";
export const SAMPLE_FORMULA_SNIP_EVENT = "lucern:sample-formula-snip";

export type LegacySampleKind = "stem" | "humanities" | "business";
export type ExperienceChapterKind = "calculus_mvt" | "linalg_eigen" | "prob_clt";
export type SampleKind = LegacySampleKind | ExperienceChapterKind;

export interface SampleSnipDemoPayload {
  locator: number;
  imageDataUrl?: string;
  ts: number;
}

export interface ExperienceQuickHook {
  id: string;
  labelKey: string;
  promptZh: string;
  promptEn: string;
  locator: number;
  highlightQuoteZh: string;
  highlightQuoteEn: string;
  highlightRectZh: [number, number, number, number];
  highlightRectEn: [number, number, number, number];
  fallbackAnswerZh: string;
  fallbackAnswerEn: string;
  prereqsZh: Array<{ id: string; label: string; question: string }>;
  prereqsEn: Array<{ id: string; label: string; question: string }>;
}

export interface ExperienceChapterCardSpec {
  packId: "calculus_lagrange_mvt" | "linalg_eigen_diag" | "prob_clt";
  kind: ExperienceChapterKind;
  tagKey: string;
  titleKey: string;
  summaryKey: string;
}

export const EXPERIENCE_CHAPTER_CARDS: readonly ExperienceChapterCardSpec[] = [
  {
    packId: "calculus_lagrange_mvt",
    kind: "calculus_mvt",
    tagKey: "readingSpeed.experience.calcTag",
    titleKey: "readingSpeed.experience.calcTitle",
    summaryKey: "readingSpeed.experience.calcSummary",
  },
  {
    packId: "linalg_eigen_diag",
    kind: "linalg_eigen",
    tagKey: "readingSpeed.experience.linalgTag",
    titleKey: "readingSpeed.experience.linalgTitle",
    summaryKey: "readingSpeed.experience.linalgSummary",
  },
  {
    packId: "prob_clt",
    kind: "prob_clt",
    tagKey: "readingSpeed.experience.probTag",
    titleKey: "readingSpeed.experience.probTitle",
    summaryKey: "readingSpeed.experience.probSummary",
  },
] as const;

export const EXPERIENCE_CHAPTER_HOOKS: Record<
  ExperienceChapterKind,
  readonly ExperienceQuickHook[]
> = {
  calculus_mvt: [
    {
      id: "mvt-hypotheses",
      labelKey: "readingSpeed.experience.hook.mvt1",
      promptZh: "为什么拉格朗日中值定理必须闭区间 [a, b] 连续、开区间 (a, b) 可导？",
      promptEn: "Why must the Mean Value Theorem be continuous on [a, b] and differentiable on (a, b)?",
      locator: 2,
      highlightQuoteZh: "在闭区间 [a, b] 上连续，在开区间 (a, b) 内可导",
      highlightQuoteEn: "continuous on the closed interval [a, b] and differentiable on the open interval (a, b)",
      highlightRectZh: [0.09, 0.162, 0.91, 0.232],
      highlightRectEn: [0.09, 0.191, 0.91, 0.261],
      fallbackAnswerZh:
        "闭区间 $[a,b]$ 连续是为了锁死两端、避免端点跳变，保证最值与割线斜率成立；开区间 $(a,b)$ 可导则确保内部处处有平滑切线，至于端点是否可导不影响内部中值点 $\\xi$ [p.2]。直观理解：平均车速 120 km/h 且一路不断线不折角，途中必有一瞬瞬时车速正好 120。",
      fallbackAnswerEn:
        "Continuity on $[a,b]$ locks the endpoints without jumps, while differentiability on $(a,b)$ guarantees smooth interior tangents—endpoint derivatives are never required for $\\xi \\in (a,b)$ [p.2]. Intuition: averaging 120 km/h continuously without kinks forces your speedometer to hit 120 at least once.",
      prereqsZh: [
        { id: "mvt-p1", label: "罗尔定理", question: "请用大白话快速讲清罗尔定理的核心直觉。" },
        { id: "mvt-p2", label: "闭区间最值定理", question: "闭区间连续为什么一定能取到最大值和最小值？" },
        { id: "mvt-p3", label: "切线斜率 $f'(\\xi)$", question: "导数 $f'(\\xi)$ 和割线斜率的几何对应关系是什么？" },
      ],
      prereqsEn: [
        { id: "mvt-p1", label: "Rolle's theorem", question: "Explain Rolle's theorem in plain intuition." },
        { id: "mvt-p2", label: "Extreme value theorem on $[a,b]$", question: "Why does continuity on $[a,b]$ guarantee extrema?" },
        { id: "mvt-p3", label: "Tangent slope $f'(\\xi)$", question: "How does $f'(\\xi)$ match the secant slope geometrically?" },
      ],
    },
    {
      id: "mvt-auxiliary",
      labelKey: "readingSpeed.experience.hook.mvt2",
      promptZh: "证明拉格朗日中值定理时，辅助函数 g(x) 是怎么想出来的？",
      promptEn: "How is the auxiliary function g(x) constructed in the proof of Lagrange MVT?",
      locator: 2,
      highlightQuoteZh: "构造辅助函数 g(x) = f(x) - f(a) - [(f(b) - f(a)) / (b - a)](x - a)",
      highlightQuoteEn: "auxiliary function g(x) = f(x) - f(a) - [(f(b) - f(a)) / (b - a)](x - a)",
      highlightRectZh: [0.09, 0.387, 0.91, 0.502],
      highlightRectEn: [0.09, 0.393, 0.91, 0.463],
      fallbackAnswerZh:
        "辅助函数 $g(x)=f(x)-f(a)-\\frac{f(b)-f(a)}{b-a}(x-a)$ 就是把原曲线减去两端割线，得到每个点到割线的「竖直高度差」[p.2]。两端高度差自然为 $0$，立刻套用罗尔定理，在高度差极值点处 $g'(\\xi)=0$，切线恰好平行割线。",
      fallbackAnswerEn:
        "$g(x)=f(x)-f(a)-\\frac{f(b)-f(a)}{b-a}(x-a)$ measures the vertical gap between the curve and the secant line [p.2]. Since the gap vanishes at both endpoints, Rolle's theorem gives $g'(\\xi)=0$ where the tangent is parallel to the secant.",
      prereqsZh: [
        { id: "mvt-a1", label: "两点式割线方程", question: "过 $(a,f(a))$ 和 $(b,f(b))$ 的割线方程怎么写？" },
        { id: "mvt-a2", label: "罗尔定理条件", question: "罗尔定理需要满足哪三条前提？" },
        { id: "mvt-a3", label: "导数零点 $g'(\\xi)=0$", question: "为什么 $g'(\\xi)=0$ 等价于 $f'(\\xi)$ 等于割线斜率？" },
      ],
      prereqsEn: [
        { id: "mvt-a1", label: "Secant line equation", question: "How do we write the secant line through $(a,f(a))$ and $(b,f(b))$?" },
        { id: "mvt-a2", label: "Rolle's hypotheses", question: "What three hypotheses does Rolle's theorem require?" },
        { id: "mvt-a3", label: "Stationary point $g'(\\xi)=0$", question: "Why does $g'(\\xi)=0$ yield equal tangent and secant slopes?" },
      ],
    },
    {
      id: "mvt-counterexample",
      labelKey: "readingSpeed.experience.hook.mvt3",
      promptZh: "不满足条件就失效的反例长什么样？",
      promptEn: "What counterexample breaks the Mean Value Theorem?",
      locator: 3,
      highlightQuoteZh: "f(x) = |x| 在 x = 0 处存在尖点",
      highlightQuoteEn: "f(x) = |x| has a sharp cusp at x = 0",
      highlightRectZh: [0.09, 0.162, 0.91, 0.255],
      highlightRectEn: [0.09, 0.191, 0.91, 0.261],
      fallbackAnswerZh:
        "最经典反例是 $f(x)=|x|$ 在 $[-1,1]$ 上：端点连线斜率为 $0$，但它在 $x=0$ 处有尖点不可导，其余位置导数不是 $-1$ 就是 $+1$，找不到任何 $f'(\\xi)=0$ [p.3]。直观上，尖角让斜率瞬间跳变，直接跨过了平均斜率。",
      fallbackAnswerEn:
        "$f(x)=|x|$ on $[-1,1]$ has secant slope $0$, yet a sharp cusp at $x=0$ makes $f'(x)$ jump from $-1$ to $+1$ without ever equaling $0$ [p.3]. A kink lets the slope skip right past the average.",
      prereqsZh: [
        { id: "mvt-c1", label: "左右导数与尖点", question: "为什么 $|x|$ 在 $x=0$ 处左右导数不等就不可导？" },
        { id: "mvt-c2", label: "断点跳变失效", question: "如果端点不连续，中值定理为什么也会失效？" },
        { id: "mvt-c3", label: "导数介值性", question: "导数在光滑区间内为什么不会突然跳变？" },
      ],
      prereqsEn: [
        { id: "mvt-c1", label: "One-sided derivatives", question: "Why do unequal left/right derivatives at $x=0$ break differentiability?" },
        { id: "mvt-c2", label: "Endpoint jump failure", question: "How does an endpoint jump break the Mean Value Theorem?" },
        { id: "mvt-c3", label: "Monotonicity transfer", question: "How does MVT prove $f'>0$ implies strict increase?" },
      ],
    },
  ],
  linalg_eigen: [
    {
      id: "eigen-geometry",
      labelKey: "readingSpeed.experience.hook.eigen1",
      promptZh: "特征向量在几何上为什么「不拐弯」？",
      promptEn: "Why do eigenvectors stay on the same line geometrically?",
      locator: 1,
      highlightQuoteZh: "唯独特征向量留在原本的直线上，只发生纯粹伸缩",
      highlightQuoteEn: "eigenvectors stay on their span and only stretch or flip",
      highlightRectZh: [0.09, 0.162, 0.91, 0.232],
      highlightRectEn: [0.09, 0.191, 0.91, 0.261],
      fallbackAnswerZh:
        "矩阵 $A$ 作用在大多数向量上会同时旋转和拉伸，唯有落在变换「主轴」上的非零特征向量 $v$ 满足 $Av=\\lambda v$，变换后仍留在原直线，只按 $\\lambda$ 缩放或反向 [p.1]。换用这些不变轴当坐标系，复杂矩阵立刻变成各轴独立放缩的对角阵。",
      fallbackAnswerEn:
        "Most vectors rotate under $A$, but an eigenvector $v$ sits along an invariant axis where $Av=\\lambda v$ only stretches or flips it along its own line [p.1]. In that eigenbasis, $A$ becomes pure independent scaling.",
      prereqsZh: [
        { id: "eig-p1", label: "线性变换与基向量", question: "怎么从几何上把矩阵理解成空间变形？" },
        { id: "eig-p2", label: "特征方程 $\\det(A-\\lambda I)=0$", question: "为什么解 $\\det(A-\\lambda I)=0$ 就能找到所有特征值？" },
        { id: "eig-p3", label: "相似对角化 $P\\Lambda P^{-1}$", question: "换基公式 $P\\Lambda P^{-1}$ 三步各自在做什么？" },
      ],
      prereqsEn: [
        { id: "eig-p1", label: "Linear maps & basis", question: "How do matrices act geometrically on vectors?" },
        { id: "eig-p2", label: "Characteristic $\\det(A-\\lambda I)=0$", question: "Why does $\\det(A-\\lambda I)=0$ find eigenvalues?" },
        { id: "eig-p3", label: "Similarity $P\\Lambda P^{-1}$", question: "What do $P^{-1}$, $\\Lambda$, and $P$ each do in $P\\Lambda P^{-1}$?" },
      ],
    },
    {
      id: "eigen-det",
      labelKey: "readingSpeed.experience.hook.eigen2",
      promptZh: "为什么求特征值一定要算 det(A - λI) = 0？",
      promptEn: "Why must we solve det(A - λI) = 0 for eigenvalues?",
      locator: 2,
      highlightQuoteZh: "特征方程 det(A - λI) = 0",
      highlightQuoteEn: "characteristic equation det(A - λI) = 0",
      highlightRectZh: [0.09, 0.162, 0.91, 0.255],
      highlightRectEn: [0.09, 0.191, 0.91, 0.261],
      fallbackAnswerZh:
        "把 $Av=\\lambda v$ 写成 $(A-\\lambda I)v=0$ 后，我们在找能把非零向量 $v$ 压成零的 $\\lambda$ [p.2]。只有当矩阵 $A-\\lambda I$ 不可逆、把空间体积压扁为 $0$ 时才存在非零解，而体积缩放倍率正是行列式，所以必然要求 $\\det(A-\\lambda I)=0$。",
      fallbackAnswerEn:
        "Rewriting $Av=\\lambda v$ as $(A-\\lambda I)v=0$ looks for a nonzero vector mapped to zero [p.2]. A nontrivial nullspace exists iff $A-\\lambda I$ collapses volume, i.e., $\\det(A-\\lambda I)=0$.",
      prereqsZh: [
        { id: "eig-d1", label: "齐次线性方程组非零解", question: "为什么 $(A-\\lambda I)v=0$ 有非零解等价于矩阵不可逆？" },
        { id: "eig-d2", label: "行列式的体积意义", question: "行列式为零在几何上代表什么？" },
        { id: "eig-d3", label: "特征子空间维度", question: "代数重数和几何重数有什么区别？" },
      ],
      prereqsEn: [
        { id: "eig-d1", label: "Nontrivial nullspace", question: "Why does a nonzero solution require a singular matrix?" },
        { id: "eig-d2", label: "Determinant as volume", question: "What does $\\det(M)=0$ mean geometrically?" },
        { id: "eig-d3", label: "Geometric multiplicity", question: "How does geometric multiplicity differ from algebraic multiplicity?" },
      ],
    },
    {
      id: "eigen-defective",
      labelKey: "readingSpeed.experience.hook.eigen3",
      promptZh: "什么样的矩阵不能对角化？举个反例",
      promptEn: "Which matrices cannot be diagonalized? Give a counterexample.",
      locator: 3,
      highlightQuoteZh: "剪切矩阵无法凑齐 n 个线性无关的特征向量",
      highlightQuoteEn: "shear matrix lacks a full basis of linearly independent eigenvectors",
      highlightRectZh: [0.09, 0.246, 0.91, 0.339],
      highlightRectEn: [0.09, 0.252, 0.91, 0.345],
      fallbackAnswerZh:
        "典型反例是二维剪切矩阵 $A=\\begin{pmatrix}1&1\\\\0&1\\end{pmatrix}$：二重特征值 $\\lambda=1$ 只对应一维特征向量 $e_1=(1,0)^T$，凑不齐 $2$ 个线性无关的特征向量来拼出可逆阵 $P$ [p.3]。直观上，剪切斜推无法拆解成两条纯拉伸主轴。",
      fallbackAnswerEn:
        "The shear matrix $A=\\begin{pmatrix}1&1\\\\0&1\\end{pmatrix}$ has $\\lambda=1$ twice but only one eigenvector direction $(1,0)^T$, so no invertible eigenbasis $P$ exists [p.3]. A shear cannot be expressed as pure axial stretching.",
      prereqsZh: [
        { id: "eig-f1", label: "线性无关与基向量", question: "为什么 $P$ 必须由 $n$ 个线性无关特征向量组成？" },
        { id: "eig-f2", label: "代数重数 vs 几何重数", question: "几何重数小于代数重数意味着什么？" },
        { id: "eig-f3", label: "矩阵高次幂 $P\\Lambda^k P^{-1}$", question: "对角化后为什么算 $A^{100}$ 特别快？" },
      ],
      prereqsEn: [
        { id: "eig-f1", label: "Linear independence & basis", question: "Why must $P$ have $n$ independent eigenvectors?" },
        { id: "eig-f2", label: "Algebraic vs. geometric multiplicity", question: "What happens when geometric multiplicity is smaller?" },
        { id: "eig-f3", label: "Matrix powers $P\\Lambda^k P^{-1}$", question: "Why does diagonalization speed up $A^{100}$?" },
      ],
    },
  ],
  prob_clt: [
    {
      id: "clt-bell-shape",
      labelKey: "readingSpeed.experience.hook.clt1",
      promptZh: "原分布不是正态，均值为什么会变钟形？",
      promptEn: "Why do sample means turn bell-shaped even for non-normal data?",
      locator: 1,
      highlightQuoteZh: "大量独立样本的均值直方图都会神奇地收敛到正态钟形曲线",
      highlightQuoteEn: "the histogram of their sample means converges to a bell curve",
      highlightRectZh: [0.09, 0.246, 0.91, 0.294],
      highlightRectEn: [0.09, 0.275, 0.91, 0.323],
      fallbackAnswerZh:
        "即使单个样本完全平坦（掷骰子）或严重偏态，把 $n$ 个独立抽样求平均时，偏大与偏小的涨落有海量组合互相抵消；而要凑出极端高/低的均值，必须几乎所有样本同向偏离，概率微乎其微 [p.1]。钟形曲线本质是「独立随机波动组合抵消」的必然统计形态。",
      fallbackAnswerEn:
        "Even when individual draws are flat or skewed, averaging $n$ independent draws gives vastly more ways for positive and negative fluctuations to cancel near the center than to align at the extremes [p.1]. The bell curve emerges from combinatorics.",
      prereqsZh: [
        { id: "clt-p1", label: "独立同分布 (i.i.d.)", question: "为什么中心极限定理要求样本独立同分布？" },
        { id: "clt-p2", label: "样本均值方差 $\\sigma^2/n$", question: "样本均值的方差为什么会随 $n$ 变小？" },
        { id: "clt-p3", label: "标准正态 $N(0,1)$", question: "为什么要把样本均值减期望再除以标准误差？" },
      ],
      prereqsEn: [
        { id: "clt-p1", label: "i.i.d. sampling", question: "Why does CLT need independent, identically distributed draws?" },
        { id: "clt-p2", label: "Mean variance $\\sigma^2/n$", question: "Why does the sample mean variance shrink as $\\sigma^2/n$?" },
        { id: "clt-p3", label: "Standard normal $N(0,1)$", question: "What does standardizing into $Z_n$ achieve?" },
      ],
    },
    {
      id: "clt-sqrt-n",
      labelKey: "readingSpeed.experience.hook.clt2",
      promptZh: "分母里的 √n 到底是怎么来的？",
      promptEn: "Where does √n in the denominator come from?",
      locator: 2,
      highlightQuoteZh: "标准误差按 σ / √n 收缩",
      highlightQuoteEn: "standard error shrinks at σ / √n",
      highlightRectZh: [0.09, 0.162, 0.91, 0.277],
      highlightRectEn: [0.09, 0.191, 0.91, 0.261],
      fallbackAnswerZh:
        "$n$ 个独立变量相加，方差线性叠加为 $n\\sigma^2$；求均值要除以 $n$，方差随之除以 $n^2$ 变成 $\\frac{\\sigma^2}{n}$ [p.2]。再开方得到标准误差 $\\frac{\\sigma}{\\sqrt{n}}$。直观结论：想把抽样误差砍半，样本量必须翻 $4$ 倍。",
      fallbackAnswerEn:
        "Summing $n$ independent draws gives variance $n\\sigma^2$; dividing by $n$ scales variance by $1/n^2$ to $\\sigma^2/n$ [p.2]. Taking the square root yields standard error $\\sigma/\\sqrt{n}$, meaning halving uncertainty takes 4x samples.",
      prereqsZh: [
        { id: "clt-s1", label: "独立变量方差可加性", question: "为什么独立随机变量相加时是方差相加而非标准差相加？" },
        { id: "clt-s2", label: "尺度变换 $\\operatorname{Var}(cX)=c^2\\operatorname{Var}(X)$", question: "为什么均值除以 $n$ 时方差要除以 $n^2$？" },
        { id: "clt-s3", label: "置信区间宽度", question: "样本量翻 4 倍对 95% 置信区间宽度有什么影响？" },
      ],
      prereqsEn: [
        { id: "clt-s1", label: "Additivity of variance", question: "Why do variances—not standard deviations—add for independent draws?" },
        { id: "clt-s2", label: "Scaling $\\operatorname{Var}(cX)=c^2\\operatorname{Var}(X)$", question: "Why does dividing by $n$ divide variance by $n^2$?" },
        { id: "clt-s3", label: "Confidence interval width", question: "How does quadrupling $n$ affect a 95% CI?" },
      ],
    },
    {
      id: "clt-failure",
      labelKey: "readingSpeed.experience.hook.clt3",
      promptZh: "什么时候中心极限定理会失效？",
      promptEn: "When does the Central Limit Theorem fail?",
      locator: 3,
      highlightQuoteZh: "柯西分布具有无穷方差",
      highlightQuoteEn: "Cauchy distribution has infinite variance",
      highlightRectZh: [0.09, 0.246, 0.91, 0.294],
      highlightRectEn: [0.09, 0.252, 0.91, 0.323],
      fallbackAnswerZh:
        "两大失效场景：一是厚尾无穷方差（如柯西分布），单次极端离群值就能掀翻整批平均；二是样本强相关，误差同向波动无法抵消 [p.3]。只有当「没有单个极端点能垄断总和」时，平均才会磨出正态钟形。",
      fallbackAnswerEn:
        "CLT fails when variance is infinite (e.g., heavy-tailed Cauchy, where one outlier hijacks the average) or when draws are strongly correlated so errors cannot cancel [p.3]. The bell curve needs finite variance and weak dependence.",
      prereqsZh: [
        { id: "clt-f1", label: "有限方差 $\\sigma^2<\\infty$", question: "有限方差在中心极限定理里起到什么保护作用？" },
        { id: "clt-f2", label: "厚尾与柯西分布", question: "柯西分布的样本均值分布长什么样？" },
        { id: "clt-f3", label: "经验法则 $n\\ge 30$", question: "偏态很严重时 $n=30$ 够不够用？" },
      ],
      prereqsEn: [
        { id: "clt-f1", label: "Finite variance $\\sigma^2<\\infty$", question: "Why is finite variance essential for CLT?" },
        { id: "clt-f2", label: "Heavy tails & Cauchy", question: "What does the sample mean of Cauchy draws follow?" },
        { id: "clt-f3", label: "Rule of thumb $n\\ge 30$", question: "When is $n=30$ not enough for skewed data?" },
      ],
    },
  ],
};

let lastSampleSnipPayload: SampleSnipDemoPayload | null = null;

export function publishSampleFormulaSnip(payload: SampleSnipDemoPayload): void {
  lastSampleSnipPayload = payload;
  if (typeof window !== "undefined") {
    window.dispatchEvent(
      new CustomEvent<SampleSnipDemoPayload>(SAMPLE_FORMULA_SNIP_EVENT, {
        detail: payload,
      }),
    );
  }
}

export function getRecentSampleFormulaSnip(maxAgeMs = 15000): SampleSnipDemoPayload | null {
  if (!lastSampleSnipPayload) return null;
  if (Date.now() - lastSampleSnipPayload.ts > maxAgeMs) return null;
  return lastSampleSnipPayload;
}

export function isExperienceChapterKind(kind: SampleKind | null): kind is ExperienceChapterKind {
  return kind === "calculus_mvt" || kind === "linalg_eigen" || kind === "prob_clt";
}

export function detectSampleMaterialKind(
  filename?: string | null,
  title?: string | null,
): SampleKind | null {
  const fn = filename || "";
  const ti = title || "";
  const isSample =
    fn.startsWith("Lucern_Sample_") ||
    ti.startsWith("【体验包】") ||
    ti.startsWith("【体验章节】") ||
    ti.startsWith("[Sample]");
  if (!isSample) return null;
  if (
    fn.includes("Lagrange") ||
    fn.includes("Calculus") ||
    ti.includes("拉格朗日") ||
    ti.includes("Lagrange") ||
    ti.includes("中值定理")
  ) {
    return "calculus_mvt";
  }
  if (
    fn.includes("Eigen") ||
    fn.includes("Linalg") ||
    ti.includes("特征值") ||
    ti.includes("对角化") ||
    ti.includes("Eigenvalues")
  ) {
    return "linalg_eigen";
  }
  if (
    fn.includes("Prob_CLT") ||
    fn.includes("CLT") ||
    ti.includes("中心极限定理") ||
    ti.includes("Central Limit")
  ) {
    return "prob_clt";
  }
  if (
    fn.includes("Causal") ||
    fn.includes("Humanities") ||
    ti.includes("因果") ||
    ti.includes("Causal") ||
    ti.includes("历史") ||
    ti.includes("History")
  ) {
    return "humanities";
  }
  if (
    fn.includes("Marginal") ||
    fn.includes("Business") ||
    fn.includes("ExamCert") ||
    ti.includes("边际") ||
    ti.includes("Marginal") ||
    ti.includes("商业") ||
    ti.includes("Business")
  ) {
    return "business";
  }
  return "stem";
}
