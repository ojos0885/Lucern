"""Shared per-KC parameterized STEM templates (Eedi misconceptions + KaTeX).

Single source of truth consumed by BOTH:
- ``deeptutor.learning.atlas.diagnostic_templates`` (adaptive placement & worked ladders)
- ``deeptutor.services.practice.stem_checkpoint_bank`` (module pretest & boss checkpoints)
"""

from __future__ import annotations

from dataclasses import dataclass
from fractions import Fraction
import random
from typing import Any, Callable

from deeptutor.learning.atlas.choice_sanitizer import (
    normalize_spaced_inline_math,
    sanitize_student_choice_text,
)


@dataclass(frozen=True, slots=True)
class KcTemplateSpec:
    stem_zh: str
    stem_en: str
    correct_zh: str
    correct_en: str
    distractors: tuple[tuple[str, str, str], ...]
    explanation_zh: str
    explanation_en: str
    steps_zh: tuple[str, ...] = ()


KcSpecFn = Callable[..., KcTemplateSpec]


def fmt_frac(f: Fraction) -> str:
    if f.denominator == 1:
        return str(f.numerator)
    if f.numerator < 0:
        return rf"-\frac{{{-f.numerator}}}{{{f.denominator}}}"
    return rf"\frac{{{f.numerator}}}{{{f.denominator}}}"


def kc_spec(
    *,
    stem_zh: str,
    stem_en: str,
    correct_zh: str,
    correct_en: str,
    distractors_zh: list[str] | tuple[str, ...],
    distractors_en: list[str] | tuple[str, ...],
    misc_codes: tuple[str, str, str],
    explanation_zh: str,
    explanation_en: str,
    steps_zh: tuple[str, ...] = (),
) -> KcTemplateSpec:
    if len(distractors_zh) != 3 or len(distractors_en) != 3 or len(misc_codes) != 3:
        raise ValueError("Expected exactly 3 distractors and 3 misconception codes")
    distractors = tuple(
        (str(dz), str(de), str(mc))
        for dz, de, mc in zip(distractors_zh, distractors_en, misc_codes, strict=True)
    )
    return KcTemplateSpec(
        stem_zh=str(stem_zh),
        stem_en=str(stem_en),
        correct_zh=str(correct_zh),
        correct_en=str(correct_en),
        distractors=distractors,
        explanation_zh=str(explanation_zh),
        explanation_en=str(explanation_en),
        steps_zh=tuple(str(s) for s in steps_zh),
    )


def render_checkpoint_mcq(
    rng: random.Random,
    *,
    kc_id: str,
    kc_name: str,
    spec: KcTemplateSpec,
    unseen_transfer: bool,
    zh: bool,
) -> dict[str, Any]:
    lang = "zh" if zh else "en"
    stem = normalize_spaced_inline_math(spec.stem_zh if zh else spec.stem_en)
    correct = sanitize_student_choice_text(spec.correct_zh if zh else spec.correct_en, lang=lang)
    distractors = [
        sanitize_student_choice_text(d[0] if zh else d[1], lang=lang)
        for d in spec.distractors
    ]
    explanation = normalize_spaced_inline_math(spec.explanation_zh if zh else spec.explanation_en)

    if not correct:
        raise ValueError(f"Empty MCQ correct option detected for {kc_id}")
    pool: list[tuple[str, bool]] = [(correct, True)]
    seen = {correct.casefold()}
    for dt in distractors:
        if not dt:
            raise ValueError(f"Empty MCQ distractor detected for {kc_id}")
        if dt.casefold() in seen:
            raise ValueError(f"Duplicate MCQ option detected for {kc_id}: {dt!r}")
        seen.add(dt.casefold())
        pool.append((dt, False))
    pool = pool[:4]
    if len(pool) != 4:
        raise ValueError(f"Expected 4 distinct MCQ options for {kc_id}, got {len(pool)}")
    rng.shuffle(pool)

    letters = ("A", "B", "C", "D")
    options: dict[str, str] = {}
    expected_letter = "A"
    for letter, (text, is_corr) in zip(letters, pool, strict=True):
        options[letter] = text
        if is_corr:
            expected_letter = letter

    return {
        "kc_id": kc_id,
        "kc_name": kc_name,
        "question": stem,
        "expected_answer": expected_letter,
        "explanation": explanation,
        "question_type": "single_choice",
        "options": options,
        "is_unseen_transfer": bool(unseen_transfer),
    }


def make_checkpoint_fn(fn_name: str, spec_fn: KcSpecFn) -> Callable[..., dict[str, Any]]:
    def _fn(rng: random.Random, kid: str, kname: str, unseen: bool, zh: bool) -> dict[str, Any]:
        spec = spec_fn(rng, unseen=unseen)
        return render_checkpoint_mcq(
            rng,
            kc_id=kid,
            kc_name=kname,
            spec=spec,
            unseen_transfer=unseen,
            zh=zh,
        )

    _fn.__name__ = fn_name
    return _fn


from . import (  # noqa: E402
    h_bio,
    h_chem,
    h_math,
    h_phys,
    j_bio,
    j_chem,
    j_math,
    j_phys,
    u_calc,
    u_discrete,
    u_linalg,
    u_prob,
)

KC_TEMPLATE_REGISTRY: dict[str, KcSpecFn] = {}
for _mod in (j_math, j_phys, j_chem, j_bio, h_math, h_phys, h_chem, h_bio, u_calc, u_linalg, u_prob, u_discrete):
    KC_TEMPLATE_REGISTRY.update(_mod.TEMPLATES)

__all__ = [
    "KC_TEMPLATE_REGISTRY",
    "KcSpecFn",
    "KcTemplateSpec",
    "fmt_frac",
    "kc_spec",
    "make_checkpoint_fn",
    "render_checkpoint_mcq",
]
