"""Recognise the requested work before suggesting a method for a new upload."""

import pytest

from deeptutor.services.course_study.paper_parser import Row, segment_rows


def parse(*lines):
    return segment_rows(
        [(1, [Row(s, (i + 1) / (len(lines) + 2)) for i, s in enumerate(lines)])], "fresh", "zh"
    )


@pytest.mark.parametrize(
    ("task", "needle"),
    [
        ("求 f(0)。", "函数值"),
        ("反推 f 的图像。", "原图"),
        ("求 g(t) 的能量。", "能量"),
        ("说明为什么横轴的次序改变。", "解释"),
    ],
)
def test_same_givens_different_request(task, needle):
    (row,) = parse("7. 已知非周期信号 g(t)=f(1-2t)。" + task)
    assert needle in row.method


@pytest.mark.parametrize(
    ("text", "needle"),
    [
        ("（i）求 𝑃(𝐶 ∪ 𝐹) 。", "并集"),
        ("(ii) Compute P (C | F).", "条件概率"),
        ("(iii) Determine whether the two random variables are independent.", "独立"),
        ("(iv) Compute the variance of Y.", "方差"),
        ("(v) Find all solutions of Ax = 0. Describe its null space.", "零空间"),
        ("(vi) Sketch the magnitude of the Fourier transform.", "频谱"),
        ("(vii) Calculate the Laplace transform and state its region of convergence.", "拉普拉斯"),
        ("(viii) Set up, but do not evaluate, an integral for the area.", "只列"),
        ("(ix) 比较甲乙两段史料对城市建设的不同态度，并引用原文。", "比较"),
        ("(x) 试证明对每个正整数 n，前 n 个奇数的和为平方数。", "证明"),
    ],
)
def test_subject_and_notation_can_change(text, needle):
    _, row = parse("Question 4. The first part involved a periodic signal.", text)
    assert needle in row.method
    assert not row.checked


def test_heading_is_not_a_default_solution_for_a_child():
    _, row = parse("Question 2. Fourier analysis", "(a) See class handout.")
    assert not row.method


@pytest.mark.parametrize(
    ("line", "needs"),
    [
        ("根据右图给出的曲线，求曲线下的面积。", True),
        ("The plot shows the distribution. Which has the greatest spread?", True),
        ("Data are listed in Table 2. Estimate the mean.", True),
        ("Use the circuit below to find the current.", True),
        ("按以下数据作图，横坐标表示秒。", False),
        ("请画出示意图并解释理由。", False),
        ("Show your region in a figure on the next sheet.", False),
        ("Draw a graph of h(t) and label the axes.", False),
        ("Which of the following statements is true?", False),
    ],
)
def test_given_visual_distinct_from_requested_drawing(line, needs):
    (item,) = parse("3. " + line)
    assert item.needs_figure is needs


def test_single_unnumbered_problem_keeps_its_setup_and_stops_before_solutions():
    (item,) = parse("设事件 M 与 N 互斥。", "求 P(M∪N)。", "参考答案", "答案不可见")
    assert item.prompt == "设事件 M 与 N 互斥。\n求 P(M∪N)。"
    assert item.number == "1" and not item.checked and "并集" in item.method
    assert not parse("Final examination", "Name and date", "Total score")
    assert not parse("Solutions", "Explain the condition.")


def test_parent_totals_are_supported_only_by_consistent_explicit_breakdowns():
    rows = parse("Problem 3. (12 pts: 5,7)", "(a) First", "(b) Second", "(i) Part", "(ii) Part")
    assert [i.marks for i in rows] == [12, 5, 7, None, None]
    rows = parse("Problem 3. (12 pts: 5,9)", "(a) First", "(b) Second")
    assert [i.marks for i in rows] == [12, None, None]
    rows = parse("Problem 3. (12 pts: 5,7)", "(a) First (6 points)", "(b) Second")
    assert [i.marks for i in rows] == [12, 6, None]


def test_keep_standalone_appendices_out_of_question_text_without_losing_the_next_question():
    rows = segment_rows(
        [
            (1, [Row("Problem 6: Estimate this probability.", 0.2)]),
            (
                2,
                [
                    Row("Standard normal table of left tail probabilities", 0.10),
                    Row("0.015 0.033 0.050", 0.21),
                ],
            ),
            (3, [Row("Extra paper", 0.10)]),
            (4, [Row("Problem 7: Construct a confidence interval.", 0.15)]),
        ],
        "s",
        "en",
    )
    assert len(rows) == 2
    assert [r.page for r in rows[0].regions] == [1]
    assert "0.015" not in rows[0].prompt


def lesson_for(prompt: str, context: str = ""):
    from deeptutor.services.course_study.comparisons import comparison
    from deeptutor.services.course_study.discrete import discrete_lesson
    from deeptutor.services.course_study.exercise import Lesson
    from deeptutor.services.course_study.time_mapping import graph_lesson

    lesson = Lesson("new-work", prompt, "zh", "original", "comparison")
    return graph_lesson(lesson) or discrete_lesson(lesson, "", context) or comparison(lesson, context)


CHART = "已知 g(t)=f(1-2t)，折点为 (0,0)、(1,2)、(3,0)，相邻点用直线相连，区间外恒为零。"


@pytest.mark.parametrize(
    ("ask", "time", "y"),
    [
        ("求 f(0)。", "1/2", "1"),
        ("求 f(-1)。", "1", "2"),
        ("求 f(-2)。", "3/2", "3/2"),
        ("求 f(9)。", "-4", "0"),
        ("Find f(-4).", "5/2", "1/2"),
        ("Evaluate $f(1)$.", "0", "0"),
        (r"求 $f(\frac{1}{2})$。", "1/4", "1/2"),
        ("Evaluate 𝑓(0).", "1/2", "1"),
        ("求 ｆ（０）。", "1/2", "1"),
    ],
)
def test_point_value_is_not_a_request_for_all_vertices(ask, time, y):
    from deeptutor.services.course_study.checks import check_line

    ex = lesson_for(CHART + ask)
    assert ex.final_step == "height" and not ex.variants
    assert ex.spec.steps[0].expected_answer == time
    assert check_line(ex.spec.steps[-1], y, "zh").outcome == "match"
    assert check_line(ex.spec.steps[-1], "(-5,0),(-1,2),(1,0)", "zh").outcome == "unknown"


@pytest.mark.parametrize(
    "prompt",
    [
        CHART + "求 f(0) 的导数。",
        CHART + "求 f 的最大值。",
        CHART + "求 f(t) 的表达式。",
        CHART + "求 f(0) 和 f(1)。",
        CHART + "反推 f 的图像，并求 f(0)。",
        CHART + "Find f(0) + 4.",
        CHART + "求 f(-1)/2。",
        CHART.replace("=f(1-2t)", "=f(1-2t)+1") + "画出 f。",
        CHART.replace("g(t)", "2g(t)") + "求 f(0)。",
        CHART + "Find f(1.5) and sketch f(t).",
        "已知最小周期为8，x[n]=sin(πn/4)。求 x[2]。",
        "设 x[0]=1, x[1]=2，其余为零。已知能量为5，求平均功率。",
        "已知 x[0]=2，x[1]=3，其余为零，y[n]=x[n]x[1-n]。求 y[1]。",
        "已知 x[0]=2，x[1]=3，其余为零，y[n]=x[n]x[1-n]。求 x[0]。",
        "已知 x[0]=2，x[1]=3，其余为零，求 y[n]=x[n]x[1-n] 的总和。",
        "已知 x[0]=2，x[1]=3，其余为零，求 x[n] 的能量与功率。",
        "给定 x[0]=2，其余为零。判断 x[n] 的能量是否为 4。",
        "设 x[0]=2，x[1]=3，其余为零，只列出能量的求和式，不用计算。",
        # Additional adversarial boundary rejections:
        CHART.replace("=f(1-2t)", "=-f(1-2t)") + "求 f(0)。",
        CHART + "判断 f(0) 是否等于 1。",
        CHART + "Find 2f(0).",
        CHART + "Evaluate f(0) - f(1).",
        CHART + "画出 f(t) 的导数图像。",
        # Space-separated LHS modifiers, trailing RHS factors/superscripts, and compound clauses:
        CHART.replace("g(t)", "2 g(t)") + "求 f(0)。",
        CHART.replace("g(t)", "1 + g(t)") + "求 f(0)。",
        CHART.replace("g(t)", "- g(t)") + "求 f(0)。",
        CHART.replace("g(t)", "2 * g(t)") + "求 f(0)。",
        CHART.replace("=f(1-2t)", "=f(1-2t) e^{-t}") + "求 f(0)。",
        CHART.replace("=f(1-2t)", "=f(1-2t)²") + "求 f(0)。",
        CHART.replace("=f(1-2t)", "=f(1-2t) y") + "求 f(0)。",
        CHART + "画出 f(t) 的图像，并写出底宽和面积。",
        CHART + "反推 f 的图像，并写出 f(t) 的积分。",
        CHART + "反推 f 的图像，并写出 g(0)。",
        # Discrete scaled targets, wrong target variable, LHS coefficients, and compound requests:
        "设 x[0]=1, x[1]=2，其余为零。求 2x[n] 的能量。",
        "设 x[0]=1, x[1]=2，其余为零，y[n]=x[n]+δ[n]。求 x[n] 的能量。",
        "设 x[0]=1, x[1]=2，其余为零，y[n]=x[n]+δ[n]。求 y[n] 的能量并画出 y[n]。",
        "设 x[0]=1, x[1]=2，其余为零，2y[n]=x[n]+δ[n]。求 y[n] 的能量。",
        "设 x[0]=1, x[1]=2，其余为零。求 x[n] 在 n>=1 上的能量。",
        "设 x[0]=1, x[1]=2，其余为零。求 x[n] 能量的一半。",
        "已知 x[0]=2，x[1]=3，其余为零，2y[n]=x[n]x[1-n]。画出 y[n]。",
        "已知 x[0]=2，x[1]=3，其余为零，-y[n]=x[1-n]。画出 y[n]。",
        "已知 x[0]=2，x[1]=3，其余为零，y[n]=x[n]x[1-n]。画出 y[n] 并标出位置和总和。",
        "已知 x[n]=sin(πn/4)，求 x[n] 的最小周期与频率。",
        "已知 x[n]=sin(πn/4)，求 x[n] 的最小周期，并画出波形。",
    ],
)
def test_point_or_topic_alone_cannot_authorise_a_different_automatic_check(prompt):
    assert not lesson_for(prompt).final_step


def test_change_of_axis_and_of_requested_work():
    from deeptutor.services.course_study.attempt_models import StudyWork
    from deeptutor.services.course_study.checks import mark_work
    from deeptutor.services.course_study.exercise import Lesson
    from deeptutor.services.course_study.time_mapping import graph_lesson

    ex = lesson_for(CHART.replace("1-2t", "-5+3t") + "求 f(1)。")
    assert [s.expected_answer for s in ex.spec.steps] == ["2", "1"]
    marked = mark_work(
        ex,
        StudyWork(final="f(1)=1", reasoning="t=2"),
        "zh",
        independent=True,
        first=True,
        help_count=0,
    )
    assert marked.status == "verified"
    # Point-value prompts must not emit graph-sketching variants.
    variant_lesson = Lesson("v", CHART + "求 f(0)。", "zh", "reverse", "comparison")
    assert graph_lesson(variant_lesson) is None
    graph = lesson_for(CHART + "画出 f(t) 的图像并标记峰点。")
    assert graph.final_step == "vertices"


def test_graph_value_accepts_equivalent_argument_forms_and_chained_time_reasoning():
    from deeptutor.services.course_study.attempt_models import StudyWork
    from deeptutor.services.course_study.checks import check_line, mark_work

    ex = lesson_for(CHART + "Find f(0.5).")
    assert [s.expected_answer for s in ex.spec.steps] == ["1/4", "1/2"]
    assert check_line(ex.spec.steps[-1], "f(0.5)=1/2", "zh").outcome == "match"
    assert check_line(ex.spec.steps[-1], r"f(\frac{1}{2}) = 0.5", "zh").outcome == "match"
    assert check_line(ex.spec.steps[-1], "f(1)=1/2", "zh").outcome == "unknown"
    chained = mark_work(
        ex,
        StudyWork(final="f(0.5)=0.5", reasoning="t=(0.5-1)/(-2)=1/4"),
        "zh",
        independent=True,
        first=True,
        help_count=0,
    )
    assert chained.status == "verified"
    inconsistent = mark_work(
        ex,
        StudyWork(final="1/2", reasoning="t=2=1/4"),
        "zh",
        independent=True,
        first=True,
        help_count=0,
    )
    assert inconsistent.status == "result_only"
    wrong_time = mark_work(
        ex,
        StudyWork(final="1/2", reasoning="t=2"),
        "zh",
        independent=True,
        first=True,
        help_count=0,
    )
    assert wrong_time.status == "revise"
    assert wrong_time.first_difference and wrong_time.first_difference.step_id == "time"
    assert "时刻" in wrong_time.summary
