"""Report evidence, never inferred intent, fabricated scores or a hidden method."""

from __future__ import annotations

import re

from deeptutor.learning.models import ProblemStepSpec
from deeptutor.services.practice.stem_verifiers import (
    CHECKER_TO_PLUGIN,
    dispatch_stem_answer,
    normalize_checker_name,
)

from .attempt_models import AttemptCheck, StudyAttemptResult, StudyWork
from .exercise import Exercise
from .expression import Q, affine, axis_relation, notation, number, points
from .models import StudyLanguage


def _scalar(s: str, label: str) -> Q | None:
    v = notation(s).strip().rstrip("。")
    aliases = {
        "n": r"n(?:_?0)?|周期|period",
        "t": "t|time|峰时刻",
        "width": "w|width|底宽比?|比例",
        "ratio": "ratio|圈数",
        "u": "u|峰点|峰|peak",
        "e": "e|能量|energy",
    }
    fn_label = re.fullmatch(r"([a-z])\(([^()]+)\)", label)
    if fn_label:
        fn_name, expected_arg = fn_label.groups()
        expected_x = number(expected_arg)
        lead = re.match(
            rf"^{re.escape(fn_name)}\s*\(\s*((?:[^()]|\((?:[^()]|\([^()]*\))*\)){{1,48}})\s*\)\s*(?:=|:)\s*",
            v,
        )
        if lead and expected_x is not None and number(lead.group(1)) == expected_x:
            v = v[lead.end() :]
    else:
        v = re.sub("^(?:" + aliases.get(label, re.escape(label)) + r")\s*(?:=|:)\s*", "", v)
    # Only accept a chain of equal numeric terms when all entries agree.
    values = [number(part) for part in v.split("=")]
    return values[0] if values and all(x == values[0] for x in values) else None


def _equation(value: str) -> Q | None:
    if value.count("=") != 1 or "t" not in value:
        return None
    a, b = value.split("=")
    if affine(a, "t") is None or affine(b, "t") is None:
        return None
    data = affine(f"({a})-({b})", "t")
    if not data or "t" not in data:
        return None
    return -data.get("", Q()) / data["t"]


def _pair(value: str) -> tuple[Q, Q] | None:
    text = notation(value).strip()
    if text.startswith("(") and text.endswith(")") and text.count("(") == 1:
        text = text[1:-1]
    parts = re.split("[,、;\n]", text)
    if len(parts) != 2:
        return None
    x, y = (_scalar(parts[0].strip(), "t"), _scalar(parts[1].strip(), "width"))
    return (x, y) if x is not None and y is not None else None


def _read(checker: str, raw: str):
    kind, _, sym = checker.partition(":")
    if kind == "points":
        return points(raw, sym)
    if kind == "number":
        return _scalar(raw, sym)
    if kind == "equation":
        return _equation(raw)
    if kind == "relation":
        return axis_relation(raw, "u", "t")
    if kind == "index":
        return axis_relation(raw, "n", "m")
    if kind == "choice":
        return raw.upper() if raw.upper() in ("A", "B") else None
    if kind == "pair":
        return _pair(raw)
    return None


def _stem_check(step: ProblemStepSpec, raw: str, lang: StudyLanguage) -> tuple[str, tuple[str, str]] | None:
    """Delegate unrecognized STEM checkers to the 10-subject deterministic stem_verifiers."""
    checker_raw = str(step.checker or "").strip()
    expected_raw = str(step.expected_answer or "").strip()
    if not checker_raw or not expected_raw:
        return None

    subject_id = ""
    stem_checker = ""
    if checker_raw.startswith("stem:"):
        _, _, rest = checker_raw.partition(":")
        if ":" in rest:
            subject_id, _, stem_checker = rest.partition(":")
        else:
            stem_checker = rest
    else:
        norm = normalize_checker_name(checker_raw)
        if norm in CHECKER_TO_PLUGIN:
            stem_checker = norm
        else:
            return None

    res = dispatch_stem_answer(
        expected=expected_raw,
        answer=raw,
        subject_id=subject_id,
        checker=stem_checker,
        language=lang,
    )
    if res is None or res.passed is None:
        return None
    if res.passed:
        return "match", ("这一项与题干推导相符。", "This entry agrees with the derivation.")
    hint = (res.zero_spoiler_hint or "").strip()
    if hint:
        return "mismatch", (hint, hint)
    return "mismatch", _difference(step.step_id, checker_raw)


def check_line(step: ProblemStepSpec, answer: str, lang: StudyLanguage) -> AttemptCheck:
    raw = answer.strip()
    key = step.step_id
    if not raw:
        outcome = "missing"
        message = ("还没有填写这一步。", "No response for this step yet.")
    else:
        value = _read(step.checker, raw)
        expected = _read(step.checker, step.expected_answer)
        if value is None or expected is None:
            stem_outcome = _stem_check(step, raw, lang)
            if stem_outcome is not None:
                outcome, message = stem_outcome
            else:
                outcome = "unknown"
                message = (
                    (
                        "暂时无法核对这种写法。保留原推导，展开参考步骤自行对照。",
                        "This notation needs review. Keep your work and compare it with the reference.",
                    )
                    if step.checker
                    else (
                        "这一步需要核对依据，暂不自动判断。",
                        "Check the evidence for this step manually.",
                    )
                )
        elif value == expected:
            outcome = "match"
            message = ("这一项与题干推导相符。", "This entry agrees with the derivation.")
        else:
            outcome = "mismatch"
            message = _difference(key, step.checker)
    return AttemptCheck(
        step_id=key, outcome=outcome, message=message[lang == "en"], observed=answer
    )


def _difference(key: str, checker: str) -> tuple[str, str]:
    by_key = {
        "read": (
            "给出的折点与题图不一致。请逐个读出时间和高度。",
            "These coordinates differ from the given vertices. Read each time and height again.",
        ),
        "relation": (
            "这条对应式与题干不等价。先标出手里的是哪幅图的横坐标。",
            "This relation is not equivalent to the given one. Identify the axis you started on.",
        ),
        "peak": (
            "这个峰的位置对不上。请写出你把原峰时刻代入的那条式子。",
            "The peak is in a different position. Write down the expression where you used the peak time.",
        ),
        "width": (
            "底宽与端点的距离不一致。重新算右端减左端。",
            "The width disagrees with the endpoint distance. Check right minus left.",
        ),
        "cycles": (
            "这个数不是最小正周期。请写出每平移一项相差几圈。",
            "This is not the least positive period. Show the turns per sample.",
        ),
        "index": (
            "这个下标关系与原式不同。把一个原样本代回检查。",
            "This index relation differs from the original. Test one sample.",
        ),
        "energy": (
            "能量值对不上。请列出求平方前的各个样本。",
            "The energy differs. List the samples before squaring.",
        ),
        "origin": (
            "原点处的幅值对不上。只看下标为零时的加法。",
            "The value at zero differs. Check just the addition at that index.",
        ),
        "product": (
            "乘积样本对不上。在同一位置写出两个因子再核对。",
            "The product samples differ. Write both factors at the same index.",
        ),
        "peak_equation": (
            "这条方程解出的时间没有命中原峰。",
            "The time implied by this equation misses the original peak.",
        ),
        "pair": (
            "这对结果与题意不符。先写出峰点方程，再核对宽度比。",
            "The pair differs. Show your peak equation, then check the width ratio.",
        ),
        "choice": (
            "这个选项在指定时刻没有达到峰值。",
            "This expression misses the peak at the specified time.",
        ),
        "time": (
            "这个时刻对不上。请代入函数括号里的对应式，保留斜率的符号重新解出 t。",
            "This time differs. Solve the equation inside the parentheses again, keeping the sign of the slope.",
        ),
        "height": (
            "这个高度与题图对应的线段取值不符。请先核对落在原图上的时刻。",
            "This height differs from the segment value on the given graph. Check the mapped time first.",
        ),
    }
    if key in by_key:
        return by_key[key]
    if checker.startswith("points:"):
        return (
            "坐标与题目要求不符。请写出从一个点到另一个点的对应式。",
            "These coordinates do not match. Show the map for one point.",
        )
    return (
        "这一项与题干推导不符。请补上所用条件和计算。",
        "This entry differs. Show the condition and calculation you used.",
    )


def _reason(line: str, exercise: Exercise) -> tuple[str, str] | None:
    """Recognize explicit claims only. A student's prose is not an ordered solution tree."""
    raw = notation(line).strip().strip("。;")
    s = re.sub(r"\s+", "", raw)
    family = exercise.spec.angle
    if len(s) > 180 or not s:
        return None
    if family == "graph_value":
        if re.fullmatch(r"t=[^=]+(?:=[^=]+)*", s) and _scalar(raw, "t") is not None:
            return "time", raw
    if family == "map_input":
        if "=" in s and (
            ("u" in s and "t" in s) or (("t" in s or "u" in s) and "g(" in s and "f(" in s)
        ):
            return "relation", raw
        match = re.fullmatch(
            r"(?:.*(?:峰|peak)[^，,。;]*[,;])?(?:峰点|peak|峰)?u=([^=]+(?:=[^=]+)?)", s
        )
        if match and ("峰" in s or "peak" in s):
            return "peak", match[1]
        if re.fullmatch(r"g\([+-]?\d+\)=f\([+-]?\d+\)", s) and exercise.diagram:
            t = max(exercise.diagram.points, key=lambda point: point[1])[0]
            if s.startswith(f"g({t:g})"):
                return "peak", s.split("f(")[1][:-1]
    if (
        family == "solve_input"
        and "t" in s
        and "=" in s
        and not re.fullmatch(r"(?:t=[^t]+|[^t]+=t)", s)
    ):
        return "peak_equation", raw
    if family == "distinguish_shift" and _pair(raw):
        return "inputs", raw
    if family in ("index_reflection", "reflected_product") and "m" in s and "n" in s and "=" in s:
        return "index", raw
    if family == "integer_period" and re.match(r"(?:ω/\(?2π\)?|ratio|圈数)=", s):
        return "turns", s.split("=", 1)[1]
    if family == "combined_energy" and re.match(r"[a-z]\[0\]=", s):
        return "origin", raw
    if family == "sample_energy" and points(raw, exercise.spec.steps[0].checker.partition(":")[2]):
        return "support", raw
    return None


def mark_work(
    exercise: Exercise,
    work: StudyWork,
    lang: StudyLanguage,
    *,
    independent: bool,
    first: bool,
    help_count: int,
) -> StudyAttemptResult:
    by_id = {s.step_id: s for s in exercise.spec.steps}
    checks = []
    differences = []

    def check(key: str, line: str, *, final: bool = False) -> AttemptCheck:
        result = check_line(by_id[key], line, lang)
        checks.append(result)
        if result.outcome == "mismatch" and not final:
            differences.append(result)
        return result

    for step in exercise.spec.steps:
        if work.responses.get(step.step_id, "").strip():
            check(
                step.step_id,
                work.responses[step.step_id],
                final=step.step_id == exercise.final_step,
            )
    unparsed = len(work.reasoning.strip().splitlines()) > 48
    for line in work.reasoning.strip().splitlines()[:48]:
        if not line.strip():
            continue
        recognized = _reason(line, exercise)
        if recognized:
            key, value = recognized
            check(key, value)
        else:
            unparsed = True
    if not exercise.final_step:
        final = None
    elif work.final.strip():
        final = check(exercise.final_step, work.final, final=True)
    else:
        final = next((c for c in checks if c.step_id == exercise.final_step), None)
    outcomes = {r.outcome for r in checks}
    matched = {r.step_id for r in checks if r.outcome == "match"}
    if not exercise.final_step:
        status = "review"
        message = (
            "已保留你的作答。请按题面和参考资料核对。",
            "Your answer is saved. Compare it with the prompt and available references.",
        )
    elif "mismatch" in outcomes:
        status = "revise"
        if differences:
            message = (differences[0].message,) * 2
        elif final and final.outcome == "mismatch":
            message = (final.message,) * 2
        else:
            message = (
                "步骤中的结果与最后作答有出入，请逐项核对。",
                "A step and the final response differ. Compare the entries.",
            )
    elif not final or final.outcome != "match":
        status = "review"
        message = (
            "还不能确定结果。保留作答，对照参考解或补充过程。",
            "There is not enough evidence. Keep your answer and compare with the reference.",
        )
    elif (
        exercise.requires_review
        or unparsed
        or "unknown" in outcomes
        or not set(exercise.process) <= matched
    ):
        status = "result_only"
        message = (
            "所填结果相符。其余推导或图形仍需对照。",
            "The result matches. Other reasoning or drawings still need review.",
        )
    else:
        status = "verified"
        message = (
            "结果和可核对的中间量都相符。",
            "The result and the checked intermediate values agree.",
        )
    return StudyAttemptResult(
        status=status,
        checks=checks,
        first_difference=differences[0] if differences else None,
        summary=message[lang == "en"],
        scope=exercise.scope,
        independent=independent,
        first_exposure=first,
        help_count=help_count,
    )
