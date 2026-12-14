"""Transferring a piecewise linear graph between time axes."""

from __future__ import annotations

import re

from .attempt_models import MappingFigure
from .exercise import Exercise, Lesson
from .expression import Point, Q, affine, format_points, notation, number
from .graph_value import point_value
from .question_task import read_task

_RELATION_START = re.compile(r"g\s*\(\s*t\s*\)\s*=\s*f\s*\(")
_BALANCED_ARG = r"((?:[^()]|\((?:[^()]|\([^()]*\))*\)){1,48})"
_POINT_REQUEST = re.compile(
    r"^(?:"
    rf"(?:请|试)?(?:反求|求解|求出|求|计算|算出|写出|给出)\s*f\s*\(\s*{_BALANCED_ARG}\s*\)\s*(?:的值|的函数值)?"
    rf"|f\s*\(\s*{_BALANCED_ARG}\s*\)\s*(?:的值)?(?:是多少|为多少|等于多少|等于几)"
    r"|(?:please\s+)?(?:find|evaluate|compute|calculate|determine|give|state|what\s+is)"
    rf"(?:\s+the\s+value\s+of)?\s+f\s*\(\s*{_BALANCED_ARG}\s*\)"
    r")\s*[。.?？!！]*$"
)
_ZH_LABEL_NOUN = (
    r"(?:其|各|所有|重要|关键|主要|相应|对应)?(?:的)?"
    r"(?:折点|顶点|峰点|峰值|峰|端点|两端|坐标轴?|横纵?坐标|纵横?坐标|横轴|纵轴|高度|幅值|刻度|交点|零点|点)"
)
_GRAPH_REQUEST = re.compile(
    r"^(?:"
    r"(?:请|试)?(?:(?:画|绘|作|描|反推|反求|还原|恢复)(?:出|制|图)?\s*"
    r"(?:原)?f(?:\s*\(\s*[tu]\s*\))?(?:\s*的?\s*(?:图像|图形|波形|草图|折线|原图|图))?"
    r"|(?:求|写出|给出)(?:出)?\s*(?:原)?f(?:\s*\(\s*[tu]\s*\))?\s*的?\s*(?:图像|图形|波形|草图|折线|原图|图))"
    rf"(?:\s*[,，、]?\s*(?:并|且|同时)?\s*(?:标明|标记|标出|标注|注明|写出)\s*{_ZH_LABEL_NOUN}"
    rf"(?:\s*(?:[、,，]|和|与|及|以及)\s*{_ZH_LABEL_NOUN})*)?"
    r"|(?:please\s+)?(?:(?:sketch|draw|plot|graph|recover|reconstruct)"
    r"(?:\s+the(?:\s+original)?\s+(?:graph|plot|waveform)\s+of)?"
    r"|(?:find|determine)\s+the(?:\s+original)?\s+(?:graph|plot|waveform)\s+of)"
    r"\s+f(?:\s*\(\s*[tu]\s*\))?"
    r"(?:\s*(?:,?\s*(?:and\s+)?(?:label|mark|show)\s+(?:its\s+|the\s+)?"
    r"(?:peak|peaks|endpoints?|vertices|corners?|axes|axis|height|coordinates?)"
    r"(?:(?:\s*,\s*|\s+and\s+)(?:its\s+|the\s+)?"
    r"(?:peak|peaks|endpoints?|vertices|corners?|axes|axis|height|coordinates?))*))?"
    r")\s*[。.?？!！]*$"
)


def _extract_relation(norm: str) -> str | None:
    """Extract the unique unmodified g(t)=f(arg) argument with strict boundary guards."""
    if len(re.findall(r"g\s*\(\s*t\s*\)\s*=", norm)) != 1:
        return None
    matches = list(_RELATION_START.finditer(norm))
    if len(matches) != 1:
        return None
    match = matches[0]
    raw_prefix = norm[: match.start()]
    prefix = raw_prefix.rstrip()
    if raw_prefix and raw_prefix[-1].isascii() and raw_prefix[-1].isalpha():
        return None
    if prefix:
        if re.search(r"[0-9.)\]}+\-*/^=|]$", prefix):
            return None
        if re.search(r"(?<![a-z])(?:[a-z]|sin|cos|tan|exp|log|ln|abs)$", prefix):
            return None
    depth = 1
    pos = match.end()
    while pos < len(norm) and depth > 0:
        if norm[pos] == "(":
            depth += 1
        elif norm[pos] == ")":
            depth -= 1
        pos += 1
    if depth != 0:
        return None
    arg = norm[match.end() : pos - 1]
    if not arg or len(arg) > 48:
        return None
    suffix = norm[pos:]
    if suffix and suffix[0].isascii() and suffix[0].isalpha():
        return None
    rest = suffix.lstrip()
    if rest and (
        re.match(r"[+\-*/^=()\[\]{}\d|]", rest)
        or re.match(r"[a-z]+\s*\(", rest)
        or re.match(r"[a-z]\s*[\^_]", rest)
        or re.match(r"[a-z](?![a-z])", rest)
    ):
        return None
    return arg


def _requested_work(prompt: str) -> tuple[str, Q | None] | None:
    """Require one explicit, unmodified request for either the full graph or a single f(x)."""
    task = read_task(prompt)
    if len(task.requests) != 1 or task.action not in ("compute", "diagram", "ask"):
        return None
    req = " ".join(notation(task.requests[0]).split())
    point_match = _POINT_REQUEST.fullmatch(req)
    if point_match:
        if task.action == "diagram":
            return None
        raw_x = next(group for group in point_match.groups() if group is not None)
        x = number(raw_x)
        if x is None or abs(x) > 1000:
            return None
        return "point", x
    if _GRAPH_REQUEST.fullmatch(req):
        return "graph", None
    return None


def _source(prompt: str) -> tuple[int, int, list[Point], str, Q | None] | None:
    work = _requested_work(prompt)
    if not work:
        return None
    norm = notation(prompt)
    relation_arg = _extract_relation(norm)
    if not relation_arg:
        return None
    text = re.sub(r"\s+", "", norm)
    if not re.search("直线|线段|折线|linear|straight", text) or re.search(
        "非直线|不是直线|不用直线|不以直线|nonlinear|notstraight|notlinear", text
    ):
        return None
    if not re.search(
        r"(?:区间|范围|支集)?外(?:恒|均|取|的值|皆|为|是|等于){0,4}(?:零|0)(?![.\d])|(?<!non)(?<!not)zero(?:elsewhere|outside)",
        text,
    ):
        return None
    formula = affine(relation_arg, "t")
    if not formula or "t" not in formula:
        return None
    a, b = formula.get("", Q()), formula["t"]
    if any(x.denominator != 1 or abs(x) > 50 for x in (a, b)):
        return None
    rows = [(Q(x), Q(y)) for x, y in re.findall(r"\(([+-]?\d{1,3}),([+-]?\d{1,3})\)", text)]
    if len(rows) != 3:
        return None
    left, peak, right = rows
    if not left[0] < peak[0] < right[0] or peak[1] <= 0 or left[1] or right[1]:
        return None
    return int(a), int(b), rows, work[0], work[1]


def _input(a: int, b: int, var: str = "t") -> str:
    return f"{a}{'+' if b>0 else '-'}{'' if abs(b)==1 else abs(b)}{var}"


def graph_lesson(lesson: Lesson, *, day: int = 0) -> Exercise | None:
    data = _source(lesson.prompt)
    if not data:
        return None
    a, b, rows, kind, target_x = data
    if kind == "point":
        if lesson.variant != "original" or target_x is None:
            return None
        return point_value(lesson, target_x, a, b, _input(a, b), rows)
    if lesson.variant == "reverse":
        return _forward(lesson)
    if lesson.variant == "delayed":
        return _choose(lesson, day)
    if lesson.variant == "sibling":
        a += 2
        s = _input(a, b)
        lesson.prompt = lesson.say(
            f"已知 $g(t)=f({s})$ 的折点依次为 ${format_points(rows)}$，相邻点用直线连接，区间外为零。画出 $f$，标出峰点与两端。",
            f"Join the points ${format_points(rows)}$ of $g(t)=f({s})$ by straight segments. It is zero elsewhere. Sketch $f$ and label its peak and endpoints.",
        )
    lesson.family = "map_input"
    t, h = rows[1]
    peak = a + b * t
    target = sorted((a + b * x, y) for x, y in rows)
    left, right = target[0][0], target[-1][0]
    width = right - left
    s = _input(a, b)
    inverse = f"({a}-u)/{abs(b)}" if b < 0 else f"(u-({a}))/{b}"
    mapping = f"$u={s}$"
    times = ",".join(str(x) for x, _ in rows)
    peak_sub = f"$g({t})=f({_input(a,b,'('+str(t)+')')})=f({peak})={h}$"
    order = ("从右向左", "right to left") if b < 0 else ("从左向右", "left to right")
    result = "$" + format_points(target) + "$"
    lesson.step(
        "read",
        (
            "读图，写出两个端点和峰点的坐标。",
            "Read off both endpoints and the peak as coordinate pairs.",
        ),
        ("先看题给的是哪幅图。", "Which graph is given?"),
        (
            "每个折点都写成 $(t,g(t))$，别把高度当作时间。",
            "Write each corner as $(t,g(t))$. Keep time and height separate.",
        ),
        (f"在 $g$ 上标出 ${format_points(rows)}$。", f"Mark ${format_points(rows)}$ on $g$."),
        (
            f"直线段由两端确定。要搬到新轴上的三个时刻是 ${times}$。",
            f"Endpoints determine each segment. The three times to map are ${times}$.",
        ),
        checker="points:g",
        expected=format_points(rows),
    )
    lesson.step(
        "relation",
        (
            "把 $g$ 图上的时刻 $t$ 换到 $f$ 的横轴，写出 $u$ 与 $t$ 的关系。",
            "Map time $t$ on $g$ to position $u$ on $f$. Write the relation.",
        ),
        (
            "圈出已知图和所求图。手里的横坐标属于哪一边？",
            "Mark the given and requested graphs. Which one owns the input in your hand?",
        ),
        (
            f"在 $g(t)=f({s})$ 中，$f$ 括号里的整体就是新坐标。",
            f"In $g(t)=f({s})$, the full argument of $f$ gives the new coordinate.",
        ),
        (f"令 {mapping}，得到 $g(t)=f(u)$。", f"Set {mapping}. Then $g(t)=f(u)$."),
        (
            "只换输入。等式两边是同一高度，纵坐标保持不变。",
            "Only the input changes. Both expressions give the same height.",
        ),
        checker="relation",
        expected=f"u={s}",
    )
    lesson.step(
        "peak",
        (
            "先算一个点。峰顶到了 $f$ 的哪个横坐标？",
            "Where does the peak land on the horizontal axis of $f$?",
        ),
        (f"手里的 ${t}$ 是 $t$ 还是 $u$？", f"Is the reading ${t}$ a value of $t$ or $u$?"),
        (
            f"把 $t={t}$ 代入 $g(t)=f({s})$，暂时不动其余点。",
            f"Set $t={t}$ in $g(t)=f({s})$. Leave the other points alone.",
        ),
        (peak_sub + "。", peak_sub + "."),
        (
            f"新横坐标是 ${peak}$，峰高仍为 ${h}$。",
            f"The peak now lies at ${peak}$ and still has height ${h}$.",
        ),
        checker="number:u",
        expected=str(peak),
    )
    lesson.step(
        "vertices",
        (
            "补齐另外两点，写出新图的三个坐标，再按横坐标递增连线。",
            "Map both endpoints and list all three new points. Connect them from left to right.",
        ),
        (
            "高度跟着原点走。端点的高度是多少？",
            "Carry the height with each point. What are the endpoint heights?",
        ),
        (f"依次把 ${times}$ 代入 {mapping}。", f"Substitute ${times}$ into {mapping} in turn."),
        (
            f"新图从左到右经过 {result}，区间外为零。",
            f"The new graph passes through {result}, then stays zero outside.",
        ),
        (
            f"系数是 ${b}$，旧图的点依次{order[0]}落下。先按新坐标排序再连线。",
            f"The coefficient ${b}$ places the points from {order[1]}. Sort by the new coordinates before connecting them.",
        ),
        checker="points:f",
        expected=format_points(target),
    )
    lesson.step(
        "width",
        ("用两个端点验算，新底宽是多少？", "Check the new base width using the endpoints."),
        (
            "右端减左端，宽度应为正。",
            "Subtract the left endpoint from the right. Width is positive.",
        ),
        (
            f"原底宽为 ${rows[-1][0]-rows[0][0]}$，水平距离乘以 $|{b}|$。",
            f"Multiply the old width ${rows[-1][0]-rows[0][0]}$ by $|{b}|$.",
        ),
        (
            f"${right}-({left})={width}$。两端高度为零。",
            f"${right}-({left})={width}$. Both endpoints have height zero.",
        ),
        (
            f"代回峰点还能核对 $f({peak})=g({t})={h}$。",
            f"Substitution also verifies $f({peak})=g({t})={h}$.",
        ),
        checker="number:width",
        expected=str(width),
    )
    return lesson.finish(
        goal=(
            "画出原图，标清坐标轴、两端和峰点。",
            "Sketch the original graph. Label the axes, endpoints and peak.",
        ),
        distinguish=(
            "题目给的是变换后的图。若已知原图再求变换图，坐标方程要反过来解。",
            "You know the transformed graph. Starting from the original instead would require solving the relation in the other direction.",
        ),
        principle=(
            "按题干的函数等式，输入对应时输出相等。换横坐标，保留高度。",
            "The equation in the question equates the outputs at paired inputs. Carry the height over to the new position.",
        ),
        compact=(
            f"令 {mapping}，得 $f(u)=g({inverse})$。依次连接 {result}，区间外取零。",
            f"Set {mapping}. Then $f(u)=g({inverse})$. Join {result} and set the function to zero elsewhere.",
        ),
        alternate=(
            f"也可先解出 $t={inverse}$，再让这个式子依次等于 ${times}$。例如令 ${inverse}={t}$，解得 $u={peak}$。",
            f"Solve for $t={inverse}$ first, then set that expression equal to ${times}$ in turn. At the peak, ${inverse}={t}$ gives $u={peak}$.",
        ),
        variation=(
            "只改常数项会移动整幅图。改成已知原图时，要解出时间，不能照搬这次的代入方向。",
            "Changing only the offset shifts the whole graph. When given the original graph, solve for time instead.",
        ),
        scope=(
            "可核对对应式与折点。手绘的连线、刻度和图外取值需自行对照。",
            "The relation and coordinates can be checked. Compare the drawn lines, scale and outside values yourself.",
        ),
        final="vertices",
        process=("relation",),
        review=True,
        variants=("sibling", "reverse", "delayed"),
        vertices=rows if lesson.variant == "sibling" else None,
        diagram=MappingFigure(points=rows, offset=a, factor=b, given_axis="g", target_axis="f"),
    )


def _forward(lesson: Lesson) -> Exercise:
    rows = [(Q(1), Q(0)), (Q(4), Q(3)), (Q(6), Q(0))]
    lesson.family = "solve_input"
    pts = "$" + format_points(rows) + "$"
    lesson.prompt = lesson.say(
        f"折线 $q$ 依次经过 {pts}，区间外为零。令 $r(t)=q(9-3t)$。求 $r$ 的峰时刻和底宽与原底宽之比，按此顺序写出两个数。",
        f"The graph of $q$ joins {pts} and is zero outside. For $r(t)=q(9-3t)$, give its peak time and its base width divided by the original width, in that order.",
    )
    lesson.step(
        "peak_equation",
        ("列出到达原峰的方程。", "Set up the equation for reaching the original peak."),
        ("已知的横坐标属于 $q$。", "The known coordinate belongs to $q$."),
        ("令 $q$ 的输入等于原峰时刻。", "Set the argument of $q$ equal to its peak time."),
        ("$9-3t=4$。", "$9-3t=4$."),
        (
            "要让 $r$ 达到最大值，括号里的数必须到达 $q$ 的峰。",
            "The argument must reach the peak of $q$ for $r$ to attain its maximum.",
        ),
        checker="equation:t",
        expected="t=5/3",
    )
    lesson.step(
        "time",
        ("解出峰时刻。", "Solve for the peak time."),
        ("先移项，再除以带符号的系数。", "Rearrange first and keep the sign of the coefficient."),
        ("$-3t=4-9$。", "$-3t=4-9$."),
        ("$t=5/3$。", "$t=5/3$."),
        ("代回得 $9-3(5/3)=4$。", "Substitution gives $9-3(5/3)=4$."),
        checker="number:t",
        expected="5/3",
    )
    lesson.step(
        "ratio",
        ("底宽变为原来的几倍？", "What fraction of the original base width remains?"),
        ("两端的距离与平移量无关。", "Translation does not change distances."),
        (
            "原横坐标每变 3，$t$ 只变 1。",
            "For a change of 3 in the original input, time changes by only 1 in magnitude.",
        ),
        ("宽度比为 $1/3$。", "The width ratio is $1/3$."),
        (
            "负号改变方向，比例取绝对值。",
            "The sign reverses the direction. Use the absolute ratio.",
        ),
        checker="number:width",
        expected="1/3",
    )
    lesson.step(
        "pair",
        (
            "按顺序写峰时刻和底宽比，逗号分隔。",
            "Enter peak time and width ratio, separated by a comma.",
        ),
        ("先写时刻，再写比值。", "Time comes first."),
        (
            "时刻从方程解出，比例从两端的间距求出。",
            "Solve for the time and compare endpoint distances.",
        ),
        ("$5/3, 1/3$。", "$5/3, 1/3$."),
        ("第二个数无单位。", "The second value is dimensionless."),
        checker="pair",
        expected="5/3,1/3",
    )
    return lesson.finish(
        goal=("求峰时刻与宽度比。", "Find peak time and width ratio."),
        distinguish=(
            "已知的是括号内函数的图。这次要解出时间。",
            "The inner function is given, so solve for time.",
        ),
        principle=(
            "同一高度对应同一个已知折点。峰点唯一，底宽用距离比。",
            "The unique peak fixes the input. The width ratio compares distances.",
        ),
        compact=(
            "$9-3t=4$，故 $t=5/3$。底宽乘以 $1/|{-3}|=1/3$。",
            "$9-3t=4$ gives $t=5/3$. The width scales by $1/|{-3}|=1/3$.",
        ),
        alternate=(
            "两端分别在 $1$ 和 $8/3$，底宽 $5/3$ 除以原底宽 $5$。",
            "The new endpoints are $1$ and $8/3$. Divide the new width $5/3$ by the original width $5$.",
        ),
        variation=(
            "常数项平移峰的位置，不改变宽度比。",
            "The offset moves the peak without changing the width ratio.",
        ),
        scope=(
            "只核对峰时刻、宽度比与所列方程。",
            "Only the peak time, width ratio and supplied equation are checked.",
        ),
        vertices=rows,
        final="pair",
        process=("peak_equation",),
        variants=("delayed",),
    )


def _choose(lesson: Lesson, day: int) -> Exercise:
    # The two candidates agree in width but not in the position of the peak.
    lesson.family = "distinguish_shift"
    x = 2 + day % 7
    offset = 2 + x
    other = offset + 2
    right = "A" if day % 2 else "B"
    a, b = (offset, other) if right == "A" else (other, offset)
    vertices = f"$({x-1},0),({x},4),({x+3},0)$"
    candidates = f"A. $q({a}-2t)$     B. $q({b}-2t)$"
    lesson.prompt = lesson.say(
        f"折线 $q$ 经过 {vertices}，区间外为零。新图在 $t=1$ 处达到唯一峰值。哪一个式子能表示新图？写出保留的选项，并代入说明为什么排除另一个。\n{candidates}",
        f"Join {vertices} to get $q$, zero elsewhere. The new graph has its only peak at $t=1$. Choose the expression that fits and explain by substitution why the other cannot.\n{candidates}",
    )
    lesson.step(
        "inputs",
        (
            "分别写出两式在峰时刻的输入，按 A、B 排列。",
            "List the two inputs at the peak time in order A, B.",
        ),
        ("先从图上读出峰对应的横坐标。", "Read the old peak coordinate first."),
        ("把 $t=1$ 分别代入两个括号。", "Set $t=1$ inside each pair of parentheses."),
        (f"两次得到 ${a-2},{b-2}$。", f"The inputs are ${a-2},{b-2}$."),
        (f"只有 ${x}$ 能让 $q$ 取到峰值。", f"Only ${x}$ reaches the unique peak of $q$."),
        checker="pair",
        expected=f"{a-2},{b-2}",
    )
    lesson.step(
        "choice",
        ("保留 A 还是 B？", "Which expression remains, A or B?"),
        ("不要只比较伸缩比例。", "The scale alone cannot distinguish them."),
        ("检查哪一项的输入等于原峰横坐标。", "Which argument equals the original peak position?"),
        (f"保留 {right}。", f"Keep {right}."),
        (f"另一项此时输入为 ${x+2}$，错过了峰。", f"The other input is ${x+2}$, missing the peak."),
        checker="choice",
        expected=right,
    )
    return lesson.finish(
        goal=("选出表达式，给出排除依据。", "Choose the expression and justify the exclusion."),
        distinguish=(
            "两式底宽相同，峰的位置不同。",
            "Both widths agree. The peak positions differ.",
        ),
        principle=(
            "唯一的峰值要求括号里的输入恰好命中原峰。",
            "The argument must reach the unique original peak.",
        ),
        compact=(
            f"${offset}-2={x}$，而 ${other}-2={x+2}$，故选 {right}。",
            f"${offset}-2={x}$ but ${other}-2={x+2}$. Keep {right}.",
        ),
        alternate=(
            "也可以分别求出两项的峰时刻，核对哪一项等于 1。",
            "Solve separately for each peak time and check which equals 1.",
        ),
        variation=(
            "若存在平台峰，单个点可能不足以排除其中一项。",
            "A flat peak could make a single observation inconclusive.",
        ),
        scope=(
            "核对两个输入与选择。文字论证需另行复核。",
            "Both inputs and the choice can be checked. Review prose separately.",
        ),
        vertices=[(x - 1, 0), (x, 4), (x + 3, 0)],
        final="choice",
        process=("inputs",),
    )
