"""Comparison guides for material that cannot be marked from a numeric result."""

from __future__ import annotations

import re

from .exercise import Exercise, Lesson
from .linear_system import linear_system


def _z_transform(lesson: Lesson) -> Exercise | None:
    text = re.sub(r"\s+", "", lesson.prompt).lower()
    if "transform" not in text and "变换" not in text:
        return None
    spike = re.search(
        r"x\[n\]=\\sum_\{k=0\}\^\{\\infty\}a\^k\\delta\[n-([2-9])k\](?=[$.,。]|$)", text
    )
    block = re.search(r"x\[n\]=\\alpha\^\{\\lfloorn/([2-9])\\rfloor\}u\[n\](?=[$.,。]|$)", text)
    if not (spike or block):
        return None
    lesson.family = "transform_series"
    d = int((spike or block)[1])
    a = "a" if spike else r"\alpha"
    z = f"z^{{-{d}}}"
    factor = a + " " + z
    numerator = "+".join(["1"] + [f"z^{{-{k}}}" for k in range(1, d)])
    result = rf"$X(z)=\frac{{{'1' if spike else numerator}}}{{1-{factor}}}$"
    bound = rf"$|z|>|{a}|^{{1/{d}}}$"
    # For the sparse train a=0 leaves no delayed samples at all. The
    # floor sequence still includes its entire first block, even then.
    roc = (
        (
            rf"$a\ne0$ 时 {bound}。若允许 $a=0$，只剩原点处的单位冲激，$X(z)=1$，收敛域为整个复平面。",
            rf"For $a\ne0$, use {bound}. If $a=0$ is allowed, only the unit impulse at the origin remains, so $X(z)=1$ on the whole complex plane.",
        )
        if spike
        else (f"收敛条件为 {bound}。", f"The series converges for {bound}.")
    )
    lesson.step(
        "pattern",
        (
            "先把前两组样本写开。每组的起点在哪？",
            "Expand the first two groups. Where does each group begin?",
        ),
        (
            "从 $n=0$ 开始，分清零值和重复值。",
            "Start at $n=0$. Distinguish gaps from repeated values.",
        ),
        (f"写成 $n={d}k+j$，其中 $0≤j<{d}$。", f"Use $n={d}k+j$ with $0≤j<{d}$."),
        (
            f"只有 $n={d}k$ 可能非零，该位置的值是 $a^k$。",
            f"Only $n={d}k$ can be nonzero, with value $a^k$.",
        )
        if spike
        else (
            rf"每组连续 ${d}$ 个样本都是 $\alpha^k$。",
            rf"Each group has ${d}$ samples of value $\alpha^k$.",
        ),
        (
            "冲激挑出一个下标。组内其余项为零。",
            "The impulse selects one index and leaves the other terms zero.",
        )
        if spike
        else (
            "下取整在同一组不变，单位阶跃去掉负下标。",
            "The floor is constant inside a group. The step excludes negative indices.",
        ),
    )
    lesson.step(
        "ratio",
        (
            "相邻两组对变换的贡献相差哪个因子？",
            "Which factor relates successive groups in the transform?",
        ),
        ("同时考虑幅度和延迟。", "Consider both amplitude and delay."),
        (
            rf"用 $X(z)=\sum_n x[n]z^{{-n}}$，每组起点推迟 ${d}$ 个样本。",
            rf"Use $X(z)=\sum_n x[n]z^{{-n}}$. Groups start ${d}$ samples apart.",
        ),
        (f"公比为 ${factor}$。", f"The common ratio is ${factor}$."),
        (
            f"幅度乘 ${a}$，延迟贡献 ${z}$。",
            f"The amplitude contributes ${a}$ and the delay contributes ${z}$.",
        ),
    )
    lesson.step(
        "sum",
        ("求和并核对收敛条件。", "Sum the series and check convergence."),
        ("首组的贡献是分子。", "The first group gives the numerator."),
        (
            rf"仅当 $|{factor}|<1$ 时，用 $\sum_{{k=0}}^\infty r^k=1/(1-r)$。",
            rf"Use $\sum_{{k=0}}^\infty r^k=1/(1-r)$ only when $|{factor}|<1$.",
        ),
        (f"{result}。{roc[0]}", f"{result}. {roc[1]}"),
        (
            "首组只有原点处的一个冲激。",
            "Only one impulse at the origin contributes to the first group.",
        )
        if spike
        else (
            f"首组贡献 ${numerator}$。若分子只写 1，就漏掉了重复样本。",
            f"The first group contributes ${numerator}$. A numerator of 1 would miss the repeated samples.",
        ),
    )
    return lesson.finish(
        goal=(
            "写出闭式。若要求收敛域，另列不等式。",
            "Give a closed form and, if requested, state the region of convergence.",
        ),
        distinguish=(
            "比较冲激间的零值和下取整带来的重复值。两者的组间距可能相同，分子不同。",
            "Compare zeros between impulses with repeated samples from the floor. Equal spacing can still give different numerators.",
        ),
        principle=(
            r"按双边 Z 变换的定义，每延迟一个采样单位就多乘 $z^{-1}$。",
            r"In the bilateral Z transform a one-sample delay contributes $z^{-1}$.",
        ),
        compact=(
            f"按 ${d}$ 项一组，公比 ${factor}$。{result}。{roc[0]}",
            f"Group every ${d}$ samples. The ratio is ${factor}$. {result}. {roc[1]}",
        ),
        alternate=(
            f"也可将序列减去其延迟 ${d}$ 项再乘 ${a}$ 的版本，只剩首组。对等式两边作变换。",
            f"Subtract a copy shifted by ${d}$ and scaled by ${a}$. Only the first group survives. Transform both sides.",
        ),
        variation=(
            "把空隙处填成与组首相同的值，分子怎样变化？",
            "How would filling each gap with the leading sample change the numerator?",
        ),
        scope=(
            "这里给出按题干推导的参考解。闭式的等价写法与收敛域需对照复核。",
            "This derivation follows the question. Review equivalent forms and convergence against the source.",
        ),
    )


def comparison(lesson: Lesson, shared: str) -> Exercise:
    example = linear_system(lesson, shared) or _z_transform(lesson)
    if example:
        return example
    lesson.family = "comparison"
    text = (shared + "\n" + lesson.prompt).lower()
    proof = bool(re.search("证明|prove|show that", text))
    system = bool(
        re.search("transfer function|impulse response|传递函数|零[状输]|feedback|反馈", text)
    )
    lesson.step(
        "target",
        ("写出要证明的结论，标明量词。", "State the claim and its quantifiers.")
        if proof
        else (
            "用自己的话写出所求量或主张。",
            "State the required quantity or your claim in your own words.",
        ),
        ("圈出题目中的动作词。", "Underline the task verb."),
        (
            "分开已经给出的条件和还要说明的结论。",
            "Separate the givens from what remains to be shown.",
        ),
        (
            "列两行，第一行写已知条件，第二行写待证结论。",
            "Write the premises on one line and the claim on the next.",
        ),
        (
            "把结论当作前提会造成循环论证。",
            "Starting from your conclusion can lead to circular reasoning.",
        ),
    )
    lesson.step(
        "evidence",
        (
            "哪条原文、图示或定义能支撑关键一步？",
            "Which passage, diagram or definition supports the key step?",
        ),
        (
            "指出具体页和行，或标出使用的图上读数。",
            "Identify the page and line, or the readings used from the diagram.",
        ),
        (
            "用传递函数前先说明初始条件与输入。",
            "State initial conditions and input before using a transfer function.",
        )
        if system
        else ("核对定理的每个前提。", "Check every assumption of the theorem."),
        (
            r"在零初始条件下，$H(s)=Y(s)/X(s)$ 描述输入到输出的关系。",
            r"With zero initial conditions, $H(s)=Y(s)/X(s)$ describes the input-output relation.",
        )
        if system
        else (
            "把论据和它能推出的结果写在同一行。缺依据的地方留待核对。",
            "Write each piece of evidence beside what it establishes. Mark unsupported steps for review.",
        ),
        (
            "约去公因子不能据此断定零输入响应消失，初始状态要另看。",
            "Cancelling factors does not prove a zero-input response vanishes. Check the initial state separately.",
        )
        if system
        else (
            "论证需要把条件和结论连起来。",
            "A valid argument links each condition to a conclusion.",
        ),
    )
    lesson.step(
        "limit",
        ("换一个边界条件，结论是否还成立？", "Does the conclusion survive a boundary case?"),
        ("改变一个假设，其他条件不动。", "Vary one assumption and hold the others fixed."),
        (
            "可用反例检验全称结论，单个例子不能证明它。",
            "A counterexample can disprove a universal claim. A single example cannot prove it.",
        ),
        (
            "写清适用范围和一处可能失效的条件。",
            "State the range of validity and one possible failure condition.",
        ),
        (
            "这样能区分已证实的结论与猜想。",
            "This distinguishes demonstrated conclusions from conjectures.",
        ),
    )
    return lesson.finish(
        goal=(
            "按题面写出结论和一条可核对的依据。",
            "Give a conclusion and at least one checkable reason.",
        ),
        distinguish=(
            "先区分求解、作图和论证，再决定要提交的形式。",
            "Distinguish calculation, drawing and argument before choosing your answer format.",
        ),
        principle=(
            "从题干与已核对资料出发，标记仍缺的条件。",
            "Use the question and checked sources. Flag missing assumptions.",
        ),
        compact=(
            "建议按条件、关键推理、结论和适用范围组织答卷。",
            "Organize the response by premises, key inference, conclusion and limits.",
        ),
        alternate=(
            "如果有另一条论证路径，标出它用到了哪些相同条件。",
            "If you have another argument, identify the assumptions both paths share.",
        ),
        variation=(
            "改变一条前提，再检查第一处受影响的推导。",
            "Change one assumption. Find the first inference it affects.",
        ),
        scope=(
            "当前提供自查提纲。未自动判分，请对照原卷、教师答案或评分说明。",
            "This is a self-check outline. No automatic score. Compare with the paper, answer key or marking guide.",
        ),
    )
