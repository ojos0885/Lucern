"""Read a single value of the original function from its transformed graph."""

from __future__ import annotations

from .exercise import Exercise, Lesson
from .expression import Point, Q


def point_value(
    lesson: Lesson, x: Q, offset: int, factor: int, formula: str, rows: list[Point]
) -> Exercise:
    """Exactly interpolate a triangular graph with explicitly stated support."""
    lesson.family = "graph_value"
    t = (x - offset) / factor
    left, peak, right = rows
    lesson.step(
        "time",
        (
            f"要读 $f({x})$，该在已知的 $g$ 图上找哪个时刻？",
            f"At what time on the given graph of $g$ can you read $f({x})$?",
        ),
        (
            f"把 $f({x})$ 和 $f({formula})$ 并排看。让两个括号里的数相同。",
            f"Compare $f({x})$ with $f({formula})$. Make their arguments equal.",
        ),
        (
            f"解 ${formula}={x}$，保留斜率的符号。",
            f"Solve ${formula}={x}$, keeping the sign of the slope.",
        ),
        (
            f"解得 $t=({x}-({offset}))/({factor})={t}$。因此 $f({x})=g({t})$。",
            f"Solving gives $t=({x}-({offset}))/({factor})={t}$. Hence $f({x})=g({t})$.",
        ),
        (
            f"题目指定的 ${x}$ 在 $f$ 的横轴上。直接去 $g$ 的横轴读 ${x}$，读到的是 $f({offset + factor * x})$。",
            f"Here ${x}$ lies on the $f$ axis. Reading $g({x})$ directly would give $f({offset + factor * x})$.",
        ),
        checker="number:t",
        expected=str(t),
    )
    known = dict(rows)
    if t in known:
        y = known[t]
        detail = (
            f"$({t},{y})$ 正好是已知折点，直接读它的纵坐标。",
            f"$({t},{y})$ is a given corner. Read its vertical coordinate.",
        )
    elif not left[0] < t < right[0]:
        y = Q()
        detail = (
            f"${t}$ 落在 $[{left[0]},{right[0]}]$ 外。题目规定图外为零，不能延长斜线。",
            f"${t}$ is outside $[{left[0]},{right[0]}]$. Use zero outside, without extrapolating a segment.",
        )
    else:
        (s, a), (e, b) = (left, peak) if t < peak[0] else (peak, right)
        ratio = (t - s) / (e - s)
        y = a + (b - a) * ratio
        frac = rf"$\frac{{{t}-({s})}}{{{e}-({s})}}={ratio}$"
        y_calc = f"${a}+({b}-{a})({ratio})={y}$"
        detail = (
            f"从 $({s},{a})$ 走向 $({e},{b})$，横向走过整段的 {frac}。这段是直线，高度按同一比例变化，得到 {y_calc}。",
            f"From $({s},{a})$ to $({e},{b})$, the horizontal fraction is {frac}. On a straight segment the same fraction applies to the height change, giving {y_calc}.",
        )
    result = f"$f({x})=g({t})={y}$"
    lesson.step(
        "height",
        (
            f"找准所在的线段或区间，写出 $f({x})$ 的值。",
            f"Locate the segment or interval. Give the value of $f({x})$.",
        ),
        (
            "先和两个端点比较，再和峰顶比较。",
            "Compare with the two endpoints first and the peak second.",
        ),
        (
            "在直线段上，走过的水平比例和高度改变量的比例相同。",
            "Within a straight segment the fraction of horizontal travel equals the fraction of vertical change.",
        ),
        (detail[0] + "所以 " + result + "。", detail[1] + " Thus " + result + "."),
        (
            "横坐标用来找位置，最后写的是对应的高度。",
            "The horizontal coordinate locates the point. Its height is the answer.",
        ),
        checker=f"number:f({x})",
        expected=str(y),
    )
    return lesson.finish(
        goal=(f"求一个高度 $f({x})$。", f"Find the height $f({x})$."),
        distinguish=(
            "已知目标横坐标，反过来找原图上的时刻。只需定位一个点。",
            "You have one target input. Work backwards to its time on the given graph.",
        ),
        principle=(
            f"在 $g(t)=f({formula})$ 中，令 ${formula}={x}$，两边就是要找的同一高度。",
            f"In $g(t)=f({formula})$, setting ${formula}={x}$ makes both sides the required height.",
        ),
        compact=(
            f"解 ${formula}={x}$ 得 $t={t}$。{result}。",
            f"Solve ${formula}={x}$ for $t={t}$. {result}.",
        ),
        alternate=(
            "也可以先把三个折点换到目标轴上，在新图上读值。",
            "Alternatively transfer the three corners first and read the new graph.",
        ),
        variation=(
            "如果要求整张图，手里拿着的就变成三个原图时刻，该往哪个方向代？",
            "If asked for the full graph, you start with three given times. Which direction should you substitute?",
        ),
        scope=(
            "按题面明确给出的三个折点、直线连接和区间外取值核对。",
            "Check against the three stated corners, straight segments and specified outside value.",
        ),
        final="height",
        process=("time",),
    )
