"""A comparison, never a numerical grader, for a reducible second-order system."""

from __future__ import annotations

import re

from .exercise import Exercise, Lesson

# Accept a complete equation on its own. A leading minus, extra term, unknown
# exponent or second equation changes the problem. Keep those in manual review.
_OPERATOR = re.compile(
    r"(?:^|[\n:：,，.。;；])\s*\$?"
    r"\(D\^2\+([1-9]\d?)D\+([1-9]\d{0,2})\)y\(t\)"
    r"=\(D\+([1-9]\d?)\)x\(t\)\$?(?=$|[\n,.;，。；])(?!\s*[+*/-])"
)
_CAUSAL = re.compile(
    r"(?:^|[\n:：,，.。;；])\s*\$?x\(t\)="
    r"(?:e\^(?:-(?:[1-9]\d?)?t|\{-(?:[1-9]\d?)?t\})|(?:\\?exp)\(-(?:[1-9]\d?)?t\))"
    r"u\(t\)\$?(?=$|[\n,.;，。；])(?!\s*[+*/-])"
)


def _decay(rate: int) -> str:
    return "e^{-t}" if rate == 1 else rf"e^{{-{rate}t}}"


def linear_system(lesson: Lesson, shared: str) -> Exercise | None:
    raw = f"{shared}\n{lesson.prompt}"
    text = re.sub(r"[ \t]", "", raw.replace("²", "^2").replace("^{2}", "^2").replace("−", "-"))
    if not re.search(
        r"零输入|零状态|传递函数|约[去分]|zero[- ](?:input|state)|transfer function|cancel",
        raw,
        re.I,
    ):
        return None
    match = _OPERATOR.search(text)
    if (
        not match
        or text.count("y(t)=") != 1
        or "差分" in text
        or "difference equation" in raw.lower()
    ):
        return None
    p, q, a = map(int, match.groups())
    b = p - a
    if b <= 0 or a * b != q:
        return None
    lesson.family = "system_response"
    den = f"(s+{a})(s+{b})"
    h = rf"$H(s)=\frac{{s+{a}}}{{{den}}}=\frac{{1}}{{s+{b}}}$"
    lesson.step(
        "state",
        ("题目中哪一部分要把初始状态置零？", "Which response starts with a zero initial state?"),
        ("分别问输入和初始状态是否为零。", "Check the input and initial state separately."),
        (r"先写 $y=y_{\rm zi}+y_{\rm zs}$。", r"Start from $y=y_{\rm zi}+y_{\rm zs}$."),
        (
            "求零状态响应时取零初始条件并保留输入。求零输入响应时撤掉输入并保留初始条件。",
            "For zero state, start from rest and keep the input. For zero input, remove the input and keep the initial conditions.",
        ),
        (
            "以下取连续时间线性时不变系统，$D$ 表示对时间求导。",
            "Use a continuous-time linear time-invariant system with $D$ denoting differentiation.",
        ),
    )
    lesson.step(
        "transfer",
        (
            "分子分母各有哪些因子？为什么这里能约分？",
            "Factor the numerator and denominator. Why can this factor cancel here?",
        ),
        (f"把 $s=-{a}$ 代入分母试一试。", f"Evaluate the denominator at $s=-{a}$."),
        (
            rf"零初始条件下，$(s^2+{p}s+{q})Y=(s+{a})X$。",
            rf"Under zero initial conditions, $(s^2+{p}s+{q})Y=(s+{a})X$.",
        ),
        (f"{h}。", f"{h}."),
        (
            rf"零初始条件下，约去 $(s+{a})$ 保持输入到输出的传递函数。还不能把它从原微分方程中删掉。",
            rf"With zero initial conditions, cancelling $(s+{a})$ preserves the input-output transfer function. It does not remove this factor from the original differential equation.",
        ),
    )
    given = _CAUSAL.search(text) if text.count("x(t)=") == 1 else None
    if given:
        rate = re.search(r"-(\d{0,2})t", given.group())
        assert rate is not None
        k = int(rate[1] or "1")
        product = rf"$Y_{{\rm zs}}(s)=\frac{{1}}{{(s+{b})(s+{k})}}$"
        if b == k:
            response = rf"$y_{{\rm zs}}(t)=t {_decay(b)}u(t)$"
            method = (
                "重极点要用二次分母的反变换。",
                "A repeated pole needs the inverse transform of a squared denominator.",
            )
        else:
            lo, hi = sorted((k, b))
            pair = rf"{_decay(lo)}-{_decay(hi)}"
            factor = pair if hi - lo == 1 else rf"\frac{{{pair}}}{{{hi-lo}}}"
            response = rf"$y_{{\rm zs}}(t)=({factor})u(t)$"
            method = (
                "拆成两个一阶分式再逐项反变换。",
                "Split into two first-order fractions and invert each term.",
            )
        lesson.step(
            "forced",
            (
                "把题给的因果输入接上，求零状态响应。",
                "Find the zero-state response to the given causal input.",
            ),
            (rf"先写 $X(s)=1/(s+{k})$。", rf"Start with $X(s)=1/(s+{k})$."),
            (
                rf"用 $Y_{{\rm zs}}=H X$，得到 {product}。",
                rf"Use $Y_{{\rm zs}}=H X$ to get {product}.",
            ),
            (f"{response}。", f"{response}."),
            method,
        )
    else:
        response = r"$Y_{\rm zs}(s)=H(s)X(s)$"
    free = (
        rf"$y_{{\rm zi}}(t)=(C_1+C_2 t){_decay(a)}$"
        if a == b
        else rf"$y_{{\rm zi}}(t)=C_1 {_decay(a)}+C_2 {_decay(b)}$"
    )
    lesson.step(
        "free",
        (
            "关掉输入，刚才约掉的因子还有影响吗？",
            "When the input is off, does the cancelled factor still matter?",
        ),
        ("回到原方程，令 $x=0$。", "Return to the original equation and set $x=0$."),
        (rf"原特征方程是 ${den}=0$。", rf"The original characteristic equation is ${den}=0$."),
        (
            f"对 $t>0$，{free}。常数由初始条件确定。",
            f"For $t>0$, {free}. Determine the constants from the initial conditions.",
        ),
        (
            rf"例如 ${_decay(a)}$ 不恒为零，却被 $D+{a}$ 消去。直接除以这个算子会漏解。",
            rf"For example, ${_decay(a)}$ is nonzero, yet $D+{a}$ annihilates it. Dividing by that operator loses solutions.",
        ),
    )
    return lesson.finish(
        goal=(
            "分开求传递函数、零状态响应和零输入响应的形式。",
            "Separate the transfer function, zero-state response and zero-input solution.",
        ),
        distinguish=(
            "约分前，先看题目要的是传递函数，还是带初始条件的响应。",
            "Before cancelling, distinguish a transfer function from a response with initial conditions.",
        ),
        principle=(
            "线性系统中，输入与初始状态各自引起的响应可以相加。",
            "In a linear system the responses to input and initial state add.",
        ),
        compact=(
            f"零初始条件下，{h}。{response}。令输入为零，用未约分的特征方程求得 {free}，$t>0$。",
            f"From rest, {h}. {response}. With no input, the original characteristic equation gives {free} for $t>0$.",
        ),
        alternate=(
            rf"也可设 $w=(D+{b})y-x$，则 $(D+{a})w=0$。先解 $w$，再解 $y$。",
            rf"Set $w=(D+{b})y-x$. Then $(D+{a})w=0$. Solve for $w$, then for $y$.",
        ),
        variation=(
            "保留输入，只改变初始状态。响应中的哪一部分随之改变？",
            "Keep the input but change the initial state. Which response changes?",
        ),
        scope=(
            "这里只核对推导思路。若题面给出初始值，还要代入求常数，并按题意核对起点处的跳变。",
            "This is a comparison guide. Use any specified initial values to solve for the constants and check jumps at the origin.",
        ),
    )
