"""Registry of all 36 reverse-constructed SymPy generators across D1-D7."""

from __future__ import annotations

from ..base import CalcGenerator
from .d1_limits import D1_GENERATORS
from .d2_derivs import D2_GENERATORS
from .d3_indef_int import D3_GENERATORS
from .d4_def_improper import D4_GENERATORS
from .d5_mv_ode import D5_GENERATORS
from .d6_linalg import D6_GENERATORS
from .d7_prob import D7_GENERATORS

ALL_GENERATORS: tuple[CalcGenerator, ...] = (
    *D1_GENERATORS,
    *D2_GENERATORS,
    *D3_GENERATORS,
    *D4_GENERATORS,
    *D5_GENERATORS,
    *D6_GENERATORS,
    *D7_GENERATORS,
)

GENERATOR_BY_ID: dict[str, CalcGenerator] = {g.generator_id: g for g in ALL_GENERATORS}

__all__ = ["ALL_GENERATORS", "GENERATOR_BY_ID"]
