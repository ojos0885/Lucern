"""Conservative readers for three discrete-time problem families.

Only use explicit, finite givens. A missing scale, figure reading or support
condition falls through to a comparison exercise, never a guessed result.
"""

from __future__ import annotations

import re

from .exercise import Exercise, Lesson
from .expression import Q, affine, format_points, notation
from .question_task import read_task

_SAMPLE = re.compile(
    r"([a-z])\[([+-]?\d{1,4})\]=([+-]?\d{1,6}(?:/\d{1,4}|\.\d{1,4})?)(?![\d.a-z/+*^πδ-])"
)


def _compact(text: str) -> str:
    return re.sub(r"\s+", "", notation(text))


def _period(text: str) -> Q | None:
    if not re.search("最小.{0,2}周期|基(本)?周期|fundamentalperiod|smallestpositiveperiod", text):
        return None
    if len(re.findall("sin|cos", text)) != 1 or len(re.findall(r"\[n\]=", text)) != 1:
        return None
    match = re.search(
        r"\[n\]=([a-z]|-?\d{1,4}|-?)\*?(?:sin|cos)\(((?:[^()]|\([^()]{1,32}\)){1,85})\)(?![+*/^(\[a-z0-9πτδ-])",
        text,
    )
    if not match:
        return None
    amp, angle = match.groups()
    if amp.isalpha() and not re.search(rf"{amp}(?:!=|≠|>|<)0", text):
        return None
    if amp not in ("", "-") and not amp.isalpha() and not int(amp):
        return None
    if re.search(r"/0(?![\d.])|\*\*|//", angle):
        return None
    # Only the coefficient of n matters. Reject nonlinear and nested phases.
    m = re.fullmatch(
        r"([+-]?(?:\d{1,4}\*?)?π\*?n(?:/\d{1,4})?|\([+-]?\d{0,4}π/\d{1,4}\)\*?n|[+-]?\d{0,4}π/\d{1,4}\*?n)(?:[+-](?:φ|ϕ|[0-9π*/.]{1,20}))?",
        angle,
    )
    if not m:
        return None
    value = affine(m.group(1).replace("n", "").rstrip("*"), "π")
    ratio = value.get("π", Q()) / 2 if value else Q()
    # At DC and the Nyquist boundary the phase can collapse the sequence.
    return ratio if ratio.denominator > 2 else None


def _period_guide(lesson: Lesson, ratio: Q) -> Exercise:
    lesson.family = "integer_period"
    n = ratio.denominator
    k = ratio.numerator
    angle = f"({2*ratio})" + r"\pi"
    lesson.step(
        "turns",
        (
            "相邻两项的相位相差多少圈？写成最简分数。",
            "How many turns separate adjacent samples? Give a reduced fraction.",
        ),
        (
            "先圈出乘在 $n$ 前面的量，常数相位保留在原式里。",
            "Identify the coefficient of $n$, leaving the fixed phase alone.",
        ),
        (
            r"一圈是 $2\pi$。用角频率除以一圈。",
            r"Divide the angular frequency by $2\pi$ radians per turn.",
        ),
        (rf"${angle}/(2\pi)={ratio}$。", rf"${angle}/(2\pi)={ratio}$ turns."),
        (
            "比较相隔若干项的相位时，固定相位恰好相消。",
            "The fixed phase cancels in the difference.",
        ),
        checker="number:ratio",
        expected=str(ratio),
    )
    lesson.step(
        "cycles",
        (
            "最少平移多少项才能回到整圈？",
            "What is the smallest positive integer shift giving whole turns?",
        ),
        ("平移量必须是正整数。", "The shift must be a positive integer."),
        (
            f"要求 $({ratio})N$ 是整数。看约分后的分母。",
            f"Require $({ratio})N$ to be an integer. Inspect the reduced denominator.",
        ),
        (f"取 $N={n}$，相位移动 ${k}$ 圈。", f"At $N={n}$ the phase advances by ${k}$ turns."),
        (
            f"${k}$ 与 ${n}$ 互素，所以更小的正整数不能消去分母。",
            f"${k}$ and ${n}$ are coprime. A smaller positive integer cannot cancel the denominator.",
        ),
        checker="number:n",
        expected=str(n),
    )
    return lesson.finish(
        goal=(
            "写出最小正周期，并说明为什么不能更小。",
            "Give the fundamental period and justify minimality.",
        ),
        distinguish=(
            "离散下标只能平移整数项。连续时间的周期可以不是整数。",
            "Discrete samples require an integer shift. A continuous-time period need not be integral.",
        ),
        principle=(
            r"按周期定义，要求所有整数 $n$ 上 $x[n+N]=x[n]$。这里振幅非零，且相邻相位差不是 $\pi$ 的整数倍。",
            r"Periodicity means $x[n+N]=x[n]$ at every integer index. Here the amplitude is nonzero and the phase increment is not a multiple of $\pi$.",
        ),
        compact=(
            rf"$\omega/(2\pi)={ratio}$ 已约尽。$N\omega=2k\pi$ 的最小正整数解为 $N={n}$。",
            rf"$\omega/(2\pi)={ratio}$ in lowest terms. The least positive integer solving $N\omega=2k\pi$ is ${n}$.",
        ),
        alternate=(
            f"也可直接列出 ${k}N={n}k$，取最小的正整数 $N$。",
            f"Alternatively, solve ${k}N={n}k$ for the smallest positive integer $N$.",
        ),
        variation=(
            "频率改变后重新约分。若振幅为零，要重新看常数序列的周期。",
            "Reduce again after a frequency change. If amplitude vanishes, reconsider the constant sequence separately.",
        ),
        scope=(
            "只核对周期和每项相差的圈数，文字证明单独复核。",
            "Only the period and turns per sample are checked. Review the written proof separately.",
        ),
        final="cycles",
        process=("turns",),
    )


def _samples(s: str) -> tuple[str, dict[int, Q]] | None:
    if not re.search(
        r"(?:其余|其他)(?:均|恒|皆|都|样本|位置|各项|各点|为|取|是|等于){0,5}[零0](?![.\d])"
        r"|(?<!non)(?<!not)zero(?:elsewhere|otherwise|atallother)|otherwisezero|(?<!\d)0otherwise",
        s,
    ):
        return None
    samples = {}
    symbol = None
    rows = _SAMPLE.findall(s)
    if not 1 <= len(rows) <= 12 or len(rows) != len(re.findall(r"\[[+-]?\d+\]=", s)):
        return None
    for letter, x, y in rows:
        if (symbol and symbol != letter) or int(x) in samples:
            return None
        symbol = letter
        try:
            samples[int(x)] = Q(y)
        except (ValueError, ZeroDivisionError):
            return None
    return symbol, samples


def _discrete_guide(
    lesson: Lesson, src: str, out: str, values: dict[int, Q], shift: int, product: bool
) -> Exercise | None:
    lesson.family = "reflected_product" if product else "index_reflection"
    mapped = {shift - x: y for x, y in values.items() if y}
    answer = {x: y * (values.get(x, 0) if product else 1) for x, y in mapped.items()}
    result = format_points([(Q(x), y) for x, y in answer.items() if y])
    if not result:
        return None
    pairs = format_points([(Q(x), y) for x, y in mapped.items()])
    m = sorted(values)[0]
    source = f"${src}[{shift}-n]$"
    term = f"${out}[n]$"
    lesson.step(
        "index",
        (
            f"旧下标是 $m$，在 {source} 里对应哪个新下标 $n$？",
            f"Which new index $n$ in {source} uses the old index $m$?",
        ),
        ("反过来读括号里的下标。", "Read the index inside the brackets."),
        (f"令 ${shift}-n=m$，解出 $n$。", f"Set ${shift}-n=m$ and solve for $n$."),
        (f"$n={shift}-m$。", f"$n={shift}-m$."),
        (
            f"例如旧下标 ${m}$ 移到 ${shift-m}$，振幅仍是 ${values[m]}$。",
            f"For example index ${m}$ moves to ${shift-m}$ and keeps amplitude ${values[m]}$.",
        ),
        checker="index",
        expected=f"n={shift}-m",
    )
    lesson.step(
        "reflected",
        (
            f"列出 {source} 的非零点，写成（下标，幅值）。",
            f"List nonzero (index, value) pairs of {source}.",
        ),
        (
            "逐个搬动样本，别在整数点之间连线。",
            "Move each sample separately. Do not interpolate discrete values.",
        ),
        (f"原来的 $m$ 变为 ${shift}-m$。", f"Each old index $m$ becomes ${shift}-m$."),
        (f"得到 ${pairs}$。", f"The reflected samples are ${pairs}$."),
        (
            "最后按新下标排序，每个非零样本画一根竖线。",
            "Sort by the new indices and draw a stem at each nonzero sample.",
        ),
        checker="points:" + (out if not product else ""),
        expected=pairs,
    )
    if product:
        lesson.step(
            "product",
            (
                f"逐点相乘后，{term} 还有哪些非零点？",
                f"Which nonzero samples remain in {term} after pointwise multiplication?",
            ),
            (
                "在同一根数轴上对齐原序列与翻转后的序列。",
                "Align the original and reflected sequences on the same axis.",
            ),
            (
                "只保留两者都非零的位置，再将同一位置的幅值相乘。",
                "Keep their common support and multiply values at matching indices.",
            ),
            (f"得到 ${result}$，其余为零。", f"The result is ${result}$ and zero elsewhere."),
            (
                f"代入 ${shift}-n$ 会交换两个因子，乘积不变。",
                f"Replacing $n$ with ${shift}-n$ swaps the factors and leaves the product unchanged.",
            ),
            checker="points:" + out,
            expected=result,
        )
    return lesson.finish(
        goal=(
            f"画 {term}，标出所有非零样本的位置与幅值。",
            f"Sketch {term} with all nonzero sample positions and values.",
        ),
        distinguish=(
            "式中有两个相乘的因子。只做翻转会少一次运算。",
            "There are two factors. Reflection alone misses the product.",
        )
        if product
        else (
            "整数下标变了，幅值没有乘上负号。",
            "The index changes, but amplitudes do not change sign.",
        ),
        principle=(
            f"题干用 {source} 在旧序列里取样。先找每个样本落在哪个整数点。",
            f"The expression {source} reads the old sequence at a transformed index. Locate each sample first.",
        ),
        compact=(
            f"令 $m={shift}-n$，$n={shift}-m$。"
            + ("逐点相乘，" if product else "")
            + f"{term} 的非零点为 ${result}$。",
            f"Set $m={shift}-n$, so $n={shift}-m$. "
            + ("Multiply at each index. " if product else "")
            + f"The nonzero samples of {term} are ${result}$.",
        ),
        alternate=(
            f"检查对称性 ${out}[{shift}-n]={out}[n]$。",
            f"Check the symmetry ${out}[{shift}-n]={out}[n]$.",
        )
        if product
        else (
            f"把新下标逐个代回 ${shift}-n$，应能找到旧样本。",
            f"Substitute each new index into ${shift}-n$ to recover the old sample.",
        ),
        variation=(
            "平移量改变时，重算每个位置。若变成卷积，还要对重叠项求和。",
            "Recompute positions for a different shift. Convolution would also require summing overlaps.",
        ),
        scope=(
            "可核对样本位置与数值，图上的标记另行复核。",
            "Sample locations and values can be checked. Verify the drawn labels separately.",
        ),
        final="product" if product else "reflected",
        process=("index",),
        review=True,
    )


def _energy(lesson: Lesson, src: str, out: str, values: dict[int, Q], impulse: bool) -> Exercise:
    lesson.family = "combined_energy" if impulse else "sample_energy"
    samples = values.copy()
    terms = []
    if impulse:
        before = values.get(0, Q())
        samples[0] = before + 1
        terms.append("origin")
        lesson.step(
            "origin",
            (
                f"先求 ${out}[0]$，写出合并后的幅值。",
                f"Find the combined amplitude ${out}[0]$ first.",
            ),
            ("单位冲激在哪个下标非零？", "Where is the unit impulse nonzero?"),
            (rf"$\delta[0]=1$，把它加到 ${src}[0]$ 上。", rf"Add $\delta[0]=1$ to ${src}[0]$."),
            (f"${out}[0]={before}+1={samples[0]}$。", f"${out}[0]={before}+1={samples[0]}$."),
            (
                "同一位置先叠加幅值，后做平方。前问画出的图不参与这次计算。",
                "Add amplitudes at the same location before squaring. No earlier drawing is needed.",
            ),
            checker="number:" + out + "[0]",
            expected=str(samples[0]),
        )
    nonzero = [(Q(x), y) for x, y in sorted(samples.items()) if y]
    expression = (
        "+".join(f"({v})^2" if v < 0 or v.denominator != 1 else f"{v}^2" for _, v in nonzero) or "0"
    )
    energy = sum((y * y for y in samples.values()), Q())
    formula = rf"$E=\sum_n |{out}[n]|^2$"
    if not impulse:
        terms.append("support")
        lesson.step(
            "support",
            ("列出非零样本的下标与数值。", "List the nonzero samples as index and value pairs."),
            ("从最小的非零下标读起。", "Begin with the lowest nonzero index."),
            ("一个位置只写一次，保留负号。", "Include each location once and keep the signs."),
            (
                f"非零点为 ${format_points(nonzero)}$。",
                f"The nonzero samples are ${format_points(nonzero)}$.",
            ),
            ("其余位置没有能量贡献。", "All other positions contribute zero energy."),
            checker="points:" + src,
            expected=format_points(nonzero),
        )
    lesson.step(
        "energy",
        (f"求 ${out}[n]$ 的总能量。", f"Find the total energy of ${out}[n]$."),
        ("检查每个位置是否只数了一次。", "Check that each index appears only once."),
        (f"按 {formula} 求和。", f"Apply {formula}."),
        (f"$E={expression}={energy}$。", f"$E={expression}={energy}$."),
        (
            "能量求和不除以样本数。实数样本取平方后不再带负号。",
            "Do not divide by the sample count. Squaring a real sample removes its sign.",
        ),
        checker="number:e",
        expected=str(energy),
    )
    alternate = (
        (
            rf"也可展开平方，$E=E_{src}+1+2{src}[0]$。最后一项是交叉项。",
            rf"Expand the square instead: $E=E_{src}+1+2{src}[0]$. The last term is the cross term.",
        )
        if impulse
        else (
            "可把负下标和非负下标分成两组，分别求平方和再相加。",
            "Sum the squared values at negative and nonnegative indices separately, then add.",
        )
    )
    return lesson.finish(
        goal=(
            f"写出 ${out}[n]$ 的能量与求和式。",
            f"Give the energy of ${out}[n]$ and show the sum.",
        ),
        distinguish=(
            "这里将两个信号相加。相同位置不能直接相加两项能量。",
            "Signals overlap at the same index. Add amplitudes before calculating energy.",
        )
        if impulse
        else (
            "题目求总能量。平均功率需要另取时间平均。",
            "Total energy is requested. Average power uses a time average instead.",
        ),
        principle=(
            f"按离散信号的能量定义 {formula}，题干给出的支集有限。",
            f"Use the discrete energy definition {formula}. The specified support is finite.",
        ),
        compact=(
            (f"${out}[0]={samples.get(0,0)}$，其余位置照旧。" if impulse else "")
            + f"$E={expression}={energy}$。",
            (f"${out}[0]={samples.get(0,0)}$, with other samples unchanged. " if impulse else "")
            + f"$E={expression}={energy}$.",
        ),
        alternate=alternate,
        variation=(
            "改变冲激位置时，先找新位置上是否已有样本。",
            "Moving the impulse requires checking whether its new position already holds a sample.",
        ),
        scope=(
            "核对数值与已列的中间量，不推断未写的过程。",
            "Numerical results and stated intermediate values can be checked. Missing work is not inferred.",
        ),
        final="energy",
        process=tuple(terms),
    )


_PERIOD_REQ = re.compile(
    r"(?:请|试)?(?:求(?:出)?|计算|确定|判断|写出|给出|find|compute|calculate|determine|give|state|whatis)"
    r"(?:the)?(?:(?:[a-z]\[n\](?:=[^，,。.?？!！]{1,85})?)(?:的|of)?)?"
    r"(?:最小正?周期|基(?:本)?周期|fundamentalperiod|smallestpositiveperiod)"
    r"(?:of[a-z]\[n\](?:=[^，,。.?？!！]{1,85})?)?[。.?？!！]*"
)
_ENERGY_REQ = re.compile(
    r"(?:请|试)?(?:求(?:出)?|计算|算出|给出|写出|find|compute|calculate|determine|give|whatis)"
    r"(?:the)?(?:total)?(?:(?:([a-z])\[n\]|信号([a-z])(?:\[n\])?)的?)?"
    r"(?:总?能量|energy)(?:of(?:the)?(?:signal)?([a-z])\[n\])?"
    r"(?:[,，]?并?(?:写出|列出|show)(?:the)?(?:求和式|sum))?[。.?？!！]*"
)
_SAMPLE_LABEL = (
    r"(?:所有|各|全部|相应|对应|其|the|all)?的?"
    r"(?:非零(?:位置|点|样本|项)|位置|下标|幅值|幅度|数值|坐标|竖线|样本"
    r"|nonzerosamples?|positions?|indices|values?|stems?)"
)


def _allows_extra_period_justification(requests: tuple[str, ...]) -> bool:
    if len(requests) == 1:
        return True
    if len(requests) != 2:
        return False
    extra = _compact(requests[1])
    return bool(re.search(r"说明为什么|为什么.{0,6}最小|解释.{0,6}最小|justify|explainwhy|minimal", extra))


def discrete_lesson(lesson: Lesson, given: str, conditions: str) -> Exercise | None:
    task = read_task(lesson.prompt)
    if not task.requests or task.action not in ("compute", "diagram", "ask"):
        return None
    req = _compact(task.requests[0])
    prompt = _compact(lesson.prompt)
    if _allows_extra_period_justification(task.requests) and _PERIOD_REQ.fullmatch(req):
        ratio = _period(prompt + _compact(conditions))
        if ratio:
            return _period_guide(lesson, ratio)
    if len(task.requests) != 1:
        return None
    current = _samples(prompt)
    original = current or _samples(_compact(given))
    if not original:
        return None
    src, values = original
    if not any(values.values()):
        return None
    energy_match = _ENERGY_REQ.fullmatch(req)
    if energy_match:
        if task.action == "diagram":
            return None
        asked = energy_match.group(1) or energy_match.group(2) or energy_match.group(3)
        combine = re.search(
            rf"(?<![a-z0-9_.\])+\-*/^=])([a-z])\[n\]={src}\[n\]\+δ\[n\](?![a-z0-9_δ(\[+*/^-])",
            prompt,
        )
        if combine and len(re.findall(r"\[n\]=", prompt)) == 1 and combine[1] != src:
            if asked in (None, combine[1]):
                return _energy(lesson, src, combine[1], values, True)
            return None
        if (
            current
            and asked in (None, src)
            and not re.search(
                r"\[n\]=|δ|[+*^/-]\w+\[|\d+[a-z]\[n\]|\[n\][a-z+*^/-]|\[[^\]]*n[^\]]+\]", prompt
            )
            and not re.search(rf"[a-z](?<!{src})\[n\]", prompt)
        ):
            return _energy(lesson, src, src, values, False)
        return None
    match = re.search(
        rf"(?<![a-z0-9_.\])+\-*/^=])([a-z])\[n\]=({src}\[n\]\*?)?{src}\[(-?\d{{1,4}})-n\](\*?{src}\[n\])?(?![a-z0-9_\[\](+*/^-])",
        prompt,
    )
    if (
        not match
        or (match[2] and match[4])
        or match[1] == src
        or len(re.findall(r"\[n\]=", prompt)) != 1
    ):
        return None
    out = match[1]
    if not re.fullmatch(
        rf"(?:请|试)?(?:画(?:出|图)?|绘(?:制|出)?|求(?:出)?|计算|写出|列出|find|plot|sketch|compute|give|list)"
        rf"(?:the)?(?:graphof|nonzerosamplesof|samplesof|sequence)?"
        rf"{out}\[n\](?:=[a-z0-9\[\]*+-]+)?"
        rf"(?:的(?:图像|图形|非零点|样本))?"
        rf"(?:[,，、]?(?:并|且)?(?:标出|标明|标记|写出|列出|label|mark|with){_SAMPLE_LABEL}"
        rf"(?:(?:[、,，]|和|与|及|以及|and){_SAMPLE_LABEL})*)?"
        rf"[。.?？!！]*",
        req,
    ):
        return None
    return _discrete_guide(lesson, src, out, values, int(match[3]), bool(match[2] or match[4]))
