"""Zero-latency Cross-Lingual Academic Query Expansion & Multi-Subquestion Splitting (Sprint 1.1).

Addresses two verified real-corpus recall bottlenecks:
1. Chinese queries targeting English-only STEM/humanities textbooks & SEC filings
   (e.g., DSP z-transform ROC, Hatcher algebraic topology, OpenStax ANOVA, Apple 10-K)
   missing lexical FTS5 terms.
2. Compound dual-topic questions (`(1)...(2)...`, `对比 A 和 B`) where a single BM25
   query crowds out the second topic.
"""

from __future__ import annotations

import re
from typing import Sequence

_CJK_RE = re.compile(r"[\u3400-\u4dbf\u4e00-\u9fff]")

# Curated high-precision Chinese -> English scholarly anchor terms (0-token, <1ms).
ZH_TO_EN_ACADEMIC_LEXICON: tuple[tuple[str, tuple[str, ...]], ...] = (
    # DSP & Signals / Control
    ("z变换", ("z-transform", "z transform", "roc", "region of convergence")),
    ("收敛域", ("region of convergence", "roc", "converges")),
    ("因果", ("causal", "causality", "right-sided")),
    ("稳定", ("stable", "stability", "bibo", "unit circle")),
    ("单位圆", ("unit circle",)),
    ("极点", ("pole", "poles", "zeros")),
    ("零点", ("zero", "zeros")),
    ("傅里叶", ("fourier", "dft", "fft", "dtft")),
    ("拉普拉斯", ("laplace", "s-plane")),
    ("奈奎斯特", ("nyquist", "sampling")),
    ("采样", ("sampling", "aliasing", "nyquist")),
    ("混叠", ("aliasing", "nyquist")),
    ("卷积", ("convolution", "impulse response")),
    ("脉冲响应", ("impulse response",)),
    ("传递函数", ("transfer function", "system function")),
    ("波特图", ("bode", "bode plot", "phase margin", "gain margin")),
    ("相位裕度", ("phase margin", "gain margin")),
    ("根轨迹", ("root locus",)),
    ("状态空间", ("state-space", "state space", "controllability", "observability")),
    ("可控性", ("controllability", "controllable")),
    ("可观性", ("observability", "observable")),
    ("滤波", ("filter", "fir", "iir", "lowpass", "highpass")),
    # Pure Math, Analysis, Topology & Linear Algebra
    ("代数拓扑", ("algebraic topology", "fundamental group", "homology", "homotopy")),
    ("基本群", ("fundamental group", "pi_1", "homotopy", "loops")),
    ("覆叠空间", ("covering space", "covering spaces", "lifting", "deck transformation")),
    ("同伦", ("homotopy", "homotopic", "deformation retract")),
    ("同调", ("homology", "chain complex", "simplicial", "singular homology")),
    ("范坎彭", ("van kampen", "seifert-van kampen")),
    ("紧致", ("compact", "compactness", "heine-borel")),
    ("连通", ("connected", "path-connected")),
    ("一致收敛", ("uniform convergence", "uniformly convergent", "weierstrass")),
    ("逐点收敛", ("pointwise convergence", "pointwise")),
    ("一致连续", ("uniformly continuous", "uniform continuity")),
    ("柯西", ("cauchy", "cauchy sequence", "cauchy-riemann", "cauchy integral")),
    ("留数", ("residue", "residues", "laurent")),
    ("解析函数", ("analytic", "holomorphic")),
    ("特征值", ("eigenvalue", "eigenvalues", "eigenvector", "characteristic polynomial")),
    ("特征向量", ("eigenvector", "eigenvectors", "invariant subspace")),
    ("奇异值", ("singular value", "svd", "singular values")),
    ("对角化", ("diagonalizable", "diagonalization")),
    ("谱定理", ("spectral theorem", "self-adjoint", "normal operator")),
    ("内积", ("inner product", "orthogonal", "gram-schmidt")),
    ("正交", ("orthogonal", "orthonormal", "projection")),
    ("秩", ("rank", "nullity", "rank-nullity")),
    ("行列式", ("determinant", "invertible")),
    ("泰勒", ("taylor", "maclaurin", "remainder")),
    ("微积分", ("calculus", "derivative", "integral")),
    ("偏导", ("partial derivative", "gradient", "jacobian")),
    ("梯度", ("gradient", "directional derivative")),
    ("散度", ("divergence", "gauss")),
    ("旋度", ("curl", "stokes")),
    ("格林公式", ("green's theorem", "greens theorem")),
    ("斯托克斯", ("stokes theorem", "stokes")),
    ("微分方程", ("differential equation", "ode", "pde")),
    ("级数", ("series", "convergence", "power series")),
    # Probability & Statistics
    ("方差分析", ("anova", "analysis of variance", "f-distribution", "f-statistic", "sum of squares")),
    ("单因素方差", ("one-way anova", "anova", "between-group", "within-group")),
    ("组间", ("between-group", "between groups", "msb", "ssb")),
    ("组内", ("within-group", "within groups", "msw", "ssw")),
    ("f检验", ("f-test", "f-statistic", "f-distribution", "anova")),
    ("假设检验", ("hypothesis test", "hypothesis testing", "null hypothesis", "p-value")),
    ("显著性", ("significance", "alpha", "p-value", "reject")),
    ("置信区间", ("confidence interval", "margin of error")),
    ("自由度", ("degrees of freedom", "df")),
    ("卡方", ("chi-square", "chi-squared", "goodness of fit")),
    ("正态分布", ("normal distribution", "gaussian", "z-score")),
    ("中心极限定理", ("central limit theorem", "sampling distribution")),
    ("条件概率", ("conditional probability", "bayes")),
    ("贝叶斯", ("bayes", "posterior", "prior", "likelihood")),
    ("最大似然", ("maximum likelihood", "mle")),
    ("期望", ("expected value", "expectation", "mean")),
    ("方差", ("variance", "standard deviation")),
    ("协方差", ("covariance", "correlation")),
    ("回归", ("regression", "least squares", "residuals", "r-squared")),
    # Mechanics, Physics & Chemistry
    ("静力学", ("statics", "equilibrium", "free-body diagram", "moment")),
    ("力矩", ("moment", "torque", "couple")),
    ("平衡", ("equilibrium", "equations of equilibrium")),
    ("摩擦", ("friction", "static friction", "kinetic friction", "impending motion")),
    ("桁架", ("truss", "method of joints", "method of sections")),
    ("剪力", ("shear force", "bending moment")),
    ("弯矩", ("bending moment", "shear")),
    ("转动惯量", ("moment of inertia", "parallel-axis")),
    ("量子力学", ("quantum mechanics", "wavefunction", "schrodinger")),
    ("薛定谔", ("schrodinger", "hamiltonian", "eigenstate")),
    ("哈密顿", ("hamiltonian", "energy levels")),
    ("不确定性原理", ("uncertainty principle", "heisenberg", "commutator")),
    ("对易子", ("commutator", "commute")),
    ("波函数", ("wavefunction", "wave function", "born", "normalization")),
    ("热力学", ("thermodynamics", "entropy", "enthalpy", "carnot")),
    ("熵", ("entropy", "second law")),
    ("电磁", ("electromagnetism", "maxwell", "faraday", "ampere")),
    ("有机化学", ("organic chemistry", "nucleophilic", "stereochemistry")),
    ("手性", ("chirality", "chiral", "enantiomer", "stereocenter", "diastereomer")),
    ("对映异构", ("enantiomer", "enantiomers", "racemic")),
    ("亲核取代", ("nucleophilic substitution", "sn1", "sn2", "leaving group")),
    ("消除反应", ("elimination", "e1", "e2", "zaitsev")),
    ("共振", ("resonance", "delocalized")),
    ("酸碱", ("acid", "base", "pka", "bronsted", "lewis")),
    # CS, OS, ML & AI
    ("操作系统", ("operating system", "process", "thread", "scheduling")),
    ("死锁", ("deadlock", "mutual exclusion", "hold and wait", "circular wait", "banker")),
    ("虚拟内存", ("virtual memory", "paging", "page table", "tlb", "page fault")),
    ("页表", ("page table", "page fault", "tlb", "address translation")),
    ("调度", ("scheduling", "scheduler", "round robin", "sjf", "mlfq")),
    ("并发", ("concurrency", "mutex", "semaphore", "lock", "race condition")),
    ("信号量", ("semaphore", "mutex", "condition variable")),
    ("文件系统", ("file system", "inode", "journaling")),
    ("注意力", ("attention", "self-attention", "scaled dot-product", "transformer")),
    ("反向传播", ("backpropagation", "gradient", "chain rule")),
    ("正则化", ("regularization", "dropout", "weight decay", "l2")),
    ("初始化", ("initialization", "kaiming", "xavier", "gaussian", "uniform")),
    ("批归一化", ("batch normalization", "batchnorm", "layer normalization")),
    # Economics, Finance, SEC 10-K & Humanities / Linguistics
    ("纳什均衡", ("nash equilibrium", "best response", "dominant strategy")),
    ("帕累托", ("pareto", "pareto efficient", "welfare")),
    ("边际效用", ("marginal utility", "indifference curve", "mrs")),
    ("弹性", ("elasticity", "price elasticity")),
    ("垄断", ("monopoly", "marginal revenue", "deadweight loss")),
    ("一般均衡", ("general equilibrium", "walrasian", "edgeworth")),
    ("货币政策", ("monetary policy", "interest rate", "inflation", "is-lm")),
    ("财政政策", ("fiscal policy", "multiplier", "government spending")),
    ("营收", ("revenue", "net sales", "total net sales")),
    ("净销售额", ("net sales", "total net sales", "revenue")),
    ("毛利", ("gross margin", "gross profit", "cost of sales")),
    ("营业利润", ("operating income", "operating expenses")),
    ("净利润", ("net income", "diluted earnings", "eps")),
    ("现金流", ("cash flows", "operating activities", "free cash flow")),
    ("研发费用", ("research and development", "r&d")),
    ("资产负债表", ("balance sheets", "total assets", "total liabilities")),
    ("回购", ("share repurchase", "repurchase", "dividends")),
    ("服务业务", ("services", "products", "net sales")),
    ("音位", ("phoneme", "phonology", "allophone", "minimal pair")),
    ("语素", ("morpheme", "morphology", "inflection", "derivation")),
    ("句法", ("syntax", "constituent", "phrase structure", "tree")),
    ("语义", ("semantics", "pragmatics", "implicature", "presupposition")),
    ("历史", ("history", "dynasty", "treaty", "empire")),
    ("古籍", ("classical", "commentary", "chronicle")),
)

EN_SYNONYM_LEXICON: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("anova", ("analysis of variance", "f-statistic", "between-group", "within-group")),
    ("roc", ("region of convergence", "z-transform")),
    ("svd", ("singular value decomposition", "singular values")),
    ("mle", ("maximum likelihood",)),
    ("tlb", ("translation lookaside buffer", "page table")),
    ("10-k", ("net sales", "operating income", "consolidated statements")),
)

_NUMBERED_SUBQ_RE = re.compile(
    r"(?:^|\s|[,，。;；])(?:\([1-4]\)|（[1-4]）|[1-4][)）\.、]|[①②③④]|第[一二三四]问?[:：]?)\s*"
)
_DUAL_COMPARE_RE = re.compile(
    r"(?:对比|比较|区分|分别说明|分别解释|compare|contrast|difference between)\s*(.+?)\s*(?:和|与|以及|跟|vs\.?|versus|and)\s*(.+)",
    re.IGNORECASE,
)


def expand_bilingual_terms(query: str, *, max_added: int = 10) -> list[str]:
    """Return zero-latency cross-lingual English/synonym anchor terms for *query*."""
    text = str(query or "").strip()
    if not text:
        return []
    lowered = text.lower()
    added: list[str] = []
    seen: set[str] = set()

    def _push(term: str) -> None:
        clean = term.strip().lower()
        if not clean or clean in seen or clean in lowered:
            return
        seen.add(clean)
        added.append(clean)

    if _CJK_RE.search(text):
        for zh_key, en_terms in ZH_TO_EN_ACADEMIC_LEXICON:
            if zh_key in lowered:
                for en_term in en_terms:
                    _push(en_term)
                    if len(added) >= max_added:
                        return added

    for en_key, syns in EN_SYNONYM_LEXICON:
        if en_key in lowered and re.search(rf"\b{re.escape(en_key)}\b", lowered):
            for syn in syns:
                _push(syn)
                if len(added) >= max_added:
                    return added

    return added


def split_subqueries(query: str, *, max_parts: int = 4) -> list[str]:
    """Split a compound/multi-part question into distinct sub-queries for RRF retrieval.

    Returns an empty list or single-item list when *query* is a single focused question.
    """
    text = " ".join(str(query or "").split()).strip()
    if len(text) < 12:
        return [text] if text else []

    # 1. Explicit numbered sub-questions: (1) ... (2) ... / ① ... ② ... / 1) ... 2) ...
    markers = list(_NUMBERED_SUBQ_RE.finditer(text))
    if len(markers) >= 2:
        parts: list[str] = []
        prefix = text[: markers[0].start()].strip(" ,，。;；:：")
        for idx, m in enumerate(markers[:max_parts]):
            end = markers[idx + 1].start() if idx + 1 < len(markers) else len(text)
            seg = text[m.end() : end].strip(" ,，。;；:：")
            if len(seg) >= 3:
                # Preserve short shared topic prefix (e.g. "在 OpenStax 统计教材中")
                combined = f"{prefix} {seg}".strip() if 0 < len(prefix) <= 36 else seg
                parts.append(combined)
        if len(parts) >= 2:
            return parts[:max_parts]

    # 2. Semicolon / multi-question-mark compound questions
    semi_parts = [
        p.strip(" ,，。;；?？")
        for p in re.split(r"[;；]|(?<=[?？])\s*", text)
        if len(p.strip(" ,，。;；?？")) >= 6
    ]
    if len(semi_parts) >= 2:
        return semi_parts[:max_parts]

    # 3. Dual-topic comparison / "compare A and B" questions
    cmp_match = _DUAL_COMPARE_RE.search(text)
    if cmp_match:
        left = cmp_match.group(1).strip(" ,，。;；?？的")
        right = cmp_match.group(2).strip(" ,，。;；?？的")
        if len(left) >= 2 and len(right) >= 2:
            return [left[:80], right[:80]]

    return [text]


def rrf_fuse_ranked_lists(
    ranked_lists: Sequence[Sequence[dict[str, object]]],
    *,
    key_fn,
    k: int = 60,
    limit: int = 8,
    guarantee_top_per_list: bool = True,
) -> list[dict[str, object]]:
    """Reciprocal Rank Fusion over multiple sub-query result lists."""
    scores: dict[object, float] = {}
    items: dict[object, dict[str, object]] = {}
    guaranteed: list[object] = []

    for lst in ranked_lists:
        if guarantee_top_per_list and lst:
            top_key = key_fn(lst[0])
            if top_key not in guaranteed:
                guaranteed.append(top_key)
        for rank, item in enumerate(lst, start=1):
            key = key_fn(item)
            scores[key] = scores.get(key, 0.0) + 1.0 / (k + rank)
            if key not in items:
                items[key] = dict(item)

    ordered_keys = sorted(scores.keys(), key=lambda key: -scores[key])
    selected: list[object] = []
    for key in guaranteed:
        if key in items and key not in selected and len(selected) < limit:
            selected.append(key)
    for key in ordered_keys:
        if key not in selected and len(selected) < limit:
            selected.append(key)

    selected.sort(key=lambda key: -scores[key])
    return [items[key] for key in selected]
