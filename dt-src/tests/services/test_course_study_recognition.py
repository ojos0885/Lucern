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
