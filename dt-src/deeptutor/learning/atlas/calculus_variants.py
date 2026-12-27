"""Teach the actual calculus variant, including those loaded from older course packs."""

from __future__ import annotations

from dataclasses import dataclass
from fractions import Fraction
import re
from typing import Any

from deeptutor.learning.models import StepScaffoldProblemSpec


@dataclass(frozen=True)
class ExponentialRemainder:
    """Validated (exp(ax) - 1 - ax) / (b x²) as x tends to zero."""

    a: int
    b: int

    @property
    def denominator(self) -> str:
        return "x^2" if self.b == 1 else f"{self.b}x^2"

    def enrichment(self, spec: StepScaffoldProblemSpec) -> dict[str, Any]:
        a, b = self.a, self.b
        common = {"sub_kc_id": spec.atlas_kc_id, "subject_id": "u_calc"}
        example_id = f"{spec.problem_id}.{a}.{b}"
        step = {
            **common,
            "item_id": f"step0.{example_id}",
            "stem_zh": spec.stem_zh,
            "step0_visual_signal_zh": rf"代入得 $0/0$，而 $e^{{{a}x}}-1$ 的一次项恰好被 ${a}x$ 抵消。",
            "chosen_route_zh": "把分子看成一个整体。求导一次后，再检查分子、分母各趋向什么。",
        }
        methods = {
            **common,
            "card_id": f"methods.{example_id}",
            "mini_example_stem_zh": spec.stem_zh,
            "standard_method_zh": (
                rf"分子求导时，$e^{{{a}x}}$ 要乘上内层 ${a}x$ 的导数。"
                rf"分母求导得到 ${2 * b}x$。第一次求导后仍为 $0/0$，可以再次使用洛必达法则。"
            ),
            "fast_shortcut_zh": (
                rf"把 $u={a}x$ 代入泰勒展开 $e^u=1+u+\frac{{u^2}}{{2}}+o(u^2)$。"
                rf"常数项和一次项抵消，比较 $\frac{{({a}x)^2}}{{2}}$ 与 ${self.denominator}$ 的系数即可。"
            ),
            "counterexample_elimination_zh": (
                rf"若把 $e^{{{a}x}}-1$ 直接换成 ${a}x$，分子就会变成零。"
                "这会抹掉决定极限的二次项。"
            ),
            "applicability_boundary_zh": (
                r"分子可以逐项求导。若拆成两个分式分别取极限，两项都与 $1/x$ 同阶，"
                "各自的双侧极限不存在。"
            ),
        }
        return {
            "kc_id": spec.atlas_kc_id,
            "traps": [],
            "step0_trees": [step],
            "multi_method_cards": [methods],
            "trap_count": 0,
            "step0_count": 1,
            "multi_method_count": 1,
        }


def exponential_remainder(spec: StepScaffoldProblemSpec) -> ExponentialRemainder | None:
    # A topic can also supply a trigonometric transfer exercise or a remix.
    # Only bind the recipe when both the actual stem and grading keys agree.
    if spec.subject_id != "u_calc" or len(spec.steps) != 2:
        return None
    a = spec.instantiated_params.get("a")
    b = spec.instantiated_params.get("b")
    if not (isinstance(a, int) and isinstance(b, int) and 1 < a < 100 and 0 < b < 100):
        return None
    terms = ExponentialRemainder(a, b)
    stem = re.sub(r"\s+", "", spec.stem_zh)
    prefix = rf"\lim_{{x\to0}}\frac{{e^{{{a}x}}-1-{a}x}}"
    if not any(prefix + "{" + d + "}" in stem for d in (terms.denominator, f"{b}x^2")):
        return None
    if re.sub(r"\s+", "", spec.steps[0].expected_answer) != f"({a})*exp({a}*x)-{a}":
        return None
    if spec.steps[1].expected_answer.strip() != str(Fraction(a * a, 2 * b)):
        return None
    return terms


def prepare_calculus_variant(spec: StepScaffoldProblemSpec) -> None:
    """Customize a fresh copy, leaving the installed bank and answer keys untouched."""
    terms = exponential_remainder(spec)
    if terms is None:
        return
    a, b = terms.a, terms.b
    spec.stem_zh = spec.stem_zh.replace(f"{{{b}x^2}}", "{" + terms.denominator + "}")
    first, second = spec.steps
    first.distractor_misconceptions[f"exp({a}*x)-{a}"] = "chain_rule_missing_inner"
    first.action_zh = (
        rf"令 $u={a}x$，则 $u'={a}$。分子求导得 ${a}e^{{{a}x}}-{a}$，"
        rf"分母求导得 ${2 * b}x$。两者仍都趋于零。"
    )
    second.action_zh = (
        rf"再次求导后，分子为 ${a * a}e^{{{a}x}}$，分母为 ${2 * b}$。"
        rf"令 $x\to0$，极限为 $\frac{{{a * a}}}{{{2 * b}}}$。"
    )
    for step in spec.steps:
        for hint in step.hints:
            hint.prompt_zh = hint.prompt_zh.replace(rf"2\cdot {b}x", f"{2 * b}x").replace(
                f" {b}x^2", f" {terms.denominator}"
            )
