"""Orchestrator for the SymPy Interactive Formula Anatomy Card.

Pipeline:
1. Normalize LaTeX + extract clickable symbol tokens with exact highlight spans.
2. Read user's ``cognitive_profile.learning_worldview`` (read-only) and evaluate
   ``resolve_analogy_gate`` (from ``deeptutor.services.cognition.analogy_bridge``)
   to enforce strict pure-math / analogy-off / domain-configured gating.
3. Check in-memory bounded LRU cache keyed by
   ``(normalized_latex, domain_signature, locale, material_id, current_page)``.
4. Run deterministic isolated SymPy verification + 0-LLM cross-page origin lookup.
5. If a real LLM key is configured, run a single bounded JSON completion
   concurrently with SymPy/cross-page lookup and merge while preserving
   deterministic ``sympy_verified``, ``match_spans``, ``cross_page_origins``,
   and analogy-gate mode. If no LLM key is configured—or on any 429/timeout/error—
   gracefully return the rich SymPy Offline Anatomy Card (never white-screen/500).
"""

from __future__ import annotations

import asyncio
from collections import OrderedDict
import json
import logging
from pathlib import Path
import re
import threading
import time
from typing import Any, Literal

from deeptutor.services.cognition.analogy_bridge import (
    ANALOGY_DOMAIN_DESCRIPTORS,
    AnalogyGateDecision,
    build_analogy_bridge_directive,
    resolve_analogy_gate,
)
from deeptutor.services.settings.cognitive_profile import (
    DEFAULT_COGNITIVE_BAND,
    UnifiedLearningProfile,
    get_account_learning_profile,
)

from .cross_page_locator import locate_formula_origins_in_material
from .schemas import (
    FormulaAnatomyRequest,
    FormulaAnatomyResponse,
    FormulaCrossPageOrigin,
    FormulaDerivationStep,
    FormulaQuadrantAnalogy,
    FormulaQuadrants,
    FormulaSymbolItem,
    FormulaSympyVerification,
)
from .sympy_sandbox import verify_formula_with_sympy
from .tokenizer import extract_formula_tokens, normalize_formula_latex

logger = logging.getLogger(__name__)

_CACHE_MAX_ENTRIES = 256
_CACHE_TTL_SECONDS = 1800.0
_LLM_TIMEOUT_SECONDS = 35.0
_LLM_MAX_TOKENS = 2000

_CACHE_LOCK = threading.RLock()
_RESPONSE_CACHE: OrderedDict[tuple[str, str, str, str, int, str, bool], tuple[float, FormulaAnatomyResponse]] = OrderedDict()

_TRANSIENT_DEGRADED_REASONS = frozenset(
    {
        "rate_limited_fallback",
        "llm_timeout_fallback",
        "llm_error_fallback",
        "llm_parse_fallback",
    }
)
_PLACEHOLDER_API_KEYS = frozenset({"", "no-key", "sk-no-key-required"})


def clear_formula_anatomy_cache() -> None:
    """Clear the backend LRU cache (useful for tests and explicit refresh)."""
    with _CACHE_LOCK:
        _RESPONSE_CACHE.clear()


def _has_configured_llm() -> bool:
    try:
        from deeptutor.services.keypool import primary_api_key
        from deeptutor.services.llm import LLMConfigError
        from deeptutor.services.llm.config import get_llm_config

        cfg = get_llm_config()
        if str(getattr(cfg, "provider_mode", "") or "").strip().lower() == "oauth":
            return bool(str(getattr(cfg, "model", "") or "").strip())
        resolved_key = (
            cfg.get_api_key().strip()
            if hasattr(cfg, "get_api_key")
            else str(primary_api_key(getattr(cfg, "api_key", None)) or "").strip()
        )
        if resolved_key and resolved_key.lower() not in _PLACEHOLDER_API_KEYS:
            return True
        endpoint_url = str(
            getattr(cfg, "effective_url", None) or getattr(cfg, "base_url", "") or ""
        ).strip().lower()
        model = str(getattr(cfg, "model", "") or "").strip()
        # Local Ollama / llama-server runtimes do not require an API key
        is_local = any(host in endpoint_url for host in ("127.0.0.1", "localhost", "[::1]"))
        return bool(is_local and model)
    except (LLMConfigError, PermissionError):
        return False
    except Exception:
        return False


def _load_profile_safe(settings_dir: Path | None = None) -> UnifiedLearningProfile:
    try:
        return get_account_learning_profile(settings_dir)
    except Exception:
        logger.debug("Falling back to default UnifiedLearningProfile", exc_info=True)
        return UnifiedLearningProfile()


def _domain_signature_for_gate(gate: AnalogyGateDecision, band: str, material_kind: str) -> str:
    if gate.enabled and gate.primary_domain:
        custom_tag = gate.custom_domain.strip().lower()[:24] if gate.primary_domain == "custom" else ""
        return f"analogy:{gate.primary_domain}:{custom_tag}:{gate.scaffolding_level}:{band}"
    reason = gate.silence_reason or "pure_geom"
    return f"pure:{reason}:{band}:{material_kind}"


def _resolve_domain_label(gate: AnalogyGateDecision, locale: Literal["zh", "en"]) -> str:
    if not gate.enabled or not gate.primary_domain:
        return ""
    if gate.primary_domain == "custom":
        return gate.custom_domain.strip() or ("自定义领域" if locale == "zh" else "Custom Domain")
    desc = ANALOGY_DOMAIN_DESCRIPTORS.get(gate.primary_domain, {})
    raw = desc.get("zh" if locale == "zh" else "en", gate.primary_domain)
    # Keep the concise heading before parentheses for badge display
    short = raw.split("（", 1)[0].split("(", 1)[0].strip()
    return short or gate.primary_domain


def _classify_formula_offline_semantics(
    normalized_latex: str,
    verification: FormulaSympyVerification,
    symbols: list[FormulaSymbolItem],
    locale: Literal["zh", "en"],
) -> tuple[str, str, str, str]:
    """Return deterministic ``(title, essence, geometric_intuition, preconditions)`` for offline mode."""
    low = normalized_latex.lower()
    is_zh = locale == "zh"

    # 1. Bayes theorem
    if "p(" in low and "|" in low and ("p(" in low.split("=")[-1] if "=" in low else False):
        if is_zh:
            return (
                "贝叶斯条件概率公式",
                "根据新观测证据 B 出现后的似然度，对先验信念 $P(A)$ 做归一化重加权，得到后验概率 $P(A|B)$。",
                "把整个样本空间按事件 $B$ 裁剪成一个更小的矩形子空间，再看其中属于 $A\\cap B$ 的面积占比。",
                "成立前提：证据事件非零概率 $P(B) > 0$。边界反例：若 $P(B) = 0$（不可能事件）则分母为 0 无定义；若错把 $P(A|B)$ 与 $P(B|A)$ 互换（忽略基础率 $P(A)$），在罕见病检测中会出现严重假阳性误判。",
            )
        return (
            "Bayes' Theorem",
            "Updates prior belief $P(A)$ by the likelihood $P(B|A)$ and renormalizes by evidence $P(B)$ to obtain posterior $P(A|B)$.",
            "Shrinks the sample space down to the rectangle where $B$ occurs, then measures the area fraction occupied by $A \\cap B$.",
            "Precondition: $P(B) > 0$. Counterexample: fails if $P(B) = 0$; swapping $P(A|B)$ and $P(B|A)$ without base rate $P(A)$ causes the base-rate fallacy in rare-event screening.",
        )

    # 2. Gaussian / Normal PDF
    if (r"\sigma" in normalized_latex and r"\mu" in normalized_latex) and (r"\pi" in normalized_latex or "exp" in low or "e^" in low):
        if is_zh:
            return (
                "正态（高斯）概率密度函数",
                "刻画受大量微小独立扰动叠加后的连续随机变量围绕均值 $\\mu$ 对称衰减的概率密度分布。",
                "一条以 $x = \\mu$ 为最高峰、左右在 $x = \\mu \\pm \\sigma$ 处出现拐点的钟形曲线，曲线下方总面积严格为 $1$。",
                "成立前提：标准差严格正值 $\\sigma > 0$ 且 $\\mu \\in \\mathbb{R}$。边界反例：当 $\\sigma \\to 0^+$ 时峰值趋于无穷（退化为狄拉克 $\\delta$ 分布）；对于厚尾/偏态数据（如金融极端崩盘）强行套用高斯假设会严重低估尾部风险。",
            )
        return (
            "Gaussian Probability Density Function",
            "Quantifies probability density decaying quadratically in exponent around mean $\\mu$ with characteristic spread $\\sigma$.",
            "A symmetric bell curve peaking at $x = \\mu$ with inflection points at $x = \\mu \\pm \\sigma$ and unit total area.",
            "Precondition: $\\sigma > 0$, $\\mu \\in \\mathbb{R}$. Counterexample: breaks down at $\\sigma = 0$ (Dirac delta); heavy-tailed phenomena violate exponential tail decay.",
        )

    # 3. Eigenvalue equation Av = \lambda v
    if r"\lambda" in normalized_latex and ("=" in normalized_latex) and (r"\mathbf{a}" in low or "av" in low.replace(" ", "") or "a v" in low or r"\det" in low):
        if is_zh:
            return (
                "矩阵特征值与特征向量方程",
                "寻找线性变换 $\\mathbf{A}$ 作用下方向保持不变、仅发生标量伸缩（倍率 $\\lambda$）的特征主轴 $\\mathbf{v}$。",
                "把矩阵 $\\mathbf{A}$ 看作对空间网格的整体拉伸与旋转：绝大多数向量会被扭转方向，而特征向量 $\\mathbf{v}$ 稳稳留在原直线上，仅被拉长或缩短 $\\lambda$ 倍。",
                "成立前提：$\\mathbf{A}$ 必须是 $n\\times n$ 方阵且特征向量非零 $\\mathbf{v} \\neq \\mathbf{0}$。边界反例：纯 90° 二维旋转矩阵在实数域 $\\mathbb{R}^2$ 内没有任何实特征向量；剪切矩阵 $\\begin{pmatrix}1 & 1\\\\0 & 1\\end{pmatrix}$ 缺少足够独立特征向量而不可对角化。",
            )
        return (
            "Eigenvalue–Eigenvector Equation",
            "Finds nonzero invariant directions $\\mathbf{v}$ that linear map $\\mathbf{A}$ purely scales by factor $\\lambda$ without rotating.",
            "Visualize $\\mathbf{A}$ warping a coordinate grid: most arrows rotate off their lines, while eigenvectors remain on their original axis scaled by $\\lambda$.",
            "Preconditions: $\\mathbf{A}$ is square ($n\\times n$) and $\\mathbf{v} \\neq \\mathbf{0}$. Counterexample: a 90° 2D rotation has no real eigenvectors; shear matrices lack a full eigenbasis.",
        )

    # 4. Fourier transform / frequency response
    if (r"\omega" in normalized_latex) and (r"\int" in normalized_latex or "h(" in low or "j\\omega" in low):
        if is_zh:
            return (
                "频域变换 / 线性系统频率响应",
                "把时域信号或线性时不变（LTI）系统投影到角频率 $\\omega$ 的复正弦基底上，直接读取每个频率分量的幅值增益与相位延迟。",
                "把输入波形拆解成不同转速的旋转指针 $e^{j\\omega t}$：滤波器的频率响应 $H(j\\omega)$ 就是对低频指针放行、对高频指针按幅值压缩并滞后相位的调节器。",
                "成立前提：系统必须满足线性与时不变（LTI），傅里叶积分需满足绝对可积（狄利克雷条件）或广义函数意义收敛。边界反例：发散指数信号 $e^{at}u(t)\\ (a>0)$ 不满足绝对可积，经典傅里叶变换不存在（需改用拉普拉斯变换）；含饱和/限幅的非线性电路不能直接用 $H(j\\omega)$ 描述。",
            )
        return (
            "Fourier Transform / LTI Frequency Response",
            "Projects time-domain signals or an LTI system onto complex sinusoids at angular frequency $\\omega$, exposing gain and phase shift.",
            "Decomposes waveforms into rotating phasors $e^{j\\omega t}$; $H(j\\omega)$ scales each phasor's radius (gain) and turns its angle (phase lag).",
            "Preconditions: linearity, time-invariance, and absolute integrability (Dirichlet conditions). Counterexample: growing exponentials $e^{at}u(t)$ ($a>0$) have no classical Fourier transform; saturating nonlinear circuits violate $H(j\\omega)$ superposition.",
        )

    # 5. Fundamental theorem of calculus / definite integral
    if r"\int" in normalized_latex:
        if is_zh:
            return (
                "定积分 / 微积分基本定理关系",
                "将区间内无数微元局部变化率连续累加，等价于边界两端的净增量（把整体求和转化为边界求差）。",
                "曲线下方由无数极窄矩形条拼成的有向面积，恰好等于原函数高度在右端点与左端点的落差。",
                "成立前提：被积函数在闭区间 $[a, b]$ 上连续（或黎曼可积），且存在原函数。边界反例：对 $\\int_{-1}^{1} \\frac{1}{x^2}\\,dx$ 直接套用牛顿-莱布尼茨公式会得出错误负值 $-2$，因为被积函数在 $x=0$ 处有无穷间断点。",
            )
        return (
            "Definite Integral / Fundamental Theorem of Calculus",
            "Accumulates infinitesimal local rates across an interval, equating total accumulation to net boundary change.",
            "Signed area of infinitely thin strips under the curve equals the net elevation change of its antiderivative between endpoints.",
            "Preconditions: integrand is continuous (or Riemann integrable) on $[a,b]$. Counterexample: blindly applying FTC to $\\int_{-1}^{1} x^{-2}\\,dx$ gives the nonsensical value $-2$ because of the pole at $x=0$.",
        )

    # 6. Gradient / Nabla / Maxwell divergence
    if r"\nabla" in normalized_latex:
        if is_zh:
            return (
                "矢量场微分算子（梯度 / 散度）关系",
                "刻画空间场量在邻域内的最大上升方向（梯度）或净向外发散强度（散度）与局部源强度的直接对应。",
                "在地形等高线图上，梯度 $\\nabla f$ 处处垂直于等高线并指向最陡上坡；散度 $\\nabla\\cdot\\mathbf{E}$ 则像衡量一个小水箱里水龙头的净出水速率。",
                "成立前提：场函数在考察点附近连续可微（一阶偏导存在）。边界反例：在绝对值尖点 $f(x)=|x|$ 的 $x=0$ 处梯度不存在；在点电荷奇点处 $\\nabla\\cdot\\mathbf{E}$ 需用广义函数 $\\delta(\\mathbf{r})$ 描述。",
            )
        return (
            "Vector Calculus Operator (Gradient / Divergence)",
            "Links spatial field variation—steepest ascent direction or net outward flux per unit volume—to local structure or source density.",
            "On a contour map, $\\nabla f$ stands perpendicular to level curves pointing steepest uphill; $\\nabla\\cdot\\mathbf{E}$ measures net outflow per tiny volume.",
            "Preconditions: local differentiability of the field. Counterexample: fails classically at sharp corners ($|x|$ at $0$) or point-charge singularities without Dirac distributions.",
        )

    # 7. Physics laws (F = ma, E = mc^2, V = IR)
    compact = normalized_latex.replace(" ", "").lower()
    if compact in ("f=ma", "f=m\\cdot a", "\\vec{f}=m\\vec{a}", "f=m*a"):
        if is_zh:
            return (
                "牛顿第二动力学定律",
                "给出矢量合力 $F$、物体惯性质量 $m$ 与瞬时加速度 $a$ 之间的线性比例约束：合力决定速度变化率而非速度本身。",
                "把质量 $m$ 想象成推动物体的“惯性阻力系数”：同样的推力箭头 $F$ 作用在两倍质量上，产生的加速度箭头长度减半且方向严格一致。",
                "成立前提：惯性参考系、恒定质量 $m$ 且宏观低速（$v \\ll c$）。边界反例：火箭喷射变质量过程必须用 $F = \\frac{dp}{dt}$；在加速电梯（非惯性系）中需补入惯性力；接近光速时需使用相对论动力学。",
            )
        return (
            "Newton's Second Law of Motion",
            "Relates net external force $F$, inertial mass $m$, and instantaneous acceleration $a$: force governs velocity change, not velocity itself.",
            "Mass $m$ scales resistance to acceleration: the same force arrow produces half the acceleration arrow on twice the mass, aligned in direction.",
            "Preconditions: inertial frame, constant mass $m$, non-relativistic speeds ($v \\ll c$). Counterexample: variable-mass rockets require $F = dp/dt$; non-inertial frames need fictitious forces.",
        )

    if compact in ("e=mc^2", "e=m\\cdot c^2", "e=mc^{2}"):
        if is_zh:
            return (
                "爱因斯坦质能等价关系",
                "揭示静止质量 $m$ 本身即是高度浓缩的内禀能量，换算系数为真空光速平方 $c^2$。",
                "在相对论时空几何中，质量是四维动量矢量在静止系中的“时间分量长度”，乘以 $c^2$ 换算为能量尺度。",
                "成立前提：物体处于静止参考系（动量 $p = 0$）。边界反例：对静止质量为 $0$ 的光子，直接代入 $E = mc^2$ 会误得 $E = 0$；完整普适式为 $E^2 = (pc)^2 + (mc^2)^2$。",
            )
        return (
            "Mass–Energy Equivalence",
            "Shows that rest mass $m$ itself stores intrinsic energy scaled by the squared speed of light $c^2$.",
            "In Minkowski spacetime, rest energy is the time-like norm of the four-momentum vector measured in the particle's rest frame.",
            "Precondition: particle at rest ($p = 0$). Counterexample: photons have $m = 0$ yet nonzero energy $E = pc$; the full relation is $E^2 = (pc)^2 + (mc^2)^2$.",
        )

    # 8. Euler / trig identity / general SymPy verified equation
    sym_names = ", ".join(f"${s.token_latex}$" for s in symbols[:4]) if symbols else f"${normalized_latex}$"
    if is_zh:
        title = "SymPy 符号解剖卡" if verification.sympy_verified else "公式结构解剖卡"
        essence = (
            f"该公式建立了 {sym_names} 之间的确定数量/结构约束；"
            + (
                "SymPy 已验证其符号与数值一致性。"
                if verification.sympy_verified
                else "点击下方任意符号可查看其直觉、量纲与易错点。"
            )
        )
        geom = (
            f"在变量空间中，该式定义了一个由 {sym_names} 共同决定的约束曲线或超曲面；"
            "固定其余参数仅微调单一自变量时，输出沿该几何切面平滑响应。"
        )
        precond = (
            "成立前提：式中的所有分母不为 0、根号/对数参数位于实数允许域内，且等号两端变量保持同一量纲与坐标系约定。"
            "边界反例：代入奇点（如分母为 0 或参数退化为 0/无穷）时式子失效，需改用极限分析。"
        )
        return title, essence, geom, precond

    title = "SymPy Verified Formula Card" if verification.sympy_verified else "Formula Structure Card"
    essence = (
        f"Defines a quantitative structural constraint connecting {sym_names}; "
        + (
            "SymPy verified its symbolic/numerical consistency."
            if verification.sympy_verified
            else "click any symbol token below to inspect its intuition, scope, and pitfalls."
        )
    )
    geom = (
        f"In variable space, this formula carves out a constraint curve or hypersurface across {sym_names}; "
        "perturbing one input moves the state smoothly along its local tangent."
    )
    precond = (
        "Preconditions: nonzero denominators, arguments inside valid real/complex domains, and consistent units/coordinates on both sides. "
        "Counterexample: breaks at singularities (zero denominators or degenerate parameter limits), where limit analysis is required."
    )
    return title, essence, geom, precond


def _build_offline_analogy_quadrant(
    *,
    gate: AnalogyGateDecision,
    normalized_latex: str,
    geometric_intuition: str,
    locale: Literal["zh", "en"],
) -> FormulaQuadrantAnalogy:
    """Strictly respect the analogy gate: hide analogies when pure math / analogy off."""
    is_zh = locale == "zh"
    if not gate.enabled or not gate.primary_domain:
        return FormulaQuadrantAnalogy(
            mode="geometric_intuition",
            domain_label="",
            content=geometric_intuition,
            breakdown_boundary=(
                "直观图像有助于快速建立空间感，但涉及高维空间、复数域或无穷极限时必须以严格符号定义为准。"
                if is_zh
                else "Geometric pictures build fast intuition, but high-dimensional, complex, or limit cases must follow the strict formal definition."
            ),
            analogy_gate_reason=gate.silence_reason or "pure_math_or_disabled",
        )

    domain_label = _resolve_domain_label(gate, locale)
    # Build a Gentner relational-structure analogy tailored to the user's familiar domain
    if is_zh:
        content = (
            f"在【{domain_label}】结构中，可以把该公式看作一条“输入状态 → 核心算子调节 → 输出约束”的平衡规则："
            f"公式里的参数控制系统的灵敏度/阈值，而算子决定局部变化如何汇总成全局结果。"
        )
        boundary = (
            f"该【{domain_label}】类比仅映射变量间的比例/累积关系，不包含严格连续性、复相位或极端奇点处的数学边界，"
            "做严格推导与计算时必须回到原公式本身。"
        )
    else:
        content = (
            f"In [{domain_label}], read this formula as a structural balance rule mapping input states through a tuning parameter/operator into a constrained output: "
            "parameters set sensitivity/thresholds while operators govern how local effects aggregate."
        )
        boundary = (
            f"This [{domain_label}] analogy maps relational structure only—it does not capture strict continuity, complex phase, or singular limits; "
            "always anchor formal proofs back to the exact equation."
        )

    return FormulaQuadrantAnalogy(
        mode="analogy",
        domain_label=domain_label,
        content=content,
        breakdown_boundary=boundary,
        analogy_gate_reason="",
    )


_UNESCAPED_LATEX_CMD_RE = re.compile(
    r"(?<!\\)\\(?="
    r"(?:frac|forall|flat|fbox|fcolorbox|frown|footnotesize"
    r"|beta|begin|bar|binom|boldsymbol|bf|bm|boxed|big|Big|bigg|Bigg|bigl|bigr|Bigl|Bigr|bot|bullet"
    r"|bigcup|bigcap|bigoplus|bigotimes|bigwedge|bigvee|bigsqcup|backslash|because|bmod|bowtie"
    r"|nabla|nu|neq|ne|neg|norm|ni|not|notin|nwarrow|nearrow|natural|nexists|nleq|ngeq|nmid|nparallel"
    r"|rho|right|rightarrow|Rightarrow|rangle|rceil|rfloor|rm|Re|rVert|rvert|rbrace|rbrack"
    r"|theta|tau|times|text|textcolor|tilde|tan|tanh|tfrac|to|top|triangle|triangledown|triangleleft|triangleright|therefore|thicksim|textstyle"
    r"|underline|uparrow|Uparrow|upsilon|updownarrow"
    r")(?![A-Za-z])"
    r"|"
    r"(?:frac|tfrac|dfrac|text|textbf|textit|textrm|tilde|times|theta|tau|nabla|neq|beta|begin|bar|binom|boldsymbol|boxed|rho|right|rightarrow|mathbb|mathrm|mathbf|mathcal)"
    r")"
)


def _repair_json_latex_escapes(snippet: str) -> str:
    """Repair single-escaped LaTeX commands inside JSON strings before `json.loads`.

    Standard JSON treats `\\f`, `\\b`, `\\n`, `\\r`, `\\t` as control characters, so
    an LLM emitting `\\frac`, `\\beta`, `\\nabla`, `\\rho`, or `\\theta` without
    double backslashes would silently corrupt KaTeX into form-feed/backspace/newline/CR/tab.
    """
    out: list[str] = []
    in_string = False
    i = 0
    n = len(snippet)
    while i < n:
        ch = snippet[i]
        if not in_string:
            out.append(ch)
            if ch == '"':
                in_string = True
            i += 1
            continue
        if ch == '"':
            out.append(ch)
            in_string = False
            i += 1
            continue
        if ch == "\\" and i + 1 < n:
            nxt = snippet[i + 1]
            # Preserve already-escaped backslashes and quotes
            if nxt in ("\\", '"', "/"):
                out.append(ch)
                out.append(nxt)
                i += 2
                continue
            # Preserve valid \uXXXX unicode escapes
            if nxt == "u" and i + 5 < n and all(c in "0123456789abcdefABCDEF" for c in snippet[i + 2 : i + 6]):
                out.append(snippet[i : i + 6])
                i += 6
                continue
            # Check if this starts a LaTeX command that collides with JSON \f/\b/\n/\r/\t
            if nxt in ("f", "b", "n", "r", "t") and _UNESCAPED_LATEX_CMD_RE.match(snippet, i):
                out.append("\\\\")
                i += 1
                continue
            # Standard JSON control escape (\n, \t, \r, \b, \f) NOT starting a LaTeX command
            if nxt in ("f", "b", "n", "r", "t"):
                out.append(ch)
                out.append(nxt)
                i += 2
                continue
            # Any other non-JSON escape like \sigma, \lambda, \int, \left, \, -> double-escape!
            out.append("\\\\")
            i += 1
            continue
        out.append(ch)
        i += 1
    return "".join(out)


def _repair_premature_close_brace(snippet: str) -> str | None:
    """Repair an LLM accidentally closing the outer JSON object early before `,"key":`."""
    cur = snippet
    changed = False
    for _ in range(2):
        try:
            loaded = json.loads(cur, strict=False)
            if isinstance(loaded, dict):
                return cur if changed else None
            return None
        except json.JSONDecodeError as exc:
            pos = exc.pos
            if (
                "Extra data" in exc.msg
                and pos > 0
                and pos < len(cur)
                and cur[pos - 1] == "}"
                and cur[pos:].lstrip().startswith(",")
            ):
                cur = cur[: pos - 1] + cur[pos:]
                changed = True
                continue
            return None
    return None


def _extract_json_object(raw_text: str) -> dict[str, Any] | None:
    text = str(raw_text or "").strip()
    if not text:
        return None
    # Strip markdown code fences if present
    fence = re.search(r"```(?:json)?\s*([\s\S]*?)```", text, re.IGNORECASE)
    if fence:
        text = fence.group(1).strip()
    start = text.find("{")
    end = text.rfind("}")
    if start == -1 or end == -1 or end <= start:
        return None
    snippet = text[start : end + 1]
    repaired = _repair_json_latex_escapes(snippet)
    trailing_comma_re = re.compile(r",(\s*[}\]])")
    base_candidates = (
        repaired,
        snippet,
        trailing_comma_re.sub(r"\1", repaired),
        trailing_comma_re.sub(r"\1", snippet),
    )
    for candidate in base_candidates:
        try:
            loaded = json.loads(candidate, strict=False)
            if isinstance(loaded, dict):
                return loaded
        except json.JSONDecodeError:
            fixed = _repair_premature_close_brace(candidate)
            if fixed is not None:
                try:
                    loaded = json.loads(fixed, strict=False)
                    if isinstance(loaded, dict):
                        return loaded
                except json.JSONDecodeError:
                    continue
            continue
    return None


def _build_llm_prompts(
    *,
    normalized_latex: str,
    context: str,
    symbols: list[FormulaSymbolItem],
    gate: AnalogyGateDecision,
    analogy_directive: str,
    locale: Literal["zh", "en"],
) -> tuple[str, str]:
    is_zh = locale == "zh"
    lang_label = "Simplified Chinese (简体中文)" if is_zh else "English"
    token_list = [s.token_latex for s in symbols[:8]]
    analogy_mode_rule = (
        f"quadrant2_content MUST be a familiar-domain analogy following this Analogy Bridge directive:\n{analogy_directive}\n"
        "Set quadrant2_boundary to 1 crisp sentence stating where the analogy fails."
        if gate.enabled and analogy_directive
        else (
            "quadrant2_content MUST be pure geometric/visual intuition (STRICTLY FORBIDDEN to use everyday/domain analogies). "
            "Set quadrant2_boundary to 1 crisp sentence stating its geometric/formal limitation."
        )
    )

    system_prompt = (
        "You are a concise STEM textbook author creating an interactive Formula Anatomy Card.\n"
        f"Language: {lang_label}.\n"
        "Output ONLY one compact single-line minified JSON object (no markdown fences, no pretty indentation).\n"
        "Rules:\n"
        "- Double-escape LaTeX backslashes in JSON strings (e.g. `\\\\frac{a}{b}`, `\\\\nabla`).\n"
        "- `title` MUST be plain text with NO `$` or LaTeX (<=18 chars).\n"
        "- Wrap inline math in prose fields with balanced `$...$` (never emit bare raw LaTeX outside `$...$` or unmatched `$`).\n"
        "- Keep every field ultra-crisp & high-signal (1 sentence each; never claim SymPy verification status in prose, as deterministic SymPy checks render separately).\n"
        "- Evaluate mathematical validity honestly if the equation is false or conditional.\n"
        f"- {analogy_mode_rule}"
    )

    schema_hint = {
        "title": "Plain-text name (no $, <=18 chars)",
        "essence": "1 crisp sentence (<=55 chars zh / <=25 words en)",
        "quadrant2_content": "1-2 crisp sentences (<=85 chars zh / <=35 words en)",
        "quadrant2_boundary": "1 sentence limitation (<=50 chars zh / <=22 words en)",
        "preconditions_and_counterexample": "Conditions + 1 concrete counterexample (<=90 chars zh / <=35 words en)",
        "symbols": [
            {
                "token_latex": "exact token from token_list",
                "display_name": "short plain/math name (<=12 chars)",
                "intuition": "crisp intuition (<=30 chars zh / <=14 words en)",
                "dimension_or_scope": "units or scope (<=22 chars zh / <=10 words en)",
                "common_misconception": "key pitfall (<=30 chars zh / <=14 words en)",
            }
        ],
        "derivation_steps": [
            {
                "title": "short step heading (<=14 chars)",
                "latex": "pure LaTeX without outer $$",
                "explanation": "1 crisp sentence (<=45 chars zh / <=18 words en)",
                "is_key_transform": True,
                "hint": "short mask hint (<=24 chars zh / <=10 words en)",
            }
        ],
    }

    ctx_block = f"\nContext: {context[:500]}" if context else ""
    user_prompt = (
        f"Formula: {normalized_latex}{ctx_block}\n"
        f"Tokens (keep exact token_latex): {json.dumps(token_list, ensure_ascii=False, separators=(',', ':'))}\n"
        "Give exactly 3 concise derivation_steps (mark 1-2 with is_key_transform:true).\n"
        f"Schema: {json.dumps(schema_hint, ensure_ascii=False, separators=(',', ':'))}"
    )
    return system_prompt, user_prompt


_TITLE_LATEX_UNICODE: tuple[tuple[str, str], ...] = (
    (r"\nabla", "∇"),
    (r"\partial", "∂"),
    (r"\cdot", "·"),
    (r"\times", "×"),
    (r"\infty", "∞"),
    (r"\int", "∫"),
    (r"\sum", "Σ"),
    (r"\alpha", "α"),
    (r"\beta", "β"),
    (r"\gamma", "γ"),
    (r"\delta", "δ"),
    (r"\varepsilon", "ε"),
    (r"\epsilon", "ε"),
    (r"\theta", "θ"),
    (r"\lambda", "λ"),
    (r"\mu", "μ"),
    (r"\pi", "π"),
    (r"\rho", "ρ"),
    (r"\sigma", "σ"),
    (r"\tau", "τ"),
    (r"\phi", "φ"),
    (r"\omega", "ω"),
    (r"\Delta", "Δ"),
    (r"\Omega", "Ω"),
)

_PROSE_MATH_SPAN_RE = re.compile(r"\$\$[\s\S]+?\$\$|(?<!\\)\$(?!\s)(?:\\.|[^$\n])+?(?<!\s)\$|`[^`\n]+`")
_BARE_SCRIPT_EXPR_RE = re.compile(
    r"(?<![A-Za-z0-9_\\$`])"
    r"([A-Za-zα-ωΑ-Ω])"
    r"((?:[\^_]\{[^{}\n$]{1,36}\})+)"
)
_BARE_LATEX_CALL_RE = re.compile(
    r"(?<![A-Za-z0-9_\\$`])"
    r"([A-Za-z]'?\([^()\n$]{0,24}\\[A-Za-z]+[^()\n$]{0,24}\))"
)
_BARE_LATEX_INLINE_RE = re.compile(
    r"(?<![A-Za-z0-9_\\$`])"
    r"((?:[0-9]{1,3}|[A-Za-z])?\\(?:frac|dfrac|tfrac|sqrt|nabla|partial|int|sum|prod|omega|sigma|lambda|mu|rho|varepsilon|epsilon|theta|pi|alpha|beta|gamma|delta|tau|phi|cdot|times|mathbf|mathbb|vec|det|sin|cos|tan|exp|ln|log|infty|le|ge|leq|geq|neq|approx|to|rightarrow|parallel)"
    r"(?:(?:\{[^{}\n$]{1,32}\}|\([^{}\n$]{1,24}\)|[\^_](?:\{[^{}\n$]{1,24}\}|[A-Za-z0-9]))*)"
    r"(?:\s+[A-Z](?![a-z]))*)"
)


def _clean_plain_title(raw_title: str) -> str:
    """Ensure Dialog plain-text title never displays raw `$` delimiters or raw TeX commands."""
    s = str(raw_title or "").strip()
    if "$" in s:
        s = re.sub(r"\$\$?([^$]+?)\$\$?", r"\1", s).replace("$", "").strip()
    if "\\" in s:
        s = re.sub(
            r"\\(?:mathbf|mathrm|mathit|mathbb|vec|boldsymbol|hat|bar|tilde|text)\{([^{}]+)\}",
            r"\1",
            s,
        )
        for cmd, uni in _TITLE_LATEX_UNICODE:
            s = re.sub(re.escape(cmd) + r"(?![A-Za-z])", uni, s)
        s = re.sub(r"\\[,;:! ]", " ", s)
    s = re.sub(r"\s+", " ", s).strip()
    return s[:150]


def _sanitize_prose_math(text: str, max_len: int = 580) -> str:
    """Conservatively wrap unwrapped bare superscript/subscript/LaTeX fragments in `$...$`
    and guard against stray unmatched `$` in LLM prose fields without ever splitting `$...$`."""
    s = str(text or "").strip()
    if not s:
        return ""
    if len(s) > max_len:
        # Trim before math wrapping, avoiding cutting in the middle of an open `$...$`
        cut = s[:max_len]
        if len(re.findall(r"(?<!\\)\$", cut)) % 2 == 1:
            last_dollar = cut.rfind("$")
            if last_dollar > 0:
                cut = cut[:last_dollar]
        s = cut.rstrip()

    # Preserve already-delimited math spans and inline code spans untouched
    masks: list[str] = []

    def _mask(m: re.Match[str]) -> str:
        idx = len(masks)
        masks.append(m.group(0))
        return f"\uE010M{idx}\uE011"

    work = _PROSE_MATH_SPAN_RE.sub(_mask, s)

    # Wrap bare braced scripts like `e^{-jωt}`, `x^{2}`, `R_{L}` outside math spans
    if "^" in work or "_" in work:
        work = _BARE_SCRIPT_EXPR_RE.sub(lambda m: f"${m.group(1)}{m.group(2)}$", work)
        work = _PROSE_MATH_SPAN_RE.sub(_mask, work)

    # Wrap bare standalone LaTeX calls/commands outside math spans (e.g. `H(j\omega)`, `j\omega C`, `\mathbb{R}`)
    if "\\" in work:
        work = _BARE_LATEX_CALL_RE.sub(lambda m: f"${m.group(1)}$", work)
        work = _PROSE_MATH_SPAN_RE.sub(_mask, work)
        work = _BARE_LATEX_INLINE_RE.sub(lambda m: f"${m.group(1)}$", work)
        work = _PROSE_MATH_SPAN_RE.sub(_mask, work)

    # Strip any remaining stray unmatched `$` outside masked valid math spans
    if "$" in work:
        work = re.sub(r"(?<!\\)\$", "", work)

    if masks:
        work = re.sub(r"\uE010M(\d+)\uE011", lambda m: masks[int(m.group(1))], work)
    work = work.strip()
    if len(work) > max_len:
        cut = work[:max_len]
        if len(re.findall(r"(?<!\\)\$", cut)) % 2 == 1:
            last_dollar = cut.rfind("$")
            if last_dollar > 0:
                cut = cut[:last_dollar]
        work = cut.rstrip()
    return work


def _resolve_fast_reasoning_effort() -> str | None:
    """Pick the lowest supported non-thinking reasoning effort for the active LLM,
    preventing reasoning models (e.g. DeepSeek-V4.1-Flash) from burning 15s+ in private CoT."""
    try:
        from deeptutor.services.llm.config import get_llm_config
        from deeptutor.services.model_selection.reasoning import supported_reasoning_efforts

        cfg = get_llm_config()
        provider = str(
            getattr(cfg, "provider_name", None) or getattr(cfg, "binding", None) or ""
        ).strip().lower()
        model = str(getattr(cfg, "model", None) or "").strip()
        if not provider or not model:
            return None
        supported = supported_reasoning_efforts(provider, model)
        if not supported:
            return None
        for candidate in ("none", "minimal", "low"):
            if candidate in supported:
                return candidate
    except Exception:  # noqa: BLE001
        return None
    return None


def _merge_llm_payload(
    parsed: dict[str, Any],
    *,
    offline_title: str,
    offline_essence: str,
    offline_analogy: FormulaQuadrantAnalogy,
    offline_preconditions: str,
    base_symbols: list[FormulaSymbolItem],
    offline_steps: list[FormulaDerivationStep],
    gate: AnalogyGateDecision,
    locale: Literal["zh", "en"],
) -> tuple[str, FormulaQuadrants, list[FormulaSymbolItem], list[FormulaDerivationStep]]:
    title = _clean_plain_title(str(parsed.get("title") or "")) or offline_title
    essence = _sanitize_prose_math(str(parsed.get("essence") or ""), 580) or offline_essence
    precond = (
        _sanitize_prose_math(str(parsed.get("preconditions_and_counterexample") or ""), 780)
        or offline_preconditions
    )

    # Quadrant 2 — ALWAYS enforce the deterministic analogy gate mode!
    # Accept both flat (`quadrant2_content` / `quadrant2_boundary`) and legacy nested `quadrant2`.
    raw_q2 = parsed.get("quadrant2") if isinstance(parsed.get("quadrant2"), dict) else {}
    q2_content = (
        _sanitize_prose_math(str(parsed.get("quadrant2_content") or raw_q2.get("content") or ""), 780)
        or offline_analogy.content
    )
    q2_boundary = (
        _sanitize_prose_math(str(parsed.get("quadrant2_boundary") or raw_q2.get("breakdown_boundary") or ""), 380)
        or offline_analogy.breakdown_boundary
    )
    if gate.enabled and gate.primary_domain:
        analogy_q = FormulaQuadrantAnalogy(
            mode="analogy",
            domain_label=_resolve_domain_label(gate, locale),
            content=q2_content,
            breakdown_boundary=q2_boundary,
            analogy_gate_reason="",
        )
    else:
        analogy_q = FormulaQuadrantAnalogy(
            mode="geometric_intuition",
            domain_label="",
            content=q2_content,
            breakdown_boundary=q2_boundary,
            analogy_gate_reason=gate.silence_reason or "pure_math_or_disabled",
        )

    # Merge LLM symbol descriptions onto deterministic tokens (preserving exact match_spans!)
    llm_sym_by_token: dict[str, dict[str, Any]] = {}
    if isinstance(parsed.get("symbols"), list):
        for item in parsed["symbols"]:
            if not isinstance(item, dict):
                continue
            tok = str(item.get("token_latex") or "").strip()
            if tok:
                llm_sym_by_token[re.sub(r"\s+", " ", tok)] = item

    merged_symbols: list[FormulaSymbolItem] = []
    for base in base_symbols:
        key = re.sub(r"\s+", " ", base.token_latex)
        hit = llm_sym_by_token.get(key)
        if hit is not None:
            merged_symbols.append(
                base.model_copy(
                    update={
                        "display_name": _sanitize_prose_math(str(hit.get("display_name") or ""), 115) or base.display_name,
                        "intuition": _sanitize_prose_math(str(hit.get("intuition") or ""), 580) or base.intuition,
                        "dimension_or_scope": _sanitize_prose_math(str(hit.get("dimension_or_scope") or ""), 310)
                        or base.dimension_or_scope,
                        "common_misconception": _sanitize_prose_math(str(hit.get("common_misconception") or ""), 390)
                        or base.common_misconception,
                    }
                )
            )
        else:
            merged_symbols.append(base)

    # Merge derivation steps (ensure at least 1 key transform step for self-derive mask)
    merged_steps: list[FormulaDerivationStep] = []
    if isinstance(parsed.get("derivation_steps"), list):
        for idx, raw_step in enumerate(parsed["derivation_steps"][:8], start=1):
            if not isinstance(raw_step, dict):
                continue
            step_latex = normalize_formula_latex(str(raw_step.get("latex") or ""))
            step_title = _sanitize_prose_math(str(raw_step.get("title") or ""), 135)
            step_expl = _sanitize_prose_math(str(raw_step.get("explanation") or ""), 580)
            if not step_latex or not step_title:
                continue
            merged_steps.append(
                FormulaDerivationStep(
                    step_index=len(merged_steps) + 1,
                    title=step_title,
                    latex=step_latex[:580],
                    explanation=step_expl or step_title,
                    is_key_transform=bool(raw_step.get("is_key_transform", idx >= 2)),
                    hint=_sanitize_prose_math(str(raw_step.get("hint") or ""), 230),
                )
            )
    if not merged_steps:
        merged_steps = offline_steps
    elif len(merged_steps) >= 2 and not any(s.is_key_transform for s in merged_steps):
        merged_steps[1] = merged_steps[1].model_copy(update={"is_key_transform": True})

    quadrants = FormulaQuadrants(
        essence=essence,
        analogy_or_intuition=analogy_q,
        preconditions_and_counterexample=precond,
        cross_page_origins=[],
    )
    return title, quadrants, merged_symbols, merged_steps


async def _invoke_llm_enrichment(
    *,
    normalized_latex: str,
    context: str,
    symbols: list[FormulaSymbolItem],
    gate: AnalogyGateDecision,
    analogy_directive: str,
    locale: Literal["zh", "en"],
) -> tuple[dict[str, Any] | None, str]:
    """Call LLM once with tight timeout; never raise (returns ``(parsed_or_none, reason)``)."""
    from deeptutor.services.llm import complete

    system_prompt, user_prompt = _build_llm_prompts(
        normalized_latex=normalized_latex,
        context=context,
        symbols=symbols,
        gate=gate,
        analogy_directive=analogy_directive,
        locale=locale,
    )
    try:
        call_kwargs: dict[str, Any] = {
            "prompt": user_prompt,
            "system_prompt": system_prompt,
            "max_retries": 0,
            "temperature": 0.2,
            "max_tokens": _LLM_MAX_TOKENS,
            "response_format": {"type": "json_object"},
        }
        fast_effort = _resolve_fast_reasoning_effort()
        if fast_effort is not None:
            call_kwargs["reasoning_effort"] = fast_effort
        raw = await asyncio.wait_for(
            complete(**call_kwargs),
            timeout=_LLM_TIMEOUT_SECONDS,
        )
    except asyncio.TimeoutError:
        logger.warning("Formula anatomy LLM enrichment timed out after %.1fs", _LLM_TIMEOUT_SECONDS)
        return None, "llm_timeout_fallback"
    except Exception as exc:  # noqa: BLE001
        msg = str(exc).lower()
        reason = "rate_limited_fallback" if ("429" in msg or "rate limit" in msg or "ratelimit" in msg) else "llm_error_fallback"
        logger.warning("Formula anatomy LLM enrichment failed (%s): %s", reason, exc)
        return None, reason

    parsed = _extract_json_object(raw)
    if parsed is None:
        logger.warning(
            "Formula anatomy LLM JSON parse failed (len=%d, head=%r)",
            len(raw or ""),
            (raw or "")[:160],
        )
        return None, "llm_parse_fallback"
    return parsed, ""


async def analyze_formula_anatomy(
    req: FormulaAnatomyRequest,
    *,
    settings_dir: Path | None = None,
    reading_root: Path | None = None,
) -> FormulaAnatomyResponse:
    """Build or retrieve a SymPy-verified interactive Formula Anatomy Card."""
    t0 = time.perf_counter()
    normalized = normalize_formula_latex(req.latex)
    if not normalized:
        normalized = req.latex.strip()

    # 1. Read cognitive profile worldview & evaluate deterministic analogy gate
    profile = _load_profile_safe(settings_dir)
    effective_band = profile.cognitive_band or DEFAULT_COGNITIVE_BAND
    gate = resolve_analogy_gate(
        worldview=profile.learning_worldview,
        user_text=f"{normalized} {req.context}".strip(),
        effective_band=effective_band,
        material_kind=req.material_kind,
        explicit_pure_math=req.explicit_pure_math,
    )
    domain_signature = _domain_signature_for_gate(gate, effective_band, req.material_kind)
    llm_configured = _has_configured_llm()
    cache_key = (
        normalized,
        domain_signature,
        req.locale,
        req.material_id or "",
        int(req.current_page or 0),
        req.workspace_id or "",
        llm_configured,
    )

    # 2. Backend LRU cache check
    if not req.bypass_cache:
        with _CACHE_LOCK:
            cached = _RESPONSE_CACHE.get(cache_key)
            if cached is not None:
                stored_ts, stored_resp = cached
                if time.monotonic() - stored_ts <= _CACHE_TTL_SECONDS:
                    _RESPONSE_CACHE.move_to_end(cache_key)
                    elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 2)
                    return stored_resp.model_copy(
                        update={"cache_hit": True, "latency_ms": elapsed_ms}
                    )
                _RESPONSE_CACHE.pop(cache_key, None)

    # 3. Deterministic zero-LLM symbol tokenization
    base_symbols = extract_formula_tokens(normalized, locale=req.locale)

    # 4. Run isolated SymPy verification, 0-LLM cross-page origin scan, AND (when configured)
    #    bounded LLM semantic enrichment CONCURRENTLY so subprocess startup never adds serial latency.
    sympy_task = asyncio.to_thread(verify_formula_with_sympy, normalized, locale=req.locale)
    origins_task = asyncio.to_thread(
        locate_formula_origins_in_material,
        req.material_id,
        base_symbols,
        current_page=req.current_page,
        reading_root=reading_root,
    )

    llm_parsed: dict[str, Any] | None = None
    fail_reason = ""
    if llm_configured:
        analogy_directive = (
            build_analogy_bridge_directive(gate=gate, language=req.locale)
            if gate.enabled
            else ""
        )
        llm_task = _invoke_llm_enrichment(
            normalized_latex=normalized,
            context=req.context,
            symbols=base_symbols,
            gate=gate,
            analogy_directive=analogy_directive,
            locale=req.locale,
        )
        (verification, offline_steps), cross_page_origins, (llm_parsed, fail_reason) = await asyncio.gather(
            sympy_task,
            origins_task,
            llm_task,
        )
    else:
        (verification, offline_steps), cross_page_origins = await asyncio.gather(
            sympy_task,
            origins_task,
        )

    offline_title, offline_essence, offline_geom, offline_precond = _classify_formula_offline_semantics(
        normalized,
        verification,
        base_symbols,
        req.locale,
    )
    offline_analogy = _build_offline_analogy_quadrant(
        gate=gate,
        normalized_latex=normalized,
        geometric_intuition=offline_geom,
        locale=req.locale,
    )

    source_mode: Literal["llm_enriched", "sympy_offline"] = "sympy_offline"
    degraded_reason = ""
    final_title = offline_title
    final_symbols = base_symbols
    final_steps = offline_steps
    final_quadrants = FormulaQuadrants(
        essence=offline_essence,
        analogy_or_intuition=offline_analogy,
        preconditions_and_counterexample=offline_precond,
        cross_page_origins=cross_page_origins,
    )

    # 5. Merge optional real-LLM semantic enrichment (graceful degradation on no key / 429 / error)
    if not llm_configured:
        degraded_reason = "no_llm_configured"
    elif llm_parsed is not None:
        merged_title, merged_q, merged_syms, merged_steps = _merge_llm_payload(
            llm_parsed,
            offline_title=offline_title,
            offline_essence=offline_essence,
            offline_analogy=offline_analogy,
            offline_preconditions=offline_precond,
            base_symbols=base_symbols,
            offline_steps=offline_steps,
            gate=gate,
            locale=req.locale,
        )
        source_mode = "llm_enriched"
        final_title = merged_title
        final_symbols = merged_syms
        final_steps = merged_steps
        final_quadrants = merged_q.model_copy(
            update={"cross_page_origins": cross_page_origins}
        )
    else:
        degraded_reason = fail_reason or "llm_error_fallback"

    elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 2)
    response = FormulaAnatomyResponse(
        normalized_latex=normalized,
        domain_signature=domain_signature,
        locale=req.locale,
        title=final_title,
        source_mode=source_mode,
        cache_hit=False,
        sympy_verified=verification.sympy_verified,
        verification=verification,
        symbols=final_symbols,
        quadrants=final_quadrants,
        derivation_steps=final_steps,
        latency_ms=elapsed_ms,
        degraded_reason=degraded_reason,
    )

    # Never poison the LRU cache with transient 429/timeout/parse failures
    if degraded_reason not in _TRANSIENT_DEGRADED_REASONS:
        with _CACHE_LOCK:
            _RESPONSE_CACHE[cache_key] = (time.monotonic(), response)
            _RESPONSE_CACHE.move_to_end(cache_key)
            while len(_RESPONSE_CACHE) > _CACHE_MAX_ENTRIES:
                _RESPONSE_CACHE.popitem(last=False)

    return response


__all__ = [
    "analyze_formula_anatomy",
    "clear_formula_anatomy_cache",
]
