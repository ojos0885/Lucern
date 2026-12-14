"""Build a course exercise on the existing learning scaffold.

These records stay on the server. A course without a mastery path must not create
a synthetic path or write evidence to an unrelated Atlas session.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from pydantic import Field

from deeptutor.learning.models import ProblemStepSpec, StepHintLevel, StepScaffoldProblemSpec

from .attempt_models import AttemptVariant, MappingFigure
from .models import StudyLanguage, StudyModel

Pair = tuple[str, str]


class Exercise(StudyModel):
    spec: StepScaffoldProblemSpec
    goal: str
    distinguish: str
    principle: str
    alternate: str
    variation: str
    scope: str
    final_step: str
    process: list[str]
    variants: list[AttemptVariant] = Field(default_factory=list)
    diagram: MappingFigure | None = None
    vertices: list[tuple[float, float]] | None = None
    requires_review: bool = False


@dataclass
class Lesson:
    identity: str
    prompt: str
    language: StudyLanguage
    variant: AttemptVariant
    family: str
    steps: list[ProblemStepSpec] = field(default_factory=list)

    def say(self, zh: str, en: str) -> str:
        return zh if self.language == "zh" else en

    def step(
        self,
        key: str,
        ask: Pair,
        nudge: Pair,
        relation: Pair,
        worked: Pair,
        why: Pair,
        *,
        checker: str = "",
        expected: str = "",
    ) -> None:
        kinds = ("text_hint", "sub_scaffold", "worked_step")
        hints = [
            StepHintLevel(level=i + 1, kind=kinds[i], prompt_zh=zh, prompt_en=en)
            for i, (zh, en) in enumerate((nudge, relation, worked))
        ]
        self.steps.append(
            ProblemStepSpec(
                step_id=key,
                step_index=len(self.steps) + 1,
                kc_id=self.family,
                prompt_zh=ask[0],
                prompt_en=ask[1],
                action_zh=worked[0],
                why_zh=why[0],
                hints=hints,
                answer_type="numeric" if checker.startswith("number") else "short",
                checker=checker,
                expected_answer=expected,
                # The shared type has no why_en field. Store the localized explanation
                # in the worked hint, leaving the prompt free of worked examples.
            )
        )
        hints[-1].prompt_zh += "\n" + why[0]
        hints[-1].prompt_en += "\n" + why[1]

    def finish(
        self,
        *,
        goal: Pair,
        distinguish: Pair,
        principle: Pair,
        compact: Pair,
        alternate: Pair,
        variation: Pair,
        scope: Pair,
        final: str = "",
        process: tuple[str, ...] = (),
        diagram: MappingFigure | None = None,
        variants: tuple[AttemptVariant, ...] = (),
        review: bool = False,
        vertices: list[tuple[float, float]] | None = None,
    ) -> Exercise:
        spec = StepScaffoldProblemSpec(
            problem_id=self.identity,
            atlas_kc_id=self.family,
            subject_id="course",
            variant_family=self.variant,
            angle=self.family,
            supports_unseen_transfer="reverse" in variants
            or self.variant in ("reverse", "delayed"),
            stem_zh=self.prompt,
            stem_en=self.prompt,
            steps=self.steps,
            final_answer=self.say(*compact),
            symbolic_proof_mode="rubric_and_audit",
            template_quality="module_level" if final else "generic",
        )
        return Exercise(
            spec=spec,
            goal=self.say(*goal),
            distinguish=self.say(*distinguish),
            principle=self.say(*principle),
            alternate=self.say(*alternate),
            variation=self.say(*variation),
            scope=self.say(*scope),
            final_step=final,
            process=list(process),
            diagram=diagram,
            variants=list(variants),
            vertices=vertices,
            requires_review=review or not final,
        )
