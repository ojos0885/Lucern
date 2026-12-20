"""Core models, domain specs, and generator protocol for `calc_drill`."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Literal, Protocol

InputKind = Literal["expr", "number", "matrix", "equation", "tuple"]
TrackId = Literal["M1", "M2", "M3"]
DomainId = Literal["D1", "D2", "D3", "D4", "D5", "D6", "D7"]


@dataclass(frozen=True, slots=True)
class CalcDomainSpec:
    domain_id: DomainId
    title_zh: str
    title_en: str
    level_start: int
    level_end: int


DOMAIN_SPECS: tuple[CalcDomainSpec, ...] = (
    CalcDomainSpec("D1", "极限与无穷小", "Limits & Infinitesimals", 1, 64),
    CalcDomainSpec("D2", "导数与微分", "Derivatives & Differentials", 65, 104),
    CalcDomainSpec("D3", "不定积分", "Indefinite Integrals", 105, 152),
    CalcDomainSpec("D4", "定积分与反常积分", "Definite & Improper Integrals", 153, 192),
    CalcDomainSpec("D5", "多元微积分与微分方程", "Multivariable Calculus & ODEs", 193, 224),
    CalcDomainSpec("D6", "线性代数", "Linear Algebra", 225, 264),
    CalcDomainSpec("D7", "概率论与数理统计", "Probability & Statistics", 265, 300),
)

DOMAIN_BY_ID: dict[str, CalcDomainSpec] = {d.domain_id: d for d in DOMAIN_SPECS}


@dataclass(frozen=True, slots=True)
class CalcLevelSpec:
    level_no: int
    code: str
    domain_id: DomainId
    title_zh: str
    title_en: str
    generator_id: str
    atlas_kc_id: str
    difficulty: int
    kaoyan_tracks: tuple[TrackId, ...]
    canonical_seed: int = 0


@dataclass(slots=True)
class CalcProblem:
    level_no: int
    domain_id: DomainId
    generator_id: str
    atlas_kc_id: str
    seed: int
    prompt_latex: str
    prompt_zh: str
    prompt_en: str
    hint_zh: str
    hint_en: str
    input_kind: InputKind
    expected_format_hint_zh: str
    expected_format_hint_en: str
    expected_answer: str
    expected_latex: str
    checker: str
    subject_id: str
    primary_misconception_code: str
    problem_context: dict[str, Any] = field(default_factory=dict)
    distractor_misconceptions: dict[str, str] = field(default_factory=dict)


class CalcGenerator(Protocol):
    generator_id: str

    def generate(
        self,
        level: CalcLevelSpec,
        seed: int,
        *,
        ugly_filter: Any = None,
    ) -> CalcProblem: ...
