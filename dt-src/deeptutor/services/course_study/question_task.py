"""Identify the requested work separately from the topic of the givens.

A reading is an editable lead. Only a separate exercise compiler can
authorise an answer check. Keep excerpts in the original writing system.
"""

from __future__ import annotations

from dataclasses import dataclass
import re
import unicodedata

from .models import StudyLanguage


def normalized(text: str) -> str:
    """Match compatibility math glyphs and PDF line breaks, never solve from this."""
    return " ".join(unicodedata.normalize("NFKC", text).split())


# The phrase that requests work is more informative than a matching noun
# anywhere on the page. In particular, "given a periodic ... find the energy".
_ACTIONS = (
    (
        "setup",
        r"只(?:需|要)?(?:列|写出.{0,24}表达式)|列式(?:即可|不算)|无需求值|写出.{0,12}不(?:必|用)计算|"
        r"\bset up\b|\b(?:do not|don't|without)\s+(?:comput(?:e|ing)|evaluat(?:e|ing)|solv(?:e|ing))\b",
    ),
    (
        "proof",
        r"(?:试|请)?证(?:明|实)|求证|论证|\b(?:prove|disprove|show that|justify that|establish that)\b",
    ),
    ("contrast", r"对比|比较|辨析|区分|\b(?:compare|contrast|distinguish|differentiate between)\b"),
    (
        "diagram",
        r"画(?:出|图|一|下|示)|作(?:出|图)|绘(?:制|图|出)|描绘|草绘|示意图|"
        r"\b(?:sketch|draw|plot(?!\s+(?:shows?|depicts?|gives?|of|below|above))|graph the|illustrate)\b",
    ),
    ("count", r"有多少(?:种|个|项|组|条|对|人|种类)|(?:求|列出).{0,8}种数|\bhow many\b"),
    (
        "reason",
        r"解释|分析|说明|阐述|谈谈|简述|简析|评析|讨论|为什么|为何|描述|"
        r"\b(?:explain|describe|discuss|why|justify|analyse|analyze|interpret|evaluate the argument)\b",
    ),
    (
        "decide",
        r"判断|是否|选出|选择|下列|哪些|哪一|\b(?:whether|which|tick|circle|select|decide|choose the correct)\b",
    ),
    ("derive", r"推导|导出|推出|\bderive\b"),
    ("estimate", r"估算|估计|近似求|\b(?:estimate|approximate the)\b"),
    (
        "construct",
        r"设计|构造|制作|编写|给出.{0,10}(?:例子|反例)|\b(?:construct|design|implement|write a|make a|provide an example)\b",
    ),
    (
        "compute",
        r"(?<!要)(?:反求|求解|求出|求|算出|计算|解出|化简|积分求值)|(?:数|值|长|量|率|度|差|和)为多少|"
        r"\b(?:find|calculate|compute|solve|determine|evaluate|simplify|obtain|what (?:are|is)|give the|state the|list the)\b",
    ),
    (
        "ask",
        r"试问|请问|回答|写出|列出|给出(?!的)|还原|反推|\b(?:how (?:would|does|do|can)|identify|state|summari[sz]e|name the|recover|reconstruct)\b",
    ),
)
_VERB = re.compile("|".join(f"(?P<{name}>{pattern})" for name, pattern in _ACTIONS), re.I)
_STOP = re.compile(r"[。！？?；;]|\.(?=\s|$)|\n\s*\n")
_CONTEXT_WORDS = re.compile(
    r"^(?:\s*(?:(?:Problem|Question|Part|Exercise|Q)\s*\.?\s*|第)?(?:[（(]?\s*(?:\d{1,3}|[a-h]|[ivx]{1,5}|[一二三四五六七八九十]+)\s*(?:[）).、．:：]|题)|\d{1,3}\s+)"
    r"|\s*[\[(（]\s*\d{1,3}\s*(?:pts?|分|marks?|points?)(?::[\d,\s]+)?\s*[\]）)])\s*",
    re.I,
)
_IGNORE_VERB = re.compile(
    r"(?:the|this|that|a|an|following|accompanying|given|above|below|in the|from the)\s+$"
    r"|(?:do not|no need to|need only|not required to|without|need not|if you can)\s+$"
    r"|(?:无需|不必|不用|不要求|无需再|要求|需要|给出的|已知|下图|如下|证明过程)\s*$",
    re.I,
)
_ADMIN = re.compile(
    r"(?:\b(?:attach|staple|hand in|submit)\b.{0,64}\b(?:cheat sheet|cover page|answer sheet|formula sheet|notes page)"
    r"|\b(?:sign|print|write)\s+your\s+(?:name|student id)\b|填写(?:姓名|学号)|(?:请|务必)(?:附上|装订).{0,10}(?:表|纸))",
    re.I,
)


def administrative(text: str) -> bool:
    """Keep administrative lines visible without supplying a made-up method."""
    return bool(
        _ADMIN.search(normalized(text[:360]))
        and not re.search(
            r"[?？]|计算|证明|\b(?:calculate|solve|determine|prove|compute|find)\b", text, re.I
        )
    )


def _sentences(text: str):
    start = 0
    for stop in _STOP.finditer(text):
        yield text[start : stop.end()].strip()
        start = stop.end()
    if start < len(text):
        yield text[start:].strip()


def _requests(prompt: str):
    for sentence in _sentences(prompt):
        sentence = _CONTEXT_WORDS.sub("", sentence, count=1)
        sentence = _CONTEXT_WORDS.sub("", sentence, count=1)
        if not sentence:
            continue
        match = next(
            (
                m
                for m in _VERB.finditer(sentence)
                if not _IGNORE_VERB.search(sentence[max(0, m.start() - 38) : m.start()].lower())
                and not (
                    m[0].lower() == "plot"
                    and m.start() > 0
                    and not re.search(r"(?:and|then|please|to|:)\s*$", sentence[: m.start()], re.I)
                )
                and not (m[0] == "求" and sentence[: m.start()].endswith(("要", "需", "追", "寻")))
            ),
            None,
        )
        if match:
            # Keep the original action with its operands. In a trailing
            # question like "X 的方差为多少" the noun precedes the verb.
            start = match.start()
            if "为多少" in match[0] or match[0] in {"是否", "哪些", "哪一"}:
                start = 0
            yield match.lastgroup or "ask", sentence[start:]
        elif sentence.endswith(("?", "？")):
            yield "ask", sentence


# Topic cues stay local to the actual request. They never authorise a
# calculator, and a title shared by siblings is not itself a request.
_TOPICS = (
    (
        "conditional",
        r"条件概率|\bconditional probabil|\bp\s*[(（][^()（）]{1,85}(?:\||∣|\\mid)",
        "条件概率",
        "Conditional probability",
    ),
    (
        "union",
        r"\bp\s*\([^()]{0,48}(?:∪|\\cup)|并集|至少一个.{0,10}概率",
        "并集概率",
        "Probability of a union",
    ),
    (
        "intersection",
        r"\bp\s*\([^()]{0,48}(?:∩|\\cap)|交集.{0,8}概率",
        "交集概率",
        "Probability of an intersection",
    ),
    (
        "independence",
        r"独立性|(?:相互|是否)独立|\bindependent\b|\bindependence\b",
        "独立性判断",
        "Independence",
    ),
    (
        "joint",
        r"联合分布|联合概率|\bjoint (?:probability|pdf|distribution)",
        "联合分布",
        "Joint distribution",
    ),
    (
        "marginal",
        r"边[际缘](?:分布|概率|密度)|\bmarginal (?:distribution|probabilit|pdf|densit)",
        "边缘分布",
        "Marginal distribution",
    ),
    (
        "covariance",
        r"协方差|相关系数|\bcov(?:ariance|\s*\()|\bcorrelation",
        "协方差与相关性",
        "Covariance and correlation",
    ),
    ("variance", r"方差|\bvar(?:iance|\s*\()", "方差", "Variance"),
    (
        "mean",
        r"期望|均值|\b(?:expected value|expectation|mean of|e\s*\[)",
        "期望",
        "Expected value",
    ),
    ("probability", r"概率|\bprobability\b|\bp\s*\([^()]+\)", "计算概率", "Probability"),
    ("confidence", r"置信区间|\bconfidence interval", "估计区间", "Interval estimation"),
    (
        "estimation",
        r"极大似然|矩估计|\bmaximum likelihood\b|\bmle\b|\bmethod of moments\b",
        "参数点估计",
        "Point estimation",
    ),
    (
        "clt",
        r"中心极限|大数定律|正态近似|\bcentral limit\b|\blaw of large numbers\b",
        "大数定律与中心极限定理",
        "Limit theorems",
    ),
    (
        "rref",
        r"行最简|简化行阶梯|\brref|\b(?:reduced )?row echelon",
        "最简行阶梯形",
        "Reduced row echelon form",
    ),
    ("nullspace", r"零空间|\bnull\s*space|\bkernel of|\bax\s*=\s*0", "求零空间", "Null space"),
    ("column", r"列空间|\bcolumn space", "列空间", "Column space"),
    (
        "eigen",
        r"特征值|特征向量|\beigen(?:value|vector|space)",
        "特征值与特征向量",
        "Eigenvalues and eigenvectors",
    ),
    ("rank", r"矩阵的秩|秩为|\brank (?:of|r\b)", "矩阵的秩", "Rank"),
    (
        "system",
        r"线性方程组|\bax\s*=\s*b|\blinear system of equations",
        "线性方程组",
        "Linear systems of equations",
    ),
    ("integral", r"积分|∫|\\int\b|\bintegrat(?:e|ion)\b|\bintegrals?\b", "积分", "Integration"),
    ("derivative", r"导数|求导|\bderivative|\bdifferentiate\b", "求导", "Differentiation"),
    ("limit", r"极限|\blimit of|\\lim\b", "求极限", "Limits"),
    (
        "value",
        r"函数值|(?<![a-z0-9])[a-z]\s*\(\s*[+\-−]?\s*(?:\d+\.?\d*|\.\d+)\s*\)|\bvalue of (?:the )?function",
        "求函数值",
        "Function value",
    ),
    ("laplace", r"拉普拉斯|\blaplace transform", "拉普拉斯变换", "Laplace transform"),
    (
        "convolution",
        r"卷积|\bconvolution\b",
        "卷积计算",
        "Convolution",
    ),
    (
        "fourier_series",
        r"傅里叶级数|\bfourier series\b",
        "傅里叶级数",
        "Fourier series",
    ),
    (
        "poles",
        r"零极点|极点|零点.{0,6}极点|\bpoles?\b.{0,24}\bzeros?\b|\bzeros?\b.{0,24}\bpoles?\b",
        "求系统零极点",
        "System poles and zeros",
    ),
    ("difference", r"差分方程|\bdifference equation", "差分方程", "Difference equation"),
    (
        "transfer",
        r"传递函数|系统函数|\btransfer function|\bsystem function",
        "传递函数",
        "Transfer function",
    ),
    (
        "product",
        r"(?:\w\s*\[[^\]]+\]\s*[×·*]?\s*){2}|逐点相乘",
        "序列逐点相乘",
        "Samplewise product",
    ),
    (
        "period",
        r"(?<!非)周期(?!表)|\bperiodic(?:ity)?\b|fundamental period",
        "判断最小周期",
        "Fundamental period",
    ),
    (
        "graph",
        r"反求.*图|反推.*图|还原.*图|reconstruct (?:the )?(?:original )?graph|recover .* graph",
        "从变换图反推原图",
        "Recover a graph",
    ),
    (
        "response",
        r"零状态|零输入|zero[- ](?:state|input)",
        "零状态与零输入",
        "Zero-state and zero-input responses",
    ),
    ("energy", r"能量|\benergy\b", "求信号能量", "Signal energy"),
    (
        "shift",
        r"翻转|平移|反推|原图|反求|time (?:revers|shift|scal)|[afgx]\s*[\[(]\s*[+−-]?\d+\s*[-−+]\s*\d*\s*[nt]",
        "信号的翻转与平移",
        "Shifts and reversals",
    ),
    ("z", r"\bz\s*-?\s*transform|[zZ]变换", "求 Z 变换", "Z transform"),
    (
        "sampling",
        r"aliasing|sampling|sampled|混叠|采样|reconstruction",
        "采样与重建",
        "Sampling and reconstruction",
    ),
    ("ift", r"inverse fourier|傅里叶逆变换", "傅里叶逆变换", "Inverse Fourier transform"),
    ("feedback", r"feedback|反馈", "反馈系统分析", "Feedback systems"),
    ("stability", r"stability|稳定性", "稳定性判断", "Stability"),
    ("filter", r"filtering|滤波", "滤波器分析", "Filter analysis"),
    ("fourier", r"fourier|spectrum|bandwidth|频域|频谱|傅里叶", "频谱分析", "Spectral analysis"),
    ("frequency", r"frequency response|频率响应", "频率响应", "Frequency response"),
    ("design", r"system design|系统设计", "系统设计", "System design"),
    ("taylor", r"taylor|泰勒", "泰勒展开", "Taylor expansion"),
)
_GENERAL = {
    "proof": ("证明与论证", "Proof"),
    "contrast": ("比较与辨析", "Comparison"),
    "count": ("分类计数", "Counting"),
    "reason": ("解释与论述", "Explanation"),
    "derive": ("推导关系", "Derivation"),
    "diagram": ("作图", "Drawing"),
    "setup": ("只列式", "Set up only"),
    "estimate": ("估算", "Estimation"),
    "decide": ("条件判断", "Decision"),
    "construct": ("设计与构造", "Construction"),
}


@dataclass(frozen=True)
class ReadTask:
    action: str
    topic: str
    method: str
    requests: tuple[str, ...]


def read_task(prompt: str, language: StudyLanguage = "zh") -> ReadTask:
    if administrative(prompt):
        return ReadTask("administration", "", "", ())
    requests = list(_requests(prompt))
    # Printed section titles are sometimes the only evidence available.
    # They can suggest a topic, but never supply missing premises.
    action = requests[0][0] if requests else ""
    target = normalized(requests[0][1] if requests else prompt)
    subject = ""
    method = ""
    for tag, pattern, zh, en in _TOPICS:
        if re.search(pattern, target, re.I):
            subject = tag
            method = zh if language == "zh" else en
            break
    if action in _GENERAL:
        form = _GENERAL[action][0 if language == "zh" else 1]
        if not method:
            method = form
        elif action in ("setup", "proof", "derive", "estimate"):
            method = form + " · " + method
    return ReadTask(action, subject, method, tuple(q for _, q in requests))


def classify(prompt: str, language: StudyLanguage) -> str:
    return read_task(prompt, language).method
