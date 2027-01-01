"""Physics deterministic verification plugin (Track 0C, j_phys + h_phys).

Implements:
- Case-sensitive 7-D SI dimensional & unit_family parser:
  (M, L, T, I, Theta, N, J) = (kg, m, s, A, K, mol, cd).
  Eliminates casefold collisions (m/M, s/S, k/K, C/c, pA/Pa, mW/MW, H/h, T/t, u).
- Exact Fraction scaling for rational units + safe AST numeric evaluator
  (no eval/exec) with scientific notation, Unicode superscripts, sqrt, pi, frac.
- Affine temperature point conversion (temp_point: degC/K/degF) vs temp_diff (ΔT).
- Dimensionless unit_family isolation (rad, deg, %, dB, dimensionless).
- Symbolic physics expression fallback via SymPy safe AST parser.
- Full coverage of all 69 physics.* checkers in MISCONCEPTION_TAXONOMY plus
  step-level verification checks.
"""

from __future__ import annotations

import ast
from fractions import Fraction
import math
import re
import time
from typing import Any, Callable, Literal

from deeptutor.services.practice.math_verifier import _est_terms

from .protocol import StemVerifyResult, make_misconception_result
from .univ_stem import (
    _EXPLICIT_INTERVAL_OR_REL_RE,
    _bounded_math_text,
    _bounded_step_batch,
    _check_exponent_offset,
    _exponent_out_of_range,
    _fold_constant_logs,
    _named_interval,
    _safe_text_match,
    _simplify_checked,
    _sym_equal,
    _within_calc_ast_budget,
)


def _sv_ok(tier: str, msg: str, exp: str = "", act: str = "") -> StemVerifyResult:
    return StemVerifyResult(
        passed=True,
        tier=tier,
        zero_spoiler_hint="",
        details={"message": msg, "expected": exp, "actual": act},
    )


def _sv_fail(
    code: str,
    *,
    details: str = "",
    tier: str = "",
    expected_answer: str = "",
    zh: bool = True,
) -> StemVerifyResult:
    d: dict[str, Any] = {"misconception_code": code}
    if details:
        d["message"] = details
    return make_misconception_result(
        passed=False,
        tier=tier,
        misconception_code=code,
        expected_answer=expected_answer,
        zh=zh,
        details=d,
    )


__all__ = [
    "PHYSICS_CHECKER_NAMES",
    "parse_quantity_with_unit",
    "parse_quantity_with_unit_meta",
    "verify_physics_answer",
    "verify_physics_steps",
]

# 7D SI vector: (M, L, T, I, Theta, N, J)
DIM_ZERO: tuple[int, int, int, int, int, int, int] = (0, 0, 0, 0, 0, 0, 0)

_SUBSCRIPT_MAP = str.maketrans("₀₁₂₃₄₅₆₇₈₉", "0123456789")
_SUPERSCRIPT_MAP = str.maketrans(
    {
        "⁰": "0",
        "¹": "1",
        "²": "2",
        "³": "3",
        "⁴": "4",
        "⁵": "5",
        "⁶": "6",
        "⁷": "7",
        "⁸": "8",
        "⁹": "9",
        "⁻": "-",
        "⁺": "+",
        "−": "-",
        "–": "-",
        "—": "-",
        "·": "*",
        "⋅": "*",
        "•": "*",
        "×": "*",
        "✕": "*",
        "÷": "/",
        "／": "/",
        "（": "(",
        "）": ")",
        "，": ",",
        "。": ".",
        "：": ":",
    }
)

# Case-sensitive unit table: unit_symbol -> (scale_in_SI_Fraction, 7D_dim, unit_family)
_UNIT_TABLE: dict[str, tuple[Fraction, tuple[int, int, int, int, int, int, int], str]] = {
    # Mass (M=1)
    "kg": (Fraction(1), (1, 0, 0, 0, 0, 0, 0), "mass"),
    "g": (Fraction(1, 1000), (1, 0, 0, 0, 0, 0, 0), "mass"),
    "mg": (Fraction(1, 10**6), (1, 0, 0, 0, 0, 0, 0), "mass"),
    "ug": (Fraction(1, 10**9), (1, 0, 0, 0, 0, 0, 0), "mass"),
    "μg": (Fraction(1, 10**9), (1, 0, 0, 0, 0, 0, 0), "mass"),
    "t": (Fraction(1000), (1, 0, 0, 0, 0, 0, 0), "mass"),
    "u": (Fraction(16605390666, 10**37), (1, 0, 0, 0, 0, 0, 0), "mass"),
    # Length (L=1)
    "m": (Fraction(1), (0, 1, 0, 0, 0, 0, 0), "length"),
    "dm": (Fraction(1, 10), (0, 1, 0, 0, 0, 0, 0), "length"),
    "cm": (Fraction(1, 100), (0, 1, 0, 0, 0, 0, 0), "length"),
    "mm": (Fraction(1, 1000), (0, 1, 0, 0, 0, 0, 0), "length"),
    "um": (Fraction(1, 10**6), (0, 1, 0, 0, 0, 0, 0), "length"),
    "μm": (Fraction(1, 10**6), (0, 1, 0, 0, 0, 0, 0), "length"),
    "nm": (Fraction(1, 10**9), (0, 1, 0, 0, 0, 0, 0), "length"),
    "pm": (Fraction(1, 10**12), (0, 1, 0, 0, 0, 0, 0), "length"),
    "fm": (Fraction(1, 10**15), (0, 1, 0, 0, 0, 0, 0), "length"),
    "km": (Fraction(1000), (0, 1, 0, 0, 0, 0, 0), "length"),
    "Å": (Fraction(1, 10**10), (0, 1, 0, 0, 0, 0, 0), "length"),
    # Time (T=1)
    "s": (Fraction(1), (0, 0, 1, 0, 0, 0, 0), "time"),
    "ms": (Fraction(1, 1000), (0, 0, 1, 0, 0, 0, 0), "time"),
    "us": (Fraction(1, 10**6), (0, 0, 1, 0, 0, 0, 0), "time"),
    "μs": (Fraction(1, 10**6), (0, 0, 1, 0, 0, 0, 0), "time"),
    "ns": (Fraction(1, 10**9), (0, 0, 1, 0, 0, 0, 0), "time"),
    "ps": (Fraction(1, 10**12), (0, 0, 1, 0, 0, 0, 0), "time"),
    "min": (Fraction(60), (0, 0, 1, 0, 0, 0, 0), "time"),
    "h": (Fraction(3600), (0, 0, 1, 0, 0, 0, 0), "time"),
    "hr": (Fraction(3600), (0, 0, 1, 0, 0, 0, 0), "time"),
    "d": (Fraction(86400), (0, 0, 1, 0, 0, 0, 0), "time"),
    # Electric Current (I=1)
    "A": (Fraction(1), (0, 0, 0, 1, 0, 0, 0), "current"),
    "mA": (Fraction(1, 1000), (0, 0, 0, 1, 0, 0, 0), "current"),
    "uA": (Fraction(1, 10**6), (0, 0, 0, 1, 0, 0, 0), "current"),
    "μA": (Fraction(1, 10**6), (0, 0, 0, 1, 0, 0, 0), "current"),
    "nA": (Fraction(1, 10**9), (0, 0, 0, 1, 0, 0, 0), "current"),
    "pA": (Fraction(1, 10**12), (0, 0, 0, 1, 0, 0, 0), "current"),
    "kA": (Fraction(1000), (0, 0, 0, 1, 0, 0, 0), "current"),
    # Temperature (Theta=1) - Kelvin is SI base; °C/°F handled with affine flag when temp_point
    "K": (Fraction(1), (0, 0, 0, 0, 1, 0, 0), "temperature"),
    "°C": (Fraction(1), (0, 0, 0, 0, 1, 0, 0), "temperature"),
    "℃": (Fraction(1), (0, 0, 0, 0, 1, 0, 0), "temperature"),
    "°F": (Fraction(5, 9), (0, 0, 0, 0, 1, 0, 0), "temperature"),
    "℉": (Fraction(5, 9), (0, 0, 0, 0, 1, 0, 0), "temperature"),
    # Amount of substance (N=1) & Luminous intensity (J=1)
    "mol": (Fraction(1), (0, 0, 0, 0, 0, 1, 0), "amount"),
    "mmol": (Fraction(1, 1000), (0, 0, 0, 0, 0, 1, 0), "amount"),
    "kmol": (Fraction(1000), (0, 0, 0, 0, 0, 1, 0), "amount"),
    "cd": (Fraction(1), (0, 0, 0, 0, 0, 0, 1), "luminous"),
    # Volume (L=3)
    "L": (Fraction(1, 1000), (0, 3, 0, 0, 0, 0, 0), "volume"),
    "l": (Fraction(1, 1000), (0, 3, 0, 0, 0, 0, 0), "volume"),
    "mL": (Fraction(1, 10**6), (0, 3, 0, 0, 0, 0, 0), "volume"),
    "ml": (Fraction(1, 10**6), (0, 3, 0, 0, 0, 0, 0), "volume"),
    "cc": (Fraction(1, 10**6), (0, 3, 0, 0, 0, 0, 0), "volume"),
    # Frequency (T=-1)
    "Hz": (Fraction(1), (0, 0, -1, 0, 0, 0, 0), "frequency"),
    "mHz": (Fraction(1, 1000), (0, 0, -1, 0, 0, 0, 0), "frequency"),
    "kHz": (Fraction(1000), (0, 0, -1, 0, 0, 0, 0), "frequency"),
    "MHz": (Fraction(10**6), (0, 0, -1, 0, 0, 0, 0), "frequency"),
    "GHz": (Fraction(10**9), (0, 0, -1, 0, 0, 0, 0), "frequency"),
    # Force (M L T^-2)
    "N": (Fraction(1), (1, 1, -2, 0, 0, 0, 0), "force"),
    "mN": (Fraction(1, 1000), (1, 1, -2, 0, 0, 0, 0), "force"),
    "uN": (Fraction(1, 10**6), (1, 1, -2, 0, 0, 0, 0), "force"),
    "μN": (Fraction(1, 10**6), (1, 1, -2, 0, 0, 0, 0), "force"),
    "kN": (Fraction(1000), (1, 1, -2, 0, 0, 0, 0), "force"),
    "MN": (Fraction(10**6), (1, 1, -2, 0, 0, 0, 0), "force"),
    "kgf": (Fraction(98, 10), (1, 1, -2, 0, 0, 0, 0), "force"),
    "gf": (Fraction(98, 10000), (1, 1, -2, 0, 0, 0, 0), "force"),
    # Pressure (M L^-1 T^-2)
    "Pa": (Fraction(1), (1, -1, -2, 0, 0, 0, 0), "pressure"),
    "mPa": (Fraction(1, 1000), (1, -1, -2, 0, 0, 0, 0), "pressure"),
    "hPa": (Fraction(100), (1, -1, -2, 0, 0, 0, 0), "pressure"),
    "kPa": (Fraction(1000), (1, -1, -2, 0, 0, 0, 0), "pressure"),
    "MPa": (Fraction(10**6), (1, -1, -2, 0, 0, 0, 0), "pressure"),
    "GPa": (Fraction(10**9), (1, -1, -2, 0, 0, 0, 0), "pressure"),
    "bar": (Fraction(10**5), (1, -1, -2, 0, 0, 0, 0), "pressure"),
    "atm": (Fraction(101325), (1, -1, -2, 0, 0, 0, 0), "pressure"),
    "mmHg": (Fraction(101325, 760), (1, -1, -2, 0, 0, 0, 0), "pressure"),
    "cmHg": (Fraction(101325, 76), (1, -1, -2, 0, 0, 0, 0), "pressure"),
    # Energy / Work (M L^2 T^-2)
    "J": (Fraction(1), (1, 2, -2, 0, 0, 0, 0), "energy"),
    "mJ": (Fraction(1, 1000), (1, 2, -2, 0, 0, 0, 0), "energy"),
    "uJ": (Fraction(1, 10**6), (1, 2, -2, 0, 0, 0, 0), "energy"),
    "μJ": (Fraction(1, 10**6), (1, 2, -2, 0, 0, 0, 0), "energy"),
    "kJ": (Fraction(1000), (1, 2, -2, 0, 0, 0, 0), "energy"),
    "MJ": (Fraction(10**6), (1, 2, -2, 0, 0, 0, 0), "energy"),
    "GJ": (Fraction(10**9), (1, 2, -2, 0, 0, 0, 0), "energy"),
    "meV": (Fraction(1602176634, 10**31), (1, 2, -2, 0, 0, 0, 0), "energy"),
    "eV": (Fraction(1602176634, 10**28), (1, 2, -2, 0, 0, 0, 0), "energy"),
    "keV": (Fraction(1602176634, 10**25), (1, 2, -2, 0, 0, 0, 0), "energy"),
    "MeV": (Fraction(1602176634, 10**22), (1, 2, -2, 0, 0, 0, 0), "energy"),
    "GeV": (Fraction(1602176634, 10**19), (1, 2, -2, 0, 0, 0, 0), "energy"),
    "cal": (Fraction(4184, 1000), (1, 2, -2, 0, 0, 0, 0), "energy"),
    "kcal": (Fraction(4184), (1, 2, -2, 0, 0, 0, 0), "energy"),
    "Wh": (Fraction(3600), (1, 2, -2, 0, 0, 0, 0), "energy"),
    "kWh": (Fraction(3600000), (1, 2, -2, 0, 0, 0, 0), "energy"),
    "kW·h": (Fraction(3600000), (1, 2, -2, 0, 0, 0, 0), "energy"),
    "kW*h": (Fraction(3600000), (1, 2, -2, 0, 0, 0, 0), "energy"),
    # Power (M L^2 T^-3)
    "W": (Fraction(1), (1, 2, -3, 0, 0, 0, 0), "power"),
    "mW": (Fraction(1, 1000), (1, 2, -3, 0, 0, 0, 0), "power"),
    "uW": (Fraction(1, 10**6), (1, 2, -3, 0, 0, 0, 0), "power"),
    "μW": (Fraction(1, 10**6), (1, 2, -3, 0, 0, 0, 0), "power"),
    "kW": (Fraction(1000), (1, 2, -3, 0, 0, 0, 0), "power"),
    "MW": (Fraction(10**6), (1, 2, -3, 0, 0, 0, 0), "power"),
    "GW": (Fraction(10**9), (1, 2, -3, 0, 0, 0, 0), "power"),
    # Charge (T I)
    "C": (Fraction(1), (0, 0, 1, 1, 0, 0, 0), "charge"),
    "mC": (Fraction(1, 1000), (0, 0, 1, 1, 0, 0, 0), "charge"),
    "uC": (Fraction(1, 10**6), (0, 0, 1, 1, 0, 0, 0), "charge"),
    "μC": (Fraction(1, 10**6), (0, 0, 1, 1, 0, 0, 0), "charge"),
    "nC": (Fraction(1, 10**9), (0, 0, 1, 1, 0, 0, 0), "charge"),
    "pC": (Fraction(1, 10**12), (0, 0, 1, 1, 0, 0, 0), "charge"),
    # Voltage / EMF / Potential (M L^2 T^-3 I^-1)
    "V": (Fraction(1), (1, 2, -3, -1, 0, 0, 0), "voltage"),
    "mV": (Fraction(1, 1000), (1, 2, -3, -1, 0, 0, 0), "voltage"),
    "uV": (Fraction(1, 10**6), (1, 2, -3, -1, 0, 0, 0), "voltage"),
    "μV": (Fraction(1, 10**6), (1, 2, -3, -1, 0, 0, 0), "voltage"),
    "kV": (Fraction(1000), (1, 2, -3, -1, 0, 0, 0), "voltage"),
    "MV": (Fraction(10**6), (1, 2, -3, -1, 0, 0, 0), "voltage"),
    # Resistance (M L^2 T^-3 I^-2)
    "Ω": (Fraction(1), (1, 2, -3, -2, 0, 0, 0), "resistance"),
    "ohm": (Fraction(1), (1, 2, -3, -2, 0, 0, 0), "resistance"),
    "ohms": (Fraction(1), (1, 2, -3, -2, 0, 0, 0), "resistance"),
    "mΩ": (Fraction(1, 1000), (1, 2, -3, -2, 0, 0, 0), "resistance"),
    "kΩ": (Fraction(1000), (1, 2, -3, -2, 0, 0, 0), "resistance"),
    "MΩ": (Fraction(10**6), (1, 2, -3, -2, 0, 0, 0), "resistance"),
    "kohm": (Fraction(1000), (1, 2, -3, -2, 0, 0, 0), "resistance"),
    "Mohm": (Fraction(10**6), (1, 2, -3, -2, 0, 0, 0), "resistance"),
    # Conductance (M^-1 L^-2 T^3 I^2)
    "S": (Fraction(1), (-1, -2, 3, 2, 0, 0, 0), "conductance"),
    "mS": (Fraction(1, 1000), (-1, -2, 3, 2, 0, 0, 0), "conductance"),
    "uS": (Fraction(1, 10**6), (-1, -2, 3, 2, 0, 0, 0), "conductance"),
    "μS": (Fraction(1, 10**6), (-1, -2, 3, 2, 0, 0, 0), "conductance"),
    # Capacitance (M^-1 L^-2 T^4 I^2)
    "F": (Fraction(1), (-1, -2, 4, 2, 0, 0, 0), "capacitance"),
    "mF": (Fraction(1, 1000), (-1, -2, 4, 2, 0, 0, 0), "capacitance"),
    "uF": (Fraction(1, 10**6), (-1, -2, 4, 2, 0, 0, 0), "capacitance"),
    "μF": (Fraction(1, 10**6), (-1, -2, 4, 2, 0, 0, 0), "capacitance"),
    "nF": (Fraction(1, 10**9), (-1, -2, 4, 2, 0, 0, 0), "capacitance"),
    "pF": (Fraction(1, 10**12), (-1, -2, 4, 2, 0, 0, 0), "capacitance"),
    # Inductance (M L^2 T^-2 I^-2)
    "H": (Fraction(1), (1, 2, -2, -2, 0, 0, 0), "inductance"),
    "mH": (Fraction(1, 1000), (1, 2, -2, -2, 0, 0, 0), "inductance"),
    "uH": (Fraction(1, 10**6), (1, 2, -2, -2, 0, 0, 0), "inductance"),
    "μH": (Fraction(1, 10**6), (1, 2, -2, -2, 0, 0, 0), "inductance"),
    # Magnetic Flux (M L^2 T^-2 I^-1) & Magnetic Field (M T^-2 I^-1)
    "Wb": (Fraction(1), (1, 2, -2, -1, 0, 0, 0), "flux"),
    "mWb": (Fraction(1, 1000), (1, 2, -2, -1, 0, 0, 0), "flux"),
    "uWb": (Fraction(1, 10**6), (1, 2, -2, -1, 0, 0, 0), "flux"),
    "μWb": (Fraction(1, 10**6), (1, 2, -2, -1, 0, 0, 0), "flux"),
    "T": (Fraction(1), (1, 0, -2, -1, 0, 0, 0), "bfield"),
    "mT": (Fraction(1, 1000), (1, 0, -2, -1, 0, 0, 0), "bfield"),
    "uT": (Fraction(1, 10**6), (1, 0, -2, -1, 0, 0, 0), "bfield"),
    "μT": (Fraction(1, 10**6), (1, 0, -2, -1, 0, 0, 0), "bfield"),
    # Isolated Dimensionless & Junior Mechanics / Electricity Meter Units
    "rad": (Fraction(1), DIM_ZERO, "rad"),
    "mrad": (Fraction(1, 1000), DIM_ZERO, "rad"),
    "deg": (Fraction(1), DIM_ZERO, "deg"),
    "°": (Fraction(1), DIM_ZERO, "deg"),
    "%": (Fraction(1, 100), DIM_ZERO, "percent"),
    "dB": (Fraction(1), DIM_ZERO, "dB"),
    "r": (Fraction(1), DIM_ZERO, "revolutions"),
    "rev": (Fraction(1), DIM_ZERO, "revolutions"),
    "rpm": (Fraction(1, 60), (0, 0, -1, 0, 0, 0, 0), "derived"),
    "r/min": (Fraction(1, 60), (0, 0, -1, 0, 0, 0, 0), "derived"),
    "r/s": (Fraction(1), (0, 0, -1, 0, 0, 0, 0), "derived"),
    "r/(kW*h)": (Fraction(1, 3600000), (-1, -2, 2, 0, 0, 0, 0), "derived"),
    "r/kWh": (Fraction(1, 3600000), (-1, -2, 2, 0, 0, 0, 0), "derived"),
    "imp/(kW*h)": (Fraction(1, 3600000), (-1, -2, 2, 0, 0, 0, 0), "derived"),
}

_UNIT_CN_ALIASES: list[tuple[str, str]] = [
    ("摄氏度", "°C"),
    ("华氏度", "°F"),
    ("开尔文", "K"),
    ("毫米汞柱", "mmHg"),
    ("厘米汞柱", "cmHg"),
    ("转每千瓦时", "r/(kW*h)"),
    ("转每分", "r/min"),
    ("转/分", "r/min"),
    ("米每二次方秒", "m/s^2"),
    ("米每秒平方", "m/s^2"),
    ("米每秒", "m/s"),
    ("千米每小时", "km/h"),
    ("立方厘米", "cm^3"),
    ("立方分米", "dm^3"),
    ("立方米", "m^3"),
    ("平方厘米", "cm^2"),
    ("平方米", "m^2"),
    ("克每立方厘米", "g/cm^3"),
    ("千克每立方米", "kg/m^3"),
    ("牛顿", "N"),
    ("帕斯卡", "Pa"),
    ("焦耳", "J"),
    ("瓦特", "W"),
    ("千瓦时", "kWh"),
    ("库仑", "C"),
    ("伏特", "V"),
    ("安培", "A"),
    ("欧姆", "Ω"),
    ("特斯拉", "T"),
    ("韦伯", "Wb"),
    ("赫兹", "Hz"),
    ("法拉", "F"),
    ("亨利", "H"),
    ("西门子", "S"),
    ("小时", "h"),
    ("分钟", "min"),
    ("千克", "kg"),
    ("毫秒", "ms"),
    ("秒", "s"),
    ("厘米", "cm"),
    ("毫米", "mm"),
    ("千米", "km"),
    ("微米", "μm"),
    ("纳米", "nm"),
    ("米", "m"),
    ("克", "g"),
    ("升", "L"),
    ("毫升", "mL"),
    ("度", "°"),
    ("弧度", "rad"),
    ("焦", "J"),
    ("瓦", "W"),
    ("牛", "N"),
    ("帕", "Pa"),
    ("伏", "V"),
    ("安", "A"),
    ("欧", "Ω"),
    ("库", "C"),
    ("特", "T"),
    ("赫", "Hz"),
]

# Full physics.* checkers (69 core + 14 junior domain/channel + 13 canonical HS checkers)
PHYSICS_CHECKER_NAMES: tuple[str, ...] = (
    "check_ac_transformer",
    "check_acoustics_wave",
    "check_ampere_force",
    "check_apparent_weight",
    "check_archimedes_vdisp",
    "check_avg_velocity",
    "check_boiling_crystal",
    "check_brake_stop_time",
    "check_buoyancy_float_sink",
    "check_capacitor_dynamic",
    "check_centripetal_net",
    "check_circuit_experiment",
    "check_circuit_fault_tree",
    "check_circuit_topology",
    "check_closed_choice",
    "check_closed_circuit_r",
    "check_collision_conservation",
    "check_conveyor_block",
    "check_conveyor_plank_crit",
    "check_convex_lens",
    "check_dynamic_circuit_rheostat",
    "check_dynamic_eq",
    "check_dynamic_equilibrium",
    "check_efield_deflection",
    "check_electric_field",
    "check_electromagnetism_rules",
    "check_electrostatic_cap",
    "check_em_induction_rod",
    "check_energy_dissipation",
    "check_faraday_emf",
    "check_fbd_balance",
    "check_float_sink",
    "check_force_friction_balance",
    "check_force_superpos",
    "check_friction_dir",
    "check_friction_regime",
    "check_gravity_force",
    "check_heat_efficiency",
    "check_heater_joule_power",
    "check_hooke_law",
    "check_household_wiring",
    "check_hydrostatic_p",
    "check_impulse_momentum",
    "check_incline_decomp",
    "check_inelastic_collision",
    "check_inertia_balance",
    "check_instant_accel",
    "check_instrument_reading",
    "check_joule_heat",
    "check_kinematic_graphs",
    "check_kinematic_multi_stage",
    "check_lenz_law",
    "check_lever_arm_perp",
    "check_lorentz_zero_work",
    "check_magnetic_circle",
    "check_mass_balance",
    "check_mech_eff",
    "check_mechanical_wave",
    "check_momentum_vector",
    "check_motor_generator",
    "check_newton_instant_cut",
    "check_newton_third",
    "check_ohm_correspondence",
    "check_optics_ray_lens",
    "check_orbital_mechanics",
    "check_phase_change",
    "check_photoelectric",
    "check_plane_mirror",
    "check_power_formula",
    "check_projectile",
    "check_projectile_orbit",
    "check_pulley_n",
    "check_relative_motion",
    "check_rheostat_dir",
    "check_series_parallel_r",
    "check_si_dimensions",
    "check_simple_machine_work_eff",
    "check_solenoid_poles",
    "check_solid_liquid_pressure",
    "check_solid_pressure",
    "check_sound_props",
    "check_specific_heat",
    "check_spring_energy",
    "check_symbolic_formula",
    "check_thermal_calorimetry",
    "check_thermo_first_law",
    "check_thermo_modern",
    "check_uniform_accel",
    "check_uniform_efield",
    "check_vector_sign",
    "check_vehicle_startup",
    "check_vertical_circle",
    "check_wave_optics_multi",
    "check_work_dot",
    "check_work_energy_thm",
    "check_work_two_cond",
)

# Route 26 legacy h_phys ghost checker names -> canonical 27 h_phys handlers
_CHECKER_ALIASES: dict[str, str] = {
    "check_uniform_accel": "check_kinematic_multi_stage",
    "check_kinematic_graphs": "check_kinematic_multi_stage",
    "check_hooke_law": "check_dynamic_equilibrium",
    "check_force_superpos": "check_dynamic_equilibrium",
    "check_dynamic_eq": "check_dynamic_equilibrium",
    "check_newton_third": "check_newton_instant_cut",
    "check_apparent_weight": "check_newton_instant_cut",
    "check_instant_accel": "check_newton_instant_cut",
    "check_conveyor_block": "check_conveyor_plank_crit",
    "check_projectile": "check_projectile_orbit",
    "check_vertical_circle": "check_projectile_orbit",
    "check_orbital_mechanics": "check_projectile_orbit",
    "check_impulse_momentum": "check_collision_conservation",
    "check_inelastic_collision": "check_collision_conservation",
    "check_electric_field": "check_electrostatic_cap",
    "check_uniform_efield": "check_electrostatic_cap",
    "check_capacitor_dynamic": "check_electrostatic_cap",
    "check_efield_deflection": "check_electrostatic_cap",
    "check_ampere_force": "check_magnetic_circle",
    "check_lenz_law": "check_em_induction_rod",
    "check_mechanical_wave": "check_wave_optics_multi",
    "check_thermo_first_law": "check_thermo_modern",
    "check_photoelectric": "check_thermo_modern",
    "check_vehicle_startup": "check_energy_dissipation",
    "check_work_energy_thm": "check_energy_dissipation",
    "check_spring_energy": "check_energy_dissipation",
}

_CHECKER_TO_PRIMARY_CODE: dict[str, str] = {
    "check_ac_transformer": "hp_ac_rms_non_sine_root2",
    "check_acoustics_wave": "jp_sound_pitch_loud_mix",
    "check_ampere_force": "hp_ampere_lhr_angle_err",
    "check_apparent_weight": "hp_over_under_weight_v_a",
    "check_archimedes_vdisp": "jp_buoyancy_v_disp_mix",
    "check_avg_velocity": "jp_avg_speed_arith_mean",
    "check_boiling_crystal": "jp_boil_pressure_temp_mix",
    "check_brake_stop_time": "hp_brake_stop_overshoot",
    "check_buoyancy_float_sink": "jp_float_sink_density_err",
    "check_capacitor_dynamic": "hp_cap_const_q_vs_u",
    "check_centripetal_net": "hp_centripetal_extra_force",
    "check_circuit_experiment": "hp_volt_amp_in_out_bias",
    "check_circuit_fault_tree": "jp_series_parallel_id_err",
    "check_circuit_topology": "jp_series_parallel_id_err",
    "check_closed_choice": "jp_ctrl_var_uncontrolled",
    "check_closed_circuit_r": "hp_internal_res_omitted",
    "check_collision_conservation": "hp_inelastic_loss_err",
    "check_convex_lens": "jp_convex_lens_focal_err",
    "check_conveyor_block": "hp_conveyor_crit_fric_err",
    "check_conveyor_plank_crit": "hp_conveyor_crit_fric_err",
    "check_dynamic_circuit_rheostat": "jp_rheostat_slide_dir_err",
    "check_dynamic_eq": "hp_dynamic_eq_tri_err",
    "check_dynamic_equilibrium": "hp_dynamic_eq_tri_err",
    "check_efield_deflection": "hp_e_particle_parabola_err",
    "check_electric_field": "hp_coulomb_field_dir_err",
    "check_electromagnetism_rules": "jp_ampere_right_hand_err",
    "check_electrostatic_cap": "hp_cap_const_q_vs_u",
    "check_em_induction_rod": "hp_rot_rod_emf_half_omit",
    "check_energy_dissipation": "hp_energy_conserv_noncons",
    "check_faraday_emf": "hp_faraday_turns_n_drop",
    "check_fbd_balance": "hp_fbd_missing_force",
    "check_float_sink": "jp_float_sink_density_err",
    "check_force_friction_balance": "jp_friction_dir_motion",
    "check_force_superpos": "hp_force_parallelogram_err",
    "check_friction_dir": "jp_friction_dir_motion",
    "check_friction_regime": "hp_static_vs_kinetic_fric",
    "check_gravity_force": "jp_gravity_dir_mass_mix",
    "check_heat_efficiency": "jp_heat_engine_eff_err",
    "check_heater_joule_power": "jp_joule_non_pure_r_err",
    "check_hooke_law": "hp_hooke_x_len_swap",
    "check_household_wiring": "jp_house_circuit_safe_err",
    "check_hydrostatic_p": "jp_liquid_pressure_area",
    "check_impulse_momentum": "hp_impulse_thm_net_force",
    "check_incline_decomp": "hp_incline_sin_cos_swap",
    "check_inelastic_collision": "hp_inelastic_loss_err",
    "check_inertia_balance": "jp_inertia_force_miscon",
    "check_instant_accel": "hp_spring_vs_rope_cut",
    "check_instrument_reading": "jp_balance_scale_mass_err",
    "check_joule_heat": "jp_joule_non_pure_r_err",
    "check_kinematic_graphs": "hp_xt_vt_slope_area_mix",
    "check_kinematic_multi_stage": "hp_kinematics_avg_v_err",
    "check_lenz_law": "hp_lenz_induce_b_dir_err",
    "check_lever_arm_perp": "jp_lever_arm_rod_len",
    "check_lorentz_zero_work": "hp_lorentz_work_nonzero",
    "check_magnetic_circle": "hp_mag_circle_center_geom_err",
    "check_mass_balance": "jp_balance_scale_mass_err",
    "check_mech_eff": "jp_mech_efficiency_err",
    "check_mechanical_wave": "hp_wave_multi_sol_dir_err",
    "check_momentum_vector": "hp_momentum_scalar_add",
    "check_motor_generator": "jp_motor_vs_gen_principle",
    "check_newton_instant_cut": "hp_spring_vs_rope_cut",
    "check_newton_third": "hp_newton_action_pair",
    "check_ohm_correspondence": "jp_ohm_local_mismatch",
    "check_optics_ray_lens": "jp_convex_lens_focal_err",
    "check_orbital_mechanics": "hp_orbit_r_v_energy_err",
    "check_phase_change": "jp_phase_change_heat_dir",
    "check_photoelectric": "hp_photoelectric_hnu_err",
    "check_plane_mirror": "jp_plane_mirror_size_err",
    "check_power_formula": "jp_power_series_parallel",
    "check_projectile": "hp_projectile_vx_vy_mix",
    "check_projectile_orbit": "hp_projectile_vx_vy_mix",
    "check_pulley_n": "jp_pulley_rope_n_count",
    "check_relative_motion": "jp_rel_motion_ref_swap",
    "check_rheostat_dir": "jp_rheostat_slide_dir_err",
    "check_series_parallel_r": "jp_parallel_r_sum_trap",
    "check_si_dimensions": "jp_speed_unit_unconverted",
    "check_simple_machine_work_eff": "jp_mech_efficiency_err",
    "check_solenoid_poles": "jp_ampere_right_hand_err",
    "check_solid_liquid_pressure": "jp_solid_pressure_area_err",
    "check_solid_pressure": "jp_solid_pressure_area_err",
    "check_sound_props": "jp_sound_pitch_loud_mix",
    "check_specific_heat": "jp_specific_heat_dt_err",
    "check_spring_energy": "hp_elastic_pe_work_err",
    "check_symbolic_formula": "jp_ctrl_var_uncontrolled",
    "check_thermal_calorimetry": "jp_specific_heat_dt_err",
    "check_thermo_first_law": "hp_thermo_first_law_sign",
    "check_thermo_modern": "hp_thermo_first_law_sign",
    "check_uniform_accel": "hp_kinematics_avg_v_err",
    "check_uniform_efield": "hp_efield_u_ed_proj_err",
    "check_vector_sign": "hp_vector_sign_unassigned",
    "check_vehicle_startup": "hp_startup_const_p_vs_a",
    "check_vertical_circle": "hp_vert_circ_rope_vs_rod",
    "check_wave_optics_multi": "hp_wave_multi_sol_dir_err",
    "check_work_dot": "hp_work_angle_cos_omitted",
    "check_work_energy_thm": "hp_kinetic_thm_frame_err",
    "check_work_two_cond": "jp_work_zero_perp_miss",
}


_UNIT_CN_ALIAS_MAP: dict[str, str] = dict(_UNIT_CN_ALIASES)
_UNIT_CN_ALIASES_RE = re.compile(
    r"(?<![\u4e00-\u9fff])("
    + "|".join(
        re.escape(cn) for cn, _ in sorted(_UNIT_CN_ALIASES, key=lambda kv: len(kv[0]), reverse=True)
    )
    + r")(?![\u4e00-\u9fff])"
)


def _physics_latex_math(text: str) -> str:
    """Expand only balanced, innermost fractions and square roots."""
    text = re.sub(r"\\(?:[,;:!]|quad\b|qquad\b)", " ", text)
    for _ in range(6):
        prev = text
        text = re.sub(r"\\sqrt\s*\{([^{}]+)\}", r"sqrt(\1)", text)
        text = re.sub(r"\\(?:d|t)?frac\s*\{([^{}]+)\}\s*\{([^{}]+)\}", r"((\1)/(\2))", text)
        if text == prev:
            break
    return re.sub(r"\\pi(?![A-Za-z])|π", "pi ", text)


def _strip_latex_phys(s: str) -> str:
    t = " ".join(str(s or "").split())
    t = t.replace("$", "")
    # Protect temperature degrees before stripping \text{C} / \mathrm{C}
    t = re.sub(r"\^\s*\{?\s*(?:\\circ|°)\s*\}?\s*(?:\\(?:text|mathrm)\{C\}|C)", "°C", t)
    t = re.sub(r"\^\s*\{?\s*(?:\\circ|°)\s*\}?\s*(?:\\(?:text|mathrm)\{F\}|F)", "°F", t)
    t = re.sub(r"\^\s*\{?\s*\\circ\s*\}?", "°", t)
    # Convert unicode superscripts attached to 10 or units BEFORE replacing ×
    # e.g. 1.6×10⁻¹⁹ -> 1.6*10^-19 ; m·s⁻² -> m*s^-2 ; 10^{8} -> 10^8
    t = re.sub(r"([⁰¹²³⁴⁵⁶⁷⁸⁹⁻⁺]+)", lambda m: "^" + m.group(1).translate(_SUPERSCRIPT_MAP), t)
    t = t.translate(_SUPERSCRIPT_MAP)
    t = re.sub(r"\\text\{([^}]*)\}", r"\1", t)
    t = re.sub(r"\\mathrm\{([^}]*)\}", r"\1", t)
    t = re.sub(r"\\operatorname\{([^}]*)\}", r"\1", t)
    t = (
        t.replace(r"\Omega", "Ω")
        .replace("Ω", "Ω")
        .replace(r"\mu", "μ")
        .replace("µ", "μ")
        .replace(r"\circ", "°")
    )
    t = t.replace("° C", "°C").replace("° F", "°F")
    t = t.replace(r"\times", "*").replace(r"\cdot", "*")
    t = t.replace(r"\left", "").replace(r"\right", "")
    t = _physics_latex_math(t)
    t = _UNIT_CN_ALIASES_RE.sub(lambda m: _UNIT_CN_ALIAS_MAP[m.group(1)], t)
    # Collapse ^{...} -> ^... for simple integers
    t = re.sub(r"\^\{([+-]?\d+)\}", r"^\1", t)
    return " ".join(t.split()).strip()


def _physics_tree(source: str) -> ast.Expression:
    """Check the AST and original tokens before evaluating either arithmetic channel."""
    if not source.isascii() or "\\" in source or not _bounded_math_text(source, 1024, scalar=True):
        raise ValueError("Invalid physics expression")
    tree = ast.parse(source, mode="eval")
    if not _within_calc_ast_budget(tree):
        raise ValueError("Expression too complex")
    return tree


def _number_token(source: str, node: ast.Constant) -> str:
    token = ast.get_source_segment(source, node) or ""
    literal = re.fullmatch(r"(?:\d+(?:\.\d*)?|\.\d+)(?:[eE]([+-]?\d+))?", token)
    if not literal or (literal[1] and abs(int(literal[1])) > 300):
        raise ValueError("Invalid decimal or scientific literal")
    return token


def _check_physics_power(node: ast.BinOp, exponent: Any) -> None:
    maximum = 10 if any(isinstance(part, ast.Pow) for part in ast.walk(node.left)) else 100
    if not math.isfinite(float(exponent)) or abs(exponent) > maximum:
        raise ValueError("Exponent too large")


def _bounded_physics_value(value: Fraction | float) -> bool:
    if isinstance(value, Fraction):
        if max(value.numerator.bit_length(), value.denominator.bit_length()) > 1024:
            return False
    if not isinstance(value, (Fraction, float)):
        return False
    try:
        return math.isfinite(float(value))
    except (ValueError, OverflowError):
        return False


def _same_magnitude(expected: Fraction | float, actual: Fraction | float, rel_tol: float) -> bool:
    """Compare within a relative error at the scale of the expected SI value."""
    if expected == actual:
        return True
    if expected == 0 or actual == 0 or (expected > 0) != (actual > 0):
        return False
    if isinstance(expected, Fraction) and isinstance(actual, Fraction):
        return abs(expected - actual) <= Fraction(str(rel_tol)) * abs(expected)
    return abs(float(expected) - float(actual)) <= rel_tol * abs(float(expected))


def _si_values_match(expected: dict[str, Any], actual: dict[str, Any], rel_tol: float) -> bool:
    """Compare quantities after dimension and family checks."""
    ev, av = expected["si_value"], actual["si_value"]
    # The velocity readout defines a 1 nm/s resolution at rest. It does
    # not supply an absolute tolerance for charge, energy or other units.
    if ev == 0 and expected["unit_family"] == "speed":
        return abs(av) <= Fraction(1, 10**9)
    return _same_magnitude(ev, av, rel_tol)


def _nonzero_result(value: Fraction | float, nonzero: bool) -> Fraction | float:
    if nonzero and value == 0:
        raise ValueError("Floating-point underflow")
    return value


def _quadrantal_component(fn: str, ratio: Fraction) -> Fraction | None:
    """Exact values only when the AST proved that the argument is k*pi/2."""
    if ratio.denominator not in {1, 2}:
        return None
    index = int(2 * ratio) % 4
    if fn == "sin":
        return Fraction((0, 1, 0, -1)[index])
    if fn == "cos":
        return Fraction((1, 0, -1, 0)[index])
    if index % 2:
        raise ValueError("Tangent pole")
    return Fraction(0)


def _safe_eval_numeric(expr: str) -> Fraction | float | None:
    """Safe AST numeric evaluator supporting rationals, scientific notation, sqrt, pi."""
    s = expr.strip()
    if not s or len(s) > 1024:
        return None
    s = s.replace("^", "**")
    # Convert 1.6e-19 or 1.6E-19 cleanly; handle 10**(-19)
    # Add implicit multiplication between digit and sqrt/pi/(
    s = re.sub(r"(\d)\s*(sqrt|pi|\()", r"\1*\2", s)
    s = re.sub(r"\)\s*(sqrt|pi|\()", r")*\1", s)
    deadline = time.monotonic() + 0.25
    try:
        tree = _physics_tree(s)
    except (SyntaxError, ValueError, OverflowError, RecursionError):
        return None

    # Propagate exact rational multiples of pi alongside the bounded arithmetic.
    pi_ratios: dict[ast.AST, Fraction] = {}

    def _eval(node: ast.AST) -> Fraction | float:
        if time.monotonic() >= deadline:
            raise ValueError("Arithmetic time limit")
        value = _compute(node)
        if node in pi_ratios and not _bounded_physics_value(pi_ratios[node]):
            raise ValueError("Oversized multiple of pi")
        if not _bounded_physics_value(value):
            raise ValueError("Nonfinite or oversized value")
        return value

    def _compute(node: ast.AST) -> Fraction | float:
        if isinstance(node, ast.Expression):
            return _eval(node.body)
        if (
            isinstance(node, ast.Constant)
            and isinstance(node.value, (int, float))
            and not isinstance(node.value, bool)
        ):
            return Fraction(_number_token(s, node))
        if isinstance(node, ast.UnaryOp):
            val = _eval(node.operand)
            if node.operand in pi_ratios:
                ratio = pi_ratios[node.operand]
                pi_ratios[node] = -ratio if isinstance(node.op, ast.USub) else ratio
            if isinstance(node.op, ast.UAdd):
                return val
            if isinstance(node.op, ast.USub):
                return -val
            raise ValueError("Unsupported unary op")
        if isinstance(node, ast.BinOp):
            left = _eval(node.left)
            right = _eval(node.right)
            a, b = pi_ratios.get(node.left), pi_ratios.get(node.right)
            if a is not None and b is not None and isinstance(node.op, (ast.Add, ast.Sub)):
                pi_ratios[node] = a + b if isinstance(node.op, ast.Add) else a - b
            elif isinstance(node.op, ast.Mult):
                if a is not None and isinstance(right, Fraction):
                    pi_ratios[node] = a * right
                elif b is not None and isinstance(left, Fraction):
                    pi_ratios[node] = left * b
            elif (
                isinstance(node.op, ast.Div)
                and a is not None
                and isinstance(right, Fraction)
                and right
            ):
                pi_ratios[node] = a / right
            if isinstance(node.op, ast.Add):
                return left + right
            if isinstance(node.op, ast.Sub):
                return left - right
            if isinstance(node.op, ast.Mult):
                return _nonzero_result(left * right, left != 0 and right != 0)
            if isinstance(node.op, ast.Div):
                if right == 0:
                    raise ZeroDivisionError()
                if isinstance(left, Fraction) and isinstance(right, Fraction):
                    return left / right
                return _nonzero_result(float(left) / float(right), left != 0)
            if isinstance(node.op, ast.Pow):
                _check_physics_power(node, right)
                if left == 0 and right <= 0:
                    raise ValueError("Undefined zero power")
                if (
                    isinstance(left, Fraction)
                    and isinstance(right, Fraction)
                    and right.denominator == 1
                ):
                    size = max(left.numerator.bit_length(), left.denominator.bit_length())
                    if (size - 1) * abs(right.numerator) > 1024:
                        raise ValueError("Power too large")
                    return left**right.numerator
                return _nonzero_result(math.pow(float(left), float(right)), left != 0)
            raise ValueError("Unsupported bin op")
        if isinstance(node, ast.Name):
            if node.id == "pi":
                pi_ratios[node] = Fraction(1)
                return math.pi
            raise ValueError(f"Unknown name {node.id}")
        if (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Name)
            and len(node.args) == 1
            and not node.keywords
        ):
            value = _eval(node.args[0])
            fn = node.func.id
            if fn == "sqrt":
                if value < 0:
                    raise ValueError("Negative sqrt")
                if isinstance(value, Fraction):
                    numerator = math.isqrt(value.numerator)
                    denominator = math.isqrt(value.denominator)
                    if (
                        numerator * numerator == value.numerator
                        and denominator * denominator == value.denominator
                    ):
                        return Fraction(numerator, denominator)
                return math.sqrt(float(value))
            if fn in {"sin", "cos", "tan"} and node.args[0] in pi_ratios:
                exact = _quadrantal_component(fn, pi_ratios[node.args[0]])
                if exact is not None:
                    return exact
            arg = float(value)
            if fn == "sin":
                return math.sin(arg)
            if fn == "cos":
                return math.cos(arg)
            if fn == "tan":
                if abs(math.cos(arg)) < 1e-15:
                    raise ValueError("Tangent pole")
                return math.tan(arg)
            if fn == "abs":
                return abs(arg)
            raise ValueError(f"Unsupported fn {fn}")
        raise ValueError("Unsupported AST node")

    try:
        return _eval(tree)
    except Exception:
        return None


def _pow_dim(dim: tuple[int, ...], exp: int) -> tuple[int, ...]:
    return tuple(d * exp for d in dim)


def _add_dim(d1: tuple[int, ...], d2: tuple[int, ...]) -> tuple[int, ...]:
    return tuple(a + b for a, b in zip(d1, d2))


def _scale_pow(scale: Fraction, exp: int) -> Fraction:
    if exp >= 0:
        return scale**exp
    return (Fraction(1) / scale) ** (-exp)


def _parse_unit_expr(unit_str: str) -> tuple[Fraction, tuple[int, ...], str] | None:
    """Parse composite physics unit expression (case-sensitive!) into (scale, dim, unit_family)."""
    u = unit_str.strip()
    if not _bounded_math_text(u, 256):
        return None
    if not u:
        return Fraction(1), DIM_ZERO, "dimensionless"
    if u in _UNIT_TABLE:
        return _UNIT_TABLE[u]

    # Tokenize unit symbols, numbers (only exponents), *, /, ^, (, )
    # Note: spaces between unit tokens act as '*'
    # Normalize spaces around operators
    u = re.sub(r"\s*([*/^()])\s*", r"\1", u)
    # Replace remaining spaces between unit tokens with '*'
    u = re.sub(r"\s+", "*", u)
    # Expand compact area/volume aliases cm2 -> cm^2, m3 -> m^3
    u = re.sub(r"(?<![A-Za-z0-9])(km|dm|cm|mm|um|μm|nm|m)([23])(?![A-Za-z0-9])", r"\1^\2", u)
    if u in _UNIT_TABLE:
        return _UNIT_TABLE[u]

    token_re = re.compile(r"([A-Za-zΩμÅ°℃℉%]+|[+-]?\d+|[*/^()])")
    tokens = token_re.findall(u)
    if "".join(tokens) != u or not tokens or len(tokens) > 96:
        return None

    pos = 0

    def parse_prod() -> tuple[Fraction, tuple[int, ...], str] | None:
        nonlocal pos
        res = parse_atom_pow()
        if res is None:
            return None
        scale, dim, fam = res
        while pos < len(tokens) and tokens[pos] in ("*", "/"):
            op = tokens[pos]
            pos += 1
            rhs = parse_atom_pow()
            if rhs is None:
                return None
            r_scale, r_dim, r_fam = rhs
            if op == "*":
                scale = scale * r_scale
                dim = _add_dim(dim, r_dim)
            else:
                if r_scale == 0:
                    return None
                scale = scale / r_scale
                dim = _add_dim(dim, _pow_dim(r_dim, -1))
            if not _bounded_physics_value(scale) or max(map(abs, dim)) > 32:
                return None
            fam = _derive_family(dim, fam, r_fam)
        return scale, dim, fam

    def parse_atom_pow() -> tuple[Fraction, tuple[int, ...], str] | None:
        nonlocal pos
        if pos >= len(tokens):
            return None
        tok = tokens[pos]
        if tok == "(":
            pos += 1
            inner = parse_prod()
            if inner is None or pos >= len(tokens) or tokens[pos] != ")":
                return None
            pos += 1
            scale, dim, fam = inner
        elif tok in _UNIT_TABLE:
            pos += 1
            scale, dim, fam = _UNIT_TABLE[tok]
        else:
            return None

        if pos < len(tokens) and tokens[pos] == "^":
            pos += 1
            if pos >= len(tokens):
                return None
            exp_tok = tokens[pos]
            try:
                exp = int(exp_tok)
            except ValueError:
                return None
            if abs(exp) > 10:
                return None
            pos += 1
            dim = _pow_dim(dim, exp)
            if (
                max(map(abs, dim)) > 32
                or (max(scale.numerator.bit_length(), scale.denominator.bit_length()) - 1)
                * abs(exp)
                > 1024
            ):
                return None
            scale = _scale_pow(scale, exp)
            if not _bounded_physics_value(scale):
                return None
            fam = _derive_family(dim, fam, fam)
        return scale, dim, fam

    parsed = parse_prod()
    if parsed is None or pos != len(tokens):
        return None
    return parsed


_DIM_TO_FAMILY: dict[tuple[int, ...], str] = {
    (1, 0, 0, 0, 0, 0, 0): "mass",
    (0, 1, 0, 0, 0, 0, 0): "length",
    (0, 0, 1, 0, 0, 0, 0): "time",
    (0, 0, 0, 1, 0, 0, 0): "current",
    (0, 0, 0, 0, 1, 0, 0): "temperature",
    (0, 0, 0, 0, 0, 1, 0): "amount",
    (0, 0, 0, 0, 0, 0, 1): "luminous",
    (0, 1, -1, 0, 0, 0, 0): "speed",
    (0, 1, -2, 0, 0, 0, 0): "acceleration",
    (1, -3, 0, 0, 0, 0, 0): "density",
    (0, 2, 0, 0, 0, 0, 0): "area",
    (0, 3, 0, 0, 0, 0, 0): "volume",
    (1, 1, -1, 0, 0, 0, 0): "momentum",
    (1, 1, -2, 0, 0, 0, 0): "force",
    (1, -1, -2, 0, 0, 0, 0): "pressure",
    (1, 2, -2, 0, 0, 0, 0): "energy",
    (1, 2, -3, 0, 0, 0, 0): "power",
    (0, 0, 1, 1, 0, 0, 0): "charge",
    (1, 2, -3, -1, 0, 0, 0): "voltage",
    (1, 2, -3, -2, 0, 0, 0): "resistance",
    (-1, -2, 3, 2, 0, 0, 0): "conductance",
    (-1, -2, 4, 2, 0, 0, 0): "capacitance",
    (1, 2, -2, -2, 0, 0, 0): "inductance",
    (1, 2, -2, -1, 0, 0, 0): "flux",
    (1, 0, -2, -1, 0, 0, 0): "bfield",
    # Intentionally omit (0, 0, -1, 0, 0, 0, 0) so rad/s ("derived") stays isolated from Hz ("frequency").
}


def _derive_family(dim: tuple[int, ...], f1: str, f2: str) -> str:
    if dim == DIM_ZERO:
        if f1 == f2 and f1 in ("rad", "deg", "percent", "dB"):
            return f1
        if f1 in ("rad", "deg", "percent", "dB") and f2 == "dimensionless":
            return f1
        if f2 in ("rad", "deg", "percent", "dB") and f1 == "dimensionless":
            return f2
        return "dimensionless"
    return _DIM_TO_FAMILY.get(dim, "derived")


_NUM_UNIT_SPLIT_RE = re.compile(
    r"^(?:[A-Za-zΩμ_\\]+\s*=\s*)?"
    r"(?P<num>[+-]?(?:(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?|"
    r"(?:(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?\s*\*\s*)?(?:10\^[+-]?\d+|sqrt\([^)]+\)|pi|\([^)]+\))|"
    r"[+-]?\([^)]+\)/?\([^)]+\)|[+-]?[\d./*+\-\s()^(?:sqrt)(?:pi)]+?))"
    r"\s*(?P<unit>(?:[A-Za-zΩμÅ°℃℉%](?:[A-Za-zΩμÅ°℃℉0-9*/^()+\-\s·]*)?)?)$"
)


def parse_quantity_with_unit_meta(raw: str) -> dict[str, Any] | None:
    """Parse quantity + optional unit into detailed metadata dict."""
    # Strip leading variable/prose assignment (e.g. "v = 5 m/s", "速度 = 5 m/s",
    # "牛顿第二定律 F = 10 N") BEFORE _strip_latex_phys runs Chinese unit aliases.
    if not _bounded_math_text(str(raw or ""), 2048):
        return None
    deadline = time.monotonic() + 0.25
    pre_raw = str(raw or "").strip().replace("$", "").strip()
    pre_assign_m = re.match(
        r"^[A-Za-zΔ\\\u4e00-\u9fff][^=+\-*/()]*?\s*=\s*(.+)$",
        pre_raw,
    )
    if pre_assign_m:
        pre_raw = pre_assign_m.group(1).strip()
    cleaned = _strip_latex_phys(pre_raw)
    if not cleaned:
        return None
    # Fallback strip for any residual leading assignment after LaTeX cleanup
    assign_m = re.match(r"^[A-Za-zΔ\u4e00-\u9fff][A-Za-z0-9_\s\u4e00-\u9fff]*\s*=\s*(.+)$", cleaned)
    if assign_m:
        cleaned = assign_m.group(1).strip()

    # Handle explicit percentage like "50%" or "75 %"
    pct_m = re.match(r"^(.+?)\s*%$", cleaned)
    if pct_m:
        num_val = _safe_eval_numeric(pct_m.group(1))
        if num_val is not None:
            scaled = num_val * Fraction(1, 100) if isinstance(num_val, Fraction) else num_val * 0.01
            if not _bounded_physics_value(scaled) or (scaled == 0 and num_val != 0):
                return None
            return {
                "raw_num": num_val,
                "si_value": scaled,
                "scale": Fraction(1, 100),
                "dim": DIM_ZERO,
                "unit": "%",
                "unit_family": "percent",
                "has_unit": True,
            }

    # Try splitting trailing unit from numeric prefix
    # Strategy: scan candidate unit boundaries from right/known symbols
    # First check if the entire string is purely numeric
    pure_num = _safe_eval_numeric(cleaned)
    if pure_num is not None:
        return {
            "raw_num": pure_num,
            "si_value": pure_num,
            "scale": Fraction(1),
            "dim": DIM_ZERO,
            "unit": "",
            "unit_family": "dimensionless",
            "has_unit": False,
        }

    # Split between numeric part and unit tail:
    # Find last boundary where left evaluates as numeric and right parses as unit
    # Common patterns: "<num> <unit>" or "<num><unit>" like "5m/s", "30°C", "9.8m/s^2", "1.6*10^-19 C"
    candidates: list[tuple[str, str]] = []
    for m in re.finditer(r"(\s+|(?<=[\d)])(?=[A-Za-zΩμÅ°℃℉%]))", cleaned):
        idx = m.end() if m.group(0).isspace() else m.start()
        left = cleaned[: m.start()].strip()
        right = cleaned[idx:].strip()
        if left and right:
            candidates.append((left, right))
    # Also try right-to-left token split for expressions like "5*sqrt(2) m/s"
    parts = cleaned.split(" ")
    if len(parts) >= 2:
        for split_i in range(len(parts) - 1, 0, -1):
            candidates.append(
                (" ".join(parts[:split_i]).strip(), " ".join(parts[split_i:]).strip())
            )

    seen_pairs: set[tuple[str, str]] = set()
    for left, right in candidates:
        if time.monotonic() >= deadline:
            return None
        if (left, right) in seen_pairs:
            continue
        seen_pairs.add((left, right))
        # Guard against splitting inside "sqrt(" or "pi" or scientific "1e-5"
        if re.search(r"[eE][+-]?$", left) and right[:1].isdigit():
            continue
        unit_parsed = _parse_unit_expr(right)
        if unit_parsed is None:
            continue
        num_val = _safe_eval_numeric(left)
        if num_val is None:
            continue
        scale, dim, fam = unit_parsed
        si_val = (
            (num_val * scale) if isinstance(num_val, Fraction) else (float(num_val) * float(scale))
        )
        if not _bounded_physics_value(si_val) or (si_val == 0 and num_val != 0):
            return None
        return {
            "raw_num": num_val,
            "si_value": si_val,
            "scale": scale,
            "dim": dim,
            "unit": right,
            "unit_family": fam,
            "has_unit": True,
        }
    return None


def parse_quantity_with_unit(raw: str) -> tuple[Fraction, tuple[int, ...], str] | None:
    """Backward-compatible 3-tuple (si_value_Fraction, 7D_dim, canonical_unit_str)."""
    meta = parse_quantity_with_unit_meta(raw)
    if meta is None:
        return None
    si_val = meta["si_value"]
    if not isinstance(si_val, Fraction):
        si_val = Fraction(str(si_val))
    return si_val, meta["dim"], meta["unit"]


def _is_temp_point_context(question: str, quantity_kind: str, exp_unit: str, ans_unit: str) -> bool:
    if quantity_kind == "temp_point":
        return True
    if quantity_kind == "temp_diff":
        return False
    # Auto-detect when temperature scales differ (e.g. °C vs K or °F)
    temp_units = {"°C", "℃", "°F", "℉", "K"}
    if not (exp_unit in temp_units or ans_unit in temp_units):
        return False
    q = question or ""
    if any(
        k in q
        for k in ("升高", "降低", "变化", "温差", "温度变化", "上升", "下降", "Δt", "ΔT", "比热容")
    ):
        return False
    if any(
        k in q
        for k in (
            "沸点",
            "熔点",
            "凝固点",
            "冰点",
            "温度为",
            "摄氏度",
            "热力学温度",
            "初温",
            "末温",
            "气温",
            "室温",
        )
    ):
        return True
    # If one is °C/°F and the other is K in default mode without diff cues, treat as temp_point
    if ({exp_unit, ans_unit} & {"°C", "℃", "°F", "℉"}) and ("K" in {exp_unit, ans_unit}):
        return True
    return False


def _to_kelvin_point(raw_num: Fraction | float, unit: str) -> float:
    val = float(raw_num)
    if unit in ("°C", "℃"):
        return val + 273.15
    if unit in ("°F", "℉"):
        return (val - 32.0) * 5.0 / 9.0 + 273.15
    return val


_CN_SUBSCRIPT_MAP: dict[str, str] = {
    "化水": "melt",
    "浮": "buoy",
    "水": "w",
    "液": "liq",
    "排": "disp",
    "物": "obj",
    "总": "tot",
    "额": "rated",
    "实": "act",
    "滑": "rh",
    "静": "stat",
    "动": "kin",
    "有": "eff",
    "放": "rel",
    "吸": "abs",
    "底": "bot",
    "内": "in",
    "外": "out",
    "甲": "a",
    "乙": "b",
    "冰": "ice",
    "盐": "salt",
    "示": "read",
    "机": "mech",
    "合": "net",
    "串": "ser",
    "并": "par",
    "块": "blk",
    "垫": "pad",
    "游": "rid",
    "码": "wt",
    "全": "full",
    "推": "push",
    "拉": "pull",
    "桥": "brg",
    "车": "car",
    "气": "gas",
    "桌": "tbl",
    "容": "ves",
}
_CN_SUB_KEYS_SORTED: tuple[str, ...] = tuple(
    sorted(_CN_SUBSCRIPT_MAP.keys(), key=len, reverse=True)
)
_PHYS_SAFE_FUNCS: frozenset[str] = frozenset(
    {"sqrt", "sin", "cos", "tan", "abs", "Abs", "ln", "log", "exp", "asin", "acos", "atan"}
)
_PHYS_GREEK_TO_ASCII: tuple[tuple[str, str], ...] = (
    (r"\rho", "rho"),
    ("ρ", "rho"),
    (r"\eta", "eta"),
    ("η", "eta"),
    (r"\theta", "theta"),
    ("θ", "theta"),
    (r"\alpha", "alpha"),
    ("α", "alpha"),
    (r"\beta", "beta"),
    ("β", "beta"),
    (r"\gamma", "gamma"),
    ("γ", "gamma"),
    (r"\lambda", "lambda_"),
    ("λ", "lambda_"),
    (r"\omega", "omega"),
    ("ω", "omega"),
    (r"\mu", "mu"),
    ("μ", "mu"),
    (r"\phi", "phi"),
    ("φ", "phi"),
    (r"\tau", "tau"),
    ("τ", "tau"),
)


def _translate_cn_subscript_text(sub_text: str) -> str:
    """Longest-first greedy translation of CJK subscript segment into underscore-joined ASCII tokens."""
    out: list[str] = []
    i = 0
    n = len(sub_text)
    while i < n:
        matched = None
        for k in _CN_SUB_KEYS_SORTED:
            if sub_text.startswith(k, i):
                matched = k
                break
        if matched:
            out.append(_CN_SUBSCRIPT_MAP[matched])
            i += len(matched)
        elif sub_text[i].isalnum():
            buf = []
            while i < n and sub_text[i].isascii() and sub_text[i].isalnum():
                buf.append(sub_text[i])
                i += 1
            if buf:
                out.append("".join(buf))
            else:
                i += 1
        else:
            i += 1
    return "_".join(out) if out else "sub"


def _preprocess_phys_symbolic(raw: str) -> str:
    """Apply blueprint §5.2 5-step physical preprocessing (no +C constant branch, atomic Delta_X, lambda_)."""
    t = str(raw or "").strip().replace("$", "")
    if not _bounded_math_text(t, 2048, scalar=True):
        return ""
    # Apply the exponent marker before translating the digits themselves.
    t = re.sub(r"([⁰¹²³⁴⁵⁶⁷⁸⁹⁻⁺]+)", lambda m: "^" + m.group(1).translate(_SUPERSCRIPT_MAP), t)
    t = re.sub(r"[₀₁₂₃₄₅₆₇₈₉]+", lambda m: "_" + m[0].translate(_SUBSCRIPT_MAP), t)
    t = t.translate(_SUPERSCRIPT_MAP)

    # Step 1: Translate Chinese subscripts in _{...} or _\text{...} or _\mathrm{...} or _CJK BEFORE stripping \text
    t = re.sub(
        r"_\s*\{\s*(?:\\(?:text|mathrm)\{([^{}]+)\}|([^{}]+))\s*\}",
        lambda m: (
            "_"
            + (
                _translate_cn_subscript_text(m.group(1) or m.group(2))
                if re.search(r"[\u4e00-\u9fff]", m.group(1) or m.group(2))
                else (m.group(1) or m.group(2))
            )
        ),
        t,
    )
    t = re.sub(
        r"_\s*\\(?:text|mathrm)\{([^{}]+)\}",
        lambda m: (
            "_"
            + (
                _translate_cn_subscript_text(m.group(1))
                if re.search(r"[\u4e00-\u9fff]", m.group(1))
                else m.group(1)
            )
        ),
        t,
    )
    t = re.sub(
        r"_\s*([\u4e00-\u9fff]+[A-Za-z0-9]*)",
        lambda m: "_" + _translate_cn_subscript_text(m.group(1)),
        t,
    )

    # Strip remaining \text{...} / \mathrm{...}
    t = re.sub(r"\\(?:text|mathrm|operatorname|mathbf|boldsymbol)\{([^{}]*)\}", r"\1", t)

    # Step 2: Atomic Delta_X binding (prevent Delta_U/Delta_I canceling Delta to U/I)
    t = re.sub(r"(?:\\Delta|Δ)\s*([A-Za-z](?:_[A-Za-z0-9_]+)?)", r"Delta_\1", t)

    # Step 3: Greek & Python keyword `lambda` -> `lambda_`
    for g_pat, g_rep in _PHYS_GREEK_TO_ASCII:
        t = t.replace(g_pat, g_rep)
    t = re.sub(r"\blambda\b", "lambda_", t)
    t = t.replace(r"\left", "").replace(r"\right", "")
    t = t.replace(r"\times", "*").replace(r"\cdot", "*")
    t = _physics_latex_math(t)
    t = re.sub(r"\^\{([^{}]+)\}", r"^(\1)", t)
    t = t.replace("^", "**")

    # Abort if leftover CJK prose exists outside subscripts
    if re.search(r"[\u4e00-\u9fff]", t):
        return ""

    # Step 4: Normalize compact subscripts & implicit multiplication via greedy protected tokenizer
    # Protect scientific literals like 1e-5
    sci_slots: list[str] = []

    def _save_sci(m: re.Match[str]) -> str:
        sci_slots.append(m.group(0))
        return f"__SCI{len(sci_slots) - 1}__"

    t = re.sub(r"\b\d+(?:\.\d+)?[eE][+-]?\d+\b", _save_sci, t)

    # Digit followed by letter -> insert *
    t = re.sub(r"(\d)\s*([A-Za-z])", r"\1*\2", t)

    pieces: list[str] = []
    pos = 0
    for m in re.finditer(r"__SCI\d+__|Delta_[A-Za-z][A-Za-z0-9_]*|[A-Za-z][A-Za-z0-9_]*", t):
        if m.start() > pos:
            pieces.append(t[pos : m.start()])
        word = m.group(0)
        # Keep ordinary quantity products like mg(h1-h2), but never turn
        # an unrecognized function name into a product of its letters.
        if (
            len(word) > 1
            and word.isalpha()
            and t[m.end() :].lstrip().startswith("(")
            and word not in _PHYS_SAFE_FUNCS
            and word
            not in {"mg", "mc", "mv", "ma", "qE", "IR", "UI", "BL", "rho", "theta", "omega", "pi"}
        ):
            return ""
        if (
            word.startswith("__SCI")
            or word.startswith("Delta_")
            or word in _PHYS_SAFE_FUNCS
            or word
            in (
                "pi",
                "lambda_",
                "rho",
                "eta",
                "theta",
                "alpha",
                "beta",
                "gamma",
                "omega",
                "mu",
                "phi",
                "tau",
            )
        ):
            pieces.append(word)
        elif "_" in word:
            pieces.append(word)
        else:
            # Split e.g. F1L1 -> F_1*L_1, mgh -> m*g*h, rhogh -> rho*g*h
            sub_tokens: list[str] = []
            wi = 0
            while wi < len(word):
                matched_kw = None
                for kw in (
                    "lambda_",
                    "theta",
                    "alpha",
                    "gamma",
                    "omega",
                    "rho",
                    "eta",
                    "beta",
                    "phi",
                    "tau",
                    "mu",
                    "pi",
                ):
                    if word.startswith(kw, wi):
                        matched_kw = kw
                        break
                if matched_kw:
                    sub_tokens.append(matched_kw)
                    wi += len(matched_kw)
                elif wi + 1 < len(word) and word[wi].isalpha() and word[wi + 1].isdigit():
                    j = wi + 1
                    while j < len(word) and word[j].isdigit():
                        j += 1
                    sub_tokens.append(f"{word[wi]}_{word[wi + 1 : j]}")
                    wi = j
                elif word[wi].isalpha():
                    sub_tokens.append(word[wi])
                    wi += 1
                else:
                    sub_tokens.append(word[wi])
                    wi += 1
            pieces.append("*".join(sub_tokens))
        pos = m.end()
    if pos < len(t):
        pieces.append(t[pos:])
    out = "".join(pieces)

    # Restore scientific literals
    for idx_s, sv in enumerate(sci_slots):
        out = out.replace(f"__SCI{idx_s}__", sv)

    # Insert * before ( for non-function identifiers (F(L_1+L_2) -> F*(L_1+L_2))
    out = re.sub(
        r"\b([A-Za-z][A-Za-z0-9_]*)\s*\(",
        lambda m: m.group(0) if m.group(1) in _PHYS_SAFE_FUNCS else f"{m.group(1)}*(",
        out,
    )
    out = re.sub(r"\)\s*\(", ")*(", out)
    out = re.sub(r"(\d)\s*\(", r"\1*(", out)
    out = re.sub(r"\)\s*([A-Za-z0-9])", r")*\1", out)
    # Space-separated symbol multiplication (e.g. "\lambda f" -> "lambda_*f", "m g h" -> "m*g*h")
    for _ in range(2):
        out = re.sub(
            r"\b([A-Za-z0-9_]+)\s+([A-Za-z_])",
            lambda m: (
                m.group(0) if m.group(1) in _PHYS_SAFE_FUNCS else f"{m.group(1)}*{m.group(2)}"
            ),
            out,
        )
    return " ".join(out.split()).strip()


def _parse_phys_ast_sympy(py_expr: str) -> Any:
    """Parse preprocessed physics Python expression into SymPy using real symbols (no +C branch)."""
    if not py_expr:
        return None
    try:
        import sympy as sp

        deadline = time.monotonic() + 0.25
        tree = _physics_tree(py_expr)
        safe_funcs: dict[str, Any] = {
            "sqrt": sp.sqrt,
            "sin": sp.sin,
            "cos": sp.cos,
            "tan": sp.tan,
            "abs": sp.Abs,
            "Abs": sp.Abs,
            "log": sp.log,
            "ln": sp.log,
            "exp": sp.exp,
        }
        sym_cache: dict[str, Any] = {}

        def _eval_node(node: ast.AST) -> Any:
            if time.monotonic() >= deadline:
                raise ValueError("Symbolic physics time limit")
            result = _convert(node)
            if result.has(sp.oo, -sp.oo, sp.zoo, sp.nan) or (
                result.is_number and result.is_real is False
            ):
                raise ValueError("Undefined intermediate result")
            if (
                result.is_Rational
                and max(int(result.p).bit_length(), int(result.q).bit_length()) > 1024
            ):
                raise ValueError("Oversized rational result")
            if result.is_Pow and result.exp.is_Integer and abs(result.exp) > 100:
                raise ValueError("Combined exponent too large")
            if result.has(sp.Add) and _est_terms(result) > 64:
                raise ValueError("Expression would expand to too many terms")
            return result

        def _convert(node: ast.AST) -> Any:
            if isinstance(node, ast.Expression):
                return _eval_node(node.body)
            if (
                isinstance(node, ast.Constant)
                and isinstance(node.value, (int, float))
                and not isinstance(node.value, bool)
            ):
                return sp.Rational(_number_token(py_expr, node))
            if isinstance(node, ast.Name):
                nid = node.id
                if nid == "pi":
                    return sp.pi
                if nid in safe_funcs:
                    raise ValueError(f"Bare function name unsupported: {nid}")
                if re.fullmatch(r"[A-Za-z][A-Za-z0-9_]*", nid):
                    if nid not in sym_cache:
                        sym_cache[nid] = sp.Symbol(nid, real=True)
                    return sym_cache[nid]
                raise ValueError(f"Invalid symbol: {nid}")
            if isinstance(node, ast.UnaryOp):
                val = _eval_node(node.operand)
                if isinstance(node.op, ast.UAdd):
                    return val
                if isinstance(node.op, ast.USub):
                    return -val
                raise ValueError("Unsupported unary op")
            if isinstance(node, ast.BinOp):
                left = _eval_node(node.left)
                right = _eval_node(node.right)
                if isinstance(node.op, ast.Add):
                    return _fold_constant_logs(left + right, sp)
                if isinstance(node.op, ast.Sub):
                    return _fold_constant_logs(left - right, sp)
                if isinstance(node.op, ast.Mult):
                    return left * right
                if isinstance(node.op, ast.Div):
                    if right.is_zero or (right.is_number and right.is_zero is not False):
                        raise ValueError("Zero divisor")
                    return left / right
                if isinstance(node.op, ast.Pow):
                    _check_exponent_offset(right, 100, sp)
                    if right.is_number:
                        _check_physics_power(node, right)
                        if right.is_nonpositive and (
                            left.is_zero or (left.is_number and left.is_zero is not False)
                        ):
                            raise ValueError("Undefined zero power")
                        if left.is_Rational and right.is_Integer:
                            bits = max(int(left.p).bit_length(), int(left.q).bit_length())
                            if (bits - 1) * abs(int(right)) > 1024:
                                raise ValueError("Numeric power too large")
                    elif any(abs(v) > 1000 for v in right.atoms(sp.Integer)):
                        raise ValueError("Symbolic power too large")
                    return left**right
                raise ValueError("Unsupported binary op")
            if (
                isinstance(node, ast.Call)
                and isinstance(node.func, ast.Name)
                and node.func.id in safe_funcs
                and not node.keywords
            ):
                name = node.func.id
                if len(node.args) != 1 and not (name == "log" and len(node.args) == 2):
                    raise ValueError("Unsupported function arity")
                args = [_eval_node(a) for a in node.args]
                if name == "exp":
                    _check_exponent_offset(args[0], 300, sp)
                if name in {"ln", "log"} and args[0].is_number and not args[0].is_positive:
                    raise ValueError("Invalid logarithm argument")
                if name == "exp" and args[0].is_number and _exponent_out_of_range(args[0], 300):
                    raise ValueError("Exponent too large")
                if (
                    name == "log"
                    and len(args) == 2
                    and (
                        args[1] == 1
                        or args[1].is_positive is False
                        or (
                            args[1].is_number
                            and (not args[1].is_positive or (args[1] - 1).is_zero is not False)
                        )
                    )
                ):
                    raise ValueError("Invalid logarithm base")
                return safe_funcs[name](*args)
            raise ValueError(f"Unsupported AST node: {type(node).__name__}")

        result = _eval_node(tree.body)
        return result if time.monotonic() < deadline else None
    except Exception:
        return None


def _check_symbolic_physics_equiv(expected: str, answer: str) -> bool | None:
    """Compare symbolic physics expressions/equations (no +C branch, rational cross-multiply, atomic Delta_X)."""
    try:
        import sympy as sp
    except Exception:
        return None

    exp_s = str(expected or "").strip()
    ans_s = str(answer or "").strip()

    # Some imported physics equations use a double equality sign. Preserve
    # both sides and keep chained or malformed comparisons out of this path.
    exp_s = re.sub(r"(?<![=!<>])==(?!=)", "=", exp_s)
    ans_s = re.sub(r"(?<![=!<>])==(?!=)", "=", ans_s)
    # Equation mode (single '=' on both sides): E = lhs - rhs, guard zoo/oo/nan, numer(together(E)) constant ratio
    if exp_s.count("=") == 1 and ans_s.count("=") == 1:
        el_raw, er_raw = (p.strip() for p in exp_s.split("=", 1))
        al_raw, ar_raw = (p.strip() for p in ans_s.split("=", 1))
        el = _parse_phys_ast_sympy(_preprocess_phys_symbolic(el_raw))
        er = _parse_phys_ast_sympy(_preprocess_phys_symbolic(er_raw))
        al = _parse_phys_ast_sympy(_preprocess_phys_symbolic(al_raw))
        ar = _parse_phys_ast_sympy(_preprocess_phys_symbolic(ar_raw))
        if el is None or er is None or al is None or ar is None:
            return None
        try:
            E_e = el - er
            E_s = al - ar
            if E_e.has(sp.zoo, sp.oo, -sp.oo, sp.nan) or E_s.has(sp.zoo, sp.oo, -sp.oo, sp.nan):
                return False
            T_e = sp.together(E_e)
            T_s = sp.together(E_s)
            N_e, D_e = sp.fraction(T_e)
            N_s, D_s = sp.fraction(T_s)
            if _simplify_checked(D_e) == 0 or _simplify_checked(D_s) == 0:
                return False
            if _simplify_checked(N_e) == 0:
                return bool(_simplify_checked(N_s) == 0)
            if _simplify_checked(N_s) == 0:
                return False
            ratio = _simplify_checked(sp.expand(N_s) / sp.expand(N_e))
            return bool(ratio.is_number and ratio.is_real is not False and ratio != 0)
        except Exception:
            return False

    # Expression mode (strip matching single LHS like "F =" only if both are expressions or single-var assignment)
    def _strip_single_lhs(raw: str) -> str:
        t = raw.strip()
        m = re.match(r"^[A-Za-z\\][A-Za-z0-9_{}\\\u4e00-\u9fff]*\s*=\s*(.+)$", t)
        return m.group(1).strip() if m else t

    pe = _preprocess_phys_symbolic(_strip_single_lhs(exp_s))
    pa = _preprocess_phys_symbolic(_strip_single_lhs(ans_s))
    ee = _parse_phys_ast_sympy(pe)
    ea = _parse_phys_ast_sympy(pa)
    if ee is None or ea is None:
        return None
    try:
        if ee.has(sp.zoo, sp.oo, -sp.oo, sp.nan) or ea.has(sp.zoo, sp.oo, -sp.oo, sp.nan):
            return False
        return _sym_equal(ee, ea)
    except Exception:
        return None


def _pick_jphys_code(preferred: str, fallback: str) -> str:
    try:
        from deeptutor.services.practice.misconceptions import MISCONCEPTION_TAXONOMY

        if preferred in MISCONCEPTION_TAXONOMY:
            return preferred
    except Exception:
        pass
    return fallback


_J_PHYS_CHECKER_FALLBACKS: dict[str, str] = {
    "check_acoustics_wave": "jp_sound_pitch_loud_mix",
    "check_archimedes_vdisp": "jp_buoyancy_v_disp_mix",
    "check_avg_velocity": "jp_avg_speed_arith_mean",
    "check_boiling_crystal": "jp_boil_pressure_temp_mix",
    "check_buoyancy_float_sink": "jp_float_sink_density_err",
    "check_circuit_fault_tree": "jp_series_parallel_id_err",
    "check_circuit_topology": "jp_series_parallel_id_err",
    "check_closed_choice": "jp_ctrl_var_uncontrolled",
    "check_convex_lens": "jp_convex_lens_focal_err",
    "check_dynamic_circuit_rheostat": "jp_rheostat_slide_dir_err",
    "check_electromagnetism_rules": "jp_ampere_right_hand_err",
    "check_fbd_balance": "jp_gravity_dir_mass_mix",
    "check_float_sink": "jp_float_sink_density_err",
    "check_force_friction_balance": "jp_friction_dir_motion",
    "check_friction_dir": "jp_friction_dir_motion",
    "check_gravity_force": "jp_gravity_dir_mass_mix",
    "check_heat_efficiency": "jp_heat_engine_eff_err",
    "check_heater_joule_power": "jp_joule_non_pure_r_err",
    "check_household_wiring": "jp_house_circuit_safe_err",
    "check_hydrostatic_p": "jp_liquid_pressure_area",
    "check_inertia_balance": "jp_inertia_force_miscon",
    "check_instrument_reading": "jp_balance_scale_mass_err",
    "check_joule_heat": "jp_joule_non_pure_r_err",
    "check_lever_arm_perp": "jp_lever_arm_rod_len",
    "check_mass_balance": "jp_balance_scale_mass_err",
    "check_mech_eff": "jp_mech_efficiency_err",
    "check_motor_generator": "jp_motor_vs_gen_principle",
    "check_ohm_correspondence": "jp_ohm_local_mismatch",
    "check_optics_ray_lens": "jp_convex_lens_focal_err",
    "check_phase_change": "jp_phase_change_heat_dir",
    "check_plane_mirror": "jp_plane_mirror_size_err",
    "check_power_formula": "jp_power_series_parallel",
    "check_pulley_n": "jp_pulley_rope_n_count",
    "check_relative_motion": "jp_rel_motion_ref_swap",
    "check_rheostat_dir": "jp_rheostat_slide_dir_err",
    "check_series_parallel_r": "jp_parallel_r_sum_trap",
    "check_si_dimensions": "jp_speed_unit_unconverted",
    "check_simple_machine_work_eff": "jp_mech_efficiency_err",
    "check_solenoid_poles": "jp_ampere_right_hand_err",
    "check_solid_liquid_pressure": "jp_solid_pressure_area_err",
    "check_solid_pressure": "jp_solid_pressure_area_err",
    "check_sound_props": "jp_sound_pitch_loud_mix",
    "check_specific_heat": "jp_specific_heat_dt_err",
    "check_symbolic_formula": "jp_ctrl_var_uncontrolled",
    "check_thermal_calorimetry": "jp_specific_heat_dt_err",
    "check_work_two_cond": "jp_work_zero_perp_miss",
}


def _default_error_code(checker: str, subject_id: str) -> str:
    bare = checker.split(".")[-1] if "." in checker else checker
    if subject_id == "j_phys":
        c = _CHECKER_TO_PRIMARY_CODE.get(bare, "")
        if c.startswith("jp_"):
            return c
        return _J_PHYS_CHECKER_FALLBACKS.get(bare, "jp_ctrl_var_uncontrolled")
    if subject_id == "h_phys":
        if bare == "check_si_dimensions":
            return "hp_si_base_unit_mix"
        if bare == "check_instrument_reading":
            return "hp_vernier_est_read_err"
    if bare in _CHECKER_TO_PRIMARY_CODE:
        return _CHECKER_TO_PRIMARY_CODE[bare]
    return "hp_fbd_missing_force"


def _make_phys_fail(
    code: str,
    details: str,
    *,
    subject_id: str = "",
    checker: str = "",
    zh: bool = True,
    extra_details: dict[str, Any] | None = None,
) -> StemVerifyResult:
    bare = checker.split(".")[-1] if "." in checker else checker
    # Ensure j_phys NEVER receives hp_* even when checker is passed
    if subject_id == "j_phys" and not code.startswith("jp_"):
        code = _default_error_code(bare, "j_phys")
    elif subject_id == "h_phys" and code.startswith("jp_"):
        mapped = _CHECKER_TO_PRIMARY_CODE.get(bare, "hp_fbd_missing_force")
        code = mapped if mapped.startswith("hp_") else "hp_fbd_missing_force"
    res = _sv_fail(code, details=details, tier="stem_physics", zh=zh)
    if extra_details:
        merged = dict(res.details or {})
        merged.update(extra_details)
        return StemVerifyResult(
            passed=res.passed,
            tier=res.tier,
            earliest_error_step=res.earliest_error_step,
            misconception_code=res.misconception_code,
            zero_spoiler_hint=res.zero_spoiler_hint,
            bridge_zh=res.bridge_zh,
            details=merged,
        )
    return res


def _check_physics_misconception(
    checker: str,
    exp_raw: str,
    ans_raw: str,
    exp_m: dict[str, Any] | None,
    ans_m: dict[str, Any] | None,
    question: str,
    subject_id: str,
    zh: bool,
) -> StemVerifyResult | None:
    """Detect domain-specific physics misconceptions across all physics checkers."""
    bare = checker.split(".")[-1] if "." in checker else checker
    primary_code = _default_error_code(bare, subject_id)

    if exp_m is None or ans_m is None:
        return None

    try:
        ev = float(exp_m["si_value"])
        av = float(ans_m["si_value"])
    except Exception:
        return None

    # Dimension / unit mismatch checks (dimension- & checker-aware, no blanket fallback)
    if exp_m["dim"] != ans_m["dim"] or exp_m["unit_family"] != ans_m["unit_family"]:
        e_dim, a_dim = exp_m["dim"], ans_m["dim"]
        if {e_dim, a_dim} == {(1, 0, 0, 0, 0, 0, 0), (1, 1, -2, 0, 0, 0, 0)}:
            return _make_phys_fail(
                "jp_gravity_dir_mass_mix",
                "质量 (kg) 与重力/力 (N) 量纲混用。",
                subject_id=subject_id,
                checker=bare,
                zh=zh,
            )
        if e_dim == (0, 1, -1, 0, 0, 0, 0) or a_dim == (0, 1, -1, 0, 0, 0, 0):
            if abs(abs(av) - abs(ev) * 3.6) < 1e-4 or abs(abs(ev) - abs(av) * 3.6) < 1e-4:
                return _make_phys_fail(
                    "jp_speed_unit_unconverted",
                    "km/h 与 m/s 未换算（相差 3.6 倍）。",
                    subject_id=subject_id,
                    checker=bare,
                    zh=zh,
                )
        if e_dim == (1, -3, 0, 0, 0, 0, 0) or a_dim == (1, -3, 0, 0, 0, 0, 0):
            if abs(abs(av) - abs(ev) * 1000.0) < 1e-4 or abs(abs(ev) - abs(av) * 1000.0) < 1e-4:
                return _make_phys_fail(
                    "jp_density_mass_unit_mix",
                    "g/cm³ 与 kg/m³ 未换算（相差 1000 倍）。",
                    subject_id=subject_id,
                    checker=bare,
                    zh=zh,
                )
        return _make_phys_fail(
            primary_code,
            f"物理量纲或单位族不一致: 期望量纲 {exp_m['dim']} ({exp_m['unit_family']}), 实际 {ans_m['dim']} ({ans_m['unit_family']})。",
            subject_id=subject_id,
            checker=bare,
            zh=zh,
        )

    # Same numeric magnitude except sign flip (vector direction / below-zero thermometer error)
    if ev != 0 and _same_magnitude(-ev, av, 1e-6):
        sign_code = (
            primary_code
            if bare
            in {
                "check_vector_sign",
                "check_thermo_first_law",
                "check_momentum_vector",
                "check_impulse_momentum",
                "check_apparent_weight",
                "check_electric_field",
                "check_lenz_law",
                "check_ampere_force",
                "check_work_dot",
                "check_energy_dissipation",
                "check_friction_dir",
                "check_spring_energy",
                "check_force_friction_balance",
                "check_instrument_reading",
            }
            else (
                "jp_friction_dir_motion" if subject_id == "j_phys" else "hp_vector_sign_unassigned"
            )
        )
        return _make_phys_fail(
            sign_code,
            f"数值大小一致但符号相反（期望 {ev}, 实际 {av}）。",
            subject_id=subject_id,
            checker=bare,
            zh=zh,
        )

    # Scale-ratio conversion traps (dimension-aware)
    if ev != 0:
        ratio = av / ev
        e_dim = exp_m["dim"]
        if e_dim == (0, 1, -1, 0, 0, 0, 0) and (
            abs(ratio - 3.6) < 1e-4 or abs(ratio - 1 / 3.6) < 1e-4
        ):
            return _make_phys_fail(
                "jp_speed_unit_unconverted",
                "速度单位 km/h 与 m/s 换算错误（3.6 因子）。",
                subject_id=subject_id,
                checker=bare,
                zh=zh,
            )
        if e_dim == (1, -3, 0, 0, 0, 0, 0) and (
            abs(ratio - 1000.0) < 1e-3 or abs(ratio - 0.001) < 1e-7
        ):
            return _make_phys_fail(
                "jp_density_mass_unit_mix",
                "密度单位 g/cm³ 与 kg/m³ 未按 10³ 换算。",
                subject_id=subject_id,
                checker=bare,
                zh=zh,
            )
        if any(
            abs(ratio - factor) <= 1e-3 * factor or abs(ratio - 1.0 / factor) <= 1e-3 / factor
            for factor in (100.0, 1000.0, 10000.0, 1e6, 3.6e6)
        ):
            si_err = _pick_jphys_code("jp_si_area_vol_unit_err", primary_code)
            return _make_phys_fail(
                si_err,
                "国际单位制词头或面积/体积/电能换算倍率错误。",
                subject_id=subject_id,
                checker=bare,
                zh=zh,
            )

    # Specific checker numerical invariants
    if bare == "check_faraday_emf" and ev != 0:
        r = ev / av if av != 0 else 0
        if r > 1.5 and abs(r - round(r)) < 1e-3:
            return _make_phys_fail(
                "hp_faraday_turns_n_drop",
                f"法拉第电磁感应定律可能漏乘匝数 N={round(r)}。",
                subject_id=subject_id,
                checker=bare,
                zh=zh,
            )
    if (
        bare in ("check_heat_efficiency", "check_thermal_calorimetry")
        and ("效率" in question or "%" in exp_raw)
        and av > 1.0
    ):
        return _make_phys_fail(
            "jp_heat_engine_eff_err",
            "热机效率不可能大于 100%。",
            subject_id=subject_id,
            checker=bare,
            zh=zh,
        )
    if (
        bare in ("check_mech_eff", "check_simple_machine_work_eff")
        and ("效率" in question or "%" in exp_raw)
        and av > 1.0
    ):
        return _make_phys_fail(
            "jp_mech_efficiency_err",
            "机械效率不可能大于 100%。",
            subject_id=subject_id,
            checker=bare,
            zh=zh,
        )

    return _make_phys_fail(
        primary_code,
        f"物理结果不匹配（期望 {exp_raw}，实际 {ans_raw}）。",
        subject_id=subject_id,
        checker=bare,
        zh=zh,
    )


_PHASE_TRANSITION_FSM: dict[tuple[str, str], tuple[str, str]] = {
    ("solid", "liquid"): ("熔化", "吸热"),
    ("liquid", "solid"): ("凝固", "放热"),
    ("liquid", "gas"): ("汽化", "吸热"),
    ("gas", "liquid"): ("液化", "放热"),
    ("solid", "gas"): ("升华", "吸热"),
    ("gas", "solid"): ("凝华", "放热"),
}


def _u_to_mev(val_u: float | Fraction) -> float:
    """Convert atomic mass unit u to energy in MeV (1 u ≈ 931.5 MeV)."""
    return float(val_u) * 931.5


def _extract_decimal_places(raw: str) -> int | None:
    """Count decimal digits on the primary numeric reading before any unit."""
    s = _strip_latex_phys(raw)
    m_assign = re.match(r"^[A-Za-zΔ\u4e00-\u9fff][A-Za-z0-9_\s\u4e00-\u9fff]*\s*=\s*(.+)$", s)
    if m_assign:
        s = m_assign.group(1).strip()
    m_num = re.match(r"^[+-]?(\d+)(?:\.(\d+))?", s)
    if not m_num:
        return None
    return len(m_num.group(2)) if m_num.group(2) is not None else 0


def _parse_phys_tuple(raw: str) -> list[str] | None:
    """Split a tuple/list physics answer like '(2g, 0)' or '减小, 不变, 减小, 不变'."""
    t = str(raw or "").strip().replace("$", "").strip()
    if not t:
        return None
    if len(t) >= 2 and ((t[0] == "(" and t[-1] == ")") or (t[0] == "[" and t[-1] == "]")):
        depth = 0
        wraps_all = True
        for i, ch in enumerate(t):
            if ch in "([":
                depth += 1
            elif ch in ")]":
                depth -= 1
                if depth == 0 and i != len(t) - 1:
                    wraps_all = False
                    break
        if wraps_all and depth == 0:
            t = t[1:-1].strip()
    t = re.sub(
        r"\\(?:text|mathrm)\s*\{\s*(?:或者|以及|或|和|与|及|且|or|and)\s*\}"
        r"|(?<![A-Za-z])(?:or|and)(?![A-Za-z])"
        r"|或者|以及|(?<![饱柔])和|(?<![参给赋])与",
        ",",
        t,
        flags=re.IGNORECASE,
    )
    parts: list[str] = []
    cur: list[str] = []
    depth = 0
    for ch in t:
        if ch in "([{":
            depth += 1
            cur.append(ch)
        elif ch in ")]}":
            depth = max(0, depth - 1)
            cur.append(ch)
        elif ch in (",", "，", ";", "；", "、", "或", "且", "&") and depth == 0:
            parts.append("".join(cur).strip())
            cur = []
        else:
            cur.append(ch)
    if cur:
        parts.append("".join(cur).strip())
    parts = [p for p in parts if p]
    if not 2 <= len(parts) <= 32:
        return None
    return parts


def _strip_var_assign(raw: str) -> str:
    t = str(raw or "").strip()
    m = re.match(r"^[A-Za-zΔ\\][A-Za-z0-9_{}\\\u4e00-\u9fff']*\s*=\s*(.+)$", t)
    return m.group(1).strip() if m else t


def _components_equiv(exp_c: str, ans_c: str) -> bool:
    ec = _strip_var_assign(exp_c)
    ac = _strip_var_assign(ans_c)
    em = parse_quantity_with_unit_meta(ec)
    am = parse_quantity_with_unit_meta(ac)
    if em is not None and am is not None:
        if em["dim"] != am["dim"] or em["unit_family"] != am["unit_family"]:
            return False
        if _si_values_match(em, am, 1e-3):
            return True
        if em["has_unit"] or am["has_unit"]:
            return False
    sym = _check_symbolic_physics_equiv(ec, ac)
    if sym is True:
        return True
    return _safe_text_match(ec, ac)


def _verify_phys_tuple_pair(
    exp_raw: str, ans_raw: str, checker: str, subject_id: str, zh: bool
) -> StemVerifyResult | None:
    et = _parse_phys_tuple(exp_raw)
    at = _parse_phys_tuple(ans_raw)
    if et is None or at is None or len(et) != len(at):
        return None
    if all(_components_equiv(e_i, a_i) for e_i, a_i in zip(et, at)):
        return _sv_ok("stem_physics", "物理多分量元组完全匹配。", exp_raw, ans_raw)
    return None


def _parse_phys_alt_set(raw: str) -> list[str]:
    """Split alternative multi-solution expressions separated by natural connectors."""
    t = str(raw or "").strip().replace("$", "").strip()
    t = re.sub(
        r"\\(?:text|mathrm)\s*\{\s*(?:或者|以及|或|和|与|及|且|or|and)\s*\}|(?<![A-Za-z])(?:or|and)(?![A-Za-z])|或者|以及",
        "或",
        t,
        flags=re.IGNORECASE,
    )
    parts: list[str] = []
    cur: list[str] = []
    depth = 0
    for ch in t:
        if ch in "([{":
            depth += 1
            cur.append(ch)
        elif ch in ")]}":
            depth = max(0, depth - 1)
            cur.append(ch)
        elif depth == 0 and ch in ("或", "和", "与", "及", "且", "、", "&", ";", "；", ",", "，"):
            seg = "".join(cur).strip()
            if seg:
                parts.append(seg)
            cur = []
        else:
            cur.append(ch)
    tail = "".join(cur).strip()
    if tail:
        parts.append(tail)
    return [_strip_var_assign(p) for p in parts] if parts else [_strip_var_assign(t)]


def _eval_wave_branch_values(
    branch_raw: str, n_vals: tuple[int, ...] = (0, 1, 2, 3)
) -> list[float] | None:
    """Evaluate a parameterized wave speed/period expression across integer n (or k) values."""
    s = _strip_latex_phys(branch_raw)
    unit_scale = 1.0
    m_unit = re.search(r"\s+(m/s|m/s\^2|Hz|kHz|MHz|mHz|s|ms|m|cm|mm)\s*$", s)
    if m_unit:
        u_tok = m_unit.group(1)
        s = s[: m_unit.start()].strip()
        if u_tok in _UNIT_TABLE:
            unit_scale = float(_UNIT_TABLE[u_tok][0])
    else:
        m_compact = re.match(r"^(.+?)(m/s|Hz|s|m|cm)$", s)
        if m_compact and not re.search(r"[a-zA-Z]$", m_compact.group(1)):
            u_tok = m_compact.group(2)
            s = m_compact.group(1).strip()
            if u_tok in _UNIT_TABLE:
                unit_scale = float(_UNIT_TABLE[u_tok][0])

    expr_py = _preprocess_phys_symbolic(s)
    sym_expr = _parse_phys_ast_sympy(expr_py)
    if sym_expr is None:
        val = _safe_eval_numeric(s)
        if val is not None:
            return [round(float(val) * unit_scale, 8)]
        return None
    try:
        free_syms = sorted(sym_expr.free_symbols, key=lambda sy: sy.name)
        if not free_syms:
            return [round(float(sym_expr.evalf()) * unit_scale, 8)]
        if len(free_syms) == 1 and free_syms[0].name in {"n", "k"}:
            var = free_syms[0]
            out: list[float] = []
            for nv in n_vals:
                v = sym_expr.subs(var, nv).evalf()
                fv = float(v)
                if math.isfinite(fv):
                    out.append(round(fv * unit_scale, 8))
            return out if out else None
    except Exception:
        return None
    return None


def _compute_conveyor_plank_kinematics(
    *,
    m: float,
    M: float,
    mu1: float,
    mu2: float,
    v0: float,
    v_belt: float,
    L: float = 1e9,
    theta_deg: float = 0.0,
    g: float = 10.0,
) -> dict[str, float]:
    """Pure-Python piecewise kinematic & energy integrator for horizontal/inclined conveyor & plank."""
    rad = math.radians(theta_deg)
    sin_t = math.sin(rad)
    cos_t = math.cos(rad)
    if v_belt >= v0:
        a = mu1 * g * cos_t - g * sin_t
    else:
        a = -mu1 * g * cos_t - g * sin_t
    dv = v_belt - v0
    if abs(a) < 1e-12:
        t_eq = 0.0
    elif (dv > 0 and a > 0) or (dv < 0 and a < 0):
        t_eq = dv / a
    else:
        t_eq = float("inf")

    if math.isfinite(t_eq):
        x_eq = v0 * t_eq + 0.5 * a * t_eq * t_eq
        if abs(x_eq) <= L:
            x_belt = v_belt * t_eq
            scratch = abs(x_belt - x_eq)
            heat = mu1 * m * g * cos_t * scratch
        else:
            disc = max(0.0, v0 * v0 + 2.0 * a * L)
            t_eq = (math.sqrt(disc) - v0) / a if abs(a) > 1e-12 else L / max(abs(v0), 1e-12)
            x_eq = L
            x_belt = v_belt * t_eq
            scratch = abs(x_belt - x_eq)
            heat = mu1 * m * g * cos_t * scratch
    else:
        t_eq = L / max(abs(v0), 1e-12)
        x_eq = L
        x_belt = v_belt * t_eq
        scratch = abs(x_belt - x_eq)
        heat = mu1 * m * g * cos_t * scratch

    a_crit = mu1 * g * cos_t
    critical_f = (M + m) * (a_crit + mu2 * g * cos_t)
    return {
        "t_eq": t_eq,
        "x_block": x_eq,
        "x_belt": x_belt,
        "scratch_ds": scratch,
        "heat_Q": heat,
        "critical_F": critical_f,
    }


def _extract_temps_c_from_text(
    question: str, problem_context: dict[str, Any] | None
) -> list[float]:
    temps: list[float] = []
    if problem_context:
        for k in ("t1", "t2", "t_1", "t_2"):
            v = problem_context.get(k)
            if isinstance(v, (int, float)):
                temps.append(float(v))
        if isinstance(problem_context.get("temps_c"), (list, tuple)):
            for v in problem_context["temps_c"]:
                if isinstance(v, (int, float)):
                    temps.append(float(v))
    if not temps and question:
        q_norm = _strip_latex_phys(question)
        for m in re.finditer(r"([+-]?\d+(?:\.\d+)?)\s*(?:°C|℃)", q_norm):
            try:
                temps.append(float(m.group(1)))
            except ValueError:
                pass
    return temps


def _is_hs_instrument_ctx(question: str, subject_id: str) -> bool:
    if subject_id == "h_phys":
        return True
    if subject_id == "j_phys":
        return False
    return any(
        kw in question for kw in ("游标卡尺", "螺旋测微", "千分尺", "欧姆挡", "欧姆表", "多用电表")
    )


def _handle_instrument_reading(
    exp_raw: str,
    ans_raw: str,
    exp_m: dict[str, Any] | None,
    ans_m: dict[str, Any] | None,
    question: str,
    subject_id: str,
    zh: bool,
    *,
    raw_checker: str = "",
    problem_context: dict[str, Any] | None = None,
) -> StemVerifyResult | None:
    if _is_hs_instrument_ctx(question, subject_id):
        if exp_m is not None and ans_m is not None and exp_m["dim"] == ans_m["dim"]:
            ev, av = float(exp_m["si_value"]), float(ans_m["si_value"])
            if "游标卡尺" in question and exp_m["dim"] == (0, 1, 0, 0, 0, 0, 0):
                if _same_magnitude(ev, av, 1e-9):
                    exp_dec = _extract_decimal_places(exp_raw)
                    ans_dec = _extract_decimal_places(ans_raw)
                    if (
                        exp_m["unit"] == ans_m["unit"]
                        and exp_dec is not None
                        and ans_dec is not None
                        and ans_dec != exp_dec
                    ):
                        msg = (
                            "游标卡尺读数不需要估读（多写或少写小数位会导致分度精度不符）。"
                            if ans_dec > exp_dec
                            else "游标卡尺读数未保留到该分度值末位小数（包括末位 0）。"
                        )
                        return _make_phys_fail(
                            "hp_vernier_est_read_err",
                            msg,
                            subject_id=subject_id,
                            checker="check_instrument_reading",
                            zh=zh,
                        )
                    return _sv_ok(
                        "stem_physics",
                        f"游标卡尺读数及有效小数位精确匹配（{exp_m['unit'] or '无量纲'}）。",
                        exp_raw,
                        ans_raw,
                    )
                return _make_phys_fail(
                    "hp_vernier_est_read_err",
                    "游标卡尺主尺零刻线或对齐格数读数有误。",
                    subject_id=subject_id,
                    checker="check_instrument_reading",
                    zh=zh,
                )

            if ("螺旋测微" in question or "千分尺" in question) and exp_m["dim"] == (
                0,
                1,
                0,
                0,
                0,
                0,
                0,
            ):
                ev_mm, av_mm = ev * 1000.0, av * 1000.0
                if abs(abs(av_mm - ev_mm) - 0.5) <= 0.005:
                    return _make_phys_fail(
                        "hp_micrometer_half_mm_miss",
                        "螺旋测微器主尺半毫米 (0.5 mm) 刻线漏读或多读。",
                        subject_id=subject_id,
                        checker="check_instrument_reading",
                        zh=zh,
                    )
                if abs(av_mm - ev_mm) <= 0.0025:
                    ans_dec = _extract_decimal_places(ans_raw)
                    if ans_m["unit"] == "mm" and ans_dec is not None and ans_dec != 3:
                        return _make_phys_fail(
                            "hp_micrometer_half_mm_miss",
                            "螺旋测微器以 mm 为单位时必须估读到千分位（小数点后 3 位）。",
                            subject_id=subject_id,
                            checker="check_instrument_reading",
                            zh=zh,
                        )
                    return _sv_ok(
                        "stem_physics",
                        "螺旋测微器读数在 ±0.002 mm 误差允许范围内。",
                        exp_raw,
                        ans_raw,
                    )
                return _make_phys_fail(
                    "hp_micrometer_half_mm_miss",
                    "螺旋测微器读数超出 ±0.002 mm 允许范围。",
                    subject_id=subject_id,
                    checker="check_instrument_reading",
                    zh=zh,
                )

            if ("欧姆" in question or "多用电表" in question or "倍率" in question) and ev != 0:
                if _same_magnitude(ev, av, 1e-3):
                    return _sv_ok("stem_physics", "欧姆表读数及倍率换算正确。", exp_raw, ans_raw)
                ratio = av / ev
                if any(
                    abs(ratio - f) <= 1e-3 * f or abs(ratio - 1.0 / f) <= 1e-3 / f
                    for f in (10.0, 100.0, 1000.0)
                ):
                    return _make_phys_fail(
                        "hp_ohmmeter_zero_recal_miss",
                        "多用电表欧姆挡漏乘倍率或换挡未重新欧姆调零。",
                        subject_id=subject_id,
                        checker="check_instrument_reading",
                        zh=zh,
                    )
                return _make_phys_fail(
                    "hp_ohmmeter_zero_recal_miss",
                    "多用电表欧姆挡读数有误。",
                    subject_id=subject_id,
                    checker="check_instrument_reading",
                    zh=zh,
                )

    if exp_m is not None and ans_m is not None and exp_m["dim"] == ans_m["dim"]:
        ev, av = float(exp_m["si_value"]), float(ans_m["si_value"])
        # 5x ammeter/voltmeter range misread (e.g. 0.4 A vs 2.0 A, 1.2 V vs 6.0 V)
        if ev != 0 and (
            abs(av - 5.0 * ev) <= 1e-6 * max(1.0, abs(ev))
            or abs(ev - 5.0 * av) <= 1e-6 * max(1.0, abs(av))
        ):
            return _make_phys_fail(
                _pick_jphys_code("jp_meter_range_5x_read_err", "jp_balance_scale_mass_err"),
                "电表读数错看大量程或小量程（相差 5 倍）。",
                subject_id=subject_id,
                checker="check_instrument_reading",
                zh=zh,
            )
        # Negative thermometer inverted read (-4°C vs 4°C)
        if (
            exp_m["dim"] == (0, 0, 0, 0, 1, 0, 0)
            and ev != 0
            and abs(float(exp_m["raw_num"]) + float(ans_m["raw_num"])) < 1e-6
        ):
            return _make_phys_fail(
                _pick_jphys_code("jp_thermo_below_zero_read", "jp_phase_change_heat_dir"),
                "零下温度计刻度倒读或漏写负号。",
                subject_id=subject_id,
                checker="check_instrument_reading",
                zh=zh,
            )
        # Missing ruler estimation digit when value is exact match e.g. "2.40 cm" vs "2.4 cm"
        if (
            _same_magnitude(ev, av, 1e-9)
            and exp_m["dim"] == (0, 1, 0, 0, 0, 0, 0)
            and ("刻度尺" in question or "估读" in question)
        ):
            em = re.search(r"\.(\d+)", exp_raw)
            am = re.search(r"\.(\d+)", ans_raw)
            if em and (not am or len(am.group(1)) < len(em.group(1))):
                return _make_phys_fail(
                    _pick_jphys_code("jp_reading_parallax_div_err", "jp_balance_scale_mass_err"),
                    "刻度尺读数必须估读到分度值的下一位。",
                    subject_id=subject_id,
                    checker="check_instrument_reading",
                    zh=zh,
                )
    return _check_physics_misconception(
        "check_instrument_reading", exp_raw, ans_raw, exp_m, ans_m, question, subject_id, zh
    )


def _handle_acoustics_wave(
    exp_raw: str,
    ans_raw: str,
    exp_m: dict[str, Any] | None,
    ans_m: dict[str, Any] | None,
    question: str,
    subject_id: str,
    zh: bool,
) -> StemVerifyResult | None:
    if exp_m is not None and ans_m is not None and exp_m["dim"] == ans_m["dim"]:
        ev, av = float(exp_m["si_value"]), float(ans_m["si_value"])
        if (
            ev != 0
            and ("回声" in question or "鸣笛" in question or "声呐" in question)
            and abs(av - 2.0 * ev) <= 1e-4 * max(1.0, abs(ev))
        ):
            return _make_phys_fail(
                _pick_jphys_code("jp_echo_roundtrip_half_miss", "jp_sound_pitch_loud_mix"),
                "回声测距走了往返两倍路程，结果忘记除以 2。",
                subject_id=subject_id,
                checker="check_acoustics_wave",
                zh=zh,
            )
    return _check_physics_misconception(
        "check_acoustics_wave", exp_raw, ans_raw, exp_m, ans_m, question, subject_id, zh
    )


def _handle_optics_ray_lens(
    exp_raw: str,
    ans_raw: str,
    exp_m: dict[str, Any] | None,
    ans_m: dict[str, Any] | None,
    question: str,
    subject_id: str,
    zh: bool,
) -> StemVerifyResult | None:
    if exp_m is not None and ans_m is not None and exp_m["unit_family"] == "deg":
        ev, av = float(exp_m["raw_num"]), float(ans_m["raw_num"])
        if abs(ev + av - 90.0) <= 1e-6 and ev != av:
            return _make_phys_fail(
                _pick_jphys_code("jp_light_angle_surface_err", "jp_convex_lens_focal_err"),
                "错把光线与镜面夹角当作入射角/反射角（应为 90°-α）。",
                subject_id=subject_id,
                checker="check_optics_ray_lens",
                zh=zh,
            )
    return _check_physics_misconception(
        "check_optics_ray_lens", exp_raw, ans_raw, exp_m, ans_m, question, subject_id, zh
    )


def _handle_force_friction_balance(
    exp_raw: str,
    ans_raw: str,
    exp_m: dict[str, Any] | None,
    ans_m: dict[str, Any] | None,
    question: str,
    subject_id: str,
    zh: bool,
) -> StemVerifyResult | None:
    if exp_m is not None and ans_m is not None:
        ev, av = float(exp_m["si_value"]), float(ans_m["si_value"])
        if (
            exp_m["dim"] == (1, 1, -2, 0, 0, 0, 0)
            and ans_m["dim"] == (1, 1, -2, 0, 0, 0, 0)
            and ev != 0
        ):
            if abs(av * 10.0 - ev) <= 1e-4 * abs(ev) or abs(ev * 10.0 - av) <= 1e-4 * abs(av):
                return _make_phys_fail(
                    "jp_gravity_dir_mass_mix",
                    "重力与质量未按 G=mg 换算（相差 g 倍）。",
                    subject_id=subject_id,
                    checker="check_force_friction_balance",
                    zh=zh,
                )
    return _check_physics_misconception(
        "check_force_friction_balance", exp_raw, ans_raw, exp_m, ans_m, question, subject_id, zh
    )


def _handle_thermal_calorimetry(
    exp_raw: str,
    ans_raw: str,
    exp_m: dict[str, Any] | None,
    ans_m: dict[str, Any] | None,
    question: str,
    subject_id: str,
    zh: bool,
) -> StemVerifyResult | None:
    if exp_m is not None and ans_m is not None:
        ev, av = float(exp_m["si_value"]), float(ans_m["si_value"])
        if (
            ("冲程" in question or "飞轮" in question)
            and ev != 0
            and (abs(av - 2.0 * ev) <= 1e-6 or abs(av - 4.0 * ev) <= 1e-6)
        ):
            return _make_phys_fail(
                _pick_jphys_code("jp_engine_stroke_valves_mix", "jp_heat_engine_eff_err"),
                "四冲程内燃机每完成 1 个工作循环，飞轮转 2 圈并做功 1 次。",
                subject_id=subject_id,
                checker="check_thermal_calorimetry",
                zh=zh,
            )
        if (
            exp_m["dim"] == (0, 0, 0, 0, 1, 0, 0)
            and "水" in question
            and float(ans_m["raw_num"]) > 100.0
            and float(exp_m["raw_num"]) == 100.0
        ):
            return _make_phys_fail(
                "jp_specific_heat_dt_err",
                "1 标准大气压下水沸腾最高只能升高到 100℃，忘记沸点截断。",
                subject_id=subject_id,
                checker="check_thermal_calorimetry",
                zh=zh,
            )
    return _check_physics_misconception(
        "check_thermal_calorimetry", exp_raw, ans_raw, exp_m, ans_m, question, subject_id, zh
    )


def _handle_solid_liquid_pressure(
    exp_raw: str,
    ans_raw: str,
    exp_m: dict[str, Any] | None,
    ans_m: dict[str, Any] | None,
    question: str,
    subject_id: str,
    zh: bool,
) -> StemVerifyResult | None:
    return _check_physics_misconception(
        "check_solid_liquid_pressure", exp_raw, ans_raw, exp_m, ans_m, question, subject_id, zh
    )


def _handle_buoyancy_float_sink(
    exp_raw: str,
    ans_raw: str,
    exp_m: dict[str, Any] | None,
    ans_m: dict[str, Any] | None,
    question: str,
    subject_id: str,
    zh: bool,
) -> StemVerifyResult | None:
    return _check_physics_misconception(
        "check_buoyancy_float_sink", exp_raw, ans_raw, exp_m, ans_m, question, subject_id, zh
    )


def _handle_simple_machine_work_eff(
    exp_raw: str,
    ans_raw: str,
    exp_m: dict[str, Any] | None,
    ans_m: dict[str, Any] | None,
    question: str,
    subject_id: str,
    zh: bool,
) -> StemVerifyResult | None:
    if exp_m is not None and ans_m is not None:
        ev, av = float(exp_m["si_value"]), float(ans_m["si_value"])
        if ev == 0.0 and av != 0.0:
            return _make_phys_fail(
                "jp_work_zero_perp_miss",
                "力与物体移动距离垂直或未移动时做功为 0 J。",
                subject_id=subject_id,
                checker="check_simple_machine_work_eff",
                zh=zh,
            )
    return _check_physics_misconception(
        "check_simple_machine_work_eff", exp_raw, ans_raw, exp_m, ans_m, question, subject_id, zh
    )


def _handle_dynamic_circuit_rheostat(
    exp_raw: str,
    ans_raw: str,
    exp_m: dict[str, Any] | None,
    ans_m: dict[str, Any] | None,
    question: str,
    subject_id: str,
    zh: bool,
) -> StemVerifyResult | None:
    return _check_physics_misconception(
        "check_dynamic_circuit_rheostat", exp_raw, ans_raw, exp_m, ans_m, question, subject_id, zh
    )


def _handle_circuit_fault_tree(
    exp_raw: str,
    ans_raw: str,
    exp_m: dict[str, Any] | None,
    ans_m: dict[str, Any] | None,
    question: str,
    subject_id: str,
    zh: bool,
) -> StemVerifyResult | None:
    return _check_physics_misconception(
        "check_circuit_fault_tree", exp_raw, ans_raw, exp_m, ans_m, question, subject_id, zh
    )


def _handle_heater_joule_power(
    exp_raw: str,
    ans_raw: str,
    exp_m: dict[str, Any] | None,
    ans_m: dict[str, Any] | None,
    question: str,
    subject_id: str,
    zh: bool,
) -> StemVerifyResult | None:
    return _check_physics_misconception(
        "check_heater_joule_power", exp_raw, ans_raw, exp_m, ans_m, question, subject_id, zh
    )


def _handle_electromagnetism_rules(
    exp_raw: str,
    ans_raw: str,
    exp_m: dict[str, Any] | None,
    ans_m: dict[str, Any] | None,
    question: str,
    subject_id: str,
    zh: bool,
) -> StemVerifyResult | None:
    return _check_physics_misconception(
        "check_electromagnetism_rules", exp_raw, ans_raw, exp_m, ans_m, question, subject_id, zh
    )


def _has_sin_cos_swap(exp_raw: str, ans_raw: str) -> bool:
    e_s = _preprocess_phys_symbolic(exp_raw)
    a_s = _preprocess_phys_symbolic(ans_raw)
    if "sin" not in e_s and "cos" not in e_s:
        return False
    swapped = re.sub(r"\bsin\b", "__SIN_TMP__", e_s)
    swapped = re.sub(r"\bcos\b", "sin", swapped)
    swapped = swapped.replace("__SIN_TMP__", "cos")
    return _check_symbolic_physics_equiv(swapped, a_s) is True


def _handle_vector_sign(
    exp_raw: str,
    ans_raw: str,
    exp_m: dict[str, Any] | None,
    ans_m: dict[str, Any] | None,
    question: str,
    subject_id: str,
    zh: bool,
    *,
    raw_checker: str = "",
    problem_context: dict[str, Any] | None = None,
) -> StemVerifyResult | None:
    if exp_m is not None and ans_m is not None and exp_m["dim"] == ans_m["dim"]:
        ev, av = float(exp_m["si_value"]), float(ans_m["si_value"])
        if ev != 0 and _same_magnitude(-ev, av, 1e-6):
            return _make_phys_fail(
                "hp_vector_sign_unassigned",
                "矢量正方向设定遗漏或符号相反（大小相同但方向相反）。",
                subject_id=subject_id,
                checker=raw_checker or "check_vector_sign",
                zh=zh,
            )
    if _check_symbolic_physics_equiv(exp_raw, f"-({ans_raw})") is True:
        return _make_phys_fail(
            "hp_vector_sign_unassigned",
            "矢量符号取反，未遵守既定正方向。",
            subject_id=subject_id,
            checker=raw_checker or "check_vector_sign",
            zh=zh,
        )
    return _check_physics_misconception(
        raw_checker or "check_vector_sign", exp_raw, ans_raw, exp_m, ans_m, question, subject_id, zh
    )


def _handle_brake_stop_time(
    exp_raw: str,
    ans_raw: str,
    exp_m: dict[str, Any] | None,
    ans_m: dict[str, Any] | None,
    question: str,
    subject_id: str,
    zh: bool,
    *,
    raw_checker: str = "",
    problem_context: dict[str, Any] | None = None,
) -> StemVerifyResult | None:
    if exp_m is not None and ans_m is not None and exp_m["dim"] == ans_m["dim"]:
        ev, av = float(exp_m["si_value"]), float(ans_m["si_value"])
        if not _same_magnitude(ev, av, 1e-3):
            return _make_phys_fail(
                "hp_brake_stop_overshoot",
                "汽车刹车停止后不再倒退，须先判停下时刻 t0 = v0/|a|。",
                subject_id=subject_id,
                checker=raw_checker or "check_brake_stop_time",
                zh=zh,
            )
    return _check_physics_misconception(
        raw_checker or "check_brake_stop_time",
        exp_raw,
        ans_raw,
        exp_m,
        ans_m,
        question,
        subject_id,
        zh,
    )


def _handle_fbd_balance(
    exp_raw: str,
    ans_raw: str,
    exp_m: dict[str, Any] | None,
    ans_m: dict[str, Any] | None,
    question: str,
    subject_id: str,
    zh: bool,
    *,
    raw_checker: str = "",
    problem_context: dict[str, Any] | None = None,
) -> StemVerifyResult | None:
    if subject_id == "j_phys":
        return _check_physics_misconception(
            "check_fbd_balance", exp_raw, ans_raw, exp_m, ans_m, question, subject_id, zh
        )
    if "作用力" in question or "反作用力" in question or "平衡力" in question:
        return _make_phys_fail(
            "hp_newton_action_pair",
            "混淆了作用力与反作用力（异体）和平衡力（同体）。",
            subject_id=subject_id,
            checker=raw_checker or "check_fbd_balance",
            zh=zh,
        )
    if "合力" in question or "平行四边形" in question:
        return _make_phys_fail(
            "hp_force_parallelogram_err",
            "合力须按平行四边形定则矢量合成，不可直接标量相加减。",
            subject_id=subject_id,
            checker=raw_checker or "check_fbd_balance",
            zh=zh,
        )
    return _check_physics_misconception(
        raw_checker or "check_fbd_balance", exp_raw, ans_raw, exp_m, ans_m, question, subject_id, zh
    )


def _handle_friction_regime(
    exp_raw: str,
    ans_raw: str,
    exp_m: dict[str, Any] | None,
    ans_m: dict[str, Any] | None,
    question: str,
    subject_id: str,
    zh: bool,
    *,
    raw_checker: str = "",
    problem_context: dict[str, Any] | None = None,
) -> StemVerifyResult | None:
    for d1, d2 in (("向前", "向后"), ("向右", "向左"), ("向上", "向下")):
        if (d1 in exp_raw and d2 in ans_raw) or (d2 in exp_raw and d1 in ans_raw):
            return _make_phys_fail(
                "hp_fric_dir_vs_motion_dir",
                "摩擦力方向阻碍相对运动趋势，未必与物体对地运动方向相反。",
                subject_id=subject_id,
                checker=raw_checker or "check_friction_regime",
                zh=zh,
            )
    if exp_m is not None and ans_m is not None and exp_m["dim"] == ans_m["dim"]:
        ev, av = float(exp_m["si_value"]), float(ans_m["si_value"])
        if ev != 0 and _same_magnitude(-ev, av, 1e-6):
            return _make_phys_fail(
                "hp_fric_dir_vs_motion_dir",
                "摩擦力方向判断反向。",
                subject_id=subject_id,
                checker=raw_checker or "check_friction_regime",
                zh=zh,
            )
        if not _same_magnitude(ev, av, 1e-3):
            return _make_phys_fail(
                "hp_static_vs_kinetic_fric",
                "未先判断静/滑动摩擦状态，错把 μN 直接代入静摩擦情形。",
                subject_id=subject_id,
                checker=raw_checker or "check_friction_regime",
                zh=zh,
            )
    return _check_physics_misconception(
        raw_checker or "check_friction_regime",
        exp_raw,
        ans_raw,
        exp_m,
        ans_m,
        question,
        subject_id,
        zh,
    )


def _handle_incline_decomp(
    exp_raw: str,
    ans_raw: str,
    exp_m: dict[str, Any] | None,
    ans_m: dict[str, Any] | None,
    question: str,
    subject_id: str,
    zh: bool,
    *,
    raw_checker: str = "",
    problem_context: dict[str, Any] | None = None,
) -> StemVerifyResult | None:
    if _has_sin_cos_swap(exp_raw, ans_raw):
        return _make_phys_fail(
            "hp_incline_sin_cos_swap",
            "斜面重力正交分解将 sinθ 与 cosθ 写反。",
            subject_id=subject_id,
            checker=raw_checker or "check_incline_decomp",
            zh=zh,
        )
    if exp_m is not None and ans_m is not None and exp_m["dim"] == ans_m["dim"]:
        ev, av = float(exp_m["si_value"]), float(ans_m["si_value"])
        if ev != 0 and av != 0:
            ratio = av / ev
            for r_swap in (
                math.tan(math.radians(30)),
                math.tan(math.radians(37)),
                math.tan(math.radians(53)),
                math.tan(math.radians(60)),
                0.75,
                4.0 / 3.0,
            ):
                if abs(ratio - r_swap) <= 2e-2 or abs(1.0 / ratio - r_swap) <= 2e-2:
                    return _make_phys_fail(
                        "hp_incline_sin_cos_swap",
                        "斜面分力三角函数 sinθ 与 cosθ 互换导致比值偏移。",
                        subject_id=subject_id,
                        checker=raw_checker or "check_incline_decomp",
                        zh=zh,
                    )
    return _check_physics_misconception(
        raw_checker or "check_incline_decomp",
        exp_raw,
        ans_raw,
        exp_m,
        ans_m,
        question,
        subject_id,
        zh,
    )


def _handle_centripetal_net(
    exp_raw: str,
    ans_raw: str,
    exp_m: dict[str, Any] | None,
    ans_m: dict[str, Any] | None,
    question: str,
    subject_id: str,
    zh: bool,
    *,
    raw_checker: str = "",
    problem_context: dict[str, Any] | None = None,
) -> StemVerifyResult | None:
    if "向心力" in ans_raw and "向心力" not in exp_raw:
        return _make_phys_fail(
            "hp_centripetal_extra_force",
            "受力分析多画了“向心力”（向心力是效果合力，不是独立施力物体施加的力）。",
            subject_id=subject_id,
            checker=raw_checker or "check_centripetal_net",
            zh=zh,
        )
    if "转弯" in question or "圆盘" in question or "外侧" in ans_raw or "内侧" in ans_raw:
        for d1, d2 in (("内侧", "外侧"), ("指向圆心", "背离圆心")):
            if (d1 in exp_raw and d2 in ans_raw) or (d2 in exp_raw and d1 in ans_raw):
                return _make_phys_fail(
                    "hp_centripetal_turn_fric_dir",
                    "倾斜转弯或转盘侧向静摩擦方向判断倒置。",
                    subject_id=subject_id,
                    checker=raw_checker or "check_centripetal_net",
                    zh=zh,
                )
    return _check_physics_misconception(
        raw_checker or "check_centripetal_net",
        exp_raw,
        ans_raw,
        exp_m,
        ans_m,
        question,
        subject_id,
        zh,
    )


def _handle_work_dot(
    exp_raw: str,
    ans_raw: str,
    exp_m: dict[str, Any] | None,
    ans_m: dict[str, Any] | None,
    question: str,
    subject_id: str,
    zh: bool,
    *,
    raw_checker: str = "",
    problem_context: dict[str, Any] | None = None,
) -> StemVerifyResult | None:
    e_sym = _preprocess_phys_symbolic(exp_raw)
    a_sym = _preprocess_phys_symbolic(ans_raw)
    if "cos" in e_sym and "cos" not in a_sym:
        e_no_cos = re.sub(r"\*?\s*cos\([^)]+\)", "", e_sym)
        if (
            _check_symbolic_physics_equiv(e_no_cos, a_sym) is True
            or _check_symbolic_physics_equiv(e_sym.replace("cos", "sin"), a_sym) is True
        ):
            return _make_phys_fail(
                "hp_work_angle_cos_omitted",
                "恒力做功公式 W = F*s*cosθ 漏乘 cosθ 或夹角判错。",
                subject_id=subject_id,
                checker=raw_checker or "check_work_dot",
                zh=zh,
            )
    if exp_m is not None and ans_m is not None and exp_m["dim"] == ans_m["dim"]:
        ev, av = float(exp_m["si_value"]), float(ans_m["si_value"])
        if av != 0 and abs(ev) < abs(av):
            cos_ratio = abs(ev / av)
            if any(
                abs(cos_ratio - math.cos(math.radians(deg))) <= 2e-2 for deg in (30, 37, 45, 53, 60)
            ):
                return _make_phys_fail(
                    "hp_work_angle_cos_omitted",
                    "恒力做功计算时直接套用 W = Fs 而漏乘 cosθ。",
                    subject_id=subject_id,
                    checker=raw_checker or "check_work_dot",
                    zh=zh,
                )
    return _check_physics_misconception(
        raw_checker or "check_work_dot", exp_raw, ans_raw, exp_m, ans_m, question, subject_id, zh
    )


def _handle_energy_dissipation(
    exp_raw: str,
    ans_raw: str,
    exp_m: dict[str, Any] | None,
    ans_m: dict[str, Any] | None,
    question: str,
    subject_id: str,
    zh: bool,
    *,
    raw_checker: str = "",
    problem_context: dict[str, Any] | None = None,
) -> StemVerifyResult | None:
    rc = raw_checker or "check_energy_dissipation"
    if rc == "check_vehicle_startup" or "机车" in question or "恒定功率" in question:
        return _make_phys_fail(
            "hp_startup_const_p_vs_a",
            "机车恒功率启动为变加速运动，不可套用匀加速位移公式，须列动能定理 Pt - fs = ΔEk。",
            subject_id=subject_id,
            checker=rc,
            zh=zh,
        )
    if rc == "check_spring_energy" or ("弹簧" in question and "弹力做功" in question):
        if exp_m is not None and ans_m is not None and exp_m["dim"] == ans_m["dim"]:
            ev, av = float(exp_m["si_value"]), float(ans_m["si_value"])
            if ev != 0 and _same_magnitude(-ev, av, 1e-6):
                return _make_phys_fail(
                    "hp_elastic_pe_work_err",
                    "弹簧弹力做功与弹性势能变化反号（W弹 = -ΔEp）。",
                    subject_id=subject_id,
                    checker=rc,
                    zh=zh,
                )
    if "生热" in question or "相对路程" in question or "热量" in question:
        return _make_phys_fail(
            "hp_friction_heat_abs_vs_rel",
            "系统摩擦生热 Q = f·s相对 必须乘相对路程而非对地位移。",
            subject_id=subject_id,
            checker=rc,
            zh=zh,
        )
    if ("Ek-x" in question or "E机-x" in question or "斜率" in question) and (
        "能量" in question or "机械能" in question
    ):
        return _make_phys_fail(
            "hp_energy_graph_slope_err",
            "混淆了 Ek-x 图斜率（合外力）与 E机-x 图斜率（除重弹外其他力）。",
            subject_id=subject_id,
            checker=rc,
            zh=zh,
        )
    if rc == "check_work_energy_thm" or "动能定理" in question or "对地" in question:
        return _make_phys_fail(
            "hp_kinetic_thm_frame_err",
            "动能定理漏计外力做功或错用非惯性/相对位移代替对地位移。",
            subject_id=subject_id,
            checker=rc,
            zh=zh,
        )
    return _check_physics_misconception(
        rc, exp_raw, ans_raw, exp_m, ans_m, question, subject_id, zh
    )


def _handle_momentum_vector(
    exp_raw: str,
    ans_raw: str,
    exp_m: dict[str, Any] | None,
    ans_m: dict[str, Any] | None,
    question: str,
    subject_id: str,
    zh: bool,
    *,
    raw_checker: str = "",
    problem_context: dict[str, Any] | None = None,
) -> StemVerifyResult | None:
    if (
        exp_m is not None
        and ans_m is not None
        and exp_m["dim"] == ans_m["dim"] == (1, 1, -1, 0, 0, 0, 0)
    ):
        ev, av = float(exp_m["si_value"]), float(ans_m["si_value"])
        if ev != 0 and not _same_magnitude(ev, av, 1e-3):
            return _make_phys_fail(
                "hp_momentum_scalar_add",
                "动量与冲量均为矢量，须先定正方向再做矢量差 p2 - p1，不可标量直接加减。",
                subject_id=subject_id,
                checker=raw_checker or "check_momentum_vector",
                zh=zh,
            )
    return _check_physics_misconception(
        raw_checker or "check_momentum_vector",
        exp_raw,
        ans_raw,
        exp_m,
        ans_m,
        question,
        subject_id,
        zh,
    )


def _handle_closed_circuit_r(
    exp_raw: str,
    ans_raw: str,
    exp_m: dict[str, Any] | None,
    ans_m: dict[str, Any] | None,
    question: str,
    subject_id: str,
    zh: bool,
    *,
    raw_checker: str = "",
    problem_context: dict[str, Any] | None = None,
) -> StemVerifyResult | None:
    if "电动机" in question or "非纯电阻" in question:
        return _make_phys_fail(
            "hp_non_pure_r_ohm_misuse",
            "非纯电阻电路不可套用 I = U/r 或 P热 = U²/r。",
            subject_id=subject_id,
            checker=raw_checker or "check_closed_circuit_r",
            zh=zh,
        )
    if "并联" in question or "混联" in question:
        return _make_phys_fail(
            "hp_circuit_series_parallel_eq_err",
            "串并联等效电阻或分压分流比例计算有误。",
            subject_id=subject_id,
            checker=raw_checker or "check_closed_circuit_r",
            zh=zh,
        )
    e_s = _preprocess_phys_symbolic(exp_raw)
    if "+r" in e_s.replace(" ", "") and "+r" not in _preprocess_phys_symbolic(ans_raw).replace(
        " ", ""
    ):
        return _make_phys_fail(
            "hp_internal_res_omitted",
            "闭合电路欧姆定律遗漏电源内阻 r，误将电动势 E 当作路端电压。",
            subject_id=subject_id,
            checker=raw_checker or "check_closed_circuit_r",
            zh=zh,
        )
    if exp_m is not None and ans_m is not None and exp_m["dim"] == ans_m["dim"]:
        ev, av = float(exp_m["si_value"]), float(ans_m["si_value"])
        if av > ev > 0 and exp_m["dim"] in ((0, 0, 0, 1, 0, 0, 0), (1, 2, -3, -1, 0, 0, 0)):
            return _make_phys_fail(
                "hp_internal_res_omitted",
                "闭合电路求电流或路端电压时遗漏电源内阻分压 Ir。",
                subject_id=subject_id,
                checker=raw_checker or "check_closed_circuit_r",
                zh=zh,
            )
    return _check_physics_misconception(
        raw_checker or "check_closed_circuit_r",
        exp_raw,
        ans_raw,
        exp_m,
        ans_m,
        question,
        subject_id,
        zh,
    )


def _handle_lorentz_zero_work(
    exp_raw: str,
    ans_raw: str,
    exp_m: dict[str, Any] | None,
    ans_m: dict[str, Any] | None,
    question: str,
    subject_id: str,
    zh: bool,
    *,
    raw_checker: str = "",
    problem_context: dict[str, Any] | None = None,
) -> StemVerifyResult | None:
    if exp_m is not None and float(exp_m["si_value"]) == 0.0:
        if ans_m is None or float(ans_m["si_value"]) != 0.0:
            return _make_phys_fail(
                "hp_lorentz_work_nonzero",
                "洛伦兹力时刻垂直于速度方向，对运动电荷永远不做功（应为 0 J）。",
                subject_id=subject_id,
                checker=raw_checker or "check_lorentz_zero_work",
                zh=zh,
            )
    return _check_physics_misconception(
        raw_checker or "check_lorentz_zero_work",
        exp_raw,
        ans_raw,
        exp_m,
        ans_m,
        question,
        subject_id,
        zh,
    )


def _handle_faraday_emf(
    exp_raw: str,
    ans_raw: str,
    exp_m: dict[str, Any] | None,
    ans_m: dict[str, Any] | None,
    question: str,
    subject_id: str,
    zh: bool,
    *,
    raw_checker: str = "",
    problem_context: dict[str, Any] | None = None,
) -> StemVerifyResult | None:
    if exp_m is not None and ans_m is not None and exp_m["dim"] == ans_m["dim"]:
        ev, av = float(exp_m["si_value"]), float(ans_m["si_value"])
        if ev != 0 and av != 0:
            r = ev / av
            r_inv = av / ev
            if r > 1.5 and abs(r - round(r)) < 1e-3:
                return _make_phys_fail(
                    "hp_faraday_turns_n_drop",
                    f"法拉第电磁感应定律计算电动势漏乘线圈匝数 N={round(r)}。",
                    subject_id=subject_id,
                    checker=raw_checker or "check_faraday_emf",
                    zh=zh,
                )
            if r_inv > 1.5 and abs(r_inv - round(r_inv)) < 1e-3:
                return _make_phys_fail(
                    "hp_faraday_turns_n_drop",
                    f"磁通量 Φ = BS 与匝数 N 无关（多乘了 N={round(r_inv)}）。",
                    subject_id=subject_id,
                    checker=raw_checker or "check_faraday_emf",
                    zh=zh,
                )
    if _has_sin_cos_swap(exp_raw, ans_raw):
        return _make_phys_fail(
            "hp_flux_area_proj_angle_err",
            "磁通量有效投影面积夹角 sin/cos 写反。",
            subject_id=subject_id,
            checker=raw_checker or "check_faraday_emf",
            zh=zh,
        )
    return _check_physics_misconception(
        raw_checker or "check_faraday_emf", exp_raw, ans_raw, exp_m, ans_m, question, subject_id, zh
    )


def _handle_si_dimensions(
    exp_raw: str,
    ans_raw: str,
    exp_m: dict[str, Any] | None,
    ans_m: dict[str, Any] | None,
    question: str,
    subject_id: str,
    zh: bool,
    *,
    raw_checker: str = "",
    problem_context: dict[str, Any] | None = None,
) -> StemVerifyResult | None:
    if subject_id == "j_phys":
        return _check_physics_misconception(
            "check_si_dimensions", exp_raw, ans_raw, exp_m, ans_m, question, subject_id, zh
        )
    # 1) Set comparison for SI base unit selection (e.g. "kg, m, s, A" vs "kg, m, s, N")
    et = _parse_phys_tuple(exp_raw)
    at = _parse_phys_tuple(ans_raw)
    if et is not None and at is not None:
        e_set = {x.strip() for x in et}
        a_set = {x.strip() for x in at}
        if e_set == a_set:
            return _sv_ok("stem_physics", "SI 基本单位集合完全一致。", exp_raw, ans_raw)
        return _make_phys_fail(
            "hp_si_base_unit_mix",
            "混淆了 SI 力学/电学基本单位（m, kg, s, A, K, mol, cd）与导出单位（N, J, W 等）。",
            subject_id=subject_id,
            checker=raw_checker or "check_si_dimensions",
            zh=zh,
        )
    # 2) Pure unit-expression decomposition (e.g. "kg*m^2/s^3" vs "kg*m/s^2")
    eu = _parse_unit_expr(_strip_latex_phys(exp_raw))
    au = _parse_unit_expr(_strip_latex_phys(ans_raw))
    if eu is not None and au is not None:
        if eu[1] == au[1] and eu[0] == au[0]:
            return _sv_ok("stem_physics", f"SI 导出单位量纲分解等价（{eu[1]}）。", exp_raw, ans_raw)
        code = (
            "hp_dim_homogeneity_exp_err"
            if ("量纲" in question or "齐次" in question or "指数" in question)
            else "hp_derived_unit_decomp_err"
        )
        return _make_phys_fail(
            code,
            f"SI 量纲拆解或幂次不一致（期望 {eu[1]}，实际 {au[1]}）。",
            subject_id=subject_id,
            checker=raw_checker or "check_si_dimensions",
            zh=zh,
        )
    return _check_physics_misconception(
        raw_checker or "check_si_dimensions",
        exp_raw,
        ans_raw,
        exp_m,
        ans_m,
        question,
        subject_id,
        zh,
    )


def _handle_kinematic_multi_stage(
    exp_raw: str,
    ans_raw: str,
    exp_m: dict[str, Any] | None,
    ans_m: dict[str, Any] | None,
    question: str,
    subject_id: str,
    zh: bool,
    *,
    raw_checker: str = "",
    problem_context: dict[str, Any] | None = None,
) -> StemVerifyResult | None:
    rc = raw_checker or "check_kinematic_multi_stage"
    if (
        "逐差法" in question
        and exp_m is not None
        and ans_m is not None
        and exp_m["dim"] == ans_m["dim"]
    ):
        ev, av = float(exp_m["si_value"]), float(ans_m["si_value"])
        if av != 0 and (abs(av / ev - 1.5) <= 2e-2 or abs(ev / av - 1.5) <= 2e-2):
            return _make_phys_fail(
                "hp_diff_method_odd_drop",
                "逐差法 6 段应除以 9T²（3×3T²），不可误除以 6T²，奇数段须先舍弃一段。",
                subject_id=subject_id,
                checker=rc,
                zh=zh,
            )
        return _make_phys_fail(
            "hp_diff_method_odd_drop",
            "逐差法计算加速度或相邻段处理有误。",
            subject_id=subject_id,
            checker=rc,
            zh=zh,
        )
    if (
        ("打点" in question or "计数点" in question)
        and exp_m is not None
        and ans_m is not None
        and exp_m["dim"] == ans_m["dim"]
    ):
        ev, av = float(exp_m["si_value"]), float(ans_m["si_value"])
        if ev != 0 and (abs(av / ev - 0.8) <= 2e-2 or abs(av / ev - 1.25) <= 2e-2):
            return _make_phys_fail(
                "hp_ticker_period_count_err",
                "打点计时器计数点间隔应数时间间隔段数（如中间 4 个点对应 5 个间隔 0.1 s）。",
                subject_id=subject_id,
                checker=rc,
                zh=zh,
            )
    if "追及" in question or "相遇" in question:
        return _make_phys_fail(
            "hp_chase_equal_v_miss",
            "同向追及未抓住共速 v1 = v2 临界时刻。",
            subject_id=subject_id,
            checker=rc,
            zh=zh,
        )
    if (
        rc == "check_kinematic_graphs"
        or "x-t" in question
        or "v-t" in question
        or "图像" in question
    ):
        return _make_phys_fail(
            "hp_xt_vt_slope_area_mix",
            "混淆了 x-t 与 v-t 图像的斜率与面积物理意义。",
            subject_id=subject_id,
            checker=rc,
            zh=zh,
        )
    if (
        exp_m is not None
        and ans_m is not None
        and exp_m["dim"] == ans_m["dim"] == (0, 1, -1, 0, 0, 0, 0)
    ):
        return _make_phys_fail(
            "hp_kinematics_avg_v_err",
            "混淆了中间时刻速度 v_{t/2}=(v0+vt)/2 与中间位置速度 v_{x/2}=sqrt((v0^2+vt^2)/2)。",
            subject_id=subject_id,
            checker=rc,
            zh=zh,
        )
    return _check_physics_misconception(
        rc, exp_raw, ans_raw, exp_m, ans_m, question, subject_id, zh
    )


def _handle_dynamic_equilibrium(
    exp_raw: str,
    ans_raw: str,
    exp_m: dict[str, Any] | None,
    ans_m: dict[str, Any] | None,
    question: str,
    subject_id: str,
    zh: bool,
    *,
    raw_checker: str = "",
    problem_context: dict[str, Any] | None = None,
) -> StemVerifyResult | None:
    rc = raw_checker or "check_dynamic_equilibrium"
    tup_ok = _verify_phys_tuple_pair(exp_raw, ans_raw, rc, subject_id, zh)
    if tup_ok is not None:
        return tup_ok
    if rc == "check_hooke_law" or "胡克" in question or "原长" in question or "弹簧" in question:
        if (
            exp_m is not None
            and ans_m is not None
            and exp_m["dim"] == ans_m["dim"]
            and float(ans_m["si_value"]) > float(exp_m["si_value"])
        ):
            return _make_phys_fail(
                "hp_hooke_x_len_swap",
                "胡克定律 F = k|L - L0| 中的 x 是形变量而非弹簧总长 L。",
                subject_id=subject_id,
                checker=rc,
                zh=zh,
            )
        return _make_phys_fail(
            "hp_hooke_x_len_swap",
            "胡克定律形变量或劲度系数串并联等效计算有误。",
            subject_id=subject_id,
            checker=rc,
            zh=zh,
        )
    if "活结" in question or "死结" in question:
        return _make_phys_fail(
            "hp_live_vs_dead_knot_tension",
            "混淆了轻绳活结（同根绳两侧张力必等）与死结（张力各自独立）条件。",
            subject_id=subject_id,
            checker=rc,
            zh=zh,
        )
    if "接触面" in question or "曲面" in question or "点与杆" in question:
        return _make_phys_fail(
            "hp_normal_force_dir_err",
            "弹力方向必须垂直于接触面或切面（过圆弧圆心）。",
            subject_id=subject_id,
            checker=rc,
            zh=zh,
        )
    if rc == "check_force_superpos":
        return _make_phys_fail(
            "hp_force_parallelogram_err",
            "力的合成未严格使用平行四边形定则。",
            subject_id=subject_id,
            checker=rc,
            zh=zh,
        )
    return _make_phys_fail(
        "hp_dynamic_eq_tri_err",
        "动态平衡相似三角形力矢与几何边未一一平行配对。",
        subject_id=subject_id,
        checker=rc,
        zh=zh,
    )


def _handle_newton_instant_cut(
    exp_raw: str,
    ans_raw: str,
    exp_m: dict[str, Any] | None,
    ans_m: dict[str, Any] | None,
    question: str,
    subject_id: str,
    zh: bool,
    *,
    raw_checker: str = "",
    problem_context: dict[str, Any] | None = None,
) -> StemVerifyResult | None:
    rc = raw_checker or "check_newton_instant_cut"
    et = _parse_phys_tuple(exp_raw)
    at = _parse_phys_tuple(ans_raw)
    if et is not None and at is not None and len(et) == len(at):
        if all(_components_equiv(e_i, a_i) for e_i, a_i in zip(et, at)):
            return _sv_ok("stem_physics", "剪断瞬间多体加速度元组完全一致。", exp_raw, ans_raw)
        if len(et) == 2 and _components_equiv(et[0], at[1]) and _components_equiv(et[1], at[0]):
            return _make_phys_fail(
                "hp_spring_vs_rope_cut",
                "剪断瞬间混淆了弹簧（弹力不突变）与轻绳（弹力立刻突变）的瞬时加速度分配。",
                subject_id=subject_id,
                checker=rc,
                zh=zh,
            )
        return _make_phys_fail(
            "hp_spring_vs_rope_cut",
            "剪断瞬时加速度元组与动力学模型不符。",
            subject_id=subject_id,
            checker=rc,
            zh=zh,
        )
    if rc == "check_newton_third" or "作用力" in question or "反作用力" in question:
        return _make_phys_fail(
            "hp_newton_action_pair",
            "混淆了异体作用力与反作用力和同体平衡力。",
            subject_id=subject_id,
            checker=rc,
            zh=zh,
        )
    if rc == "check_apparent_weight" or "超重" in question or "失重" in question:
        return _make_phys_fail(
            "hp_over_under_weight_v_a",
            "超重/失重仅取决于加速度方向，与速度方向无关。",
            subject_id=subject_id,
            checker=rc,
            zh=zh,
        )
    if "平衡阻力" in question or "倾角" in question or "截距" in question:
        return _make_phys_fail(
            "hp_exp_newton2_balance_tilt",
            "验证牛顿第二定律实验平衡阻力须不挂槽码连纸带至点迹均匀。",
            subject_id=subject_id,
            checker=rc,
            zh=zh,
        )
    if "m<<M" in question or "m≪M" in question or "槽码" in question or "传感器" in question:
        return _make_phys_fail(
            "hp_exp_newton2_mass_cond",
            "未满足 m≪M 时细绳真实拉力 T = Mmg/(M+m) < mg。",
            subject_id=subject_id,
            checker=rc,
            zh=zh,
        )
    return _check_physics_misconception(
        rc, exp_raw, ans_raw, exp_m, ans_m, question, subject_id, zh
    )


def _handle_conveyor_plank_crit(
    exp_raw: str,
    ans_raw: str,
    exp_m: dict[str, Any] | None,
    ans_m: dict[str, Any] | None,
    question: str,
    subject_id: str,
    zh: bool,
    *,
    raw_checker: str = "",
    problem_context: dict[str, Any] | None = None,
) -> StemVerifyResult | None:
    rc = raw_checker or "check_conveyor_plank_crit"
    tup_ok = _verify_phys_tuple_pair(exp_raw, ans_raw, rc, subject_id, zh)
    if tup_ok is not None:
        return tup_ok
    if (
        problem_context
        and all(k in problem_context for k in ("m", "M", "mu1", "mu2", "v0", "v_belt"))
        and exp_m is not None
        and ans_m is not None
        and exp_m["dim"] == ans_m["dim"]
    ):
        kin = _compute_conveyor_plank_kinematics(
            m=float(problem_context["m"]),
            M=float(problem_context["M"]),
            mu1=float(problem_context["mu1"]),
            mu2=float(problem_context["mu2"]),
            v0=float(problem_context["v0"]),
            v_belt=float(problem_context["v_belt"]),
            L=float(problem_context.get("L", 1e9)),
            theta_deg=float(problem_context.get("theta_deg", 0.0)),
            g=float(problem_context.get("g", 10.0)),
        )
        av = float(ans_m["si_value"])
        if (
            "划痕" in question
            and abs(av - abs(kin["x_block"])) <= max(1e-6, 1e-2 * max(1.0, abs(av)))
            and abs(kin["x_block"] - kin["scratch_ds"]) > 1e-3
        ):
            return _make_phys_fail(
                "hp_conveyor_scratch_vs_disp",
                "错把滑块对地位移当作传送带划痕长度，漏减皮带位移。",
                subject_id=subject_id,
                checker=rc,
                zh=zh,
            )
    if "划痕" in question or "相对位移" in question:
        return _make_phys_fail(
            "hp_conveyor_scratch_vs_disp",
            "传送带划痕长度为滑块与皮带的相对位移 Δs = |x带 - x块|。",
            subject_id=subject_id,
            checker=rc,
            zh=zh,
        )
    if "临界" in question or "板块" in question or "木板" in question:
        return _make_phys_fail(
            "hp_plank_block_rel_slip_crit",
            "板块相对滑动临界外力 Fc 须先由不受外力物体求临界加速度 ac，再整体求 (M+m)ac。",
            subject_id=subject_id,
            checker=rc,
            zh=zh,
        )
    if "生热" in question or "热量" in question:
        return _make_phys_fail(
            "hp_friction_heat_abs_vs_rel",
            "摩擦生热 Q = f·s相对 须乘相对总路程。",
            subject_id=subject_id,
            checker=rc,
            zh=zh,
        )
    return _make_phys_fail(
        "hp_conveyor_crit_fric_err",
        "传送带/板块共速时刻后未重新核验静摩擦力与相对滑动临界条件。",
        subject_id=subject_id,
        checker=rc,
        zh=zh,
    )


def _handle_projectile_orbit(
    exp_raw: str,
    ans_raw: str,
    exp_m: dict[str, Any] | None,
    ans_m: dict[str, Any] | None,
    question: str,
    subject_id: str,
    zh: bool,
    *,
    raw_checker: str = "",
    problem_context: dict[str, Any] | None = None,
) -> StemVerifyResult | None:
    rc = raw_checker or "check_projectile_orbit"
    e_s = _preprocess_phys_symbolic(exp_raw)
    a_s = _preprocess_phys_symbolic(ans_raw)
    if (
        ("*cos" in e_s and "/cos" in a_s)
        or ("/cos" in e_s and "*cos" in a_s)
        or "关联速度" in question
        or "拉船" in question
    ):
        return _make_phys_fail(
            "hp_rope_proj_vel_decomp",
            "关联速度须以物体真实运动速度为合速度向沿绳与垂直绳分解（v绳 = v物 cosθ）。",
            subject_id=subject_id,
            checker=rc,
            zh=zh,
        )
    if (
        rc == "check_vertical_circle"
        or "轻绳" in question
        or "轻杆" in question
        or "最高点" in question
    ):
        if (
            exp_m is not None
            and ans_m is not None
            and (
                (float(exp_m["si_value"]) == 0.0 and float(ans_m["si_value"]) != 0.0)
                or (float(exp_m["si_value"]) != 0.0 and float(ans_m["si_value"]) == 0.0)
            )
        ):
            return _make_phys_fail(
                "hp_vert_circ_rope_vs_rod",
                "混淆了竖直圆周最高点轻绳临界速度 sqrt(gR) 与轻杆最小速度 0。",
                subject_id=subject_id,
                checker=rc,
                zh=zh,
            )
        return _make_phys_fail(
            "hp_vert_circ_rope_vs_rod",
            "竖直圆周最高点临界条件与支撑类型判断错误。",
            subject_id=subject_id,
            checker=rc,
            zh=zh,
        )
    if "小船" in question or "渡河" in question:
        return _make_phys_fail(
            "hp_boat_river_time_vs_path",
            "混淆了小船渡河最短时间策略与最短航程策略。",
            subject_id=subject_id,
            checker=rc,
            zh=zh,
        )
    if "双星" in question:
        return _make_phys_fail(
            "hp_double_star_radius_swap",
            "双星系统引力分母为间距 L² 而向心力半径为各自轨道半径 r1, r2（满足 m1 r1 = m2 r2）。",
            subject_id=subject_id,
            checker=rc,
            zh=zh,
        )
    if (
        rc == "check_orbital_mechanics"
        or "卫星" in question
        or "变轨" in question
        or "开普勒" in question
    ):
        return _make_phys_fail(
            "hp_orbit_r_v_energy_err",
            "混淆了卫星稳态圆轨高轨低速规律与离心升轨必须点火加速。",
            subject_id=subject_id,
            checker=rc,
            zh=zh,
        )
    if "皮带" in question or "同轴" in question or "齿轮" in question:
        return _make_phys_fail(
            "hp_gear_belt_v_omega_mix",
            "混淆了同轴转动 ω 相等与皮带/齿轮传动边缘线速度 v 相等。",
            subject_id=subject_id,
            checker=rc,
            zh=zh,
        )
    return _make_phys_fail(
        "hp_projectile_vx_vy_mix",
        "平抛时间只由竖直高度决定且满足速度偏角正切 tanθ = 2tanα。",
        subject_id=subject_id,
        checker=rc,
        zh=zh,
    )


def _handle_collision_conservation(
    exp_raw: str,
    ans_raw: str,
    exp_m: dict[str, Any] | None,
    ans_m: dict[str, Any] | None,
    question: str,
    subject_id: str,
    zh: bool,
    *,
    raw_checker: str = "",
    problem_context: dict[str, Any] | None = None,
) -> StemVerifyResult | None:
    rc = raw_checker or "check_collision_conservation"
    tup_ok = _verify_phys_tuple_pair(exp_raw, ans_raw, rc, subject_id, zh)
    if tup_ok is not None:
        return tup_ok
    if "人船" in question or ("船" in question and "对地" in question):
        return _make_phys_fail(
            "hp_boat_person_ground_rel_mix",
            "人船模型须用对地位移 x人 + x船 = L，得 x船 = mL/(M+m)。",
            subject_id=subject_id,
            checker=rc,
            zh=zh,
        )
    if rc == "check_inelastic_collision" or "完全非弹性" in question or "共速" in question:
        return _make_phys_fail(
            "hp_inelastic_loss_err",
            "完全非弹性碰撞动量守恒但机械能不守恒（动能损失最大）。",
            subject_id=subject_id,
            checker=rc,
            zh=zh,
        )
    if "弹性碰撞" in question or "反弹" in question:
        if (
            exp_m is not None
            and ans_m is not None
            and float(exp_m["si_value"]) * float(ans_m["si_value"]) < 0
        ):
            return _make_phys_fail(
                "hp_elastic_mass_ratio_rebound",
                "弹性碰撞碰后速度方向或轻球撞重球反弹条件判反。",
                subject_id=subject_id,
                checker=rc,
                zh=zh,
            )
        return _make_phys_fail(
            "hp_elastic_mass_ratio_rebound",
            "弹性碰撞动量守恒与动能守恒联立结果有误。",
            subject_id=subject_id,
            checker=rc,
            zh=zh,
        )
    if rc == "check_impulse_momentum" or "冲量" in question or "动量定理" in question:
        return _make_phys_fail(
            "hp_impulse_thm_net_force",
            "动量定理须取合外力总冲量与矢量动量差。",
            subject_id=subject_id,
            checker=rc,
            zh=zh,
        )
    return _make_phys_fail(
        "hp_momentum_scalar_add",
        "碰撞过程须按矢量方向联立动量守恒与恢复系数关系。",
        subject_id=subject_id,
        checker=rc,
        zh=zh,
    )


def _handle_electrostatic_cap(
    exp_raw: str,
    ans_raw: str,
    exp_m: dict[str, Any] | None,
    ans_m: dict[str, Any] | None,
    question: str,
    subject_id: str,
    zh: bool,
    *,
    raw_checker: str = "",
    problem_context: dict[str, Any] | None = None,
) -> StemVerifyResult | None:
    rc = raw_checker or "check_electrostatic_cap"
    et = _parse_phys_tuple(exp_raw)
    at = _parse_phys_tuple(ans_raw)
    if et is not None and at is not None and len(et) == len(at):
        if all(_components_equiv(e_i, a_i) for e_i, a_i in zip(et, at)):
            return _sv_ok(
                "stem_physics", "电容器动态变化四量元组 (C, Q, U, E) 完全正确。", exp_raw, ans_raw
            )
        if len(et) == 4:
            return _make_phys_fail(
                "hp_cap_const_q_vs_u",
                "电容器动态分析混淆了接电源（恒 U）与断开电源（恒 Q）锁定条件。",
                subject_id=subject_id,
                checker=rc,
                zh=zh,
            )
    if rc == "check_capacitor_dynamic" or "电容" in question:
        return _make_phys_fail(
            "hp_cap_const_q_vs_u",
            "电容器动态变化未准确区分恒 Q 与恒 U 条件。",
            subject_id=subject_id,
            checker=rc,
            zh=zh,
        )
    if rc == "check_uniform_efield" or "U=Ed" in question or "沿场强" in question:
        return _make_phys_fail(
            "hp_efield_u_ed_proj_err",
            "U = Ed 中 d 必须是沿电场线方向的投影距离 L cosθ。",
            subject_id=subject_id,
            checker=rc,
            zh=zh,
        )
    if rc == "check_efield_deflection" or "偏转" in question or "示波" in question:
        return _make_phys_fail(
            "hp_e_particle_parabola_err",
            "带电粒子电场加速偏转纵向偏移 y = U2*L^2/(4*U1*d)。",
            subject_id=subject_id,
            checker=rc,
            zh=zh,
        )
    if "负电荷" in question or "电势能" in question:
        return _make_phys_fail(
            "hp_ep_neg_charge_phi_err",
            "负电荷在低电势处电势能更高（Ep = qφ，注意 q < 0）。",
            subject_id=subject_id,
            checker=rc,
            zh=zh,
        )
    if "φ-x" in question or "电势" in question:
        return _make_phys_fail(
            "hp_phi_x_slope_sign_err",
            "φ-x 图像斜率为正说明电势升高，场强指向 -x 方向（Ex = -dφ/dx）。",
            subject_id=subject_id,
            checker=rc,
            zh=zh,
        )
    return _check_physics_misconception(
        rc, exp_raw, ans_raw, exp_m, ans_m, question, subject_id, zh
    )


def _handle_circuit_experiment(
    exp_raw: str,
    ans_raw: str,
    exp_m: dict[str, Any] | None,
    ans_m: dict[str, Any] | None,
    question: str,
    subject_id: str,
    zh: bool,
    *,
    raw_checker: str = "",
    problem_context: dict[str, Any] | None = None,
) -> StemVerifyResult | None:
    rc = raw_checker or "check_circuit_experiment"
    if "改装" in question or "分流" in question or "分压电阻" in question or "表头" in question:
        return _make_phys_fail(
            "hp_meter_mod_shunt_series_swap",
            "表头扩电压须串联大电阻 R = U/Ig - Rg，扩电流须并联小电阻。",
            subject_id=subject_id,
            checker=rc,
            zh=zh,
        )
    if "限流" in question or ("分压" in question and "滑动变阻器" in question):
        return _make_phys_fail(
            "hp_divider_vs_limiter_choice",
            "电压从零起调、小阻控大阻或限流超量程必须选用滑动变阻器分压接法。",
            subject_id=subject_id,
            checker=rc,
            zh=zh,
        )
    if "测电源" in question or "电动势" in question or "U-I" in question:
        return _make_phys_fail(
            "hp_exp_er_sys_bias_dir",
            "测电源 E, r 常规外接使 E测, r测 双偏小，电流表内接使 E 准而 r 偏大。",
            subject_id=subject_id,
            checker=rc,
            zh=zh,
        )
    if "光敏" in question or "热敏" in question or "NTC" in question:
        return _make_phys_fail(
            "hp_sensor_ntc_ldr_dir_swap",
            "光敏电阻与 NTC 热敏电阻随光强/温度升高阻值均减小。",
            subject_id=subject_id,
            checker=rc,
            zh=zh,
        )
    if "内接" in question or "外接" in question:
        return _make_phys_fail(
            "hp_volt_amp_in_out_bias",
            "伏安法测电阻遵循“大内偏大，小外偏小”。",
            subject_id=subject_id,
            checker=rc,
            zh=zh,
        )
    return _check_physics_misconception(
        rc, exp_raw, ans_raw, exp_m, ans_m, question, subject_id, zh
    )


def _handle_magnetic_circle(
    exp_raw: str,
    ans_raw: str,
    exp_m: dict[str, Any] | None,
    ans_m: dict[str, Any] | None,
    question: str,
    subject_id: str,
    zh: bool,
    *,
    raw_checker: str = "",
    problem_context: dict[str, Any] | None = None,
) -> StemVerifyResult | None:
    rc = raw_checker or "check_magnetic_circle"
    if rc == "check_ampere_force" or "安培力" in question or "有效长度" in question:
        return _make_phys_fail(
            "hp_ampere_lhr_angle_err",
            "安培力有效长度为垂直磁场 B 的首尾连线投影。",
            subject_id=subject_id,
            checker=rc,
            zh=zh,
        )
    if exp_m is not None and ans_m is not None and exp_m["dim"] == ans_m["dim"]:
        ev, av = float(exp_m["si_value"]), float(ans_m["si_value"])
        if ev != 0 and (
            abs(av - 2.0 * ev) <= 1e-3 * abs(ev) or abs(2.0 * av - ev) <= 1e-3 * abs(ev)
        ):
            return _make_phys_fail(
                "hp_mag_circle_center_geom_err",
                "有界磁场定圆心将弦切角与圆心角/偏向角混淆（相差 2 倍）。",
                subject_id=subject_id,
                checker=rc,
                zh=zh,
            )
    if "霍尔" in question or "电势高低" in question:
        return _make_phys_fail(
            "hp_ep_neg_charge_phi_err",
            "注意霍尔载流子正负电荷及电势高低判定。",
            subject_id=subject_id,
            checker=rc,
            zh=zh,
        )
    return _make_phys_fail(
        "hp_mag_circle_center_geom_err",
        "带电粒子在磁场中匀速圆周运动几何半径、圆心角或周期计算有误。",
        subject_id=subject_id,
        checker=rc,
        zh=zh,
    )


def _handle_em_induction_rod(
    exp_raw: str,
    ans_raw: str,
    exp_m: dict[str, Any] | None,
    ans_m: dict[str, Any] | None,
    question: str,
    subject_id: str,
    zh: bool,
    *,
    raw_checker: str = "",
    problem_context: dict[str, Any] | None = None,
) -> StemVerifyResult | None:
    rc = raw_checker or "check_em_induction_rod"
    if rc == "check_lenz_law" or "楞次" in question:
        return _make_phys_fail(
            "hp_lenz_induce_b_dir_err",
            "楞次定律遵循“增反减同”，感应磁场并非永远与原磁场反向。",
            subject_id=subject_id,
            checker=rc,
            zh=zh,
        )
    if exp_m is not None and ans_m is not None and exp_m["dim"] == ans_m["dim"]:
        ev, av = float(exp_m["si_value"]), float(ans_m["si_value"])
        if (
            ev != 0
            and ("转动" in question or "绕端" in question)
            and (abs(av - 2.0 * ev) <= 1e-3 * abs(ev) or abs(2.0 * av - ev) <= 1e-3 * abs(ev))
        ):
            return _make_phys_fail(
                "hp_rot_rod_emf_half_omit",
                "导体棒绕端点转动切割感生电动势 E = 1/2 * B * L^2 * ω，不可漏乘 1/2。",
                subject_id=subject_id,
                checker=rc,
                zh=zh,
            )
    if _check_symbolic_physics_equiv(f"2*({exp_raw})", ans_raw) is True:
        return _make_phys_fail(
            "hp_rot_rod_emf_half_omit",
            "转动切割电动势公式漏乘系数 1/2（应为 1/2*B*L^2*ω）。",
            subject_id=subject_id,
            checker=rc,
            zh=zh,
        )
    if "电荷量" in question or "电量" in question:
        return _make_phys_fail(
            "hp_rod_charge_q_avg_vs_inst",
            "电磁感应通过截面电荷量须用平均电动势计算 q = NΔΦ/R总。",
            subject_id=subject_id,
            checker=rc,
            zh=zh,
        )
    if "自感" in question or "闪亮" in question:
        return _make_phys_fail(
            "hp_self_induct_flash_cond_err",
            "断电自感是否闪亮取决于原线圈电流 IL 是否大于灯泡电流 I灯。",
            subject_id=subject_id,
            checker=rc,
            zh=zh,
        )
    return _check_physics_misconception(
        rc, exp_raw, ans_raw, exp_m, ans_m, question, subject_id, zh
    )


def _handle_ac_transformer(
    exp_raw: str,
    ans_raw: str,
    exp_m: dict[str, Any] | None,
    ans_m: dict[str, Any] | None,
    question: str,
    subject_id: str,
    zh: bool,
    *,
    raw_checker: str = "",
    problem_context: dict[str, Any] | None = None,
) -> StemVerifyResult | None:
    rc = raw_checker or "check_ac_transformer"
    if "方波" in question or "半波" in question or "整流" in question or "非正弦" in question:
        if exp_m is not None and ans_m is not None and exp_m["dim"] == ans_m["dim"]:
            ev, av = float(exp_m["si_value"]), float(ans_m["si_value"])
            if ev != 0 and any(
                abs(av / ev - f) <= 1.5e-2 or abs(ev / av - f) <= 1.5e-2
                for f in (math.sqrt(2), math.sqrt(2) / 2.0)
            ):
                return _make_phys_fail(
                    "hp_ac_rms_non_sine_root2",
                    "非正弦/半波整流交变电流不可直接除 √2，必须按热效应分段积分求有效值。",
                    subject_id=subject_id,
                    checker=rc,
                    zh=zh,
                )
        return _make_phys_fail(
            "hp_ac_rms_non_sine_root2",
            "非正弦波有效值须按焦耳热等效定义计算，不能机械套用 Um/√2。",
            subject_id=subject_id,
            checker=rc,
            zh=zh,
        )
    if "等效电阻" in question or ("原线圈" in question and "串联" in question):
        return _make_phys_fail(
            "hp_trans_equiv_r_turns_sq",
            "变压器等效电阻须按匝数比平方变换 R等 = (n1/n2)^2 * R负。",
            subject_id=subject_id,
            checker=rc,
            zh=zh,
        )
    if "输电" in question or "损耗" in question or "线损" in question:
        return _make_phys_fail(
            "hp_grid_loss_u_vs_du_mix",
            "远距离输电损耗功率必用 ΔP = I线^2 * R线，不可误用输电总电压 U2^2/R线。",
            subject_id=subject_id,
            checker=rc,
            zh=zh,
        )
    if "中性面" in question:
        return _make_phys_fail(
            "hp_ac_neutral_plane_max_mix",
            "中性面磁通量 Φ 最大但感应电动势 e = 0。",
            subject_id=subject_id,
            checker=rc,
            zh=zh,
        )
    if "直流" in question or "决定" in question:
        return _make_phys_fail(
            "hp_trans_dc_or_causal_order",
            "变压器仅对交流有效且输入电压定输出电压、输出功率反决定输入电流。",
            subject_id=subject_id,
            checker=rc,
            zh=zh,
        )
    return _make_phys_fail(
        "hp_ac_four_values_heat_charge",
        "交变电流四值混淆：发热功率用有效值、耐压看峰值、电荷量用平均值。",
        subject_id=subject_id,
        checker=rc,
        zh=zh,
    )


def _handle_wave_optics_multi(
    exp_raw: str,
    ans_raw: str,
    exp_m: dict[str, Any] | None,
    ans_m: dict[str, Any] | None,
    question: str,
    subject_id: str,
    zh: bool,
    *,
    raw_checker: str = "",
    problem_context: dict[str, Any] | None = None,
) -> StemVerifyResult | None:
    rc = raw_checker or "check_wave_optics_multi"
    # 1) Bidirectional / periodic integer-n multi-solution set evaluation
    e_branches = _parse_phys_alt_set(exp_raw)
    a_branches = _parse_phys_alt_set(ans_raw)
    if len(e_branches) >= 2 or any(re.search(r"\b[nk]\b", b) for b in e_branches):
        e_vals: list[float] = []
        a_vals: list[float] = []
        ok_e = True
        for b in e_branches:
            vals = _eval_wave_branch_values(b)
            if vals is None:
                ok_e = False
                break
            e_vals.extend(vals)
        ok_a = True
        for b in a_branches:
            vals = _eval_wave_branch_values(b)
            if vals is None:
                ok_a = False
                break
            a_vals.extend(vals)
        if ok_e and ok_a and e_vals and a_vals:
            e_set = sorted({round(v, 4) for v in e_vals})
            a_set = sorted({round(v, 4) for v in a_vals})
            if len(e_set) == len(a_set) and all(
                abs(x - y) <= max(1e-5, 1e-3 * abs(x)) for x, y in zip(e_set, a_set)
            ):
                return _sv_ok("stem_physics", "机械波双向/周期通解集合完全等价。", exp_raw, ans_raw)
            return _make_phys_fail(
                "hp_wave_multi_sol_dir_err",
                "机械波未判双向传播（左传/右传）或遗漏周期整数倍 nT/nλ 通解分支。",
                subject_id=subject_id,
                checker=rc,
                zh=zh,
            )

    # 2) Double-slit spacing Δx = (x_n - x_1)/(n - 1) vs /n
    if "双缝" in question or "条纹" in question or "亮纹" in question:
        if (
            exp_m is not None
            and ans_m is not None
            and exp_m["dim"] == ans_m["dim"]
            and float(ans_m["si_value"]) != 0
        ):
            ratio = float(exp_m["si_value"]) / float(ans_m["si_value"])
            if any(abs(ratio - n / (n - 1)) <= 5e-3 for n in range(3, 15)):
                return _make_phys_fail(
                    "hp_double_slit_dx_count_err",
                    "双缝干涉第 1 到第 n 条亮纹有 (n-1) 个间距，不可误除以 n。",
                    subject_id=subject_id,
                    checker=rc,
                    zh=zh,
                )
        return _make_phys_fail(
            "hp_double_slit_dx_count_err",
            "双缝干涉条纹间距与波长测量计算有误。",
            subject_id=subject_id,
            checker=rc,
            zh=zh,
        )

    if "折射" in question or "折射率" in question:
        return _make_phys_fail(
            "hp_refract_angle_interface_mix",
            "光的折射定律入射角与折射角必须取光线与法线的夹角，且 n = sin(i)/sin(r)。",
            subject_id=subject_id,
            checker=rc,
            zh=zh,
        )
    if "全反射" in question or "临界角" in question:
        return _make_phys_fail(
            "hp_tir_dense_to_rare_invert",
            "全反射必须从光密介质射向光疏介质且入射角大于等于临界角 C。",
            subject_id=subject_id,
            checker=rc,
            zh=zh,
        )
    if "单摆" in question or "摆长" in question:
        return _make_phys_fail(
            "hp_pendulum_len_bob_radius",
            "单摆摆长等于悬线长度加摆球半径 L = l + r。",
            subject_id=subject_id,
            checker=rc,
            zh=zh,
        )
    if "介质" in question or "偏振" in question:
        return _make_phys_fail(
            "hp_optics_medium_ray_geom_err",
            "光进入不同介质时频率 f 不变，波速与波长同比减小。",
            subject_id=subject_id,
            checker=rc,
            zh=zh,
        )
    return _make_phys_fail(
        "hp_wave_multi_sol_dir_err",
        "机械波双向传播或简谐振动通解判断有误。",
        subject_id=subject_id,
        checker=rc,
        zh=zh,
    )


def _handle_thermo_modern(
    exp_raw: str,
    ans_raw: str,
    exp_m: dict[str, Any] | None,
    ans_m: dict[str, Any] | None,
    question: str,
    subject_id: str,
    zh: bool,
    *,
    raw_checker: str = "",
    problem_context: dict[str, Any] | None = None,
) -> StemVerifyResult | None:
    rc = raw_checker or "check_thermo_modern"
    # 1) Atomic mass unit u <-> 931.5 MeV nuclear mass-energy equivalence
    if exp_m is not None and ans_m is not None:
        u_m, en_m = None, None
        if exp_m["unit"] == "u" and ans_m["dim"] == (1, 2, -2, 0, 0, 0, 0):
            u_m, en_m = exp_m, ans_m
        elif ans_m["unit"] == "u" and exp_m["dim"] == (1, 2, -2, 0, 0, 0, 0):
            u_m, en_m = ans_m, exp_m
        if u_m is not None and en_m is not None:
            u_joules = _u_to_mev(u_m["raw_num"]) * float(_UNIT_TABLE["MeV"][0])
            en_joules = float(en_m["si_value"])
            if abs(u_joules - en_joules) <= max(1e-18, 5e-3 * abs(u_joules)):
                return _sv_ok(
                    "stem_physics",
                    "质量亏损 u 与核能 MeV/J 换算等价（1 u ≈ 931.5 MeV）。",
                    exp_raw,
                    ans_raw,
                )
            return _make_phys_fail(
                "hp_binding_energy_per_nucleon",
                "核能质量亏损 ΔE = Δm·c^2（1 u ≈ 931.5 MeV）换算有误。",
                subject_id=subject_id,
                checker=rc,
                zh=zh,
            )

    # 2) Ideal gas Celsius vs Kelvin ratio & offset traps (hp_gas_temp_celsius_vs_kelvin)
    is_gas_ctx = any(
        kw in question
        for kw in ("气体", "压强", "摄氏", "°C", "℃", "状态方程", "查理", "盖-吕萨克")
    )
    has_c_in_q = any(kw in question for kw in ("°C", "℃", "摄氏"))
    if is_gas_ctx and exp_m is not None and ans_m is not None:
        ev, av = float(exp_m["si_value"]), float(ans_m["si_value"])
        temps_c = _extract_temps_c_from_text(question, problem_context)
        if exp_m["dim"] == (0, 0, 0, 0, 1, 0, 0):
            ek = _to_kelvin_point(exp_m["raw_num"], exp_m["unit"])
            av_raw = float(ans_m["raw_num"])
            if ans_m["dim"] == (0, 0, 0, 0, 1, 0, 0):
                ak = _to_kelvin_point(ans_m["raw_num"], ans_m["unit"])
                if abs(abs(ev - av) - 273.15) <= 0.3 or abs(abs(ek - ak) - 273.15) <= 0.3:
                    return _make_phys_fail(
                        "hp_gas_temp_celsius_vs_kelvin",
                        "理想气体状态方程必须使用开尔文热力学温度 T = t + 273.15 K。",
                        subject_id=subject_id,
                        checker=rc,
                        zh=zh,
                    )
                if (
                    len(temps_c) == 1
                    and abs(temps_c[0]) > 1e-6
                    and (temps_c[0] + 273.15) > 0
                    and av_raw != 0
                ):
                    wrong_c_temp = temps_c[0] * (ek / (temps_c[0] + 273.15))
                    if abs(av_raw - wrong_c_temp) <= max(0.3, 2e-2 * abs(wrong_c_temp)):
                        return _make_phys_fail(
                            "hp_gas_temp_celsius_vs_kelvin",
                            "理想气体状态方程直接按摄氏度比例缩放，忘记转换为开尔文 T = t + 273.15 K。",
                            subject_id=subject_id,
                            checker=rc,
                            zh=zh,
                        )
            elif ans_m["dim"] == DIM_ZERO and not ans_m["has_unit"]:
                if abs(abs(ek - av_raw) - 273.15) <= 0.3:
                    return _make_phys_fail(
                        "hp_gas_temp_celsius_vs_kelvin",
                        "理想气体状态方程必须使用开尔文热力学温度 T = t + 273.15 K。",
                        subject_id=subject_id,
                        checker=rc,
                        zh=zh,
                    )
                if (
                    len(temps_c) == 1
                    and abs(temps_c[0]) > 1e-6
                    and (temps_c[0] + 273.15) > 0
                    and av_raw != 0
                ):
                    wrong_c_temp = temps_c[0] * (ek / (temps_c[0] + 273.15))
                    if abs(av_raw - wrong_c_temp) <= max(0.3, 2e-2 * abs(wrong_c_temp)):
                        return _make_phys_fail(
                            "hp_gas_temp_celsius_vs_kelvin",
                            "理想气体状态方程直接按摄氏度比例缩放，忘记转换为开尔文 T = t + 273.15 K。",
                            subject_id=subject_id,
                            checker=rc,
                            zh=zh,
                        )
                if (
                    has_c_in_q
                    and exp_m["unit"] == "K"
                    and abs(av_raw - ek) > max(1e-9, 1e-3 * abs(ek))
                ):
                    return _make_phys_fail(
                        "hp_gas_temp_celsius_vs_kelvin",
                        "题干给出摄氏温度而期望热力学温度 (K)，作答未标注单位且未换算为开尔文 T = t + 273.15 K。",
                        subject_id=subject_id,
                        checker=rc,
                        zh=zh,
                    )
        if len(temps_c) >= 2 and ev != 0 and av != 0:
            t1, t2 = temps_c[0], temps_c[1]
            if abs(t1) > 1e-6 and abs(t2) > 1e-6 and (t1 + 273.15) > 0 and (t2 + 273.15) > 0:
                c_ratio = t2 / t1
                k_ratio = (t2 + 273.15) / (t1 + 273.15)
                wrong_factor = c_ratio / k_ratio
                if abs(av / ev - wrong_factor) <= 2e-2 or abs(ev / av - wrong_factor) <= 2e-2:
                    return _make_phys_fail(
                        "hp_gas_temp_celsius_vs_kelvin",
                        "理想气体状态方程直接代入摄氏温度比值 t2/t1，忘记转换为开尔文 T = t + 273.15 K。",
                        subject_id=subject_id,
                        checker=rc,
                        zh=zh,
                    )

    # 3) Nuclear equation (A, Z) tuple check
    tup_ok = _verify_phys_tuple_pair(exp_raw, ans_raw, rc, subject_id, zh)
    if tup_ok is not None:
        return tup_ok

    # 4) Bohr group C_n^2 vs single (n - 1) lines
    if "氢原子" in question or "跃迁" in question or "谱线" in question:
        if exp_m is not None and ans_m is not None and exp_m["dim"] == DIM_ZERO == ans_m["dim"]:
            ev_i, av_i = round(float(exp_m["si_value"])), round(float(ans_m["si_value"]))
            for n in range(2, 12):
                g_cnt = n * (n - 1) // 2
                s_cnt = n - 1
                if (ev_i == s_cnt and av_i == g_cnt) or (ev_i == g_cnt and av_i == s_cnt):
                    return _make_phys_fail(
                        "hp_bohr_group_vs_single_lines",
                        "混淆了“一群”氢原子 C_n^2 种光子与“一个”氢原子至多 n-1 种光子。",
                        subject_id=subject_id,
                        checker=rc,
                        zh=zh,
                    )
        return _make_phys_fail(
            "hp_bohr_group_vs_single_lines",
            "玻尔氢原子能级跃迁或光子/电子激发条件判断有误。",
            subject_id=subject_id,
            checker=rc,
            zh=zh,
        )

    if (
        rc == "check_thermo_first_law"
        or "热力学第一定律" in question
        or "膨胀" in question
        or "内能" in question
    ):
        return _make_phys_fail(
            "hp_thermo_first_law_sign",
            "热力学第一定律 ΔU = W + Q 符号错误：气体膨胀对外做功 W < 0，被压缩 W > 0。",
            subject_id=subject_id,
            checker=rc,
            zh=zh,
        )
    if (
        rc == "check_photoelectric"
        or "光电效应" in question
        or "遏止电压" in question
        or "光强" in question
    ):
        if "Uc" in question or "斜率" in question or "截止" in question:
            return _make_phys_fail(
                "hp_photoelectric_uc_nu_intercept",
                "光电效应 Uc-ν 图像斜率为 h/e，纵截距为 -W0/e。",
                subject_id=subject_id,
                checker=rc,
                zh=zh,
            )
        return _make_phys_fail(
            "hp_photoelectric_hnu_err",
            "最大初动能只由入射光频率 ν 决定（Ekm = hν - W0），与光强无关。",
            subject_id=subject_id,
            checker=rc,
            zh=zh,
        )
    if "油膜" in question:
        return _make_phys_fail(
            "hp_oil_film_pure_vol_conc",
            "油膜法计算分子直径须先用纯油酸体积 V纯 = V滴 * 浓度。",
            subject_id=subject_id,
            checker=rc,
            zh=zh,
        )
    if "水银柱" in question or "活塞" in question:
        return _make_phys_fail(
            "hp_gas_piston_pressure_sign",
            "液柱或活塞封闭气体压强列受力平衡方程正负号有误。",
            subject_id=subject_id,
            checker=rc,
            zh=zh,
        )
    if "核" in question or "衰变" in question or "半衰期" in question:
        return _make_phys_fail(
            "hp_nuclear_az_conserv_err",
            "核反应与衰变方程须满足质量数 A 与电荷数 Z 双守恒。",
            subject_id=subject_id,
            checker=rc,
            zh=zh,
        )
    return _check_physics_misconception(
        rc, exp_raw, ans_raw, exp_m, ans_m, question, subject_id, zh
    )


_HS_CONTEXT_HANDLERS: frozenset[str] = frozenset(
    {
        "check_instrument_reading",
        "check_vector_sign",
        "check_brake_stop_time",
        "check_fbd_balance",
        "check_friction_regime",
        "check_incline_decomp",
        "check_centripetal_net",
        "check_work_dot",
        "check_energy_dissipation",
        "check_momentum_vector",
        "check_closed_circuit_r",
        "check_lorentz_zero_work",
        "check_faraday_emf",
        "check_si_dimensions",
        "check_kinematic_multi_stage",
        "check_dynamic_equilibrium",
        "check_newton_instant_cut",
        "check_conveyor_plank_crit",
        "check_projectile_orbit",
        "check_collision_conservation",
        "check_electrostatic_cap",
        "check_circuit_experiment",
        "check_magnetic_circle",
        "check_em_induction_rod",
        "check_ac_transformer",
        "check_wave_optics_multi",
        "check_thermo_modern",
    }
)


def _check_physics_handler_registry() -> dict[str, Callable[..., StemVerifyResult | None]]:
    """Build explicit callable registry for all physics checkers (69 core + 14 junior + 13 canonical HS)."""
    handlers: dict[str, Callable[..., StemVerifyResult | None]] = {}
    specialized: dict[str, Callable[..., StemVerifyResult | None]] = {
        "check_instrument_reading": _handle_instrument_reading,
        "check_acoustics_wave": _handle_acoustics_wave,
        "check_optics_ray_lens": _handle_optics_ray_lens,
        "check_force_friction_balance": _handle_force_friction_balance,
        "check_thermal_calorimetry": _handle_thermal_calorimetry,
        "check_solid_liquid_pressure": _handle_solid_liquid_pressure,
        "check_buoyancy_float_sink": _handle_buoyancy_float_sink,
        "check_simple_machine_work_eff": _handle_simple_machine_work_eff,
        "check_dynamic_circuit_rheostat": _handle_dynamic_circuit_rheostat,
        "check_circuit_fault_tree": _handle_circuit_fault_tree,
        "check_heater_joule_power": _handle_heater_joule_power,
        "check_electromagnetism_rules": _handle_electromagnetism_rules,
        "check_vector_sign": _handle_vector_sign,
        "check_brake_stop_time": _handle_brake_stop_time,
        "check_fbd_balance": _handle_fbd_balance,
        "check_friction_regime": _handle_friction_regime,
        "check_incline_decomp": _handle_incline_decomp,
        "check_centripetal_net": _handle_centripetal_net,
        "check_work_dot": _handle_work_dot,
        "check_energy_dissipation": _handle_energy_dissipation,
        "check_momentum_vector": _handle_momentum_vector,
        "check_closed_circuit_r": _handle_closed_circuit_r,
        "check_lorentz_zero_work": _handle_lorentz_zero_work,
        "check_faraday_emf": _handle_faraday_emf,
        "check_si_dimensions": _handle_si_dimensions,
        "check_kinematic_multi_stage": _handle_kinematic_multi_stage,
        "check_dynamic_equilibrium": _handle_dynamic_equilibrium,
        "check_newton_instant_cut": _handle_newton_instant_cut,
        "check_conveyor_plank_crit": _handle_conveyor_plank_crit,
        "check_projectile_orbit": _handle_projectile_orbit,
        "check_collision_conservation": _handle_collision_conservation,
        "check_electrostatic_cap": _handle_electrostatic_cap,
        "check_circuit_experiment": _handle_circuit_experiment,
        "check_magnetic_circle": _handle_magnetic_circle,
        "check_em_induction_rod": _handle_em_induction_rod,
        "check_ac_transformer": _handle_ac_transformer,
        "check_wave_optics_multi": _handle_wave_optics_multi,
        "check_thermo_modern": _handle_thermo_modern,
    }
    for cname in PHYSICS_CHECKER_NAMES:
        canonical = _CHECKER_ALIASES.get(cname, cname)
        if canonical in specialized:
            handlers[cname] = specialized[canonical]
            continue

        def _make_handler(fn_name: str) -> Callable[..., StemVerifyResult | None]:
            def _handler(
                exp_raw: str,
                ans_raw: str,
                exp_m: dict[str, Any] | None,
                ans_m: dict[str, Any] | None,
                question: str,
                subject_id: str,
                zh: bool,
            ) -> StemVerifyResult | None:
                return _check_physics_misconception(
                    fn_name, exp_raw, ans_raw, exp_m, ans_m, question, subject_id, zh
                )

            return _handler

        handlers[cname] = _make_handler(cname)
    return handlers


_PHYSICS_HANDLERS = _check_physics_handler_registry()


def _is_physics_label(raw: str) -> bool:
    """Only normalize punctuation within actual prose or single option keys."""
    text = raw.strip().strip("$").strip()
    if re.fullmatch(r"(?:[A-Za-z0-9]|\([A-Za-z0-9]\)|（[A-Za-z0-9]）|\[[A-Za-z0-9]\])", text):
        return True
    if re.search(r"[\u4e00-\u9fff]", text):
        return bool(re.fullmatch(r"[A-Za-z0-9\u4e00-\u9fff\s，。；、：！？,.!?;:（）()]+", text))
    return _safe_text_match(text, text)


def _verify_qualitative_physics_checker(
    bare_checker: str,
    exp_s: str,
    ans_s: str,
    *,
    subject_id: str,
    zh: bool,
) -> StemVerifyResult | None:
    """Domain-specific qualitative / JSON / FSM verification when inputs are non-numeric labels."""
    ne = re.sub(
        r"[\s，。；、：！？,.!?;:\"'`~()（）\[\]{}$]+", "", _strip_latex_phys(exp_s)
    ).lower()
    na = re.sub(
        r"[\s，。；、：！？,.!?;:\"'`~()（）\[\]{}$]+", "", _strip_latex_phys(ans_s)
    ).lower()
    if bare_checker == "check_closed_choice":
        # Exact option key or normalized short tag match
        ek = re.sub(r"[^a-z0-9]", "", ne) if re.fullmatch(r"[A-Za-z]", exp_s.strip()) else ne
        ak = re.sub(r"[^a-z0-9]", "", na) if re.fullmatch(r"[A-Za-z]", ans_s.strip()) else na
        if ek and ek == ak and _is_physics_label(exp_s) and _is_physics_label(ans_s):
            return _sv_ok("stem_physics", "物理选择/短标签作答正确。", exp_s, ans_s)
        return _make_phys_fail(
            _default_error_code(bare_checker, subject_id),
            f"选项或概念判断不正确（期望 {exp_s}，实际 {ans_s}）。",
            subject_id=subject_id,
            checker=bare_checker,
            zh=zh,
        )

    if bare_checker == "check_thermal_calorimetry":
        # Check PHASE_TRANSITION_FSM pairs if both mention phase name + 吸热/放热
        for p_name, heat_dir in _PHASE_TRANSITION_FSM.values():
            if p_name in exp_s and p_name in ans_s:
                if (
                    heat_dir in exp_s
                    and heat_dir not in ans_s
                    and ("吸热" in ans_s or "放热" in ans_s)
                ):
                    return _make_phys_fail(
                        "jp_phase_change_heat_dir",
                        f"{p_name}过程应为{heat_dir}。",
                        subject_id=subject_id,
                        checker=bare_checker,
                        zh=zh,
                    )

    if bare_checker == "check_optics_ray_lens":
        # Check convex lens 5-regime keywords if present
        for k_pair in (("实像", "虚像"), ("倒立", "正立"), ("放大", "缩小"), ("凹透镜", "凸透镜")):
            if k_pair[0] in exp_s and k_pair[1] in ans_s and k_pair[0] not in ans_s:
                code = _pick_jphys_code(
                    "jp_myopia_hyperopia_lens_swap"
                    if "透镜" in k_pair[0]
                    else "jp_convex_lens_focal_err",
                    "jp_convex_lens_focal_err",
                )
                return _make_phys_fail(
                    code,
                    f"成像性质或矫正透镜类型判断有误（应含 {k_pair[0]}）。",
                    subject_id=subject_id,
                    checker=bare_checker,
                    zh=zh,
                )

    if bare_checker == "check_electromagnetism_rules":
        # Check motor vs generator or N/S poles swap
        if ("电动机" in exp_s and "发电机" in ans_s) or ("发电机" in exp_s and "电动机" in ans_s):
            return _make_phys_fail(
                "jp_motor_vs_gen_principle",
                "混淆了电动机（通电受力）与发电机（电磁感应）原理。",
                subject_id=subject_id,
                checker=bare_checker,
                zh=zh,
            )
        if re.fullmatch(r"[NSns]+", exp_s.strip()) and re.fullmatch(r"[NSns]+", ans_s.strip()):
            if exp_s.strip().upper() == ans_s.strip().upper():
                return _sv_ok("stem_physics", "磁极方向判断正确。", exp_s, ans_s)
            return _make_phys_fail(
                "jp_ampere_right_hand_err",
                "右手螺旋定则磁极判断反向。",
                subject_id=subject_id,
                checker=bare_checker,
                zh=zh,
            )

    if bare_checker == "check_circuit_fault_tree":
        if ("断路" in exp_s and "短路" in ans_s) or ("短路" in exp_s and "断路" in ans_s):
            return _make_phys_fail(
                _pick_jphys_code("jp_circuit_fault_open_short", "jp_series_parallel_id_err"),
                "混淆了电路断路与短路故障特征。",
                subject_id=subject_id,
                checker=bare_checker,
                zh=zh,
            )

    if bare_checker == "check_buoyancy_float_sink":
        for state_a, state_b in (
            ("漂浮", "沉底"),
            ("漂浮", "悬浮"),
            ("悬浮", "沉底"),
            ("上升", "下降"),
            ("不变", "上升"),
            ("不变", "下降"),
        ):
            if state_a in exp_s and state_b in ans_s and state_a not in ans_s:
                code = _pick_jphys_code(
                    "jp_ice_melt_level_err"
                    if state_a in ("上升", "下降", "不变")
                    else "jp_float_sink_density_err",
                    "jp_float_sink_density_err",
                )
                return _make_phys_fail(
                    code,
                    f"浮沉状态或液面升降判断错误（应为 {state_a}）。",
                    subject_id=subject_id,
                    checker=bare_checker,
                    zh=zh,
                )

    pe = re.sub(r"[\s，。；、：！？,.!?;:\"'`~()（）\[\]{}$]+", "", _strip_latex_phys(exp_s))
    pa = re.sub(r"[\s，。；、：！？,.!?;:\"'`~()（）\[\]{}$]+", "", _strip_latex_phys(ans_s))
    if pe and pe == pa and _is_physics_label(exp_s) and _is_physics_label(ans_s):
        return _sv_ok("stem_physics", "物理定性判断与参考答案一致。", exp_s, ans_s)
    return None


def verify_physics_answer(
    expected: str,
    answer: str,
    *,
    question: str = "",
    checker: str = "",
    subject_id: str = "",
    language: str = "zh",
    quantity_kind: str = "default",
    enforce_target_unit: bool = False,
    unit_suffix: str | None = None,
    distractor_misconceptions: dict[str, str] | None = None,
    answer_type: str = "",
    problem_context: dict[str, Any] | None = None,
    strictness_profile: Literal["junior", "senior", "university"] | None = None,
) -> StemVerifyResult:
    """Verify a physics answer using 7D SI units, affine temperatures, or symbolic equivalence."""
    zh = (language or "zh").startswith("zh")
    raw_bare_checker = checker.split(".")[-1] if "." in checker else checker
    bare_checker = _CHECKER_ALIASES.get(raw_bare_checker, raw_bare_checker)
    exp_s = str(expected or "").strip()
    ans_s = str(answer or "").strip()

    allow_half_open_interval = bool(_EXPLICIT_INTERVAL_OR_REL_RE.search(exp_s))
    if not _bounded_math_text(
        exp_s, 4096, scalar=not allow_half_open_interval
    ) or not _bounded_math_text(ans_s, 4096, scalar=not allow_half_open_interval):
        return _make_phys_fail(
            _default_error_code(raw_bare_checker, subject_id),
            "表达式过长或括号不匹配。" if zh else "Expression too long or unbalanced.",
            subject_id=subject_id,
            checker=raw_bare_checker,
            zh=zh,
        )

    def _invoke_handler(fn: Callable[..., StemVerifyResult | None]) -> StemVerifyResult | None:
        if bare_checker in _HS_CONTEXT_HANDLERS:
            return fn(
                exp_s,
                ans_s,
                exp_m,
                ans_m,
                question,
                subject_id,
                zh,
                raw_checker=raw_bare_checker,
                problem_context=problem_context,
            )
        return fn(exp_s, ans_s, exp_m, ans_m, question, subject_id, zh)

    if not ans_s:
        return _make_phys_fail(
            _default_error_code(raw_bare_checker, subject_id),
            "作答为空。",
            subject_id=subject_id,
            checker=raw_bare_checker,
            zh=zh,
        )

    # 1. Exact distractor misconception check if provided
    if distractor_misconceptions:
        norm_ans = _strip_latex_phys(ans_s)
        for d_key, d_code in distractor_misconceptions.items():
            if ans_s == d_key or norm_ans == _strip_latex_phys(d_key):
                return _sv_fail(
                    d_code, details=f"命中干扰项误区 ({d_key})。", tier="stem_physics", zh=zh
                )

    # Quantity parsing deliberately accepts a label in front of a number.
    # A choice can instead be a statement: e=0 and ΔΦ=0 are different claims.
    if answer_type == "choice" and "=" in exp_s and "=" in ans_s:
        expected_label = re.sub(r"[\s$]", "", exp_s.partition("=")[0])
        answer_label = re.sub(r"[\s$]", "", ans_s.partition("=")[0])
        if expected_label != answer_label:
            return _make_phys_fail(
                _default_error_code(raw_bare_checker, subject_id),
                "两个选项描述的量或条件不同，请比较完整表述。"
                if zh
                else "The choices describe different quantities or conditions. Compare the full statements.",
                subject_id=subject_id,
                checker=raw_bare_checker,
                zh=zh,
            )

    # 1b. Symbolic formula channel bypasses quantity/unit splitting when explicitly requested
    if bare_checker == "check_symbolic_formula":
        sym_eq = _check_symbolic_physics_equiv(exp_s, ans_s)
        if sym_eq is True:
            return _sv_ok("stem_physics", "物理符号公式等价。", exp_s, ans_s)
        # Fallback numeric equality for pure dimensionless rationals like "10000" or "3/4"
        n_e = _safe_eval_numeric(_strip_latex_phys(exp_s))
        n_a = _safe_eval_numeric(_strip_latex_phys(ans_s))
        if n_e is not None and n_a is not None and _same_magnitude(n_e, n_a, 1e-4):
            return _sv_ok("stem_physics", "无量纲物理数值等价。", exp_s, ans_s)
        return _make_phys_fail(
            _default_error_code(raw_bare_checker, subject_id),
            f"物理符号或数值公式不匹配（期望 {exp_s}，实际 {ans_s}）。",
            subject_id=subject_id,
            checker=raw_bare_checker,
            zh=zh,
        )

    # 2. Parse expected and student quantities
    exp_m = parse_quantity_with_unit_meta(exp_s)
    ans_m = parse_quantity_with_unit_meta(ans_s)

    # UI fixed unit suffix: append before checking enforce_target_unit so valid bare numbers pass
    if exp_m is not None and not exp_m["has_unit"] and unit_suffix:
        exp_appended = parse_quantity_with_unit_meta(f"{exp_s} {unit_suffix}")
        if exp_appended is not None:
            exp_m = exp_appended
    if ans_m is not None and not ans_m["has_unit"] and unit_suffix:
        appended = parse_quantity_with_unit_meta(f"{ans_s} {unit_suffix}")
        if appended is not None:
            ans_m = appended

    # Enforce missing unit when expected carries a physical unit and enforce_target_unit (or university strictness) is True
    effective_enforce_unit = enforce_target_unit or (strictness_profile == "university")
    if ans_m is not None and not ans_m["has_unit"] and exp_m is not None and exp_m["has_unit"]:
        if effective_enforce_unit:
            return _make_phys_fail(
                _pick_jphys_code("jp_si_area_vol_unit_err", "jp_speed_unit_unconverted")
                if subject_id == "j_phys"
                else _default_error_code(raw_bare_checker, subject_id),
                f"缺少必须标注的物理单位（期望包含 {exp_m['unit']}）。",
                subject_id=subject_id,
                checker=raw_bare_checker,
                zh=zh,
                extra_details={"error_type": "target_unit_not_converted"},
            )

    # Enforce exact target unit scale when requested
    if enforce_target_unit and exp_m is not None and ans_m is not None and exp_m["has_unit"]:
        if not ans_m["has_unit"]:
            return _make_phys_fail(
                _default_error_code(raw_bare_checker, subject_id),
                f"缺少单位（目标单位为 {exp_m['unit']}）。",
                subject_id=subject_id,
                checker=raw_bare_checker,
                zh=zh,
                extra_details={"error_type": "target_unit_not_converted"},
            )
        if (
            exp_m["dim"] == ans_m["dim"]
            and exp_m["unit_family"] == ans_m["unit_family"]
            and exp_m["scale"] != ans_m["scale"]
        ):
            return _make_phys_fail(
                _pick_jphys_code("jp_si_area_vol_unit_err", "jp_speed_unit_unconverted")
                if subject_id == "j_phys"
                else _default_error_code(raw_bare_checker, subject_id),
                f"单位未按要求换算为 {exp_m['unit']}（当前单位为 {ans_m['unit']}）。",
                subject_id=subject_id,
                checker=raw_bare_checker,
                zh=zh,
                extra_details={"error_type": "target_unit_not_converted"},
            )

    # 3. Both parsed as physical quantities
    if exp_m is not None and ans_m is not None:
        # Affine temperature point check
        if _is_temp_point_context(question, quantity_kind, exp_m["unit"], ans_m["unit"]) and (
            exp_m["dim"] == (0, 0, 0, 0, 1, 0, 0) and ans_m["dim"] == (0, 0, 0, 0, 1, 0, 0)
        ):
            ek = _to_kelvin_point(exp_m["raw_num"], exp_m["unit"])
            ak = _to_kelvin_point(ans_m["raw_num"], ans_m["unit"])
            if abs(ek - ak) <= 1e-6:
                return _sv_ok("stem_physics", f"温度点数值一致（{ek:.6g} K）。", exp_s, ans_s)
            if bare_checker == "check_thermo_modern":
                thermo_res = _invoke_handler(_handle_thermo_modern)
                if thermo_res is not None:
                    return thermo_res
            return _make_phys_fail(
                _default_error_code(raw_bare_checker or "check_phase_change", subject_id),
                f"温度点数值不一致（期望 {ek:.4g} K，实际 {ak:.4g} K）。",
                subject_id=subject_id,
                checker=raw_bare_checker,
                zh=zh,
            )

        # Standard SI dimensional + unit_family check
        if exp_m["dim"] == ans_m["dim"] and exp_m["unit_family"] == ans_m["unit_family"]:
            if bare_checker == "check_instrument_reading" and _is_hs_instrument_ctx(
                question, subject_id
            ):
                inst_res = _handle_instrument_reading(
                    exp_s,
                    ans_s,
                    exp_m,
                    ans_m,
                    question,
                    subject_id,
                    zh,
                    raw_checker=raw_bare_checker,
                    problem_context=problem_context,
                )
                if inst_res is not None:
                    return inst_res
            ev = exp_m["si_value"]
            av = ans_m["si_value"]
            if isinstance(ev, Fraction) and isinstance(av, Fraction) and ev == av:
                # Special check: ruler reading must keep estimation digit if check_instrument_reading
                if bare_checker == "check_instrument_reading":
                    inst_res = _handle_instrument_reading(
                        exp_s, ans_s, exp_m, ans_m, question, subject_id, zh
                    )
                    if (
                        inst_res is not None
                        and inst_res.passed is False
                        and inst_res.misconception_code
                        == _pick_jphys_code(
                            "jp_reading_parallax_div_err", "jp_balance_scale_mass_err"
                        )
                    ):
                        return inst_res
                return _sv_ok(
                    "stem_physics",
                    f"物理量与单位精确匹配（{exp_m['unit'] or '无量纲'}）。",
                    exp_s,
                    ans_s,
                )
            ev_f = float(ev)
            av_f = float(av)
            if strictness_profile == "university":
                rel_tol = 1e-4
            elif strictness_profile == "junior":
                rel_tol = 2e-3
            else:
                rel_tol = 5e-4 if exp_m["unit_family"] == "pressure" else 1e-3
            if _si_values_match(exp_m, ans_m, rel_tol):
                return _sv_ok(
                    "stem_physics",
                    f"物理量与单位等价（误差 {abs(ev_f - av_f):.2e}）。",
                    exp_s,
                    ans_s,
                )

        # Handler dispatch for detailed misconception diagnosis
        handler = _PHYSICS_HANDLERS.get(bare_checker)
        if handler is not None:
            res = _invoke_handler(handler)
            if res is not None:
                return res
        res = _check_physics_misconception(
            raw_bare_checker, exp_s, ans_s, exp_m, ans_m, question, subject_id, zh
        )
        if res is not None:
            return res

    # 4. Symbolic physics expression equivalence fallback (e.g. F*cos(theta), v0*t + 1/2*a*t^2)
    sym_eq = _check_symbolic_physics_equiv(exp_s, ans_s)
    if sym_eq is True:
        return _sv_ok("stem_physics", "物理符号表达式等价。", exp_s, ans_s)

    # 4b. HS specialized handler dispatch for tuples, wave multi-solutions, SI unit decompositions & symbolic traps
    if bare_checker in _HS_CONTEXT_HANDLERS:
        handler = _PHYSICS_HANDLERS.get(bare_checker)
        if handler is not None:
            res = _invoke_handler(handler)
            if res is not None:
                return res

    # 4c. General multi-part / multi-solution physics tuple fallback (`2 s, 4 s` vs `2 s和4 s`)
    tup_res = _verify_phys_tuple_pair(exp_s, ans_s, raw_bare_checker, subject_id, zh)
    if tup_res is not None:
        return tup_res

    # 5. Domain-specific qualitative / discrete label checker
    qual_res = _verify_qualitative_physics_checker(
        bare_checker, exp_s, ans_s, subject_id=subject_id, zh=zh
    )
    if qual_res is not None:
        return qual_res

    # 5b. Explicit interval / inequality / real-set fallback (e.g. `(-oo, 15]`, `(-∞, 15]`)
    if _EXPLICIT_INTERVAL_OR_REL_RE.search(exp_s):
        iv_e, name_e = _named_interval(exp_s)
        iv_a, name_a = _named_interval(ans_s)
        if iv_e is not None and iv_a is not None and not (name_e and name_a and name_e != name_a):
            import sympy as sp

            try:
                if (
                    iv_e == iv_a
                    or _simplify_checked(iv_e.symmetric_difference(iv_a)) == sp.EmptySet
                ):
                    return _sv_ok("stem_physics", "区间/集合表示完全等价。", exp_s, ans_s)
            except Exception:
                pass

    # 6. Normalized string equality fallback
    ne = _strip_latex_phys(exp_s).replace(" ", "")
    na = _strip_latex_phys(ans_s).replace(" ", "")
    if _safe_text_match(ne, na):
        return _sv_ok("stem_physics", "物理表述一致。", exp_s, ans_s)

    return _make_phys_fail(
        _default_error_code(raw_bare_checker, subject_id),
        f"物理作答与参考答案不一致（期望 {exp_s}，实际 {ans_s}）。",
        subject_id=subject_id,
        checker=raw_bare_checker,
        zh=zh,
    )


def verify_physics_steps(
    steps: list[str],
    *,
    expected_answer: str = "",
    question: str = "",
    subject_id: str = "",
    checker: str = "",
    language: str = "zh",
    strictness_profile: Literal["junior", "senior", "university"] | None = None,
) -> dict[str, Any] | None:
    """Check multi-step physics reasoning for common step-level misconceptions."""
    zh = (language or "zh").startswith("zh")
    errors: list[dict[str, Any]] = []
    q_low = question or ""
    if not _bounded_step_batch(steps):
        return None
    non_empty_indices = [i for i, s in enumerate(steps) if str(s or "").strip()]
    verified_indices: set[int] = set()

    for idx, step in enumerate(steps):
        st = str(step or "").strip()
        if not st:
            continue

        # Kinetic work-energy theorem without net work / mixing individual vs net work
        if (
            ("动能定理" in st or "W=" in st)
            and ("合外力" not in st and "总功" not in st)
            and any(k in q_low for k in ("多力", "合力", "摩擦力"))
        ):
            if "仅" in st or "只有重力" in st:
                errors.append(
                    {
                        "step_index": idx,
                        "error_type": "hp_fbd_missing_force"
                        if subject_id != "j_phys"
                        else "jp_work_zero_perp_miss",
                        "detail": "受力分析或功的计算疑似遗漏摩擦力或其他外力。",
                    }
                )

        # Unconverted km/h directly plugged into m/s kinematics without /3.6
        if ("km/h" in st or "千米每小时" in st) and (
            "m/s^2" in st or "m/s²" in st or "a=" in st or "v=" in st
        ):
            if "3.6" not in st and "/3.6" not in st and "÷3.6" not in st and "1000/3600" not in st:
                errors.append(
                    {
                        "step_index": idx,
                        "error_type": "jp_speed_unit_unconverted",
                        "detail": "步骤中出现 km/h 与 m/s² 混用且未见 3.6 单位换算。",
                    }
                )

        # Incline sin/cos blatant swap when vertical component / along-slope stated
        if (
            "斜面" in q_low
            and ("沿斜面" in st or "下滑力" in st)
            and "cos" in st
            and "sin" not in st
            and "支持力" not in st
            and "N=" not in st
        ):
            errors.append(
                {
                    "step_index": idx,
                    "error_type": "hp_incline_sin_cos_swap",
                    "detail": "沿斜面的重力分力应使用 mg*sinθ，而非 cosθ。",
                }
            )

        # Parallel resistance direct addition trap
        if (
            ("并联" in st or "并联" in q_low)
            and re.search(r"R\s*[=_总]?\s*=\s*R_?1\s*\+\s*R_?2", st)
            and "/" not in st
        ):
            errors.append(
                {
                    "step_index": idx,
                    "error_type": "jp_parallel_r_sum_trap",
                    "detail": "并联总电阻应满足 1/R = 1/R1 + 1/R2，不能直接相加。",
                }
            )

        # Junior step rules:
        # 1) Non-column liquid pressure p = G/S
        if (
            ("液体压强" in q_low or "容器底" in q_low)
            and any(k in q_low for k in ("广口", "缩口", "锥形", "梯形"))
            and re.search(r"p\s*=\s*G\s*/\s*S", st.replace(" ", ""))
        ):
            errors.append(
                {
                    "step_index": idx,
                    "error_type": "jp_liquid_pressure_area",
                    "detail": "非柱形容器液体对底面压强必须用 p=ρgh，不能用 p=G/S。",
                }
            )

        # 2) Floating object plugging V_disp = V_obj
        if "漂浮" in q_low and re.search(
            r"V_?\s*(?:排|disp)\s*=\s*V_?\s*(?:物|obj)", st.replace(" ", "")
        ):
            errors.append(
                {
                    "step_index": idx,
                    "error_type": "jp_buoyancy_v_disp_mix",
                    "detail": "物体漂浮时未完全浸没，V排 < V物，不能直接代入 V排 = V物。",
                }
            )

        # 3) Arithmetic mean average speed (v1+v2)/2
        if "平均速度" in q_low and re.search(
            r"=\s*\(\s*v_?1\s*\+\s*v_?2\s*\)\s*/\s*2", st.replace(" ", "")
        ):
            errors.append(
                {
                    "step_index": idx,
                    "error_type": "jp_avg_speed_arith_mean",
                    "detail": "平均速度必须按 v̄ = s总/t总 计算，不能取两段速度算术平均 (v1+v2)/2。",
                }
            )

        # 4) Non-pure resistance motor applying Q = U^2*t/R
        if any(k in q_low for k in ("电动机", "非纯电阻")) and re.search(
            r"Q\s*=\s*U\^?2\s*\*?\s*t\s*/\s*R", st.replace(" ", "")
        ):
            errors.append(
                {
                    "step_index": idx,
                    "error_type": "jp_joule_non_pure_r_err",
                    "detail": "电动机工作时属于非纯电阻电路，不能用 Q = U²t/R 计算电热，只能用 Q = I²Rt。",
                }
            )

        # 5) 1 atm water heating final temperature > 100 °C unclamped
        if (
            "水" in q_low and ("标准大气压" in q_low or "1 atm" in q_low or "1.013" in q_low)
        ) and any(k in q_low for k in ("吸热", "加热", "末温")):
            m_temp = re.search(r"(?:t|末温)\s*=\s*(\d+(?:\.\d+)?)\s*(?:°C|℃)", st)
            if m_temp:
                try:
                    if float(m_temp.group(1)) > 100.0:
                        errors.append(
                            {
                                "step_index": idx,
                                "error_type": "jp_specific_heat_dt_err",
                                "detail": "1 标准大气压下水沸腾后温度保持 100℃ 不变，计算末温超过 100℃ 未截断。",
                            }
                        )
                except ValueError:
                    pass

        # Mechanical/heat efficiency > 100% claim in step
        eff_m = re.search(r"(?:η|eta|效率)\s*=\s*(\d+(?:\.\d+)?)\s*%", st)
        if eff_m:
            try:
                if float(eff_m.group(1)) > 100.0:
                    errors.append(
                        {
                            "step_index": idx,
                            "error_type": "jp_mech_efficiency_err"
                            if "机械" in q_low
                            else "jp_heat_engine_eff_err",
                            "detail": "效率计算结果超过 100%，违背能量守恒与实际机械/热机限制。",
                        }
                    )
            except ValueError:
                pass

        # Brake stop overshoot check: t > t_stop = v0 / |a| plugged directly into kinematics
        if any(k in q_low for k in ("刹车", "制动", "匀减速", "停下", "停止")):
            # Extract v0 (m/s) and |a| (m/s^2) from question and prior steps
            ctx_blob = _strip_latex_phys(
                q_low + "\n" + "\n".join(str(s or "") for s in steps[: idx + 1])
            )
            m_v0 = re.search(r"(?:v_?0|初速度[^0-9]*)\s*=?\s*(\d+(?:\.\d+)?)\s*m/s", ctx_blob)
            m_a = re.search(r"(?:a|加速度[^0-9\-]*)\s*=?\s*-?(\d+(?:\.\d+)?)\s*m/s\^?2", ctx_blob)
            if m_v0 and m_a:
                v0_val = float(m_v0.group(1))
                a_val = abs(float(m_a.group(1)))
                if a_val > 0:
                    t_stop = v0_val / a_val
                    # Detect t > t_stop plugged into x = ... or t = ...
                    st_clean = _strip_latex_phys(st)
                    t_matches = re.findall(r"(?:t\s*=|\*)\s*(\d+(?:\.\d+)?)\s*(?:s|\b)", st_clean)
                    if any(float(tv) > t_stop + 1e-6 for tv in t_matches) and (
                        "x=" in st_clean.replace(" ", "")
                        or "s=" in st_clean.replace(" ", "")
                        or "位移" in st
                        or "路程" in st
                        or "v=" in st_clean.replace(" ", "")
                    ):
                        if "停止" not in st and "t_停" not in st and "stop" not in st.lower():
                            errors.append(
                                {
                                    "step_index": idx,
                                    "error_type": "hp_brake_stop_overshoot",
                                    "detail": f"刹车过程在 t_停 = v0/a = {t_stop:g} s 时已静止，不能将 t > {t_stop:g} s 直接代入位移/速度公式。",
                                }
                            )
                            continue
            # Direct negative velocity result in braking step (v = ... = -10 m/s)
            if ("v=" in st.replace(" ", "") or "末速度" in st) and re.search(
                r"=\s*-\d+(?:\.\d+)?\s*(?:m/s)?", _strip_latex_phys(st)
            ):
                errors.append(
                    {
                        "step_index": idx,
                        "error_type": "hp_brake_stop_overshoot",
                        "detail": "刹车问题出现负速度，说明所取时间已超过实际停车时间 t_停 = v0/a。",
                    }
                )
                continue

    # Final step vs expected_answer cross-check if expected_answer provided
    if expected_answer and non_empty_indices and not errors:
        last_idx = non_empty_indices[-1]
        last_nonempty = str(steps[last_idx] or "").strip()
        if parse_quantity_with_unit_meta(last_nonempty) is not None:
            fin = verify_physics_answer(
                expected_answer,
                last_nonempty,
                question=question,
                checker=checker,
                subject_id=subject_id,
                language=language,
            )
            if fin.passed is False and fin.misconception_code:
                errors.append(
                    {
                        "step_index": last_idx,
                        "error_type": fin.misconception_code,
                        "detail": str((fin.details or {}).get("message") or fin.zero_spoiler_hint),
                    }
                )
            elif fin.passed is True:
                verified_indices.add(last_idx)

    if not errors:
        verified_all = bool(non_empty_indices) and len(verified_indices) == len(non_empty_indices)
        if not verified_all:
            return None

    if subject_id == "j_phys":
        for err in errors:
            if str(err.get("error_type", "")).startswith("hp_"):
                err["error_type"] = _default_error_code(checker, "j_phys")

    earliest = errors[0]["step_index"] if errors else None
    return {
        "all_valid": earliest is None,
        "verified_all": earliest is None,
        "earliest_error_step": (earliest + 1) if earliest is not None else None,
        "earliest_error_index": earliest,
        "earliest_error_text": str(steps[earliest]) if earliest is not None else "",
        "errors": errors,
        "misconception_code": errors[0]["error_type"] if errors else "",
        "verification_tier": "stem_physics",
        "details": errors[0]["detail"]
        if errors
        else ("物理推导步骤校验通过。" if zh else "Physics steps verified."),
    }
