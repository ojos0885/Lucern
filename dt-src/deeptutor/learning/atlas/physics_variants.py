"""Adapt rendered physics steps, including those in separately installed 1.2.13 packs."""

from __future__ import annotations

import hashlib
import re

from deeptutor.learning.models import StepScaffoldProblemSpec

_WAVE_SVG_1213 = "bb0958bf5c8c1fc03de76be3e80fde9dfda00aad7bf5ce8c8e45d680f1b13ef2"


def prepare_physics_variant(spec: StepScaffoldProblemSpec) -> None:
    """Work on the instantiated copy. Keep the bank, answer keys and SI values intact."""
    if spec.atlas_kc_id == "h_phys.u09.t05.s1":
        # Only the published wave diagram exceeds the 8 KiB limit. Remove
        # insignificant zeroes from its coordinates before normal SVG validation.
        if hashlib.sha256(spec.diagram_svg.encode()).hexdigest() == _WAVE_SVG_1213:
            spec.diagram_svg = re.sub(r'(?<=\d)\.0(?=[ ,"])', "", spec.diagram_svg)
    elif spec.atlas_kc_id == "h_phys.u03.t09.s3":
        _label_conveyor_options(spec)
    elif spec.atlas_kc_id == "h_phys.u13.t01.s3":
        for step in spec.steps:
            # The equation already ends in the quantity with its unit. The raw
            # answer is for grading, not a second rendering of the same result.
            suffix = f"，输入时可写作 {step.expected_answer} {step.unit_suffix}。"
            if step.action_zh.endswith(suffix) and r"\times10^" in step.action_zh:
                step.action_zh = step.action_zh.removesuffix(suffix) + "。"
                for hint in step.hints:
                    if hint.kind == "worked_step" and hint.prompt_zh.endswith(suffix):
                        hint.prompt_zh = hint.prompt_zh.removesuffix(suffix) + "。"


def _label_conveyor_options(spec: StepScaffoldProblemSpec) -> None:
    params = spec.instantiated_params
    unit = re.search(r"单位([sm])$", str(params.get("sc", "")))
    step = next((s for s in spec.steps if s.step_id == "s2"), None)
    proof = str(params.get("proof", ""))
    if (
        not unit
        or not step
        or step.answer_type != "choice"
        or not isinstance(step.options, dict)
        or step.options.get(step.expected_answer) != spec.final_answer
        or not all(re.fullmatch(r"[+−-]?\d+(?:\.\d+)?", v) for v in step.options.values())
        or f"{spec.final_answer} {unit[1]}" not in proof
        or not step.why_zh.endswith(proof)
        or step.action_zh
        != "比较两个初速度，找出相对滑动的终点。按题意区分历时、对地位移与相对路程。"
    ):
        return
    step.unit_suffix = unit[1]
    step.options = {key: f"{value} {unit[1]}" for key, value in step.options.items()}
    step.action_zh = proof
    step.why_zh = step.why_zh.removesuffix(proof)
    for hint in step.hints:
        if hint.kind == "worked_step":
            hint.prompt_zh = hint.prompt_zh.removesuffix(f"因此，{spec.final_answer}。")
