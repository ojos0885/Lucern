import type { PrereqConcept } from "@/lib/reading-fast-ask";
import { normalizeConceptCapsuleMath } from "./math-stream-guard";

const MIN_PILLS = 2;
const MAX_PILLS = 4;

interface LexiconEntry {
  triggers: readonly string[];
  zh: readonly string[];
  en: readonly string[];
}

const PREREQ_LEXICON: readonly LexiconEntry[] = [
  {
    triggers: ["拉格朗日", "中值定理", "lagrange", "mean value", "mvt", "罗尔", "rolle"],
    zh: ["罗尔定理", "闭区间连续性与最值定理", "导数与切线斜率 $f'(\\xi)$", "费马引理"],
    en: ["Rolle's theorem", "Extreme value theorem on $[a,b]$", "Tangent slope $f'(\\xi)$", "Fermat's theorem"],
  },
  {
    triggers: ["泰勒", "麦克劳林", "taylor", "maclaurin", "余项"],
    zh: ["高阶导数", "拉格朗日余项", "幂级数收敛半径", "局部线性近似"],
    en: ["Higher-order derivatives", "Lagrange remainder", "Radius of convergence", "Local linear approximation"],
  },
  {
    triggers: ["特征值", "特征向量", "对角化", "eigen", "diagonaliz", "det(a", "相似矩阵"],
    zh: ["线性变换与不变方向", "特征方程 $\\det(A-\\lambda I)=0$", "相似矩阵 $P\\Lambda P^{-1}$", "代数重数与几何重数"],
    en: ["Invariant subspaces of $Av$", "Characteristic equation $\\det(A-\\lambda I)=0$", "Similarity $P\\Lambda P^{-1}$", "Algebraic vs. geometric multiplicity"],
  },
  {
    triggers: ["中心极限定理", "central limit", "clt", "样本均值", "标准误", "大数定律"],
    zh: ["独立同分布 (i.i.d.)", "样本均值方差 $\\sigma^2/n$", "标准化 $Z_n$ 与正态分布", "大数定律与收敛性"],
    en: ["i.i.d. random variables", "Sample-mean variance $\\sigma^2/n$", "Standardization $Z_n$", "Law of large numbers"],
  },
  {
    triggers: ["贝叶斯", "bayes", "后验", "先验", "似然", "条件概率"],
    zh: ["先验概率与基率", "条件概率 $P(A\\mid B)$", "全概率公式", "极大似然估计 (MLE)"],
    en: ["Prior & base rate", "Conditional probability $P(A\\mid B)$", "Law of total probability", "Maximum likelihood (MLE)"],
  },
  {
    triggers: ["梯度", "反向传播", "backprop", "链式法则", "梯度下降", "凸优化"],
    zh: ["多元复合函数链式法则", "方向导数与梯度方向", "凸函数与局部最优", "学习率与步长稳定性"],
    en: ["Multivariable chain rule", "Directional derivative & gradient", "Convexity & local optima", "Step size & convergence"],
  },
  {
    triggers: ["注意力", "attention", "transformer", "softmax", "自注意力"],
    zh: ["点积相似度与缩放 $\\sqrt{d_k}$", "Softmax 概率归一化", "位置编码 (Positional Encoding)", "多头投影子空间"],
    en: ["Scaled dot-product $\\sqrt{d_k}$", "Softmax normalization", "Positional encoding", "Multi-head subspaces"],
  },
  {
    triggers: ["熵", "交叉熵", "kl散度", "entropy", "kl divergence", "cross-entropy"],
    zh: ["自信息量 $-\\log p(x)$", "香农熵与平均编码长度", "吉布斯不等式", "KL 散度的非对称性"],
    en: ["Self-information $-\\log p(x)$", "Shannon entropy", "Gibbs' inequality", "Asymmetry of KL divergence"],
  },
  {
    triggers: ["傅里叶", "fourier", "频域", "卷积", "拉普拉斯"],
    zh: ["正交三角函数基", "欧拉公式 $e^{i\\theta}$", "时域卷积与频域乘积", "采样定理"],
    en: ["Orthogonal sinusoidal basis", "Euler's formula $e^{i\\theta}$", "Convolution theorem", "Sampling theorem"],
  },
  {
    triggers: ["混杂", "因果", "do(", "confounder", "causal"],
    zh: ["相关与因果的区别", "混杂变量 $Z$", "干预算子 $\\operatorname{do}(X)$", "后门准则"],
    en: ["Correlation vs. causation", "Confounder $Z$", "Intervention $\\operatorname{do}(X)$", "Backdoor criterion"],
  },
  {
    triggers: ["边际", "沉没成本", "marginal", "sunk cost", "纳什均衡", "博弈"],
    zh: ["沉没成本与机会成本", "边际收益 $MR$ 与边际成本 $MC$", "增量决策思维", "供需均衡与弹性"],
    en: ["Sunk vs. opportunity cost", "$MR$ vs. $MC$", "Incremental decision making", "Equilibrium & elasticity"],
  },
];

const GENERIC_STOPWORDS = new Set([
  "核心直觉",
  "直观理解",
  "总结",
  "结论",
  "注意",
  "例子",
  "反例",
  "关键",
  "步骤",
  "原因",
  "方法",
  "本质",
  "summary",
  "note",
  "example",
  "intuition",
  "takeaway",
  "conclusion",
  "step",
]);

function compareKey(label: string): string {
  const stripped = String(label || "")
    .replace(/\$[^$]*\$/g, "")
    .replace(/[\s\-_·.,，。；;:：()（）[\]【】「」《》'"`]+/g, "")
    .toLowerCase();
  return stripped || String(label || "").trim().toLowerCase();
}

function makeConcept(idx: number, rawLabel: string, language: "zh" | "en", explicit?: PrereqConcept): PrereqConcept {
  const clean = normalizeConceptCapsuleMath(rawLabel);
  const question =
    explicit?.question?.trim() ||
    (language === "zh"
      ? `请用大白话快速讲清前置概念「${clean}」，以及它和当前节点的直接联系。`
      : `Briefly explain the prerequisite concept '${clean}' in plain intuition and how it connects to this node.`);
  return {
    id: explicit?.id || `prereq-local-${idx}`,
    label: clean,
    question,
  };
}

function triggerMatchesHaystack(trigger: string, haystack: string): boolean {
  if (trigger === "先验") {
    return /先验(?!证)/.test(haystack);
  }
  if (/^[a-z]{1,3}$/.test(trigger)) {
    return new RegExp(`\\b${trigger}\\b`).test(haystack);
  }
  return haystack.includes(trigger);
}

/**
 * Resolve 2-4 prerequisite concept pills for a node, prioritizing server/LLM metadata
 * and filling remaining slots via 0-LLM curated dictionary + lightweight prose term extraction.
 */
export function resolveNodePrereqConcepts(opts: {
  existing?: PrereqConcept[];
  question: string;
  answerMarkdown: string;
  anchorQuote?: string;
  language: "zh" | "en";
  maxCount?: number;
}): PrereqConcept[] {
  const cap = Math.max(MIN_PILLS, Math.min(MAX_PILLS, opts.maxCount ?? MAX_PILLS));
  const out: PrereqConcept[] = [];
  const seen = new Set<string>();
  const qKey = compareKey(opts.question);
  const anchorKey = compareKey(opts.anchorQuote ?? "");

  const isSelfTopic = (key: string): boolean => {
    if (key.length < 2) return false;
    if (
      anchorKey &&
      anchorKey.length >= 2 &&
      (key === anchorKey || key.includes(anchorKey) || anchorKey.includes(key))
    ) {
      return true;
    }
    if (qKey && key.length >= 3 && (key === qKey || qKey.includes(key))) {
      return true;
    }
    return false;
  };

  const tryPush = (
    label: string,
    explicit?: PrereqConcept,
    allowSelf = false,
    fromProse = false,
  ) => {
    if (out.length >= cap) return;
    const clean = normalizeConceptCapsuleMath(label);
    if (!clean || clean.length < 2 || clean.length > 64) return;
    if (GENERIC_STOPWORDS.has(clean.toLowerCase())) return;
    if (!/[A-Za-z\u4e00-\u9fff]/.test(clean)) return;
    if (/[。！？!?]/.test(clean)) return;
    if (fromProse) {
      const plainNoMath = clean.replace(/\$[^$]*\$/g, "").trim();
      if (/[，,、；;：:]/.test(plainNoMath)) return;
      const cjkCount = (plainNoMath.match(/[\u4e00-\u9fff]/g) ?? []).length;
      if (cjkCount > 12 || plainNoMath.length > 28) return;
    }
    const key = compareKey(clean);
    if (!key || seen.has(key)) return;
    if (!explicit && !allowSelf && isSelfTopic(key)) return;
    seen.add(key);
    out.push(makeConcept(out.length + 1, clean, opts.language, explicit));
  };

  // 1. Preserve server / LLM-provided prereqs with original IDs intact (for backwards compatibility)
  for (const item of opts.existing ?? []) {
    if (item?.label) {
      tryPush(item.label, item);
    }
  }

  // Only run 0-LLM dictionary/extraction enrichment when fewer than 2 pills are present
  // (or when existing list has room and comes from a node without explicit 3-pill metadata).
  if (out.length < MIN_PILLS) {
    const haystack = `${opts.question} ${opts.anchorQuote ?? ""} ${opts.answerMarkdown}`.toLowerCase();
    for (const entry of PREREQ_LEXICON) {
      if (entry.triggers.some((t) => triggerMatchesHaystack(t, haystack))) {
        for (const lbl of opts.language === "zh" ? entry.zh : entry.en) {
          tryPush(lbl);
        }
        if (out.length >= cap) break;
      }
    }
  }

  if (out.length < MIN_PILLS && opts.answerMarkdown) {
    for (const m of opts.answerMarkdown.matchAll(/\*\*([^*\n]{2,36})\*\*/g)) {
      tryPush(m[1], undefined, false, true);
    }
    for (const m of opts.answerMarkdown.matchAll(/[「《]([^」》\n]{2,26})[」》]/g)) {
      tryPush(m[1], undefined, false, true);
    }
  }

  if (out.length < MIN_PILLS) {
    const fallbacks =
      opts.language === "zh"
        ? ["核心定义与前提条件", "几何与直观图像", "反例与适用边界"]
        : ["Core definition & hypotheses", "Geometric intuition", "Boundary & counterexample"];
    for (const lbl of fallbacks) {
      tryPush(lbl, undefined, true);
    }
  }

  return out.slice(0, cap);
}
