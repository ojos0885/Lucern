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
      promptZh: "结合教材第 3 页中值定理定理框与几何图，解释为什么连续且内部可导就一定能找到平行切点 c？",
      promptEn: "Using the Mean Value Theorem box on p. 3, explain why continuity on [a,b] and differentiability on (a,b) guarantee a parallel tangent.",
      locator: 3,
      highlightQuoteZh: "line tangent to the graph of f at x = c is parallel to",
      highlightQuoteEn: "line tangent to the graph of f at x = c is parallel to",
      highlightRectZh: [0.10, 0.14, 0.65, 0.30],
      highlightRectEn: [0.10, 0.14, 0.65, 0.30],
      fallbackAnswerZh:
        "闭区间 $[a,b]$ 连续锁死端点无跳变，开区间 $(a,b)$ 可导保证内部处处光滑有切线，因此第 3 页中值定理保证至少存在一点 $c\\in(a,b)$ 使切线斜率 $f'(c)=\\frac{f(b)-f(a)}{b-a}$ 平行于割线 [p.3]。",
      fallbackAnswerEn:
        "Continuity on $[a,b]$ rules out endpoint jumps and differentiability on $(a,b)$ ensures interior smoothness, guaranteeing an interior tangent parallel to the secant at some $c\\in(a,b)$ [p.3].",
      prereqsZh: [
        { id: "mvt-p1", label: "罗尔定理", question: "请用大白话快速讲清第 1 页罗尔定理的核心直觉。" },
        { id: "mvt-p2", label: "闭区间最值定理", question: "闭区间连续为什么一定能取到最大值和最小值？" },
        { id: "mvt-p3", label: "切线斜率 $f'(c)$", question: "导数 $f'(c)$ 和割线斜率的几何对应关系是什么？" },
      ],
      prereqsEn: [
        { id: "mvt-p1", label: "Rolle's theorem", question: "Explain Rolle's theorem on p. 1 in plain intuition." },
        { id: "mvt-p2", label: "Extreme value theorem on $[a,b]$", question: "Why does continuity on $[a,b]$ guarantee extrema?" },
        { id: "mvt-p3", label: "Tangent slope $f'(c)$", question: "How does $f'(c)$ match the secant slope geometrically?" },
      ],
    },
    {
      id: "mvt-auxiliary",
      labelKey: "readingSpeed.experience.hook.mvt2",
      promptZh: "第 3 页证明中值定理时构造了 h(x) = f(x) - g(x)，它和罗尔定理之间的桥梁直觉是什么？",
      promptEn: "Explain the geometric intuition behind h(x) = f(x) - g(x) on p. 3 that reduces MVT to Rolle's Theorem.",
      locator: 3,
      highlightQuoteZh: "Define h(x) = f(x) − g(x) for a ≤ x ≤ b (see margin).",
      highlightQuoteEn: "Define h(x) = f(x) − g(x) for a ≤ x ≤ b (see margin).",
      highlightRectZh: [0.10, 0.62, 0.65, 0.72],
      highlightRectEn: [0.10, 0.62, 0.65, 0.72],
      fallbackAnswerZh:
        "第 3 页构造 $h(x)=f(x)-g(x)$ 度量原曲线 $f(x)$ 与两点割线 $g(x)$ 之间的竖直高度差 [p.3]。因为 $h(a)=h(b)=0$，直接满足第 1 页罗尔定理条件，极值点处 $h'(c)=0$ 即得 $f'(c)=g'(c)=\\frac{f(b)-f(a)}{b-a}$。",
      fallbackAnswerEn:
        "On p. 3, $h(x)=f(x)-g(x)$ measures the vertical gap between $f(x)$ and the secant line $g(x)$. Since $h(a)=h(b)=0$, Rolle's theorem yields $h'(c)=0$, forcing $f'(c)=g'(c)$ [p.3].",
      prereqsZh: [
        { id: "mvt-a1", label: "两点式割线 $g(x)$", question: "过 $(a,f(a))$ 和 $(b,f(b))$ 的割线函数 $g(x)$ 怎么写？" },
        { id: "mvt-a2", label: "罗尔定理条件", question: "罗尔定理需要满足哪三条前提？" },
        { id: "mvt-a3", label: "导数零点 $h'(c)=0$", question: "为什么 $h'(c)=0$ 等价于 $f'(c)$ 等于割线斜率？" },
      ],
      prereqsEn: [
        { id: "mvt-a1", label: "Secant line $g(x)$", question: "How do we write $g(x)$ through $(a,f(a))$ and $(b,f(b))$?" },
        { id: "mvt-a2", label: "Rolle's hypotheses", question: "What three hypotheses does Rolle's theorem require?" },
        { id: "mvt-a3", label: "Stationary point $h'(c)=0$", question: "Why does $h'(c)=0$ yield equal tangent and secant slopes?" },
      ],
    },
    {
      id: "mvt-counterexample",
      labelKey: "readingSpeed.experience.hook.mvt3",
      promptZh: "第 1 页提到可导函数图像不能有尖点 corners 或垂直切线，举例说明尖点为什么会破坏中值定理？",
      promptEn: "P. 1 notes differentiable graphs cannot have corners or vertical tangents. Give an example where a corner breaks MVT.",
      locator: 1,
      highlightQuoteZh: "their graphs can not have any “corners” or vertical tangents.",
      highlightQuoteEn: "their graphs can not have any “corners” or vertical tangents.",
      highlightRectZh: [0.10, 0.45, 0.65, 0.58],
      highlightRectEn: [0.10, 0.45, 0.65, 0.58],
      fallbackAnswerZh:
        "如第 1 页所述，可导函数不能有尖点或垂直切线 [p.1]。最经典反例是 $f(x)=|x|$ 在 $[-1,1]$ 上：割线斜率为 $0$，但 $x=0$ 尖点不可导，其余点斜率非 $-1$ 即 $+1$，跳过了 $0$。",
      fallbackAnswerEn:
        "As noted on p. 1, differentiable curves cannot have sharp corners or vertical tangents. For $f(x)=|x|$ on $[-1,1]$, the secant slope is $0$ while $f'(x)$ jumps from $-1$ to $+1$ across the cusp at $x=0$ [p.1].",
      prereqsZh: [
        { id: "mvt-c1", label: "左右导数与尖点", question: "为什么 $|x|$ 在 $x=0$ 处左右导数不等就不可导？" },
        { id: "mvt-c2", label: "端点跳变失效", question: "如果端点不连续，中值定理为什么也会失效？" },
        { id: "mvt-c3", label: "推论 Corollary 1", question: "第 4 页 Corollary 1 怎么用中值定理证明导数恒零必为常数？" },
      ],
      prereqsEn: [
        { id: "mvt-c1", label: "One-sided derivatives", question: "Why do unequal left/right derivatives at $x=0$ break differentiability?" },
        { id: "mvt-c2", label: "Endpoint jump failure", question: "How does an endpoint jump break MVT?" },
        { id: "mvt-c3", label: "Corollary 1 (p. 4)", question: "How does MVT prove $f'=0$ implies constant?" },
      ],
    },
  ],
  linalg_eigen: [
    {
      id: "eigen-geometry",
      labelKey: "readingSpeed.experience.hook.eigen1",
      promptZh: "结合第 2 页 Definition 7.2，解释为什么说特征向量经过矩阵 A 相乘后只会同向或反向伸缩而不改变直线方向？",
      promptEn: "Using Definition 7.2 on p. 2, explain why multiplying an eigenvector X by A keeps it in the same or opposite direction.",
      locator: 2,
      highlightQuoteZh: "The eigenvectors of a matrix A are those vectors X for which multiplication by A",
      highlightQuoteEn: "The eigenvectors of a matrix A are those vectors X for which multiplication by A",
      highlightRectZh: [0.09, 0.25, 0.91, 0.34],
      highlightRectEn: [0.09, 0.25, 0.91, 0.34],
      fallbackAnswerZh:
        "第 2 页 Definition 7.2 给出 $AX=\\lambda X$：绝大多数向量被矩阵 $A$ 乘法都会旋转偏离，唯独非零特征向量 $X$ 仍落在原方向或反方向直线上，只按 $\\lambda$ 缩放 [p.2]。",
      fallbackAnswerEn:
        "Definition 7.2 on p. 2 states $AX=\\lambda X$: multiplying eigenvector $X$ by $A$ scales or flips it along its own line instead of rotating off [p.2].",
      prereqsZh: [
        { id: "eig-p1", label: "矩阵乘法几何意义", question: "怎么从几何上把矩阵 $A$ 理解成空间变形？" },
        { id: "eig-p2", label: "特征方程 $\\det(\\lambda I-A)=0$", question: "为什么解 $\\det(\\lambda I-A)=0$ 就能找到所有特征值？" },
        { id: "eig-p3", label: "相似对角化 $P^{-1}AP=D$", question: "第 4 页换基公式 $P^{-1}AP=D$ 在做什么？" },
      ],
      prereqsEn: [
        { id: "eig-p1", label: "Linear maps & basis", question: "How do matrices act geometrically on vectors?" },
        { id: "eig-p2", label: "Characteristic $\\det(\\lambda I-A)=0$", question: "Why does $\\det(\\lambda I-A)=0$ find eigenvalues?" },
        { id: "eig-p3", label: "Similarity $P^{-1}AP=D$", question: "What does $P^{-1}AP=D$ on p. 4 achieve?" },
      ],
    },
    {
      id: "eigen-det",
      labelKey: "readingSpeed.experience.hook.eigen2",
      promptZh: "结合第 2 页反证推导，为什么一旦 λI - A 可逆就只剩零向量 X = 0，因此必须要求 det(λI - A) = 0？",
      promptEn: "From the invertibility contradiction on p. 2, explain why a nonzero eigenvector forces det(λI - A) = 0.",
      locator: 2,
      highlightQuoteZh: "det (λI −A) = 0",
      highlightQuoteEn: "det (λI −A) = 0",
      highlightRectZh: [0.09, 0.72, 0.91, 0.82],
      highlightRectEn: [0.09, 0.72, 0.91, 0.82],
      fallbackAnswerZh:
        "第 2 页反证得太漂亮了：如果 $(\\lambda I-A)$ 可逆，两端左乘 $(\\lambda I-A)^{-1}$ 会立刻得出 $X=(\\lambda I-A)^{-1}0=0$，与特征向量要求 $X\\ne 0$ 矛盾！所以 $(\\lambda I-A)$ 必然不可逆，从而行列式 $\\det(\\lambda I-A)=0$ [p.2]。",
      fallbackAnswerEn:
        "As p. 2 shows by contradiction: if $(\\lambda I-A)$ were invertible, then $X=(\\lambda I-A)^{-1}0=0$, contradicting $X\\ne 0$. Hence $\\det(\\lambda I-A)=0$ [p.2].",
      prereqsZh: [
        { id: "eig-d1", label: "齐次线性方程组非零解", question: "为什么 $(\\lambda I-A)X=0$ 有非零解等价于矩阵不可逆？" },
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
      promptZh: "为什么第 5 页提到重数为 2 的特征值只找到一个基本特征向量时，P 不可逆导致矩阵无法相似对角化？",
      promptEn: "Why does having only one basic eigenvector for a multiplicity-2 eigenvalue make P non-invertible on p. 5?",
      locator: 5,
      highlightQuoteZh: "Hence this matrix cannot be diagonalized.",
      highlightQuoteEn: "Hence this matrix cannot be diagonalized.",
      highlightRectZh: [0.09, 0.25, 0.91, 0.34],
      highlightRectEn: [0.09, 0.25, 0.91, 0.34],
      fallbackAnswerZh:
        "第 5 页直指要害：为了对角化必须构造可逆阵 $P=[X_1\\ X_2]$，但重数为 $2$ 的特征值只给了 $1$ 个基本特征向量，重复放同一列会让 $P$ 两列线性相关从而不可逆，满足 $\\dim(E_\\lambda(A)) < m$ 时就不可对角化 [p.5]。",
      fallbackAnswerEn:
        "On p. 5, constructing an invertible $2\\times 2$ matrix $P$ fails when a multiplicity-2 eigenvalue yields only one basic eigenvector—repeating it would make $P$ singular [p.5].",
      prereqsZh: [
        { id: "eig-f1", label: "线性无关与基向量", question: "为什么 $P$ 必须由 $n$ 个线性无关特征向量组成？" },
        { id: "eig-f2", label: "特征子空间维数 $\\dim E_\\lambda$", question: "为什么 $\\dim E_\\lambda(A)$ 永远不超过代数重数 $m$？" },
        { id: "eig-f3", label: "矩阵高次幂 $PD^kP^{-1}$", question: "第 4 页对角化后为什么算 $A^{100}$ 特别快？" },
      ],
      prereqsEn: [
        { id: "eig-f1", label: "Linear independence & basis", question: "Why must $P$ have $n$ independent eigenvectors?" },
        { id: "eig-f2", label: "Eigenspace dimension", question: "Why is $\\dim E_\\lambda(A) \\le m$?" },
        { id: "eig-f3", label: "Matrix powers $PD^{100}P^{-1}$", question: "Why does diagonalization on p. 4 speed up $A^{100}$?" },
      ],
    },
  ],
  prob_clt: [
    {
      id: "clt-bell-shape",
      labelKey: "readingSpeed.experience.hook.clt1",
      promptZh: "结合第 2 页 6.2.3 中心极限定理表述与第 3 页 Figure 6.5/6.6 模拟直方图，解释为什么非正态总体抽取样本均值也会逼近正态分布？",
      promptEn: "Using §6.2.3 on p. 2 and Figures 6.5–6.6 on p. 3, explain why sample means approach a normal curve even from non-normal parents.",
      locator: 2,
      highlightQuoteZh: "What is remarkable is that regardless of the shape of the parent population, the",
      highlightQuoteEn: "What is remarkable is that regardless of the shape of the parent population, the",
      highlightRectZh: [0.12, 0.50, 0.88, 0.66],
      highlightRectEn: [0.12, 0.50, 0.88, 0.66],
      fallbackAnswerZh:
        "无论总体是均匀还是严重偏态分布，只要具有有限期望 $\\mu$ 和有限方差 $\\sigma^2$，随着样本量 $n$ 增大，样本均值 $\\bar X$ 抽样分布都会渐近收敛到 $\\mathcal{N}(\\mu,\\sigma^2/n)$ [p.2]。原因在于独立正负波动在均值附近海量抵消。",
      fallbackAnswerEn:
        "Regardless of parent shape, given finite mean $\\mu$ and variance $\\sigma^2$, the sampling distribution of $\\bar X$ approaches $\\mathcal{N}(\\mu,\\sigma^2/n)$ as $n$ grows [p.2].",
      prereqsZh: [
        { id: "clt-p1", label: "独立同分布 (i.i.d.)", question: "为什么中心极限定理要求样本独立同分布？" },
        { id: "clt-p2", label: "样本均值方差 $\\sigma^2/n$", question: "样本均值的方差为什么会随 $n$ 变小？" },
        { id: "clt-p3", label: "均匀分布模拟 Figure 6.5", question: "第 3 页均匀总体 n=2 到 n=10 直方图为什么从三角形变钟形？" },
      ],
      prereqsEn: [
        { id: "clt-p1", label: "i.i.d. sampling", question: "Why does CLT need independent, identically distributed draws?" },
        { id: "clt-p2", label: "Mean variance $\\sigma^2/n$", question: "Why does the sample mean variance shrink as $\\sigma^2/n$?" },
        { id: "clt-p3", label: "Figure 6.5 simulation", question: "Why does $n=2$ look triangular and $n=10$ look bell-shaped on p. 3?" },
      ],
    },
    {
      id: "clt-sqrt-n",
      labelKey: "readingSpeed.experience.hook.clt2",
      promptZh: "结合第 2 页标准误差公式和底部脚注 3（variance sum law），逐步解释为什么样本均值方差是 σ²/n、标准误差是 σ/√n？",
      promptEn: "Walk through footnote 3 on p. 2 to show why averaging n draws scales variance by 1/n and standard error by σ/√n.",
      locator: 2,
      highlightQuoteZh: "That is, the variance of the sampling distribution of the mean is the population variance divided",
      highlightQuoteEn: "That is, the variance of the sampling distribution of the mean is the population variance divided",
      highlightRectZh: [0.12, 0.14, 0.88, 0.34],
      highlightRectEn: [0.12, 0.14, 0.88, 0.34],
      fallbackAnswerZh:
        "第 2 页脚注 3 用方差和律给出两步证明：$n$ 个独立样本之和方差线性相加为 $n\\sigma^2$；样本均值是总和乘 $1/n$，因此方差乘 $1/n^2$ 得到 $\\sigma^2/n$，开方即标准误差 $\\sigma/\\sqrt{n}$ [p.2]。",
      fallbackAnswerEn:
        "Footnote 3 on p. 2 proves it in two lines: summing $n$ draws gives variance $n\\sigma^2$, multiplying by $1/n$ scales variance by $1/n^2$ to $\\sigma^2/n$, so standard error is $\\sigma/\\sqrt{n}$ [p.2].",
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
      promptZh: "看第 3 页 Figure 6.6 的双峰强偏态总体，为什么偏态越大需要的 n 越大？如果是无限方差的柯西分布，中心极限定理为什么会彻底失效？",
      promptEn: "Looking at Figure 6.6 on p. 3, why do skewed parents need larger n, and why does infinite-variance Cauchy break CLT?",
      locator: 3,
      highlightQuoteZh: "A simulation of a sampling distribution. The parent population is very non-normal.",
      highlightQuoteEn: "A simulation of a sampling distribution. The parent population is very non-normal.",
      highlightRectZh: [0.12, 0.56, 0.88, 0.84],
      highlightRectEn: [0.12, 0.56, 0.88, 0.84],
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

// Bind only shipped workbooks (including their original filenames). Uploaded
// exercises can share a prefix without sharing the example's questions.
const sampleFiles = new Map<string, SampleKind>([
  ["Contemporary_Calculus_3_2_Mean_Value_Theorem.pdf", "calculus_mvt"],
  ["Kuttler_Linear_Algebra_Ch7_Eigenvalues_Diagonalization.pdf", "linalg_eigen"],
  ["Favero_Statistics_6_2_Central_Limit_Theorem.pdf", "prob_clt"],
  ["Lucern_Sample_Calculus_Lagrange_MVT.pdf", "calculus_mvt"],
  ["Lucern_Sample_Linalg_Eigen_Diag.pdf", "linalg_eigen"],
  ["Lucern_Sample_Prob_CLT.pdf", "prob_clt"],
  ["Lucern_Sample_Bayesian_Inference.pdf", "stem"],
  ["Lucern_Sample_Causal_Inference.pdf", "humanities"],
  ["Lucern_Sample_Marginal_Decisions.pdf", "business"],
]);

export function detectSampleMaterialKind(
  filename?: string | null,
  title?: string | null,
): SampleKind | null {
  const workbook = sampleFiles.get(filename ?? "");
  if (workbook) return workbook;

  // Snips and older library entries can have just a localized sample title.
  const label = title?.trim() || "";
  if (!/^(?:【体验包】|【体验章节】|\[Sample\])/.test(label)) return null;
  if (/拉格朗日|中值定理|Lagrange|Mean Value Theorem|^\[Sample\] Calculus$/.test(label)) return "calculus_mvt";
  if (/特征值|对角化|Eigenvalues/.test(label)) return "linalg_eigen";
  if (/中心极限定理|Central Limit/.test(label)) return "prob_clt";
  if (/因果|Causal|历史|History/.test(label)) return "humanities";
  if (/边际|Marginal|商业|Business/.test(label)) return "business";
  if (/贝叶斯|Bayes/.test(label)) return "stem";
  return null;
}
