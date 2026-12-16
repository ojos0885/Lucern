"""Exam Playbook synthesis: chapter score weights, NL plan adjustment,
'See X -> Do Y' recognition tables, 4-step SOPs, and Step-0 3-second triage drills.

All outputs are strictly derived from the course's attached exam papers and
syllabus, with zero external model dependency and zero internal KC ID leakage.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
import re
import time
import unicodedata

from .attempt_models import AttemptSource
from .models import StudyLanguage, StudyLesson, StudyOutline
from .paper_models import PaperCount, PaperEdition, PaperItem, PaperOrigin
from .playbook_models import (
    AdjustedChapterPlan,
    ChapterScoreWeight,
    ExamDiagnosticReport,
    ExamPlaybook,
    MotherQuestionSummary,
    PlanAdjustmentInput,
    PlanAdjustmentState,
    PlaybookAnchor,
    PlaybookChapter,
    RecognitionDrillItem,
    RecognitionDrillOption,
    RecognitionDrillReceipt,
    RecognitionRule,
    RecognitionStats,
    SopStep,
    SopTemplate,
    SopWorkedExample,
    SubmitRecognitionDrill,
)
from .question_task import normalized
from .store import StudyError, digest

# Strip internal KC IDs, storage item IDs, or developer tokens from any learner-visible text.
_INTERNAL_ID_RE = re.compile(
    r"(?<![A-Za-z0-9_])(?:(?:diag|ldr)\.)?"
    r"(?:j_math|h_math|u_calc|u_linalg|u_prob|j_phys|h_phys|j_chem|h_chem|h_bio)"
    r"(?:\.[a-z0-9_]+)+|"
    r"(?<![A-Za-z0-9_])(?:item|kc|node|lesson|plan|note)_[a-f0-9]{6,}(?![A-Za-z0-9_])",
    re.I,
)

_CHAPTER_LABEL_RE = re.compile(
    r"(?:第\s*([一二三四五六七八九十\d]{1,3})\s*[章课讲节单元]+|(?:chapter|lesson|lecture|unit|module)\s*(\d{1,3}))",
    re.I,
)
_CHAPTER_EXPR_RE = re.compile(
    r"第\s*[一二三四五六七八九十\d]{1,3}"
    r"(?:\s*(?:[-~～到至]|、|,|，|和|与|及)\s*(?:第\s*)?[一二三四五六七八九十\d]{1,3})*\s*[章课讲单元]|"
    r"\b(?:chapters?|lessons?|lectures?|units?|modules?)\s+\d{1,3}"
    r"(?:\s*(?:-|to|,|and|&)\s*(?:(?:chapters?|lessons?|lectures?|units?|modules?)\s+)?\d{1,3})*\b",
    re.I,
)
_BLIND_PREFIX_RE = re.compile(
    r"^(?:\s*(?:(?:question|problem|exercise|assignment|task|lab|q)\s*\.?\s*\d{1,3}(?:\s*[.．、)）:：]|\b)|第\s*[一二三四五六七八九十百\d]+\s*题|(?:作业|练习|习题)\s*[一二三四五六七八九十百\d]+|\d{1,3}\s*[.．、)）:：])\s*)*",
    re.I,
)
_BLIND_MARKS_RE = re.compile(
    r"[\[(（【]\s*(?:本题(?:共)?|共)?\s*\d{1,3}(?:\.\d+)?\s*(?:分|pts?\.?|points?|marks?)\s*[\])）】]",
    re.I,
)
_BLIND_CHAPTER_HEAD_RE = re.compile(
    r"^(?:第\s*[一二三四五六七八九十\d]{1,3}\s*[章课讲单元]|(?:chapter|lesson|lecture|unit|module)\s*\d{1,3})"
    r"(?:\s*[·:：\-—]?\s*(?:(?!(?:已知|求|设|证明|判断|试|正态|甲|现|某|(?:given|find|compute|prove|determine|let|suppose|consider)\b))[^\n,，。；;(\[（【]){0,24})?",
    re.I,
)


def sanitize_display_text(text: str, *, max_len: int = 240) -> str:
    """Clean prompt/title text for UI display while keeping balanced LaTeX math."""
    cleaned = _INTERNAL_ID_RE.sub("", text or "")
    cleaned = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f\ufffd]", "", cleaned)
    cleaned = " ".join(cleaned.split()).strip()
    if len(cleaned) <= max_len:
        return cleaned
    # Avoid cutting inside a $...$ inline math span.
    cut = cleaned[: max_len - 1]
    if cut.count("$") % 2 == 1:
        last_dollar = cut.rfind("$")
        if last_dollar > max_len // 3:
            cut = cut[:last_dollar]
    return cut.rstrip(" ,;，；") + "…"


def _parse_cn_or_arabic_int(raw: str) -> int | None:
    raw = unicodedata.normalize("NFKC", raw).strip()
    if re.fullmatch(r"[1-9]\d{0,2}", raw):
        return int(raw)
    if raw == "两":
        return 2
    digits = "一二三四五六七八九"
    if len(raw) == 1 and raw in digits:
        return digits.index(raw) + 1
    m = re.fullmatch(r"([一二三四五六七八九])?十([一二三四五六七八九])?", raw)
    if m:
        tens = (digits.index(m.group(1)) + 1) if m.group(1) else 1
        ones = (digits.index(m.group(2)) + 1) if m.group(2) else 0
        return tens * 10 + ones
    return None


def extract_chapter_numbers(text: str) -> list[int]:
    """Extract explicit chapter numbers and ranges such as '第1、2章', '第1-3章', 'Chapter 3'."""
    norm = unicodedata.normalize("NFKC", text or "")
    found: list[int] = []

    def _add_range(start: int | None, end: int | None) -> None:
        if start and end and start <= end <= start + 30:
            for num in range(start, end + 1):
                if num not in found:
                    found.append(num)

    # Ranges like "第1-3章", "第 1~3 课", "第1到3讲", "Chapters 1-3", "Lessons 2 to 4"
    for m in re.finditer(
        r"第\s*([一二三四五六七八九十\d]{1,3})\s*[-~～到至]\s*(?:第\s*)?([一二三四五六七八九十\d]{1,3})\s*[章课讲单元]",
        norm,
    ):
        _add_range(_parse_cn_or_arabic_int(m.group(1)), _parse_cn_or_arabic_int(m.group(2)))
    for m in re.finditer(
        r"\b(?:chapters?|lessons?|lectures?|units?|modules?)\s+(\d{1,3})\s*(?:-|to)\s*(?:(?:chapters?|lessons?|lectures?|units?|modules?)\s+)?(\d{1,3})\b",
        norm,
        re.I,
    ):
        _add_range(_parse_cn_or_arabic_int(m.group(1)), _parse_cn_or_arabic_int(m.group(2)))

    # Multi-chapter list like "第1、2章" or "第1和第2课" or "Lesson 3 and Lesson 4"
    for m in re.finditer(
        r"第\s*([一二三四五六七八九十\d]{1,3}(?:\s*[、,，和与及]\s*(?:第\s*)?[一二三四五六七八九十\d]{1,3})*)\s*[章课讲单元]",
        norm,
    ):
        for token in re.split(r"[、,，和与及\s第]+", m.group(1)):
            n = _parse_cn_or_arabic_int(token)
            if n and n not in found:
                found.append(n)
    for m in re.finditer(
        r"\b(?:chapters?|lessons?|lectures?|units?|modules?)\s+(\d{1,3}(?:\s*(?:,|and|&|和|与|、)\s*(?:(?:chapters?|lessons?|lectures?|units?|modules?)\s+)?\d{1,3})*)\b",
        norm,
        re.I,
    ):
        for token in re.findall(r"\d{1,3}", m.group(1)):
            n = _parse_cn_or_arabic_int(token)
            if n and n not in found:
                found.append(n)
    return found


@dataclass(frozen=True)
class _PatternSpec:
    key: str
    subject_family: str
    keywords: tuple[str, ...]
    chapter_zh: str
    chapter_en: str
    name_zh: str
    name_en: str
    see_zh: str
    see_en: str
    do_zh: str
    do_en: str
    pitfall_zh: str
    pitfall_en: str
    principle_zh: str
    principle_en: str
    steps_zh: tuple[tuple[str, str, str, str], ...]
    steps_en: tuple[tuple[str, str, str, str], ...]


_PATTERN_SPECS: tuple[_PatternSpec, ...] = (
    # ---- Signals & Systems ----
    _PatternSpec(
        key="z",
        subject_family="signals",
        keywords=("z变换", "z-transform", "z transform", "差分方程", "difference equation", "h(z)", "x(z)", "y[n]"),
        chapter_zh="Z 变换与离散 LTI 系统",
        chapter_en="Z-Transform & Discrete LTI Systems",
        name_zh="Z 变换与离散差分方程分析",
        name_en="Z-Transform & Discrete Difference Equations",
        see_zh="题干出现序列 $x[n]$、「Z 变换」「$H(z)$」「差分方程 $y[n]-ay[n-1]=x[n]$」或单位圆稳定性",
        see_en="Stem mentions sequence $x[n]$, Z-transform, $H(z)$, difference equation, or unit-circle stability",
        do_zh="对差分方程取 Z 变换化出 $H(z)$，先做 $H(z)/z$ 部分分式展开，再依据 ROC 与单位圆 $|z|=1$ 关系写回 $h[n]$",
        do_en="Transform the difference equation to $H(z)$, run partial fractions on $H(z)/z$, and invert using the ROC relative to $|z|=1$",
        pitfall_zh="一定要对 $X(z)/z$ 展开而非直接对 $X(z)$ 展开！因果离散系统稳定要求全部极点满足 $|p_k|<1$",
        pitfall_en="Expand $X(z)/z$ (not $X(z)$) before multiplying back by $z$; causal stability requires every pole inside $|z|<1$",
        principle_zh="Z 变换将离散移位化为 $z^{-1}$ 乘法，ROC 与单位圆 $|z|=1$ 的包含关系直接判定序列因果性与 BIBO 稳定性。",
        principle_en="The Z-transform turns unit delays into $z^{-1}$ factors; pole locations relative to the unit circle $|z|=1$ govern causality and stability.",
        steps_zh=(
            ("写 $z$ 域代数方程求 $H(z)$", "把 $y[n-k]$ 换成 $z^{-k}Y(z)$（单边含初值），整理出 $H(z)=Y(z)/X(z)$", "$y[n-1]\\leftrightarrow z^{-1}Y(z)+y[-1]$", "注意分子分母同乘 $z^N$ 化成正幂次"),
            ("求全部极点并定 ROC", "分解分母求极点 $p_k$，由因果性（圆外）或稳定性（含单位圆）确定 ROC", "$|z|>\\max|p_k|\\ (\\text{因果})$", "稳定当且仅当 ROC 包含 $|z|=1$"),
            ("对 $X(z)/z$ 做部分分式展开", "用留数法拆成 $\\frac{A_k}{z-p_k}$，再乘回 $z$ 得标准形式 $\\frac{A_k z}{z-p_k}$", "$\\frac{X(z)}{z}=\\sum\\frac{A_k}{z-p_k}$", "切忌漏乘回 $z$"),
            ("按 ROC 方向查表反变换", "极点在 ROC 内侧取右边序列 $p^n u[n]$，在 ROC 外侧取左边序列 $-p^n u[-n-1]$", "$\\mathcal{Z}^{-1}\\{\\frac{z}{z-a}\\}=a^n u[n]\\ (|z|>|a|)$", "代 $n=0,1$ 回原差分方程验算"),
        ),
        steps_en=(
            ("Transform to $H(z)$", "Replace shifts $y[n-k]$ with $z^{-k}Y(z)$ and solve $H(z)$", "$y[n-1]\\leftrightarrow z^{-1}Y(z)+y[-1]$", "Convert to positive powers of $z$"),
            ("Locate Poles & ROC", "Factor denominator poles and fix ROC by causality/stability", "$|z|>\\max|p_k|$", "BIBO stable iff $|z|=1$ lies inside ROC"),
            ("Expand $X(z)/z$", "Decompose $X(z)/z$ into partial fractions, then multiply back by $z$", "$\\frac{X(z)}{z}=\\sum\\frac{A_k}{z-p_k}$", "Do not forget to multiply back by $z$"),
            ("Invert by ROC Side", "Map inside-ROC poles to right-sided $a^nu[n]$ and outside to $-a^nu[-n-1]$", "$\\mathcal{Z}^{-1}\\{\\frac{z}{z-a}\\}=a^nu[n]$", "Verify $n=0,1$ in the original recurrence"),
        ),
    ),
    _PatternSpec(
        key="laplace",
        subject_family="signals",
        keywords=(
            "拉普拉斯",
            "laplace",
            "s域",
            "h(s)",
            "x(s)",
            "传递函数",
            "transfer function",
            "零极点",
            "poles",
            "zeros",
        ),
        chapter_zh="拉普拉斯变换与系统函数",
        chapter_en="Laplace Transform & System Function",
        name_zh="拉普拉斯变换与系统函数 $H(s)$",
        name_en="Laplace Transform & System Function $H(s)$",
        see_zh="题干出现「拉普拉斯变换」「$H(s)$」「零极点」「收敛域 ROC」或含初值微分方程",
        see_en="Stem mentions Laplace transform, $H(s)$, poles/zeros, ROC, or an ODE with initial conditions",
        do_zh="两边取拉普拉斯变换（单边含初值 $sY(s)-y(0^-)$），化成有理分式后拆部分分式并标出 ROC",
        do_en="Take the Laplace transform ($sY(s)-y(0^-)$ for unilateral), factor $H(s)$, run partial fractions, and mark the ROC",
        pitfall_zh="切勿漏写收敛域 ROC！同一 $X(s)$ 对应因果/反因果不同 ROC；单边变换初值取 $0^-$ 而非 $0^+$",
        pitfall_en="Never omit the ROC! The same $X(s)$ maps to different time signals by ROC; unilateral initial values use $0^-$",
        principle_zh="拉普拉斯变换将时域微积分与卷积化为复频域代数乘除，系统因果与稳定性完全由极点位置与 ROC 决定。",
        principle_en="The Laplace transform turns time-domain differentiation and convolution into $s$-domain algebra; causality and stability follow directly from poles and ROC.",
        steps_zh=(
            ("判断单双边与列变换式", "先看是否含 $0^-$ 初始条件，确定单边或双边拉普拉斯变换并写出 $s$ 域代数方程", "$\\mathcal{L}\\{y'(t)\\}=sY(s)-y(0^-)$", "核对每阶导数的初值项符号"),
            ("求解 $H(s)$ 与全部极点", "化简分式求出 $H(s)=Y(s)/X(s)$，因式分解分母得到全部极点 $p_k$", "$H(s)=\\frac{N(s)}{D(s)}=\\frac{B(s)}{\\prod (s-p_k)}$", "确认分子分母无公因子对消遗漏"),
            ("确定收敛域与稳定性", "结合因果性/稳定性条件标出 ROC，检查虚轴 $\\operatorname{Re}(s)=0$ 是否落在 ROC 内", "$\\operatorname{Re}(s)>\\max\\operatorname{Re}(p_k)$", "因果且稳定要求全部极点位于左半平面"),
            ("部分分式展开反变换", "用留数法或待定系数拆成一阶/共轭项，查常用变换对写回时域并附 $u(t)$", "$\\mathcal{L}^{-1}\\{\\frac{A}{s-p}\\}=Ae^{pt}u(t)$", "检查重极点项是否带 $t^k/k!$ 因子"),
        ),
        steps_en=(
            ("Select Transform & Algebraize", "Check for $0^-$ initial conditions, apply unilateral/bilateral Laplace transform", "$\\mathcal{L}\\{y'(t)\\}=sY(s)-y(0^-)$", "Verify signs on all initial-condition terms"),
            ("Find $H(s)$ & Poles", "Solve for $H(s)=Y(s)/X(s)$ and factor the denominator into poles $p_k$", "$H(s)=\\frac{N(s)}{\\prod(s-p_k)}$", "Check for pole-zero cancellations"),
            ("Fix ROC & Stability", "Combine causality/stability to write the ROC and check if the $j\\omega$-axis lies inside", "$\\operatorname{Re}(s)>\\max\\operatorname{Re}(p_k)$", "Causal & BIBO stable requires all poles in the LHP"),
            ("Partial Fractions & Invert", "Expand into simple/repeated terms via residues and invert with $u(t)$ or $u(-t)$", "$\\mathcal{L}^{-1}\\{\\frac{A}{s-p}\\}=Ae^{pt}u(t)$", "Verify repeated-pole $t^k/k!$ factors"),
        ),
    ),
    _PatternSpec(
        key="fourier_series",
        subject_family="signals",
        keywords=("傅里叶级数", "fourier series", "周期信号展开", "指数级数", "三角级数", "谐波", "a_k", "c_n"),
        chapter_zh="傅里叶级数与周期频谱",
        chapter_en="Fourier Series & Periodic Spectra",
        name_zh="周期信号傅里叶级数展开",
        name_en="Fourier Series Expansion",
        see_zh="题干给出周期信号 $x(t)=x(t+T)$，要求求傅里叶级数系数 $a_k$ / $c_n$、谐波分量或直流分量",
        see_en="Stem gives a periodic signal $x(t)=x(t+T)$ asking for Fourier coefficients $a_k$, harmonics, or DC term",
        do_zh="先算基波周期 $T_0$ 与角频率 $\\omega_0=2\\pi/T_0$，利用奇偶对称性或欧拉公式直接读出系数，避免硬积分",
        do_en="Find fundamental period $T_0$ and $\\omega_0=2\\pi/T_0$, then exploit symmetry or Euler's formula before integrating",
        pitfall_zh="务必单独验算 $k=0$ 直流项，避免分母出现 $0/0$ 奇点；注意积分区间只需任取一个完整周期 $T_0$",
        pitfall_en="Always compute the $k=0$ DC term separately to avoid $0/0$; any single full period of length $T_0$ works",
        principle_zh="任何满足狄利克雷条件的周期信号都可分解为基频整数倍谐波的线性叠加，时域对称性直接决定频谱奇偶与实虚。",
        principle_en="Any Dirichlet-regular periodic signal decomposes into harmonic multiples of $\\omega_0$, with symmetry controlling real/imaginary coefficients.",
        steps_zh=(
            ("锁定基波周期与基频", "从波形或表达式确定最小正周期 $T_0$ 及基波角频率 $\\omega_0$", "$\\omega_0=\\frac{2\\pi}{T_0}$", "多频叠加时取各分周期的最小公倍数"),
            ("用欧拉公式或对称性化简", "三角波/余弦和优先用欧拉公式直读 $a_k$；方波/脉冲检查奇偶对称消去零项", "$\\cos(\\omega_0 t)=\\frac{e^{j\\omega_0 t}+e^{-j\\omega_0 t}}{2}$", "偶实信号系数实偶，奇实信号系数虚奇"),
            ("分情况求 $a_0$ 与 $a_k$", "先求直流分量 $a_0$，再对 $k\\neq 0$ 在最简周期区间积分或应用微分性质", "$a_k=\\frac{1}{T_0}\\int_{T_0} x(t)e^{-jk\\omega_0 t}\\,dt$", "单独校验 $k=0$ 防止除以零"),
            ("回代频谱或算功率", "按题目要求画出离散幅度/相位谱，或用帕塞瓦尔定理计算平均功率", "$P=\\sum_{k=-\\infty}^{\\infty}|a_k|^2$", "检查系数下标与对应频率 $k\\omega_0$ 匹配"),
        ),
        steps_en=(
            ("Find $T_0$ and $\\omega_0$", "Determine the fundamental period $T_0$ and $\\omega_0=2\\pi/T_0$", "$\\omega_0=\\frac{2\\pi}{T_0}$", "Use LCM for sums of periodic components"),
            ("Exploit Euler & Symmetry", "Read $a_k$ directly from Euler's identity for sinusoids, or apply even/odd symmetry", "$\\cos(\\omega_0 t)=\\frac{e^{j\\omega_0 t}+e^{-j\\omega_0 t}}{2}$", "Real even gives real even $a_k$; real odd gives imaginary odd"),
            ("Compute $a_0$ and $a_k$", "Compute DC term $a_0$ separately, then integrate or differentiate over one clean period", "$a_k=\\frac{1}{T_0}\\int_{T_0}x(t)e^{-jk\\omega_0 t}dt$", "Guard $k=0$ against $0/0$"),
            ("Assemble Spectrum / Power", "Plot discrete magnitude/phase or apply Parseval's relation for average power", "$P=\\sum |a_k|^2$", "Match index $k$ to harmonic frequency $k\\omega_0$"),
        ),
    ),
    _PatternSpec(
        key="fourier",
        subject_family="signals",
        keywords=("傅里叶", "fourier", "频谱", "spectrum", "频域", "bandwidth", "逆变换", "inverse fourier", "sinc"),
        chapter_zh="傅里叶变换与频域分析",
        chapter_en="Fourier Transform & Spectral Analysis",
        name_zh="连续/离散傅里叶变换与频谱分析",
        name_en="Fourier Transform & Spectral Analysis",
        see_zh="题干出现「傅里叶变换」「频谱 $X(j\\omega)$」「$\\operatorname{sinc}$」「调制」「带宽」或频域乘积",
        see_en="Stem mentions Fourier transform, spectrum $X(j\\omega)$, $\\operatorname{sinc}$, modulation, or bandwidth",
        do_zh="先认基本变换对（门函数↔$\\operatorname{sinc}$、冲激↔常数、指数衰减），再用时移/频移/尺度/对偶性质拼出结果",
        do_en="Match standard transform pairs (rect↔$\\operatorname{sinc}$, impulse↔const) and apply shift, scaling, or duality properties",
        pitfall_zh="别忘反变换系数 $\\frac{1}{2\\pi}$！尺度变换 $x(at)$ 对应 $\\frac{1}{|a|}X(\\frac{j\\omega}{a})$，绝对值号和分母极易漏写",
        pitfall_en="Do not drop the $\\frac{1}{2\\pi}$ inverse factor, and keep $\\frac{1}{|a|}$ in time-scaling $x(at)\\leftrightarrow\\frac{1}{|a|}X(j\\omega/a)$",
        principle_zh="傅里叶变换把时域卷积映射为频域相乘，利用对偶性与时频移位性质可将复杂波形拆成已知基本变换对。",
        principle_en="Fourier analysis converts convolution into spectral multiplication; standard pairs plus shift/duality eliminate brute-force integration.",
        steps_zh=(
            ("拆分基本变换对", "将目标信号拆成矩形窗、冲激、单边指数或三角函数等已知基本对的组合", "$e^{-at}u(t)\\leftrightarrow\\frac{1}{a+j\\omega}\\ (a>0)$", "确认指数衰减系数 $a>0$ 保证绝对可积"),
            ("套用时移/频移/对偶性质", "按「先基本对、后尺度、再移位或调制」顺序写出变换结果", "$x(t-t_0)\\leftrightarrow e^{-j\\omega t_0}X(j\\omega)$", "尺度变换必须带 $\\frac{1}{|a|}$"),
            ("频域乘积或帕塞瓦尔转化", "遇系统响应直接算 $Y(j\\omega)=H(j\\omega)X(j\\omega)$；求能量优先走帕塞瓦尔公式", "$E=\\frac{1}{2\\pi}\\int_{-\\infty}^{\\infty}|X(j\\omega)|^2\\,d\\omega$", "核对 $\\omega$ 与 $f$ 两种记法的 $2\\pi$ 系数"),
            ("化简幅度/相位或反变换", "整理成实虚部或模幅角形式，利用对偶性快速写回时域结果", "$\\mathcal{F}^{-1}\\{X(j\\omega)\\}=\\frac{1}{2\\pi}\\int X(j\\omega)e^{j\\omega t}d\\omega$", "代 $\\omega=0$ 验算面积 $\\int x(t)dt=X(0)$"),
        ),
        steps_en=(
            ("Match Basic Pairs", "Decompose into rect, impulse, decaying exponential, or sinusoid pairs", "$e^{-at}u(t)\\leftrightarrow\\frac{1}{a+j\\omega}\\ (a>0)$", "Check $a>0$ for convergence"),
            ("Apply Shift/Scale/Duality", "Apply scaling, shift, modulation, or duality in clean order", "$x(t-t_0)\\leftrightarrow e^{-j\\omega t_0}X(j\\omega)$", "Keep $\\frac{1}{|a|}$ in scaling"),
            ("Multiply in Frequency", "Compute $Y(j\\omega)=H(j\\omega)X(j\\omega)$ or Parseval energy", "$E=\\frac{1}{2\\pi}\\int|X(j\\omega)|^2d\\omega$", "Verify $\\omega$ vs $f$ $2\\pi$ conventions"),
            ("Invert & Sanity Check", "Simplify magnitude/phase and check $\\omega=0$ against $\\int x(t)dt$", "$X(0)=\\int_{-\\infty}^{\\infty}x(t)dt$", "Cross-check symmetry of real/imag parts"),
        ),
    ),
    _PatternSpec(
        key="convolution",
        subject_family="signals",
        keywords=("卷积", "convolution", "单位冲激响应", "冲激响应", "impulse response", "y(t)=x(t)*h(t)"),
        chapter_zh="LTI 系统与卷积计算",
        chapter_en="LTI Systems & Convolution",
        name_zh="LTI 系统卷积积分 / 卷积和",
        name_en="LTI Convolution Integral / Sum",
        see_zh="题干给定输入 $x(t)$ 与冲激响应 $h(t)$，出现「卷积」「$x(t)*h(t)$」「求零状态响应」",
        see_en="Stem gives input $x(t)$ and impulse response $h(t)$, asking for convolution $x*h$ or zero-state response",
        do_zh="先用冲激筛选/微积分性质消元；分段函数画「翻转—平移—分段定上下限」三步草图确定交叠区间",
        do_en="Apply impulse sifting first; for piecewise signals, flip, shift, and mark exact overlap limits before integrating",
        pitfall_zh="最常见丢分点是积分上下限写错！务必按交叠边界对 $t$ 分类讨论并检验端点连续性",
        pitfall_en="Wrong integration limits cause most errors—split $t$ by overlap boundaries and verify continuity at seams",
        principle_zh="LTI 系统的零状态响应等于输入与单位冲激响应的卷积，交叠区间的起止点由两函数支撑集共同截断决定。",
        principle_en="An LTI system's zero-state output is $x*h$, with integration bounds determined strictly by the overlap of the two supports.",
        steps_zh=(
            ("先看能否用冲激性质秒解", "含 $\\delta(t-t_0)$ 直接平移；优先固定较复杂信号、翻转平移较简单信号", "$x(t)*\\delta(t-t_0)=x(t-t_0)$", "利用交换律选好被翻转的函数"),
            ("标出支撑集并划分 $t$ 区间", "写出 $x(\\tau)$ 与 $h(t-\\tau)$ 的非零区间，由端点相遇解出全部 $t$ 分段点", "$a\\le\\tau\\le b\\ \\text{且}\\ c\\le t-\\tau\\le d$", "确认无重叠段直接记为 $0$"),
            ("逐段积分或逐项求和", "对每个非零 $t$ 区间代入准确上下限积分（离散则做表格法/多项式乘法）", "$y(t)=\\int_{\\tau_{\\min}}^{\\tau_{\\max}} x(\\tau)h(t-\\tau)\\,d\\tau$", "被积变量是 $\\tau$，把 $t$ 当常数"),
            ("端点连续性与面积验算", "检查各段交界处是否连续，并用面积定理 $\\int y=\\int x\\cdot\\int h$ 秒查算错", "$\\int y(t)dt=\\left(\\int x(t)dt\\right)\\left(\\int h(t)dt\\right)$", "补写全定义域分段表达式"),
        ),
        steps_en=(
            ("Use Impulse & Commutativity", "Apply $\\delta$-sifting first; flip the simpler signal", "$x(t)*\\delta(t-t_0)=x(t-t_0)$", "Pick the simpler signal to reverse"),
            ("Partition $t$ by Support Overlap", "Find where the support edges of $x(\\tau)$ and $h(t-\\tau)$ cross", "$a\\le\\tau\\le b,\\ c\\le t-\\tau\\le d$", "Mark zero-overlap regions explicitly"),
            ("Integrate / Sum Each Region", "Evaluate each overlap interval with exact $\\tau$ limits", "$y(t)=\\int_{\\tau_{\\min}}^{\\tau_{\\max}}x(\\tau)h(t-\\tau)d\\tau$", "Treat $t$ as constant while integrating $\\tau$"),
            ("Check Seam Continuity & Area", "Verify continuity at boundary $t$ values and check the area product", "$\\int y=(\\int x)(\\int h)$", "State the complete piecewise formula"),
        ),
    ),
    _PatternSpec(
        key="sampling",
        subject_family="signals",
        keywords=("采样", "sampling", "aliasing", "混叠", "奈奎斯特", "nyquist", "重建", "reconstruction", "滤波", "filter", "频率响应", "frequency response"),
        chapter_zh="采样定理与频域滤波",
        chapter_en="Sampling Theorem & Filtering",
        name_zh="采样定理、混叠判断与滤波重建",
        name_en="Sampling, Aliasing & Filter Reconstruction",
        see_zh="题干出现「采样频率 $\\omega_s$」「奈奎斯特率」「混叠」「低通滤波器」「重建信号」",
        see_en="Stem mentions sampling rate $\\omega_s$, Nyquist rate, aliasing, low-pass filter, or signal reconstruction",
        do_zh="先读原信号最高频率 $\\omega_m$，立即比较 $\\omega_s$ 与 $2\\omega_m$；把原频谱按 $\\pm k\\omega_s$ 周期延拓再乘滤波器增益",
        do_en="Identify maximum frequency $\\omega_m$, compare $\\omega_s$ with $2\\omega_m$, replicate the spectrum every $k\\omega_s$, and apply the filter",
        pitfall_zh="注意审题给的是角频率 $\\omega$（rad/s）还是频率 $f$（Hz），以及理想低通增益是否含采样周期 $T$！",
        pitfall_en="Distinguish $\\omega$ (rad/s) from $f$ (Hz) and check whether the reconstruction LPF gain includes $T$",
        principle_zh="时域冲激串采样等价于频域以 $\\omega_s$ 为周期搬移并乘 $\\frac{1}{T}$，无混叠的充要条件是 $\\omega_s > 2\\omega_m$。",
        principle_en="Impulse-train sampling replicates $X(j\\omega)$ every $\\omega_s$ scaled by $1/T$; alias-free recovery holds iff $\\omega_s > 2\\omega_m$.",
        steps_zh=(
            ("提取信号最高频率 $\\omega_m$", "展开三角乘积/调制项求出全部频率分量，确定最高角频率 $\\omega_m$", "$\\omega_{\\text{Nyquist}}=2\\omega_m$", "遇信号相乘时带宽为两者最高频之和"),
            ("判别是否发生混叠", "对比给定采样率 $\\omega_s$ 与 $2\\omega_m$，标出搬移后的镜像频率 $\\omega_s-\\omega_0$", "$\\omega_s > 2\\omega_m \\Rightarrow \\text{无混叠}$", "若 $\\omega_s<2\\omega_m$ 需标出落入通带的混叠分量"),
            ("画延拓频谱并过滤波器", "写出 $X_p(j\\omega)=\\frac{1}{T}\\sum X(j(\\omega-k\\omega_s))$ 并与滤波器截止频率 $\\omega_c$ 截断", "$\\omega_m < \\omega_c < \\omega_s - \\omega_m$", "核对增益 $T$ 是否抵消 $\\frac{1}{T}$"),
            ("写回重建时域表达式", "对通带内留存分量做逆变换，写出重建后的时域信号或无失真条件", "$x_r(t)=\\sum x(nT)\\operatorname{sinc}\\!\\left(\\frac{t-nT}{T}\\right)$", "检验单位与截止边界不等号"),
        ),
        steps_en=(
            ("Find Max Frequency $\\omega_m$", "Expand products/modulations to find the highest frequency $\\omega_m$", "$\\omega_{\\text{Nyquist}}=2\\omega_m$", "Product of two signals adds their bandwidths"),
            ("Test Aliasing Condition", "Compare $\\omega_s$ against $2\\omega_m$ and list folded images $\\omega_s-\\omega_0$", "$\\omega_s > 2\\omega_m$", "Track aliased tones inside the passband"),
            ("Replicate & Filter Spectrum", "Form $\\frac{1}{T}\\sum X(j(\\omega-k\\omega_s))$ and clip at filter cutoff $\\omega_c$", "$\\omega_m < \\omega_c < \\omega_s-\\omega_m$", "Check LPF gain $T$ cancels $1/T$"),
            ("Write Reconstructed Output", "Invert surviving passband lines back to time domain", "$x_r(t)=\\sum x(nT)\\operatorname{sinc}((t-nT)/T)$", "Verify Hz vs rad/s units"),
        ),
    ),
    _PatternSpec(
        key="signals_basic",
        subject_family="signals",
        keywords=(
            "翻转",
            "平移",
            "反推",
            "原图",
            "周期",
            "能量",
            "stability",
            "稳定性",
            "零状态",
            "零输入",
            "fundamental period",
            "signal energy",
            "time revers",
            "time shift",
            "reconstruct",
        ),
        chapter_zh="信号基本运算与系统性质",
        chapter_en="Signal Operations & System Properties",
        name_zh="信号时域变换、周期与能量判别",
        name_en="Signal Transformations, Periodicity & Energy",
        see_zh="题干出现「$f(a-bt)$ 翻转平移」「最小正周期」「信号能量 $E$」「因果/稳定/时不变」",
        see_en="Stem asks for time shift/reversal $f(a-bt)$, fundamental period, signal energy, or causality/stability",
        do_zh="时域变换严格按「先平移、再翻转缩放」反解自变量端点；能量直接代 $E=\\int|x(t)|^2dt$，周期求最小公倍数",
        do_en="Track endpoints by solving $a-bt=u_k$ (shift then scale/flip); evaluate energy via $\\int|x(t)|^2dt$ and period via rational LCM",
        pitfall_zh="离散信号 $\\cos(\\omega_0 n)$ 只有 $\\omega_0/(2\\pi)$ 为有理数才具周期性！变换 $f(1-2t)$ 切勿把平移量除错顺序",
        pitfall_en="Discrete $\\cos(\\omega_0 n)$ is periodic only when $\\omega_0/(2\\pi)\\in\\mathbb{Q}$; solve $a-bt=u$ directly to avoid shift/scale order mistakes",
        principle_zh="自变量代换 $u=at+b$ 的关键点映射与定义式积分/求和是全部信号基础题的统一底层动作。",
        principle_en="Direct endpoint substitution $u=at+b$ and definition-based norm/period tests solve all foundational signal questions cleanly.",
        steps_zh=(
            ("写出自变量映射关系", "令原信号关键点 $u_k=at_k+b$，逐点反解新横坐标 $t_k=(u_k-b)/a$", "$t_k=\\frac{u_k-b}{a}$", "不要凭直觉猜左右移，直接代端点"),
            ("核对能量/周期定义式", "求能量套 $E=\\int|x(t)|^2dt$；判周期检验 $x(t+T)=x(t)$ 或 $\\frac{\\omega_0}{2\\pi}=\\frac{m}{N}$", "$E=\\int_{-\\infty}^{\\infty}|x(t)|^2\\,dt$", "离散周期 $N$ 必须是正整数"),
            ("分段计算或验证系统性质", "分段求平方积分；判时不变/线性则分别算「先变换后系统」与「先系统后变换」", "$T\\{ax_1+bx_2\\}=aT\\{x_1\\}+bT\\{x_2\\}$", "稳定判据核对 $\\int|h(t)|dt<\\infty$"),
            ("带入特殊点反查波形/数值", "取 $t=0$ 与区间端点代入原式核对幅值与正负号", "$g(0)=f(b)$", "确认非零区间宽度按 $|a|$ 缩放"),
        ),
        steps_en=(
            ("Map Critical Endpoints", "Set $u_k=at_k+b$ and solve directly for each transformed coordinate $t_k$", "$t_k=(u_k-b)/a$", "Never guess shift direction—solve the equation"),
            ("Apply Energy / Period Definition", "Write $E=\\int|x(t)|^2dt$ or test $\\omega_0/(2\\pi)=m/N$", "$E=\\int_{-\\infty}^{\\infty}|x(t)|^2dt$", "Discrete period $N$ must be a positive integer"),
            ("Evaluate Piecewise / Properties", "Integrate squared segments or compare shifted input vs shifted output", "$T\\{ax_1+bx_2\\}=aT\\{x_1\\}+bT\\{x_2\\}$", "Check BIBO via $\\int|h(t)|dt<\\infty$"),
            ("Spot-Check Anchor Points", "Plug $t=0$ and endpoints back into the original definition", "$g(0)=f(b)$", "Verify support width scales by $1/|a|$"),
        ),
    ),
    # ---- Probability & Statistics ----
    _PatternSpec(
        key="conditional",
        subject_family="probability",
        keywords=("条件概率", "贝叶斯", "全概率", "bayes", "conditional", "total probability", "后验", "先验", "p("),
        chapter_zh="条件概率与贝叶斯公式",
        chapter_en="Conditional Probability & Bayes' Theorem",
        name_zh="全概率公式与贝叶斯逆推",
        name_en="Total Probability & Bayes' Rule",
        see_zh="题干出现「已知结果反求原因」「条件概率 $P(A|B)$」「多箱抽样」「检测阳性求患病率」",
        see_en="Stem asks for cause given outcome, conditional probability $P(A|B)$, multi-urn draw, or diagnostic test posterior",
        do_zh="立刻划出完备事件组 $B_1,\\dots,B_n$（互斥且和为 $\\Omega$），画两层概率树写出先验 $P(B_i)$ 与似然 $P(A|B_i)$",
        do_en="Partition the sample space into mutually exclusive $B_1,\\dots,B_n$, list priors $P(B_i)$ and likelihoods $P(A|B_i)$",
        pitfall_zh="严防把 $P(A|B)$ 与 $P(B|A)$ 写反！全概率分母必须加全所有分支，确认 $\\sum P(B_i)=1$",
        pitfall_en="Never swap $P(A|B)$ and $P(B|A)$! Ensure the partition is exhaustive ($\\sum P(B_i)=1$) before summing the denominator",
        principle_zh="全概率由因推果汇总所有路径概率，贝叶斯公式则是把目标路径占全概率总和的比重提取为后验概率。",
        principle_en="Total probability aggregates all causal branches to an outcome; Bayes' rule divides the target branch by that total.",
        steps_zh=(
            ("定义完备事件组与结果事件", "明确设出原因划分 $B_1,\\dots,B_n$ 与观测结果事件 $A$", "$\\bigcup_i B_i=\\Omega,\\ B_iB_j=\\varnothing$", "核对各 $P(B_i)$ 之和严格等于 1"),
            ("列全先验与条件概率", "从题干提取每支的 $P(B_i)$ 和 $P(A|B_i)$，算各联合概率 $P(B_iA)$", "$P(B_iA)=P(B_i)P(A|B_i)$", "区分「放回」与「不放回」抽样"),
            ("套全概率公式算总分母", "将全部能触发结果 $A$ 的分支乘积相加得到 $P(A)$", "$P(A)=\\sum_{i=1}^n P(B_i)P(A|B_i)$", "勿漏掉阴性/次品等补事件分支"),
            ("用贝叶斯公式求后验概率", "用目标分支联合概率除以 $P(A)$ 得 $P(B_k|A)$ 并化简分数", "$P(B_k|A)=\\frac{P(B_k)P(A|B_k)}{P(A)}$", "检验结果落在 $[0,1]$ 且各后验之和为 1"),
        ),
        steps_en=(
            ("Define Partition & Event", "Name mutually exclusive causes $B_1,\\dots,B_n$ and observed event $A$", "$\\sum_i P(B_i)=1$", "Verify partition probabilities sum to 1"),
            ("List Priors & Likelihoods", "Read each $P(B_i)$ and $P(A|B_i)$ and compute branch products", "$P(B_iA)=P(B_i)P(A|B_i)$", "Check with vs without replacement"),
            ("Sum Total Probability", "Add all branches producing $A$ to form the denominator $P(A)$", "$P(A)=\\sum P(B_i)P(A|B_i)$", "Include complement branches if needed"),
            ("Apply Bayes' Ratio", "Divide the target branch by $P(A)$ to obtain $P(B_k|A)$", "$P(B_k|A)=\\frac{P(B_k)P(A|B_k)}{P(A)}$", "Check $0\\le P\\le 1$ and posterior sum $=1$"),
        ),
    ),
    _PatternSpec(
        key="joint",
        subject_family="probability",
        keywords=("联合分布", "联合密度", "边缘分布", "边缘密度", "独立性", "joint", "marginal", "independent", "二维", "f(x,y)"),
        chapter_zh="二维随机变量与独立性",
        chapter_en="Joint Distributions & Independence",
        name_zh="二维联合/边缘分布与独立性判别",
        name_en="Joint/Marginal Distributions & Independence",
        see_zh="题干给出二维联合密度 $f(x,y)$ 或联合分布律，要求求归一化常数 $C$、边缘密度 $f_X(x)$、条件密度或判独立",
        see_en="Stem gives joint PDF $f(x,y)$ or PMF asking for constant $C$, marginals $f_X(x)$, conditionals, or independence",
        do_zh="先画 $(x,y)$ 支撑区域草图！积分求常数 $\\iint f=1$；求边缘对另一变量积分；判独立先看区域是否为矩形再验 $f=f_X f_Y$",
        do_en="Sketch the support region in the $(x,y)$ plane first! Normalize $\\iint f=1$, integrate out the other variable for marginals, and check rectangular support for independence",
        pitfall_zh="只要支撑区域是三角形/斜边区域（如 $0<x<y<1$），$X$ 与 $Y$ 必定不独立！求边缘密度时切勿遗漏 $x$ 的取值范围",
        pitfall_en="Non-rectangular support (e.g. $0<x<y<1$) immediately rules out independence; always state the domain of each marginal",
        principle_zh="二维联合分布的全部边界陷阱都在积分区域几何形状上，画区定限即可统摄归一化、边缘与条件分布。",
        principle_en="Every trap in joint distributions hides in the geometry of the support region; drawing the region fixes all integration limits.",
        steps_zh=(
            ("画支撑区域 $D$ 并求常数", "在平面画出 $f(x,y)>0$ 区域，用二重积分 $\\iint_D f(x,y)dxdy=1$ 定未知常数", "$\\iint_D f(x,y)\\,dx\\,dy=1$", "先定外层常数限、再定内层函数限"),
            ("对另一变量积分求边缘密度", "求 $f_X(x)$ 时固定 $x$，找出该竖线穿过区域 $D$ 的 $y$ 上下限再积分", "$f_X(x)=\\int_{-\\infty}^{\\infty} f(x,y)\\,dy$", "必须写清 $f_X(x)$ 非零范围及「其他为 0」"),
            ("求条件密度与概率事件", "按定义写 $f_{Y|X}(y|x)=f(x,y)/f_X(x)$；求 $P(X+Y\\le z)$ 在 $D$ 上切交集积分", "$f_{Y|X}(y|x)=\\frac{f(x,y)}{f_X(x)}$", "分母 $f_X(x)>0$ 才可除"),
            ("区域+乘积双关判独立", "先看支撑区是否为矩形；若为矩形再验证 $f(x,y)=f_X(x)f_Y(y)$ 是否处处成立", "$f(x,y)=f_X(x)f_Y(y)$", "用 $\\int f_X(x)dx=1$ 反查积分无误"),
        ),
        steps_en=(
            ("Sketch Support $D$ & Normalize", "Draw $f(x,y)>0$ in the plane and solve $\\iint_D f(x,y)dxdy=1$", "$\\iint_D f(x,y)dxdy=1$", "Keep outer limits constant and inner limits functions"),
            ("Integrate Out to Get Marginals", "Fix $x$ and read the vertical $y$-slice bounds across $D$", "$f_X(x)=\\int f(x,y)dy$", "Always specify the piecewise domain of $f_X$"),
            ("Conditionals & Event Areas", "Form $f_{Y|X}=f/f_X$ and intersect event inequalities with $D$", "$f_{Y|X}(y|x)=\\frac{f(x,y)}{f_X(x)}$", "Require $f_X(x)>0$"),
            ("Check Independence Twice", "Check rectangular support first, then verify $f(x,y)=f_X(x)f_Y(y)$", "$f(x,y)=f_X(x)f_Y(y)$", "Verify $\\int f_X(x)dx=1$"),
        ),
    ),
    _PatternSpec(
        key="moments",
        subject_family="probability",
        keywords=("期望", "方差", "协方差", "相关系数", "mean", "expected value", "expectation", "variance", "covariance", "correlation", "cov", "var"),
        chapter_zh="数字特征（期望、方差与协方差）",
        chapter_en="Expectation, Variance & Covariance",
        name_zh="期望、方差、协方差与相关系数",
        name_en="Expectation, Variance & Correlation",
        see_zh="题干出现「$E(X)$」「$D(X)$ / $\\operatorname{Var}$」「$\\operatorname{Cov}(X,Y)$」「相关系数 $\\rho_{XY}$」或随机变量线性组合",
        see_en="Stem asks for $E[X]$, $\\operatorname{Var}(X)$, $\\operatorname{Cov}(X,Y)$, correlation $\\rho_{XY}$, or linear combinations",
        do_zh="先认常见分布直接套公式表（二项/泊松/指数/正态），线性组合用期望可加性与 $D(aX+bY)=a^2D(X)+b^2D(Y)+2ab\\operatorname{Cov}$",
        do_en="Recall known distribution moments first; use linearity of expectation and $\\operatorname{Var}(aX+bY)=a^2\\operatorname{Var}(X)+b^2\\operatorname{Var}(Y)+2ab\\operatorname{Cov}(X,Y)$",
        pitfall_zh="切记「不相关 $\\rho=0$ 推不出独立」（仅二维正态等价）；算方差必用 $D(X)=E(X^2)-[E(X)]^2$ 且 $D(aX)=a^2D(X)$ 莫漏平方！",
        pitfall_en="Uncorrelated ($\\rho=0$) does NOT imply independent in general; never drop the $a^2$ in $\\operatorname{Var}(aX)=a^2\\operatorname{Var}(X)$",
        principle_zh="数字特征计算的核心是拆解为基本分布的已知期望方差与二阶矩，利用线性展开大幅减少积分量。",
        principle_en="Moment calculations collapse cleanly via linearity, standard distribution formulas, and the shortcut $\\operatorname{Var}(X)=E[X^2]-E[X]^2$.",
        steps_zh=(
            ("识别已知分布或拆线性组合", "先看 $X,Y$ 是否服从二项/泊松/正态/均匀/指数分布，或可写成示性函数之和", "$E(aX+bY+c)=aE(X)+bE(Y)+c$", "常数项进方差直接归零"),
            ("求一阶矩与二阶矩", "计算 $E(X), E(Y)$ 与 $E(X^2), E(XY)$，优先利用对称性消去奇函数积分", "$D(X)=E(X^2)-[E(X)]^2$", "独立时 $E(XY)=E(X)E(Y)$"),
            ("代协方差与相关系数公式", "按定义计算 $\\operatorname{Cov}(X,Y)=E(XY)-E(X)E(Y)$ 及 $\\rho_{XY}$", "$\\rho_{XY}=\\frac{\\operatorname{Cov}(X,Y)}{\\sqrt{D(X)}\\sqrt{D(Y)}}$", "若含线性组合先展开双线性项"),
            ("符号与界限核验", "验证方差非负 $D(X)\\ge 0$、相关系数满足 $|\\rho_{XY}|\\le 1$", "$|\\rho_{XY}|\\le 1,\\ D(X)\\ge 0$", "检查是否漏掉交叉项系数 $2ab$"),
        ),
        steps_en=(
            ("Identify Known Distributions", "Match Binomial/Poisson/Normal/Exponential or split into indicator sums", "$E[aX+bY+c]=aE[X]+bE[Y]+c$", "Additive constants vanish in variance"),
            ("Compute First & Second Moments", "Evaluate $E[X],E[X^2],E[XY]$ using symmetry where possible", "$\\operatorname{Var}(X)=E[X^2]-E[X]^2$", "If independent, $E[XY]=E[X]E[Y]$"),
            ("Evaluate Covariance & Correlation", "Apply $\\operatorname{Cov}(X,Y)=E[XY]-E[X]E[Y]$ and $\\rho_{XY}$", "$\\rho_{XY}=\\frac{\\operatorname{Cov}(X,Y)}{\\sqrt{\\operatorname{Var}(X)\\operatorname{Var}(Y)}}$", "Keep bilinear cross-term $2ab$"),
            ("Check Bounds & Signs", "Confirm $\\operatorname{Var}\\ge 0$ and $|\\rho_{XY}|\\le 1$", "$|\\rho_{XY}|\\le 1$", "Double-check squared scaling constants"),
        ),
    ),
    _PatternSpec(
        key="estimation",
        subject_family="probability",
        keywords=("极大似然", "矩估计", "点估计", "无偏", "mle", "maximum likelihood", "method of moments", "似然函数", "估计量"),
        chapter_zh="参数点估计（矩估计与极大似然）",
        chapter_en="Point Estimation (MoM & MLE)",
        name_zh="矩估计与极大似然估计（MLE）",
        name_en="Method of Moments & Maximum Likelihood Estimation",
        see_zh="题干给出样本 $X_1,\\dots,X_n$，要求求未知参数 $\\theta$ 的「矩估计」「极大似然估计」或证明「无偏性」",
        see_en="Stem gives i.i.d. sample $X_1,\\dots,X_n$ asking for MoM estimator, MLE of $\\theta$, or unbiasedness",
        do_zh="矩估计立刻令 $E(X)=\\bar{X}$ 反解 $\\theta$；MLE 立刻写似然函数 $L(\\theta)=\\prod f(x_i;\\theta)$，取对数 $\\ln L$ 求导令零（支撑含 $\\theta$ 则看单调边界！）",
        do_en="For MoM set $E[X]=\\bar{X}$; for MLE form $L(\\theta)=\\prod f(x_i;\\theta)$, maximize $\\ln L$ by differentiation—or check monotonicity if support depends on $\\theta$",
        pitfall_zh="若分布区间端点含未知参数（如 $U(0,\\theta)$），$\\ln L$ 导数恒不为 0！此时必用单调性取极值 $\\hat\\theta=\\max X_i$",
        pitfall_en="When the support depends on $\\theta$ (e.g. $U(0,\\theta)$), $\\frac{d}{d\\theta}\\ln L\\neq 0$—use monotonicity to pick $\\max X_i$ or $\\min X_i$",
        principle_zh="矩估计用样本矩替代总体矩，极大似然通过最大化样本联合出现概率锁定最可能的参数值。",
        principle_en="MoM equates sample and population moments; MLE selects the parameter maximizing the observed sample's joint likelihood.",
        steps_zh=(
            ("写似然函数或总体矩", "矩估计先求 $E(X),E(X^2)$；MLE 连乘样本密度/分布律写 $L(\\theta)$", "$L(\\theta)=\\prod_{i=1}^n f(x_i;\\theta)$", "先检查支撑集范围是否含 $\\theta$"),
            ("取对数并求驻点/边界极值", "常规型取 $\\ln L(\\theta)$ 对 $\\theta$ 求偏导置零；边界含参型直接判 $L(\\theta)$ 单调性", "$\\frac{\\partial \\ln L(\\theta)}{\\partial \\theta}=0$", "多参数需联立偏导方程组"),
            ("反解估计量并改大写样本", "解出 $\\hat{\\theta}$ 后将小写观测值 $x_i$ 规范写成随机变量 $X_i$ 与 $\\bar{X}$", "$\\hat{\\theta}=g(X_1,\\dots,X_n)$", "核对解落在参数允许范围内"),
            ("验算无偏性或有效性", "按题要求计算 $E(\\hat{\\theta})$ 检验是否等于 $\\theta$，偏差时乘修正系数", "$E(\\hat{\\theta})=\\theta$", "记得 $S^2$ 分母为 $n-1$ 才无偏"),
        ),
        steps_en=(
            ("Write Moments or Likelihood", "Compute $E[X]$ for MoM, or $L(\\theta)=\\prod f(x_i;\\theta)$ for MLE", "$L(\\theta)=\\prod_{i=1}^n f(x_i;\\theta)$", "Check if support bounds contain $\\theta$"),
            ("Maximize $\\ln L$ or Check Boundary", "Solve $\\frac{\\partial}{\\partial\\theta}\\ln L=0$, or use monotonicity for boundary parameters", "$\\frac{\\partial \\ln L}{\\partial\\theta}=0$", "Solve simultaneously for multiple parameters"),
            ("Express Estimator in Random Sample", "Solve for $\\hat\\theta$ in terms of $X_1,\\dots,X_n$ and $\\bar X$", "$\\hat\\theta=g(X_1,\\dots,X_n)$", "Confirm $\\hat\\theta$ lies in parameter space"),
            ("Check Unbiasedness", "Evaluate $E[\\hat\\theta]$ against $\\theta$ if requested", "$E[\\hat\\theta]=\\theta$", "Recall sample variance uses $n-1$"),
        ),
    ),
    _PatternSpec(
        key="inference",
        subject_family="probability",
        keywords=("置信区间", "假设检验", "中心极限", "大数定律", "显著性", "confidence interval", "hypothesis", "central limit", "正态近似", "t检验", "卡方"),
        chapter_zh="中心极限定理与统计推断",
        chapter_en="CLT, Confidence Intervals & Hypothesis Testing",
        name_zh="中心极限定理、置信区间与假设检验",
        name_en="CLT, Confidence Intervals & Hypothesis Testing",
        see_zh="题干出现「置信度 $1-\\alpha$」「置信区间」「显著性水平 $\\alpha$」「拒绝域」「大样本近似概率」",
        see_en="Stem asks for $(1-\\alpha)$ confidence interval, hypothesis test at level $\\alpha$, rejection region, or CLT approximation",
        do_zh="立刻判断方差 $\\sigma^2$ 已知（用 $Z$）还是未知（用 $t_{n-1}$）；选定枢轴量/检验统计量，查分位点写区间或拒绝域",
        do_en="Check whether $\\sigma^2$ is known ($Z$) or unknown ($t_{n-1}$), construct the pivotal/test statistic, and compare with critical quantiles",
        pitfall_zh="分清双侧分位点 $z_{\\alpha/2}$ 与单侧 $z_\\alpha$！自由度是 $n-1$ 而非 $n$；CLT 标准化分母是 $\\sigma/\\sqrt{n}$ 别忘开根号",
        pitfall_en="Distinguish two-sided $z_{\\alpha/2}$ from one-sided $z_\\alpha$; degrees of freedom are $n-1$, and CLT divides by $\\sigma/\\sqrt{n}$",
        principle_zh="所有区间估计与假设检验本质都是找不含未知参数的枢轴量分布，再用临界分位点框定小概率拒绝域。",
        principle_en="Intervals and tests both pivot the estimator into a known reference distribution ($Z,t,\\chi^2$) and bound tail probability $\\alpha$.",
        steps_zh=(
            ("判别总体方差与单双侧", "确认 $\\sigma^2$ 已知或未知、求双侧还是单侧检验，写出原假设 $H_0$ 与备择 $H_1$", "$H_0:\\mu=\\mu_0\\quad \\text{vs}\\quad H_1:\\mu\\neq\\mu_0$", "单侧看题干「高于/低于/不少于」"),
            ("构造枢轴量 / 标准化统计量", "方差已知选 $Z=\\frac{\\bar{X}-\\mu}{\\sigma/\\sqrt{n}}$，方差未知选 $T=\\frac{\\bar{X}-\\mu}{S/\\sqrt{n}}\\sim t(n-1)$", "$T=\\frac{\\bar{X}-\\mu_0}{S/\\sqrt{n}}\\sim t(n-1)$", "检查 $S$ 为无偏样本标准差"),
            ("查分位点定区间或拒绝域", "双侧查 $\\alpha/2$、单侧查 $\\alpha$，代入样本均值、标准差与 $n$ 算数值边界", "$\\bar{x}\\pm t_{\\alpha/2}(n-1)\\frac{s}{\\sqrt{n}}$", "别把 $\\alpha$ 与 $\\alpha/2$ 查混"),
            ("对照临界值下统计结论", "比较观测统计量是否落入拒绝域，规范表述「在显著性水平 $\\alpha$ 下拒绝/不能拒绝 $H_0$」", "$|t|\\ge t_{\\alpha/2}(n-1)\\Rightarrow \\text{拒绝 }H_0$", "核对自由度与四舍五入精度"),
        ),
        steps_en=(
            ("Check $\\sigma^2$ & Sidedness", "Determine known vs unknown variance and one- vs two-sided hypotheses $H_0,H_1$", "$H_0:\\mu=\\mu_0$", "Match directional wording to $H_1$"),
            ("Build Pivot / Test Statistic", "Use $Z$ when $\\sigma$ is known, $T\\sim t(n-1)$ when estimated by $S$", "$T=\\frac{\\bar X-\\mu_0}{S/\\sqrt{n}}$", "Ensure $\\sqrt{n}$ is in the denominator"),
            ("Lookup Quantile & Bounds", "Use $\\alpha/2$ for two-sided and $\\alpha$ for one-sided intervals/cutoffs", "$\\bar x\\pm t_{\\alpha/2}(n-1)\\frac{s}{\\sqrt{n}}$", "Verify degrees of freedom $n-1$"),
            ("State Decision Clearly", "Compare test value against critical cutoff and state accept/reject $H_0$", "$|t|\\ge t_{\\alpha/2}(n-1)$", "State conclusion at level $\\alpha$"),
        ),
    ),
    # ---- Linear Algebra & Calculus ----
    _PatternSpec(
        key="eigen",
        subject_family="linalg",
        keywords=("特征值", "特征向量", "对角化", "eigen", "相似", "正交", "二次型"),
        chapter_zh="特征值与矩阵对角化",
        chapter_en="Eigenvalues & Diagonalization",
        name_zh="特征值、特征向量与相似对角化",
        name_en="Eigenvalues, Eigenvectors & Diagonalization",
        see_zh="题干出现「特征值」「特征向量」「相似对角化 $P^{-1}AP=\\Lambda$」「正交矩阵 $Q$」",
        see_en="Stem mentions eigenvalues, eigenvectors, diagonalization $P^{-1}AP=\\Lambda$, or orthogonal matrix $Q$",
        do_zh="先列特征方程 $|\\lambda E-A|=0$ 因式分解求全部 $\\lambda_i$，再逐一解齐次方程组 $(\\lambda_i E-A)x=0$ 求基础解系",
        do_en="Solve $|\\lambda I-A|=0$ by factoring rows/columns first, then find a basis of $\\ker(\\lambda_i I-A)$ for each eigenvalue",
        pitfall_zh="重特征值必须检验几何重数等于代数重数；实对称矩阵不同特征值已正交，只需对重特征值组内施密特正交化并全部单位化",
        pitfall_en="Check geometric vs algebraic multiplicity for repeated eigenvalues; normalize all columns of $Q$ for symmetric matrices",
        principle_zh="特征向量是线性变换保持方向不变的轴线，凑齐 $n$ 个线性无关特征向量即可将矩阵对角化。",
        principle_en="Eigenvectors are invariant directions; $n$ linearly independent eigenvectors yield a diagonalizing basis $P$.",
        steps_zh=(
            ("解特征多项式求 $\\lambda_i$", "优先用行/列变换提公因式化简 $|\\lambda E-A|=0$，切忌盲目硬展三阶行列式", "$|\\lambda E-A|=0$", "用迹 $\\sum\\lambda_i=\\operatorname{tr}(A)$ 与行列式 $\\prod\\lambda_i=|A|$ 秒验"),
            ("逐一求特征向量基础解系", "把每个 $\\lambda_i$ 代入 $(\\lambda_i E-A)x=0$，初等行变换化行最简写基础解系", "$(\\lambda_i E-A)x=0$", "特征向量必须是非零向量"),
            ("判定对角化或正交单位化", "确认总计有 $n$ 个线性无关向量；实对称题对重根做施密特正交化并单位化", "$P=[\\xi_1,\\dots,\\xi_n]$", "注意 $P$ 列序与 $\\Lambda$ 对角元严格一致"),
            ("回代验证 $AP=P\\Lambda$", "直接左乘 $A$ 检验每列满足 $A\\xi_i=\\lambda_i\\xi_i$", "$P^{-1}AP=\\Lambda$", "正交题检查 $Q^TQ=E$"),
        ),
        steps_en=(
            ("Factor Characteristic Polynomial", "Use row/column ops to factor $|\\lambda I-A|=0$", "$|\\lambda I-A|=0$", "Check $\\sum\\lambda_i=\\operatorname{tr}(A)$ and $\\prod\\lambda_i=\\det A$"),
            ("Find Eigenspace Bases", "Row-reduce $(\\lambda_i I-A)x=0$ for each $\\lambda_i$", "$(\\lambda_i I-A)x=0$", "Eigenvectors must be nonzero"),
            ("Assemble $P$ or Orthonormal $Q$", "Check $n$ independent vectors; apply Gram-Schmidt on repeated symmetric blocks", "$P=[v_1,\\dots,v_n]$", "Match column order of $P$ and $\\Lambda$"),
            ("Verify $AP=P\\Lambda$", "Check $Av_i=\\lambda_i v_i$ column by column", "$P^{-1}AP=\\Lambda$", "Confirm $Q^TQ=I$ when orthogonal"),
        ),
    ),
    _PatternSpec(
        key="linear_system",
        subject_family="linalg",
        keywords=("线性方程组", "行最简", "零空间", "列空间", "矩阵的秩", "rref", "null space", "column space", "rank", "ax=b"),
        chapter_zh="线性方程组与向量空间",
        chapter_en="Linear Systems & Vector Spaces",
        name_zh="线性方程组解结构与矩阵的秩",
        name_en="Linear Systems, Rank & Null Space",
        see_zh="题干出现「$Ax=b$」「行最简 RREF」「基础解系」「秩 $r(A)$」「零空间/列空间」",
        see_en="Stem asks for $Ax=b$, RREF, rank, basis of null space, or column space",
        do_zh="立刻对增广矩阵 $[A\\mid b]$ 只做初等行变换化行阶梯/行最简，比较 $r(A)$ 与 $r(A\\mid b)$ 判解并设自由变量",
        do_en="Row-reduce $[A\\mid b]$ to echelon/RREF form, compare $\\operatorname{rank}(A)$ with $\\operatorname{rank}(A\\mid b)$, and parameterize free variables",
        pitfall_zh="解方程组严禁做初等列变换！列空间的基必须取原矩阵 $A$ 的主元列，而非行化简后的列",
        pitfall_en="Never use column operations while solving $Ax=b$; column-space bases must come from the ORIGINAL pivot columns of $A$",
        principle_zh="初等行变换不改变方程组同解性与行空间，主元个数同时锁死了秩、解空间维数与基向量位置。",
        principle_en="Elementary row operations preserve solution sets and pivot indices, fixing rank, nullity, and basis dimensions at once.",
        steps_zh=(
            ("写增广矩阵做行化简", "构造 $[A\\mid b]$，只用初等行变换化成行阶梯形并继续化为行最简形", "$[A\\mid b]\\xrightarrow{\\text{行变换}}[U\\mid c]$", "遇含参主元需分「主元 $=0$ 与 $\\neq 0$」讨论"),
            ("比较秩数判定解的存在性", "对比 $r(A)$ 与 $r(A\\mid b)$：不等无解，等于 $n$ 唯一解，小于 $n$ 无穷多解", "$r(A)=r(A\\mid b)<n$", "自由变量个数 $=n-r(A)$"),
            ("求特解与齐次基础解系", "令自由变量全零得特解 $\\eta^*$，再轮流令一个自由变量为 1 求齐次基础解系", "$x=\\eta^*+\\sum k_i\\xi_i$", "列空间取原矩阵主元列"),
            ("代回原方程组逐行核对", "将特解与一个基向量代回原 $Ax=b$ 与 $Ax=0$ 验算", "$A\\eta^*=b,\\ A\\xi_i=0$", "注明任意常数 $k_i\\in\\mathbb{R}$"),
        ),
        steps_en=(
            ("Row-Reduce $[A\\mid b]$", "Apply row operations only to reach REF/RREF", "$[A\\mid b]\\to[U\\mid c]$", "Split cases whenever a parametric pivot can vanish"),
            ("Compare Ranks", "Check $\\operatorname{rank}(A)$ vs $\\operatorname{rank}(A\\mid b)$ and count $n-r$ free variables", "$r(A)=r(A\\mid b)$", "Free variables equal $n-r(A)$"),
            ("Build General Solution", "Zero free variables for particular solution, then unit vectors for null basis", "$x=x_p+\\sum c_iv_i$", "Pick original pivot columns for $\\operatorname{Col}(A)$"),
            ("Back-Substitute to Verify", "Check $Ax_p=b$ and $Av_i=0$ in the original system", "$Ax_p=b,\\ Av_i=0$", "State $c_i\\in\\mathbb{R}$"),
        ),
    ),
    _PatternSpec(
        key="calculus",
        subject_family="calculus",
        keywords=("极限", "导数", "求导", "积分", "泰勒", "微分方程", "limit", "derivative", "integral", "taylor"),
        chapter_zh="微积分核心计算",
        chapter_en="Core Calculus Computation",
        name_zh="极限、导数、泰勒展开与积分计算",
        name_en="Limits, Differentiation, Taylor & Integration",
        see_zh="题干出现「$\\lim$ 未定式」「泰勒展开」「变限积分求导」「换元/分部积分」",
        see_en="Stem contains indeterminate limits, Taylor expansion, variable-limit integrals, or integration by parts",
        do_zh="未定式先看类型（$0/0, 1^\\infty$），加减优先泰勒展开至同阶，乘除优先等价无穷小；积分按「凑微分→换元→分部」顺序试探",
        do_en="Classify indeterminate form first ($0/0,1^\\infty$); use Taylor expansion for sums, equivalents for products, and substitution before parts for integrals",
        pitfall_zh="加减法中严禁随便用低阶等价无穷小代换导致抵消出错！定积分换元必须同步更换上下限",
        pitfall_en="Avoid low-order equivalent replacements inside sums/differences; always update bounds on definite-integral substitutions",
        principle_zh="化繁为简的顺序是：先判定型态与阶数，再以泰勒/换元降维成基本初等函数。",
        principle_en="Classify the form and leading order first, then reduce via Taylor expansion or substitution to elementary forms.",
        steps_zh=(
            ("判别题型与主阶", "代入极限点确认未定式类型，或观察被积函数结构确定主导项阶数", "$1^\\infty \\Rightarrow e^{\\lim (u-1)v}$", "先提非零因子缩小表达式"),
            ("选定核心变换工具", "极限加减展泰勒至分子分母同阶；积分按「反、对、幂、指、三」定分部次序", "$\\int u\\,dv=uv-\\int v\\,du$", "定积分优先检查对称区间奇偶性"),
            ("展开化简与代入上下限", "合并同阶项消去零因子；换元积分同步变换新变量积分限", "$F(b)-F(a)$", "不定积分切莫漏写常数 $+C$"),
            ("边界与量级核验", "用特殊值或求导反验原函数，确保符号与常数无误", "$F'(x)=f(x)$", "核对极限收敛性与定义域"),
        ),
        steps_en=(
            ("Classify Form & Order", "Identify indeterminate type or dominant integrand structure", "$1^\\infty\\Rightarrow e^{\\lim(u-1)v}$", "Factor out nonzero limits early"),
            ("Apply Best Reduction", "Expand Taylor to matching order for sums; pick $u$ via LIATE for parts", "$\\int u\\,dv=uv-\\int v\\,du$", "Check odd/even symmetry on $[-a,a]$"),
            ("Simplify & Evaluate Bounds", "Cancel matching powers and update definite bounds under substitution", "$F(b)-F(a)$", "Keep $+C$ for indefinite integrals"),
            ("Differentiate / Spot-Check", "Differentiate antiderivative or test a sample value", "$F'(x)=f(x)$", "Verify domain and sign"),
        ),
    ),
)


_GENERAL_DISTRACTOR_SPECS: tuple[_PatternSpec, ...] = (
    _PatternSpec(
        key="gen_distractor_proof",
        subject_family="general",
        keywords=(),
        chapter_zh="定理证明与前提辨析",
        chapter_en="Theorem Proof & Precondition Check",
        name_zh="定理证明与充分必要条件辨析",
        name_en="Proof & Precondition Verification",
        see_zh="题干要求「证明」「推导结论」或检验定理成立前提",
        see_en="Stem asks to prove a claim or verify theorem hypotheses",
        do_zh="先逐条核对定理前提条件，再选择直接推导、反证法或归纳法逐步落笔",
        do_en="Verify every theorem precondition first, then apply direct proof, contradiction, or induction",
        pitfall_zh="切勿在前提未验证时直接引用特例结论",
        pitfall_en="Never invoke a theorem without verifying all preconditions",
        principle_zh="严谨论证必须先锁死前提，再沿等价逻辑链推进。",
        principle_en="Sound proofs check all hypotheses before chaining deductions.",
        steps_zh=(("核对前提", "", "", ""), ("选定证法", "", "", ""), ("分步推导", "", "", ""), ("收口检验", "", "", "")),
        steps_en=(("Check Hypotheses", "", "", ""), ("Select Method", "", "", ""), ("Derive Stepwise", "", "", ""), ("Verify Conclusion", "", "", "")),
    ),
    _PatternSpec(
        key="gen_distractor_boundary",
        subject_family="general",
        keywords=(),
        chapter_zh="边界条件与临界分类讨论",
        chapter_en="Boundary Conditions & Case Analysis",
        name_zh="临界阈值与多情形分类讨论",
        name_en="Critical Threshold & Casework Analysis",
        see_zh="题干含未知参数、分段定义或极限边界状态",
        see_en="Stem contains unknown parameters, piecewise definitions, or edge states",
        do_zh="先找出所有状态切换的临界点，将定义域拆成互不重叠区间逐段分析",
        do_en="Locate all transition thresholds and partition the domain into disjoint cases",
        pitfall_zh="切勿漏检退化情形与区间端点能否取等",
        pitfall_en="Do not omit degenerate cases or boundary equalities",
        principle_zh="临界点划分决定每段适用规律。",
        principle_en="Critical thresholds determine which regime governs each region.",
        steps_zh=(("找临界点", "", "", ""), ("划分区间", "", "", ""), ("逐段求解", "", "", ""), ("汇总并集", "", "", "")),
        steps_en=(("Find Thresholds", "", "", ""), ("Split Cases", "", "", ""), ("Solve Each", "", "", ""), ("Merge Results", "", "", "")),
    ),
    _PatternSpec(
        key="gen_distractor_model",
        subject_family="general",
        keywords=(),
        chapter_zh="定量建模与公式联立求解",
        chapter_en="Quantitative Modeling & System Setup",
        name_zh="核心定律建模与方程联立求解",
        name_en="Governing Law Modeling & Solving",
        see_zh="题干给出多组量化指标，要求联立关系求未知目标量",
        see_en="Stem supplies quantitative parameters requiring linked equations for an unknown",
        do_zh="先统一量纲并列出未知量清单，按守恒/平衡主方程联立消元",
        do_en="Normalize units, list unknowns, and couple the governing conservation/balance equations",
        pitfall_zh="注意单位换算与符号方向定义一致",
        pitfall_en="Keep units and sign conventions consistent throughout",
        principle_zh="未知数个数与独立方程数匹配后即可封闭求解。",
        principle_en="Match unknowns with independent governing relations to close the system.",
        steps_zh=(("列已知量", "", "", ""), ("立主方程", "", "", ""), ("消元求解", "", "", ""), ("量纲复核", "", "", "")),
        steps_en=(("List Givens", "", "", ""), ("Write Equations", "", "", ""), ("Eliminate & Solve", "", "", ""), ("Check Units", "", "", "")),
    ),
    _PatternSpec(
        key="gen_distractor_compare",
        subject_family="general",
        keywords=(),
        chapter_zh="方案对比与反例排查",
        chapter_en="Comparative Trade-Off & Counterexample Analysis",
        name_zh="多策略对比与典型反例排查",
        name_en="Strategy Comparison & Counterexample Check",
        see_zh="题干要求比较两种方案优劣、复杂度差异或构造反例",
        see_en="Stem asks to compare approaches, evaluate trade-offs, or construct a counterexample",
        do_zh="先建立统一评测维度表（前提、代价、边界失效场景），逐项对照给结论",
        do_en="Build a shared rubric (assumptions, cost, failure modes) and compare point by point",
        pitfall_zh="避免只背定义不结合题干具体约束场景",
        pitfall_en="Anchor comparisons in the stem's concrete constraints rather than rote definitions",
        principle_zh="对比题得分点在于维度完整且紧扣约束。",
        principle_en="Comparison questions reward complete criteria tied to the prompt constraints.",
        steps_zh=(("定比较维度", "", "", ""), ("逐项对照", "", "", ""), ("举边界反例", "", "", ""), ("给场景结论", "", "", "")),
        steps_en=(("Set Rubric", "", "", ""), ("Compare Criteria", "", "", ""), ("Test Edge Case", "", "", ""), ("Conclude", "", "", "")),
    ),
)


_PROB_EVENT_P_RE = re.compile(r"(?<![A-Za-z0-9_])P\(\s*[A-Za-z0-9_]+(?:\s*[|∩∪,><=≤≥]|\s*\))")
_PROB_CTX_RE = re.compile(
    r"(?:随机|分布|概率|样本|正态|泊松|二项|方差|期望|密度|事件|独立性|\b(?:random|probab|distribution|pdf|pmf|density|normal|poisson|binomial|expectation|variance|standard deviation|sample mean|event)\b)",
    re.I,
)
_SIGNALS_CTX_RE = re.compile(
    r"(?:奈奎斯特|混叠|低通|高通|带通|频谱|角频率|滤波|信号|时域|频域|冲激|阶跃|传递函数|\b(?:nyquist|aliasing|low[- ]?pass|high[- ]?pass|band[- ]?pass|spectrum|frequency|signal|time[- ]?domain|impulse|lti|transfer function)\b|ω_?[sm0]|omega_?[sm0]|h\(j)",
    re.I,
)
_NON_SIGNALS_CYCLE_RE = re.compile(r"(?:生命|产品|研发|开发|项目|迭代|商业|经济|元素|细胞)周期")
_LINALG_CTX_RE = re.compile(
    r"(?:矩阵|对角|特征|方程组|向量|阶梯|主元|基向量|\b(?:matrix|matrices|diagonal|eigen|vector|rref|echelon|pivot|span|basis|subspace|null space|column space)\b)",
    re.I,
)
_CALC_CTX_RE = re.compile(
    r"(?:\\lim|\blim_|->|→|∞|无穷|收敛|发散|连续|导数|微分|积分|\b(?:converg|diverg|continu|deriv|integral|function|asymptot|l'hopital)\b)",
    re.I,
)


_PROB_STAT_CTX_RE = re.compile(
    r"(?:随机变量|概率密度|分布函数|数学期望|方差|协方差|正态|泊松|二项|显著性|原假设|置信|样本均值|e\(|d\(|var\(|cov\(|\b(?:random variable|pdf|pmf|normal|poisson|binomial|variance|covariance|standard deviation|null hypothesis|p-value|significance|chi-square|t-test|z-test)\b)",
    re.I,
)
_CALC_DERIV_CTX_RE = re.compile(
    r"(?:\\int|\\frac\{d|\\lim|\blim_|dy/dx|d/dx|f'\(|[a-z]\s*(?:->|→)\s*(?:[0-9∞+-]|\\infty)|∞|导数|求导|微分|积分|斜率|切线|\b(?:first|second|partial|directional|implicit)\s+derivative\b|\b(?:calculus|slope|tangent|differentiab|antiderivative|dx|dt|du|converg|diverg|asymptot|l'hopital)\b)",
    re.I,
)
_LINALG_RANK_CTX_RE = re.compile(
    r"(?:矩阵的秩|行最简|阶梯|主元|零空间|列空间|方程组|线性无关|\b(?:rank\s*\(|(?:row|column|full)\s+rank|rank\s+of\s+(?:a|the)?\s*matrix|matrix\s+rank|rref|echelon|nullity|null\s+space|column\s+space|pivot|linear\s+system|ax\s*=\s*b|eigen)\b)",
    re.I,
)
_NON_MATH_EXPECT_RE = re.compile(r"(?:客户|用户|市场|团队|产品|投资|利益相关|管理|质量|性能|功能)期望")
_PROB_CONVOLVE_OVERRIDE_RE = re.compile(r"(?:概率密度|随机变量|联合密度|分布函数|指数分布|独立同分布|\b(?:random variable|pdf|i\.i\.d\.)\b)", re.I)


def _keyword_hit(kw: str, haystack_lower: str, raw_haystack: str) -> bool:
    if kw == "p(":
        return bool(_PROB_EVENT_P_RE.search(raw_haystack))
    if kw == "independent":
        if re.search(r"\blinearly\s+independent\b", haystack_lower):
            return False
        return bool(re.search(r"\bindependent\b", haystack_lower)) and bool(_PROB_CTX_RE.search(haystack_lower))
    if kw in {"mean", "var", "cov"}:
        return bool(re.search(rf"(?<![a-z0-9_]){re.escape(kw)}(?![a-z0-9_])", haystack_lower)) and bool(
            _PROB_STAT_CTX_RE.search(haystack_lower)
        )
    if kw == "期望":
        cleaned = _NON_MATH_EXPECT_RE.sub("", haystack_lower)
        return "期望" in cleaned and bool(_PROB_STAT_CTX_RE.search(cleaned))
    if kw == "hypothesis":
        return bool(re.search(r"(?<![a-z0-9_])hypothesis(?![a-z0-9_])", haystack_lower)) and bool(
            _PROB_STAT_CTX_RE.search(haystack_lower)
        )
    if kw in {"卷积", "convolution"}:
        pat = r"(?<![a-z0-9_])convolution(?![a-z0-9_])" if kw.isascii() else re.escape(kw)
        if not re.search(pat, haystack_lower):
            return False
        if _PROB_CONVOLVE_OVERRIDE_RE.search(haystack_lower) and not _SIGNALS_CTX_RE.search(haystack_lower):
            return False
        return True
    if kw in {"sampling", "filter", "采样"}:
        pat = rf"(?<![a-z0-9_]){re.escape(kw)}(?![a-z0-9_])" if kw.isascii() else re.escape(kw)
        return bool(re.search(pat, haystack_lower)) and bool(_SIGNALS_CTX_RE.search(haystack_lower))
    if kw == "周期":
        cleaned = _NON_SIGNALS_CYCLE_RE.sub("", haystack_lower)
        return "周期" in cleaned
    if kw == "相似":
        return "相似" in haystack_lower and bool(_LINALG_CTX_RE.search(haystack_lower))
    if kw == "rank":
        return bool(re.search(r"(?<![a-z0-9_])rank(?![a-z0-9_])", haystack_lower)) and bool(
            _LINALG_RANK_CTX_RE.search(haystack_lower)
        )
    if kw == "derivative":
        return bool(re.search(r"(?<![a-z0-9_])derivative(?![a-z0-9_])", haystack_lower)) and bool(
            _CALC_DERIV_CTX_RE.search(haystack_lower)
        )
    if kw in {"limit", "integral"}:
        if kw == "integral" and re.search(r"\bintegral\s+(?:architecture|part|role|component|design|product)\b", haystack_lower):
            return False
        return bool(re.search(rf"(?<![a-z0-9_]){kw}(?![a-z0-9_])", haystack_lower)) and bool(
            _CALC_DERIV_CTX_RE.search(haystack_lower)
        )
    if kw in {"eigen", "time revers"}:
        return bool(re.search(rf"(?<![a-z0-9_]){re.escape(kw)}", haystack_lower))
    if kw.isascii():
        # Enforce word/token boundaries on ASCII keywords so e.g. 'mle'/'z'/'poles' never match inside words.
        prefix = r"(?<![a-z0-9_])" if kw[0].isalnum() else ""
        suffix = r"(?![a-z0-9_])" if kw[-1].isalnum() else ""
        return bool(re.search(prefix + re.escape(kw) + suffix, haystack_lower))
    return kw in haystack_lower


def _match_pattern_spec(method: str, concepts: list[str], prompt: str) -> _PatternSpec | None:
    raw_haystack = normalized(" ".join([method, *concepts, prompt[:600]]))
    haystack = raw_haystack.lower()
    if not haystack:
        return None
    for spec in _PATTERN_SPECS:
        if any(_keyword_hit(kw, haystack, raw_haystack) for kw in spec.keywords):
            return spec
    return None


def _build_generic_spec(method: str, concepts: list[str], prompt: str, language: StudyLanguage) -> _PatternSpec:
    clean_method = sanitize_display_text(method or (concepts[0] if concepts else ""), max_len=60)
    if not clean_method:
        clean_method = "综合题型" if language == "zh" else "Core Exam Pattern"
    cue_sample = sanitize_display_text(prompt, max_len=72)
    slug = "gen_" + digest([clean_method.lower()])[:12]
    return _PatternSpec(
        key=slug,
        subject_family="general",
        keywords=(),
        chapter_zh=clean_method,
        chapter_en=clean_method,
        name_zh=clean_method,
        name_en=clean_method,
        see_zh=f"题干围绕「{clean_method}」设问，常见关键条件如：{cue_sample or '给定前提与目标求解量'}",
        see_en=f"Stem focuses on '{clean_method}', featuring cues like: {cue_sample or 'given conditions and target quantity'}",
        do_zh=f"先圈出已知条件与目标量，直接写出「{clean_method}」对应的核心定义式或定理前提再代入化简",
        do_en=f"Extract givens and target first, then state the governing definition/theorem for '{clean_method}' before substituting",
        pitfall_zh="切勿跳过前提条件直接套结论；代入数值前先核对符号、区间边界与量纲",
        pitfall_en="Do not apply a theorem without checking its hypotheses; verify signs, boundaries, and units before plugging numbers",
        principle_zh=f"「{clean_method}」的考场核心是先将题面条件翻译为标准定义式，再按边界约束完成等价化简。",
        principle_en=f"The key to '{clean_method}' is translating stem conditions into the canonical definition and checking boundary constraints.",
        steps_zh=(
            ("拆解已知与所求", f"圈出题干中的给定条件、变量范围以及「{clean_method}」要求的目标量", "列已知量 / 目标量清单", "核对隐含前提条件"),
            ("列出核心定理或定义式", f"写出「{clean_method}」最直接的公式或等价关系，建立主方程", "写出核心关系式", "确认定理适用条件满足"),
            ("代入化简与边界讨论", "分步完成代数/微积分运算，遇参数或分段点单独分类讨论", "逐步保留中间等式", "防止跳步引起正负号错误"),
            ("回代验算与规范作答", "将结论代回原题干检验边界值、量纲与合理性并写出最终答句", "回代检验结论一致性", "确认已回应全部小问"),
        ),
        steps_en=(
            ("Extract Givens & Goal", f"List all conditions, domains, and target quantities for '{clean_method}'", "Givens -> Target", "Check hidden constraints"),
            ("State Governing Law", f"Write the core definition or theorem for '{clean_method}'", "Core relation", "Verify preconditions hold"),
            ("Substitute & Simplify", "Carry out algebra/calculus step by step and check edge cases", "Keep intermediate lines", "Guard signs and boundaries"),
            ("Back-Check Final Answer", "Plug result back into the prompt and verify units/limits", "Sanity check", "Ensure every sub-part is answered"),
        ),
    )


@dataclass
class _Entry:
    paper: PaperCount
    origin: PaperOrigin
    item: PaperItem | None
    prompt: str
    effective_marks: float | None
    spec: _PatternSpec
    chapter_number: int | None
    chapter_label: str
    chapter_id: str


def _resolve_chapter(
    origin: PaperOrigin,
    prompt: str,
    spec: _PatternSpec,
    lessons: list[StudyLesson],
    language: StudyLanguage,
    extra_concepts: list[str] | None = None,
) -> tuple[int | None, str, str]:
    # 1. Explicit chapter label in origin.concepts (or parent concepts) or prompt header.
    explicit_nums: list[int] = []
    for concept in [*origin.concepts, *(extra_concepts or [])]:
        explicit_nums.extend(extract_chapter_numbers(concept))
    if not explicit_nums:
        explicit_nums.extend(extract_chapter_numbers(prompt[:200]))
    if explicit_nums:
        ch_num = explicit_nums[0]
        # Match syllabus lesson title if available.
        matched_lesson = next(
            (
                lesson
                for idx, lesson in enumerate(lessons, 1)
                if idx == ch_num or ch_num in extract_chapter_numbers(lesson.title)
            ),
            None,
        )
        if matched_lesson:
            title = sanitize_display_text(matched_lesson.title, max_len=64)
            if not extract_chapter_numbers(title):
                prefix = f"第 {ch_num} 章 · " if language == "zh" else f"Chapter {ch_num} · "
                title = prefix + title
            return ch_num, title, f"ch-{ch_num}"
        spec_title = spec.chapter_zh if language == "zh" else spec.chapter_en
        label = (
            f"第 {ch_num} 章 · {spec_title}"
            if language == "zh"
            else f"Chapter {ch_num} · {spec_title}"
        )
        return ch_num, label, f"ch-{ch_num}"

    # 2. Match against course syllabus lessons by topic/title keywords.
    haystack = normalized(" ".join([origin.method, *origin.concepts, prompt[:400]])).lower()
    for idx, lesson in enumerate(lessons, 1):
        tokens = [
            tok.lower()
            for tok in [lesson.title, *lesson.topics]
            if len(tok.strip()) >= 2
        ]
        # Also break out Chinese/English phrases inside lesson title after chapter prefix.
        stripped = _CHAPTER_LABEL_RE.sub("", lesson.title).strip(" ·:：-—")
        if len(stripped) >= 2:
            tokens.append(stripped.lower())
        if any(tok in haystack for tok in tokens):
            ch_nums = extract_chapter_numbers(lesson.title)
            ch_num = ch_nums[0] if ch_nums else idx
            title = sanitize_display_text(lesson.title, max_len=64)
            if not extract_chapter_numbers(title):
                prefix = f"第 {ch_num} 章 · " if language == "zh" else f"Chapter {ch_num} · "
                title = prefix + title
            return ch_num, title, f"ch-{ch_num}"

    # 3. Canonical module label from matched pattern spec.
    label = spec.chapter_zh if language == "zh" else spec.chapter_en
    return None, sanitize_display_text(label, max_len=64), f"topic-{spec.key}"


def _effective_item_marks(
    edition: PaperEdition | None, origin: PaperOrigin
) -> float | None:
    if origin.marks is not None:
        return float(origin.marks)
    if edition is None:
        return None
    by_id = {item.item_id: item for item in edition.items}
    item = by_id.get(origin.item_id)
    if not item:
        return None
    if item.marks is not None:
        return float(item.marks)
    # If parent carries the block marks and siblings have no individual marks,
    # allocate proportionally for chapter score-weight visualization without
    # altering PaperCount.total_marks.
    if item.parent_id and (parent := by_id.get(item.parent_id)) and parent.marks is not None:
        siblings = [row for row in edition.items if row.parent_id == parent.item_id]
        unscored = [row for row in siblings if row.marks is None]
        scored_sum = sum(row.marks for row in siblings if row.marks is not None)
        remaining = max(0.0, float(parent.marks) - scored_sum)
        if unscored and remaining > 0:
            return round(remaining / len(unscored), 2)
    return None


def _collect_entries(
    papers: list[PaperCount],
    editions: dict[str, PaperEdition],
    outline: StudyOutline | None,
    language: StudyLanguage,
) -> list[_Entry]:
    lessons = list(outline.lessons) if outline else []
    # Prefer reviewed non-duplicate exam papers; fall back to available assignments if none.
    primary = [
        p for p in papers if p.available and p.version and not p.duplicate_of and p.role == "paper"
    ]
    if not any(p.origins for p in primary):
        primary = [p for p in papers if p.available and p.version and not p.duplicate_of]
    entries: list[_Entry] = []
    for paper in primary:
        edition = editions.get(paper.material_id)
        by_id = {item.item_id: item for item in edition.items} if edition else {}
        for origin in paper.origins:
            item = by_id.get(origin.item_id)
            prompt = item.prompt if item else origin.prompt_excerpt
            parent_item = by_id[item.parent_id] if item and item.parent_id and item.parent_id in by_id else None
            parent_prompt = parent_item.prompt if parent_item else ""
            full_prompt = f"{parent_prompt}\n{prompt}".strip() if parent_prompt else prompt
            spec = _match_pattern_spec(origin.method, origin.concepts, full_prompt)
            if spec is None:
                spec = _build_generic_spec(origin.method, origin.concepts, full_prompt, language)
            ch_num, ch_label, ch_id = _resolve_chapter(
                origin,
                full_prompt,
                spec,
                lessons,
                language,
                extra_concepts=parent_item.concepts if parent_item else None,
            )
            entries.append(
                _Entry(
                    paper=paper,
                    origin=origin,
                    item=item,
                    prompt=full_prompt,
                    effective_marks=_effective_item_marks(edition, origin),
                    spec=spec,
                    chapter_number=ch_num,
                    chapter_label=ch_label,
                    chapter_id=ch_id,
                )
            )
    return entries


def _make_anchor(entry: _Entry) -> PlaybookAnchor:
    box = entry.origin.region_box
    if box is None and entry.item and entry.item.regions:
        box = list(entry.item.regions[0].box)
    return PlaybookAnchor(
        material_id=entry.paper.material_id,
        revision=entry.paper.revision,
        version=entry.origin.version,
        item_id=entry.origin.item_id,
        paper_title=sanitize_display_text(entry.paper.title, max_len=80),
        year=entry.paper.year,
        number=entry.origin.number,
        page=entry.origin.page,
        region_box=box,
        marks=entry.effective_marks,
        prompt_excerpt=sanitize_display_text(entry.prompt, max_len=200),
    )


def _blind_stem_preview(prompt: str) -> str:
    """Strip explicit question numbers, chapter-title banners, and point tags so Step-0 stays spoiler-free."""
    lines = [line.strip() for line in (prompt or "").splitlines() if line.strip()]
    if not lines:
        return ""
    first = _BLIND_PREFIX_RE.sub("", lines[0]).lstrip(".．、)）:： ").strip()
    if _BLIND_CHAPTER_HEAD_RE.match(first):
        remainder = _BLIND_CHAPTER_HEAD_RE.sub("", first)
        remainder = _BLIND_MARKS_RE.sub("", remainder).strip(" ·:：-—")
        if remainder:
            lines[0] = remainder
        elif len(lines) > 1:
            lines = lines[1:]
        else:
            lines[0] = _BLIND_MARKS_RE.sub("", first).strip()
    else:
        lines[0] = _BLIND_MARKS_RE.sub("", first).strip()
    candidate = sanitize_display_text(" ".join(lines), max_len=260)
    if len(candidate) >= 12:
        return candidate
    return sanitize_display_text(prompt, max_len=260)


def _extract_cue_highlight(entry: _Entry, language: StudyLanguage) -> str:
    # Search inside spoiler-scrubbed stem first so cue never grabs "3. 第3章 ... [32分]".
    blind = _blind_stem_preview(entry.prompt)
    norm = normalized(blind or entry.prompt)
    for kw in entry.spec.keywords:
        m = re.search(re.escape(kw), norm, re.I)
        if m:
            start = max(0, m.start() - 12)
            prefix = norm[start : m.start()]
            # Snap start past any sentence/clause delimiter so cues don't begin with "-)=0。"
            sep = re.search(r"[。！？;；，,]\s*|\.\s+", prefix)
            if sep:
                start = start + sep.end()
            elif start > 0:
                ws = re.search(r"\s+", prefix)
                if ws and start + ws.end() <= m.start():
                    start = start + ws.end()
            end = min(len(norm), m.end() + 18)
            snippet = norm[start:end].lstrip("。！？;；，,：:.-—)）]】 ")
            return sanitize_display_text(snippet or norm[m.start() : end], max_len=64)
    return sanitize_display_text(
        entry.origin.method or (entry.spec.name_zh if language == "zh" else entry.spec.name_en),
        max_len=64,
    )


def _chapter_matches_adjustment(
    chapter_num: int | None,
    label: str,
    entries: list[_Entry],
    target_chapters: list[int],
    target_keywords: list[str],
) -> bool:
    if chapter_num is not None and chapter_num in target_chapters:
        return True
    if not target_keywords:
        return False
    corpus = normalized(
        " ".join(
            [
                label,
                *(e.origin.method for e in entries),
                *(c for e in entries for c in e.origin.concepts),
                *(e.spec.name_zh for e in entries),
                *(e.spec.name_en for e in entries),
                *(kw for e in entries for kw in e.spec.keywords),
            ]
        )
    ).lower()
    for kw in target_keywords:
        clean = normalized(kw).lower()
        if clean and clean in corpus:
            return True
    return False


def _allocate_time(
    weights: list[ChapterScoreWeight],
    *,
    days_budget: int | None,
    daily_minutes: int | None,
) -> None:
    days = days_budget if days_budget is not None and days_budget > 0 else 7
    per_day = daily_minutes if daily_minutes is not None and daily_minutes > 0 else 60
    total_minutes = days * per_day
    active = [w for w in weights if w.status != "skipped"]
    if not active:
        for w in weights:
            w.allocated_minutes = 0
            w.allocated_days = 0.0
        return
    raw_scores = [
        max(0.05, (w.mark_share if w.mark_share > 0 else 0.1) * max(w.weight_multiplier, 0.2))
        for w in active
    ]
    denom = sum(raw_scores) or 1.0
    for w in weights:
        if w.status == "skipped":
            w.allocated_minutes = 0
            w.allocated_days = 0.0
    for w, score in zip(active, raw_scores, strict=True):
        share = score / denom
        mins = max(15, int(round(total_minutes * share / 5.0) * 5))
        w.allocated_minutes = mins
        w.allocated_days = round(days * share, 1)


def _build_triage_deck(
    entries: list[_Entry],
    chapter_weights: list[ChapterScoreWeight],
    language: StudyLanguage,
) -> list[RecognitionDrillItem]:
    if not entries:
        return []
    weight_by_chapter = {w.chapter_id: w for w in chapter_weights}
    # Pool of distinct candidate patterns from course + same subject family.
    course_specs: dict[str, _PatternSpec] = {}
    families: set[str] = set()
    for entry in entries:
        course_specs[entry.spec.key] = entry.spec
        families.add(entry.spec.subject_family)
    non_general_families = families - {"general"}
    if non_general_families:
        supplemental = [
            spec
            for spec in _PATTERN_SPECS
            if spec.key not in course_specs and spec.subject_family in non_general_families
        ]
        if len(course_specs) + len(supplemental) < 4:
            supplemental.extend(
                spec
                for spec in _PATTERN_SPECS
                if spec.key not in course_specs and spec not in supplemental
            )
    else:
        supplemental = [
            spec for spec in _GENERAL_DISTRACTOR_SPECS if spec.key not in course_specs
        ]
    all_specs = list(course_specs.values()) + supplemental

    # Prefer ready, non-skipped items sorted by chapter priority & marks.
    skipped_ids = {w.chapter_id for w in chapter_weights if w.status == "skipped"}
    candidates = [e for e in entries if e.chapter_id not in skipped_ids]
    if not candidates:
        candidates = list(entries)

    def _rank(entry: _Entry):
        cw = weight_by_chapter.get(entry.chapter_id)
        status_rank = 0 if cw and cw.status == "focus" else 1
        share = cw.mark_share if cw else 0.0
        marks = entry.effective_marks or 0.0
        return (not entry.origin.ready, status_rank, -share, -marks, entry.origin.page)

    ranked = sorted(candidates, key=_rank)
    seen_identities: set[str] = set()
    deck: list[RecognitionDrillItem] = []

    for entry in ranked:
        if entry.origin.identity in seen_identities:
            continue
        seen_identities.add(entry.origin.identity)
        cw = weight_by_chapter.get(entry.chapter_id)
        spec = entry.spec
        correct_name = spec.name_zh if language == "zh" else spec.name_en
        correct_move = spec.do_zh if language == "zh" else spec.do_en
        cue = _extract_cue_highlight(entry, language)
        pitfall = spec.pitfall_zh if language == "zh" else spec.pitfall_en
        see_cue = spec.see_zh if language == "zh" else spec.see_en

        if spec.subject_family == "general":
            pool = [s for s in course_specs.values() if s.key != spec.key] + [
                s for s in _GENERAL_DISTRACTOR_SPECS if s.key != spec.key
            ]
            distractors = pool[:3]
        else:
            distractors = [s for s in all_specs if s.key != spec.key][:3]
        raw_options: list[RecognitionDrillOption] = [
            RecognitionDrillOption(
                option_id=f"opt_{digest([entry.origin.item_id, spec.key])[:10]}",
                pattern_name=correct_name,
                first_move=correct_move,
                is_correct=True,
                distractor_reason="",
            )
        ]
        for other in distractors:
            other_name = other.name_zh if language == "zh" else other.name_en
            other_move = other.do_zh if language == "zh" else other.do_en
            other_cue = other.see_zh if language == "zh" else other.see_en
            reason = (
                f"「{other_name}」通常对应题干特征：{other_cue}；而本题关键线索是「{cue}」。"
                if language == "zh"
                else f"'{other_name}' targets cues like: {other_cue}; this stem hinges on '{cue}'."
            )
            raw_options.append(
                RecognitionDrillOption(
                    option_id=f"opt_{digest([entry.origin.item_id, other.key])[:10]}",
                    pattern_name=other_name,
                    first_move=other_move,
                    is_correct=False,
                    distractor_reason=reason,
                )
            )
        # Deterministic shuffle so the right answer isn't always first.
        raw_options.sort(key=lambda o: digest([entry.origin.item_id, o.option_id]))
        drill_id = "drill_" + digest([entry.paper.material_id, entry.origin.item_id])[:16]
        explanation = (
            f"核心线索「{cue}」命中【{correct_name}】（{see_cue}）。考场第一反应：{correct_move}。防坑：{pitfall}"
            if language == "zh"
            else f"Cue '{cue}' identifies [{correct_name}] ({see_cue}). Opening move: {correct_move}. Pitfall: {pitfall}"
        )
        weight_score = round(
            (cw.mark_share * 100.0 if cw else 10.0)
            * (cw.weight_multiplier if cw else 1.0)
            + (entry.effective_marks or 0.0),
            2,
        )
        deck.append(
            RecognitionDrillItem(
                drill_id=drill_id,
                anchor=_make_anchor(entry),
                chapter_label=entry.chapter_label,
                stem_preview=_blind_stem_preview(entry.prompt)
                or (
                    f"{entry.paper.title} · 第 {entry.origin.number} 题"
                    if language == "zh"
                    else f"{entry.paper.title} · Question {entry.origin.number}"
                ),
                marks=entry.effective_marks,
                weight_score=max(0.1, weight_score),
                recommended_seconds=3,
                correct_pattern=correct_name,
                correct_first_move=correct_move,
                cue_highlight=cue,
                options=raw_options,
                explanation=explanation,
            )
        )
        if len(deck) >= 16:
            break
    return deck


def build_exam_playbook_bundle(
    *,
    course_title: str,
    papers: list[PaperCount],
    editions: dict[str, PaperEdition],
    outline: StudyOutline | None = None,
    adjustment: PlanAdjustmentState | None = None,
    default_daily_minutes: int | None = None,
    days_left: int | None = None,
    language: StudyLanguage = "zh",
) -> tuple[list[ChapterScoreWeight], ExamDiagnosticReport | None, ExamPlaybook | None]:
    """Aggregate exam papers into chapter score weights, diagnostic report, and 3-pane Playbook."""
    entries = _collect_entries(papers, editions, outline, language)
    if not entries:
        return [], None, None

    grouped: dict[str, list[_Entry]] = defaultdict(list)
    chapter_meta: dict[str, tuple[int | None, str]] = {}
    for entry in entries:
        grouped[entry.chapter_id].append(entry)
        chapter_meta[entry.chapter_id] = (entry.chapter_number, entry.chapter_label)

    total_scored_marks = sum(e.effective_marks or 0.0 for e in entries)
    scored_count = sum(1 for e in entries if e.effective_marks is not None)
    unscored_count = len(entries) - scored_count
    total_questions = len(entries)

    chapter_weights: list[ChapterScoreWeight] = []
    playbook_chapters: list[PlaybookChapter] = []

    for ch_id, ch_entries in grouped.items():
        ch_num, ch_label = chapter_meta[ch_id]
        ch_marks = round(sum(e.effective_marks or 0.0 for e in ch_entries), 2)
        if total_scored_marks > 0:
            share = round(ch_marks / total_scored_marks, 4)
        else:
            share = round(len(ch_entries) / max(1, total_questions), 4)
        share = max(0.0, min(1.0, share))
        paper_occ = len({e.paper.material_id for e in ch_entries})

        status = "normal"
        multiplier = 1.0
        if adjustment:
            is_skipped = _chapter_matches_adjustment(
                ch_num, ch_label, ch_entries, adjustment.skipped_chapters, adjustment.skipped_keywords
            )
            is_boosted = _chapter_matches_adjustment(
                ch_num, ch_label, ch_entries, adjustment.boosted_chapters, adjustment.boosted_keywords
            )
            if is_boosted:
                status = "focus"
                multiplier = 1.8
            elif is_skipped:
                status = "skipped"
                multiplier = 0.0

        if status == "skipped":
            priority = "low"
        elif status == "focus" or share >= 0.25:
            priority = "high"
        elif share >= 0.12:
            priority = "medium"
        else:
            priority = "low"

        # Group chapter entries by pattern spec for mother questions, recognition rules, and SOPs.
        by_spec: dict[str, list[_Entry]] = defaultdict(list)
        for e in ch_entries:
            by_spec[e.spec.key].append(e)

        mother_questions: list[MotherQuestionSummary] = []
        rules: list[RecognitionRule] = []
        sops: list[SopTemplate] = []

        ordered_specs = sorted(
            by_spec.items(),
            key=lambda kv: (
                -sum(x.effective_marks or 0.0 for x in kv[1]),
                -len(kv[1]),
                kv[0],
            ),
        )

        for spec_key, spec_entries in ordered_specs:
            spec = spec_entries[0].spec
            rep = max(
                spec_entries,
                key=lambda x: (x.origin.ready, x.effective_marks or 0.0, x.paper.year or 0),
            )
            rep_anchor = _make_anchor(rep)
            spec_marks = round(sum(x.effective_marks or 0.0 for x in spec_entries), 2)
            pattern_name = spec.name_zh if language == "zh" else spec.name_en

            mother_questions.append(
                MotherQuestionSummary(
                    item_id=rep.origin.item_id,
                    material_id=rep.paper.material_id,
                    revision=rep.paper.revision,
                    version=rep.origin.version,
                    paper_title=rep_anchor.paper_title,
                    year=rep.paper.year,
                    number=rep.origin.number,
                    page=rep.origin.page,
                    region_box=rep_anchor.region_box,
                    method=pattern_name,
                    marks=rep.effective_marks,
                    frequency=len(spec_entries),
                    prompt_excerpt=rep_anchor.prompt_excerpt,
                )
            )

            rules.append(
                RecognitionRule(
                    rule_id=f"rule_{digest([ch_id, spec_key])[:12]}",
                    pattern_name=pattern_name,
                    see_cue=spec.see_zh if language == "zh" else spec.see_en,
                    do_action=spec.do_zh if language == "zh" else spec.do_en,
                    pitfall=spec.pitfall_zh if language == "zh" else spec.pitfall_en,
                    frequency=len(spec_entries),
                    marks_total=spec_marks,
                    anchors=[_make_anchor(x) for x in spec_entries[:6]],
                )
            )

            raw_steps = spec.steps_zh if language == "zh" else spec.steps_en
            sop_steps = [
                SopStep(
                    step_number=idx,
                    title=title,
                    action=action,
                    formula_hint=formula,
                    checkpoint=checkpoint,
                )
                for idx, (title, action, formula, checkpoint) in enumerate(raw_steps, 1)
            ]
            cue = _extract_cue_highlight(rep, language)
            if language == "zh":
                walkthrough = [
                    f"审题定位：从第 {rep.origin.number} 题（第 {rep.origin.page} 页）抓到线索「{cue}」，锁定母题【{pattern_name}】。",
                    f"起手立式：{spec.do_zh}",
                    f"关键核验：{raw_steps[2][1]}（防坑：{spec.pitfall_zh}）",
                    f"收口验算：{raw_steps[3][1]}，确认结果形式与题干所求完全一致。",
                ]
                takeaway = f"见到「{cue}」立即触发【{pattern_name}】四步 SOP；{spec.pitfall_zh}"
            else:
                walkthrough = [
                    f"Spot cue: Question {rep.origin.number} (p.{rep.origin.page}) triggers '{cue}' -> [{pattern_name}].",
                    f"Opening move: {spec.do_en}",
                    f"Key check: {raw_steps[2][1]} (Pitfall: {spec.pitfall_en})",
                    f"Wrap & verify: {raw_steps[3][1]} against the asked quantity.",
                ]
                takeaway = f"Seeing '{cue}' triggers the 4-step [{pattern_name}] SOP; {spec.pitfall_en}"

            sops.append(
                SopTemplate(
                    template_id=f"sop_{digest([ch_id, spec_key])[:12]}",
                    pattern_name=pattern_name,
                    core_principle=spec.principle_zh if language == "zh" else spec.principle_en,
                    steps=sop_steps,
                    worked_example=SopWorkedExample(
                        anchor=rep_anchor,
                        question_stem=sanitize_display_text(rep.prompt, max_len=360)
                        or rep_anchor.prompt_excerpt
                        or pattern_name,
                        step_walkthrough=walkthrough,
                        key_takeaway=takeaway,
                    ),
                )
            )

        chapter_weights.append(
            ChapterScoreWeight(
                chapter_id=ch_id,
                chapter_number=ch_num,
                label=ch_label,
                total_marks=ch_marks,
                mark_share=share,
                question_count=len(ch_entries),
                paper_occurrences=paper_occ,
                priority=priority,
                status=status,
                weight_multiplier=multiplier,
                mother_questions=mother_questions[:5],
            )
        )
        playbook_chapters.append(
            PlaybookChapter(
                chapter_id=ch_id,
                chapter_number=ch_num,
                title=ch_label,
                total_marks=ch_marks,
                mark_share=share,
                question_count=len(ch_entries),
                priority=priority,
                status=status,
                recognition_rules=rules,
                sop_templates=sops,
            )
        )

    def _chapter_sort_key(w: ChapterScoreWeight):
        status_order = {"focus": 0, "normal": 1, "skipped": 2}[w.status]
        return (status_order, -w.mark_share, -w.question_count, w.chapter_number or 999, w.label)

    chapter_weights.sort(key=_chapter_sort_key)
    effective_days = (
        adjustment.days_limit
        if adjustment and adjustment.days_limit is not None
        else days_left
    )
    effective_daily = (
        adjustment.daily_minutes
        if adjustment and adjustment.daily_minutes is not None
        else default_daily_minutes
    )
    _allocate_time(chapter_weights, days_budget=effective_days, daily_minutes=effective_daily)

    weight_order = {w.chapter_id: idx for idx, w in enumerate(chapter_weights)}
    weight_map = {w.chapter_id: w for w in chapter_weights}
    for ch in playbook_chapters:
        ch.allocated_minutes = weight_map[ch.chapter_id].allocated_minutes
    playbook_chapters.sort(key=lambda ch: weight_order[ch.chapter_id])

    top_focus = [w.label for w in chapter_weights if w.status != "skipped"][:3]
    highest = max(
        chapter_weights,
        key=lambda w: (w.total_marks, w.mark_share, w.question_count),
    )
    pct = int(round(highest.mark_share * 100))
    if language == "zh":
        focus_tail = (
            f"建议优先攻克：{'、'.join(top_focus)}。"
            if top_focus
            else "当前全部章节均已跳过，可点击「恢复默认权重」或重新输入冲刺指令。"
        )
        if total_scored_marks > 0:
            summary = (
                f"已拆解 {len(entries)} 道真题（累计 {total_scored_marks:g} 分），"
                f"最高权重为「{highest.label}」（{highest.total_marks:g} 分 / 占 {pct}%）。"
                f"{focus_tail}"
            )
        else:
            summary = (
                f"已拆解 {len(entries)} 道真题（暂未标全分值，按频次加权），"
                f"最高频章节为「{highest.label}」（占 {pct}%）。{focus_tail}"
            )
    else:
        focus_tail = (
            f"Priority focus: {', '.join(top_focus)}."
            if top_focus
            else "All chapters are currently skipped; reset weights or update your sprint directive."
        )
        if total_scored_marks > 0:
            summary = (
                f"Analyzed {len(entries)} exam items ({total_scored_marks:g} pts total). "
                f"Top weight: {highest.label} ({highest.total_marks:g} pts / {pct}%). "
                f"{focus_tail}"
            )
        else:
            summary = (
                f"Analyzed {len(entries)} exam items (weighted by frequency). "
                f"Top cluster: {highest.label} ({pct}%). {focus_tail}"
            )

    diagnostic = ExamDiagnosticReport(
        total_scored_marks=round(total_scored_marks, 2),
        scored_question_count=scored_count,
        unscored_question_count=unscored_count,
        top_focus_chapters=top_focus,
        priority_summary=summary,
        adjustment_note=adjustment.summary if adjustment else "",
        days_budget=effective_days,
        daily_minutes=effective_daily,
    )

    triage_deck = _build_triage_deck(entries, chapter_weights, language)
    playbook = ExamPlaybook(
        course_title=sanitize_display_text(course_title, max_len=100),
        total_marks=round(total_scored_marks, 2),
        chapter_count=len(playbook_chapters),
        chapters=playbook_chapters,
        triage_deck=triage_deck,
    )
    return chapter_weights, diagnostic, playbook


# ---- Natural Language Plan Adjustment ----

_SKIP_CLAUSE_RE = re.compile(
    r"(?:都会了|已掌握|会了|不考|不复习|跳过|略过|排除|去掉|移除|\bskip\b|\bomit\b|\bexclude\b|\balready know\b|\bmastered\b)",
    re.I,
)
_BOOST_CLAUSE_RE = re.compile(
    r"(?:把重心放到|重心放到|重心放在|重心放|重点(?:复习|放在|放|看|练|攻克|突破|突击)?|优先(?:复习|看|练)?|加权|加倍|主攻|多练|突击|集中(?:在|于)?|\bfocus(?:\s+\w+){0,2}\s+on\b|\bprioritize\b|\bemphasize\b|\bweight\b|\bdouble\b)",
    re.I,
)
_TOP_CHAPTER_RE = re.compile(
    r"(?:最高分(?:的)?(?:章节|模块)?|分值最高(?:的)?(?:章节|模块)?|权重最高(?:的)?(?:章节|模块)?|高频(?:核心)?章节|"
    r"\b(?:top|highest)[- ]?(?:weighted|scoring|yield)\s+chapters?\b|"
    r"\bhighest\s+(?:weight|score)\s+chapters?\b)",
    re.I,
)
_DAYS_RE = re.compile(
    r"(?:只有|还剩|剩(?:下|余)?|冲刺|还有|仅剩|within|only|left|for)?\s*"
    r"([一二三四五六七八九十两\d]{1,3})\s*(?:天|日|days?)(?:\s*(?:时间|冲刺|复习|left|remaining))?",
    re.I,
)
_DAILY_MINS_RE = re.compile(
    r"(?:每天|每日|daily|per day)?\s*(\d{2,3})\s*(?:分钟|minutes?|mins?)(?:\s*(?:每天|每日|daily|per day|/day))?",
    re.I,
)
_DAILY_HOURS_RE = re.compile(
    r"(?:(?:每天|每日|daily|per day)\s*([一二三四五六七八九十两\d](?:\.\d)?)\s*(?:个?小时|hours?|hrs?)"
    r"|([一二三四五六七八九十两\d](?:\.\d)?)\s*(?:个?小时|hours?|hrs?)\s*(?:每天|每日|daily|per day|/day))",
    re.I,
)
_NOISE_PHRASES_RE = re.compile(
    r"(?:我都会了|都会了|已掌握|会了|不考|不复习|跳过|略过|排除|去掉|移除|"
    r"把重心放到|重心放到|重心放在|重心放|重点复习|重点放在|重点放|重点看|重点练|重点攻克|重点突破|重点突击|重点|"
    r"优先复习|优先看|优先练|优先|加权|加倍|主攻|多练|突击|集中在|集中于|放到前面|放前面|靠前|只看|只有|还剩|还有|仅剩|冲刺|时间|"
    r"\bskip\b|\bomit\b|\bexclude\b|\balready know\b|\bmastered\b|\bfocus(?:\s+\w+){0,2}\s+on\b|\bprioritize\b|\bemphasize\b|\bdouble\b|\bheavily\b|\bonly\b|\bleft\b|\bremaining\b|\bthe\b|\bwith\b|\bper day\b|\bdaily\b)",
    re.I,
)


def _extract_topic_keywords(clause: str) -> list[str]:
    stripped = _CHAPTER_EXPR_RE.sub(" ", clause)
    stripped = _CHAPTER_LABEL_RE.sub(" ", stripped)
    stripped = _TOP_CHAPTER_RE.sub(" ", stripped)
    stripped = _DAYS_RE.sub(" ", stripped)
    stripped = _DAILY_MINS_RE.sub(" ", stripped)
    stripped = _DAILY_HOURS_RE.sub(" ", stripped)
    stripped = _NOISE_PHRASES_RE.sub(" ", stripped)
    parts = re.split(r"[、,，和与及/]|(?:\b(?:and|but|while|yet|however)\b)|&|但是|但|不过|而且|并且|同时", stripped, flags=re.I)
    keywords: list[str] = []
    for part in parts:
        cleaned = re.sub(r"^[的了把给在到对将请要但]+|[的了呢吧啊呀但。！!？?]+$", "", part.strip()).strip()
        if len(cleaned) >= 2 and cleaned not in keywords:
            keywords.append(cleaned[:48])
    return keywords


def parse_natural_plan_adjustment(
    *,
    body: PlanAdjustmentInput,
    course_title: str,
    papers: list[PaperCount],
    editions: dict[str, PaperEdition],
    outline: StudyOutline | None,
    default_daily_minutes: int | None,
    days_left: int | None,
) -> PlanAdjustmentState:
    """Parse a natural-language study plan directive into structured chapter weights and reordered tasks."""
    raw = unicodedata.normalize("NFKC", body.instruction or "").strip()
    if not raw:
        raise StudyError("plan_instruction_empty", 422)

    skipped_chapters: list[int] = []
    skipped_keywords: list[str] = []
    boosted_chapters: list[int] = []
    boosted_keywords: list[str] = []
    boost_top_chapter = False
    days_limit: int | None = None
    daily_minutes: int | None = None

    def _add_targets(segment: str, *, mode: str) -> None:
        nonlocal boost_top_chapter
        if mode == "boost" and _TOP_CHAPTER_RE.search(segment):
            boost_top_chapter = True
        target_ch = boosted_chapters if mode == "boost" else skipped_chapters
        target_kw = boosted_keywords if mode == "boost" else skipped_keywords
        for n in extract_chapter_numbers(segment):
            if n not in target_ch:
                target_ch.append(n)
        for kw in _extract_topic_keywords(segment):
            if kw not in target_kw:
                target_kw.append(kw)

    clauses = [c.strip() for c in re.split(r"[，,。；;\n]+", raw) if c.strip()]
    for clause in clauses:
        if m_days := _DAYS_RE.search(clause):
            parsed_days = _parse_cn_or_arabic_int(m_days.group(1))
            if parsed_days and 1 <= parsed_days <= 365:
                days_limit = parsed_days
        if m_mins := _DAILY_MINS_RE.search(clause):
            val = int(m_mins.group(1))
            if 10 <= val <= 720:
                daily_minutes = val
        elif m_hrs := _DAILY_HOURS_RE.search(clause):
            tok = m_hrs.group(1) or m_hrs.group(2)
            hrs = float(tok) if re.fullmatch(r"\d+(?:\.\d)?", tok) else float(_parse_cn_or_arabic_int(tok) or 0)
            mins = int(round(hrs * 60))
            if 10 <= mins <= 720:
                daily_minutes = mins

        m_skip = _SKIP_CLAUSE_RE.search(clause)
        m_boost = _BOOST_CLAUSE_RE.search(clause)

        if m_boost and not m_skip:
            _add_targets(clause, mode="boost")
        elif m_skip and not m_boost:
            _add_targets(clause, mode="skip")
        elif m_skip and m_boost:
            # Split around whichever directive appears second so both skip-then-boost
            # and boost-then-skip single clauses route cleanly.
            if m_skip.start() < m_boost.start():
                _add_targets(clause[: m_boost.start()], mode="skip")
                _add_targets(clause[m_boost.start() :], mode="boost")
            else:
                _add_targets(clause[: m_skip.start()], mode="boost")
                _add_targets(clause[m_skip.start() :], mode="skip")

    if boost_top_chapter:
        baseline_weights, _, _ = build_exam_playbook_bundle(
            course_title=course_title,
            papers=papers,
            editions=editions,
            outline=outline,
            adjustment=None,
            default_daily_minutes=daily_minutes or default_daily_minutes,
            days_left=days_limit if days_limit is not None else days_left,
            language=body.language,
        )
        if baseline_weights:
            top_w = max(
                baseline_weights,
                key=lambda w: (w.total_marks, w.mark_share, w.question_count),
            )
            if top_w.chapter_number is not None:
                if top_w.chapter_number not in boosted_chapters:
                    boosted_chapters.append(top_w.chapter_number)
            elif top_w.label and top_w.label not in boosted_keywords:
                boosted_keywords.append(top_w.label)

    if not any([skipped_chapters, skipped_keywords, boosted_chapters, boosted_keywords, days_limit, daily_minutes]):
        raise StudyError("plan_instruction_unrecognized", 422)

    # Build provisional adjustment state, then run chapter aggregation & task reordering.
    provisional = PlanAdjustmentState(
        instruction=raw,
        skipped_chapters=skipped_chapters,
        skipped_keywords=skipped_keywords,
        boosted_chapters=boosted_chapters,
        boosted_keywords=boosted_keywords,
        days_limit=days_limit,
        daily_minutes=daily_minutes,
        chapter_plan=[],
        reordered_task_sources=[],
        summary="",
        updated_at=time.time(),
    )
    weights, _, _ = build_exam_playbook_bundle(
        course_title=course_title,
        papers=papers,
        editions=editions,
        outline=outline,
        adjustment=provisional,
        default_daily_minutes=daily_minutes or default_daily_minutes,
        days_left=days_limit if days_limit is not None else days_left,
        language=body.language,
    )
    entries = _collect_entries(papers, editions, outline, body.language)
    weight_map = {w.chapter_id: w for w in weights}

    # Build deduplicated reordered ready task sources (focus first, normal second, skipped omitted).
    ready_entries = [e for e in entries if e.origin.ready]
    active_entries = [
        e for e in ready_entries if weight_map.get(e.chapter_id) and weight_map[e.chapter_id].status != "skipped"
    ]
    if not active_entries:
        active_entries = ready_entries

    def _task_sort(e: _Entry):
        w = weight_map.get(e.chapter_id)
        rank = {"focus": 0, "normal": 1, "skipped": 2}[w.status] if w else 1
        return (rank, -(w.mark_share if w else 0.0), -(e.effective_marks or 0.0), e.origin.page)

    seen_identities: set[str] = set()
    reordered: list[AttemptSource] = []
    for e in sorted(active_entries, key=_task_sort):
        if e.origin.identity in seen_identities:
            continue
        seen_identities.add(e.origin.identity)
        reordered.append(
            AttemptSource(
                material_id=e.origin.material_id,
                revision=e.origin.revision,
                version=e.origin.version,
                item_id=e.origin.item_id,
            )
        )

    chapter_plan = [
        AdjustedChapterPlan(
            chapter_id=w.chapter_id,
            chapter_number=w.chapter_number,
            label=w.label,
            status=w.status,
            weight_multiplier=w.weight_multiplier,
            mark_share=w.mark_share,
            allocated_minutes=w.allocated_minutes,
            allocated_days=w.allocated_days,
        )
        for w in weights
    ]

    summary_parts: list[str] = []
    if body.language == "zh":
        if skipped_chapters or skipped_keywords:
            items = [*(f"第{n}章" for n in skipped_chapters), *skipped_keywords]
            summary_parts.append(f"已跳过：{'、'.join(items)}")
        if boosted_chapters or boosted_keywords:
            items = [*(f"第{n}章" for n in boosted_chapters), *boosted_keywords]
            summary_parts.append(f"已加权主攻：{'、'.join(items)}")
        if days_limit is not None:
            summary_parts.append(f"按 {days_limit} 天冲刺重算时间预算")
        if daily_minutes is not None:
            summary_parts.append(f"每日 {daily_minutes} 分钟")
        summary = "；".join(summary_parts) + "。"
    else:
        if skipped_chapters or skipped_keywords:
            items = [*(f"Chapter {n}" for n in skipped_chapters), *skipped_keywords]
            summary_parts.append(f"Skipped: {', '.join(items)}")
        if boosted_chapters or boosted_keywords:
            items = [*(f"Chapter {n}" for n in boosted_chapters), *boosted_keywords]
            summary_parts.append(f"Prioritized: {', '.join(items)}")
        if days_limit is not None:
            summary_parts.append(f"Rebalanced for {days_limit} day(s)")
        if daily_minutes is not None:
            summary_parts.append(f"{daily_minutes} min/day")
        summary = "; ".join(summary_parts) + "."

    return provisional.model_copy(
        update={
            "chapter_plan": chapter_plan,
            "reordered_task_sources": reordered,
            "summary": summary,
        }
    )


def grade_recognition_submission(
    *,
    submission: SubmitRecognitionDrill,
    papers: list[PaperCount],
    editions: dict[str, PaperEdition],
    outline: StudyOutline | None,
    stats: RecognitionStats,
) -> tuple[RecognitionDrillReceipt, RecognitionStats]:
    """Deterministically grade a Step-0 '3-second pattern recognition' submission."""
    entries = _collect_entries(papers, editions, outline, submission.language)
    target = next(
        (
            e
            for e in entries
            if e.origin.material_id == submission.source.material_id
            and e.origin.revision == submission.source.revision
            and e.origin.version == submission.source.version
            and e.origin.item_id == submission.source.item_id
        ),
        None,
    )
    if target is None:
        raise StudyError("question_not_found", 404)

    spec = target.spec
    expected_pattern = spec.name_zh if submission.language == "zh" else spec.name_en
    expected_move = spec.do_zh if submission.language == "zh" else spec.do_en
    cue = _extract_cue_highlight(target, submission.language)
    pitfall = spec.pitfall_zh if submission.language == "zh" else spec.pitfall_en
    see_cue = spec.see_zh if submission.language == "zh" else spec.see_en

    selected_norm = normalized(submission.selected_pattern).lower()
    expected_variants = {
        normalized(expected_pattern).lower(),
        normalized(spec.name_zh).lower(),
        normalized(spec.name_en).lower(),
    }
    correct = selected_norm in expected_variants
    within_target = correct and submission.elapsed_ms <= 3500

    next_stats = RecognitionStats(
        streak=(stats.streak + 1) if correct else 0,
        total_checked=stats.total_checked + 1,
        total_correct=stats.total_correct + (1 if correct else 0),
        fast_correct=stats.fast_correct + (1 if within_target else 0),
    )

    sec = round(submission.elapsed_ms / 1000.0, 1)
    if submission.language == "zh":
        if correct:
            speed_note = f"耗时 {sec} 秒（3 秒内闪电认题！）" if within_target else f"耗时 {sec} 秒，认题准确。"
            feedback = f"{speed_note} 题干线索「{cue}」命中【{expected_pattern}】，起手动作：{expected_move}。注意防坑：{pitfall}"
        else:
            feedback = (
                f"你选了「{submission.selected_pattern}」，但本题关键线索「{cue}」指向【{expected_pattern}】"
                f"（{see_cue}）。正确起手式：{expected_move}。防坑：{pitfall}"
            )
    else:
        if correct:
            speed_note = f"{sec}s (under 3s snap target!)" if within_target else f"{sec}s — spot-on identification."
            feedback = f"{speed_note} Cue '{cue}' maps to [{expected_pattern}]. Opening move: {expected_move}. Pitfall: {pitfall}"
        else:
            feedback = (
                f"You picked '{submission.selected_pattern}', but cue '{cue}' signals [{expected_pattern}] "
                f"({see_cue}). Opening move: {expected_move}. Pitfall: {pitfall}"
            )

    receipt = RecognitionDrillReceipt(
        drill_id=submission.drill_id,
        correct=correct,
        within_target=within_target,
        expected_pattern=expected_pattern,
        expected_first_move=expected_move,
        cue_highlight=cue,
        feedback_reason=feedback,
        ready_for_practice=bool(target.origin.ready),
        streak=next_stats.streak,
        total_checked=next_stats.total_checked,
        total_correct=next_stats.total_correct,
    )
    return receipt, next_stats
