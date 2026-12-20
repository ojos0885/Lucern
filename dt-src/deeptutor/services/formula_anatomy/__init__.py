"""SymPy Interactive Formula Anatomy Card service package."""

from importlib import import_module
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from .cross_page_locator import (
        locate_formula_origins_in_material,
        locate_formula_origins_in_units,
    )
    from .service import analyze_formula_anatomy, clear_formula_anatomy_cache

from .schemas import (
    FormulaAnatomyRequest,
    FormulaAnatomyResponse,
    FormulaCrossPageOrigin,
    FormulaDerivationStep,
    FormulaQuadrantAnalogy,
    FormulaQuadrants,
    FormulaSpan,
    FormulaSymbolItem,
    FormulaSympyVerification,
    SympyCheckDetail,
)
from .sympy_sandbox import (
    latex_side_to_python,
    validate_formula_ast,
    verify_formula_with_sympy,
)
from .tokenizer import extract_formula_tokens, normalize_formula_latex

__all__ = [
    "FormulaAnatomyRequest",
    "FormulaAnatomyResponse",
    "FormulaCrossPageOrigin",
    "FormulaDerivationStep",
    "FormulaQuadrantAnalogy",
    "FormulaQuadrants",
    "FormulaSpan",
    "FormulaSymbolItem",
    "FormulaSympyVerification",
    "SympyCheckDetail",
    "analyze_formula_anatomy",
    "clear_formula_anatomy_cache",
    "extract_formula_tokens",
    "latex_side_to_python",
    "locate_formula_origins_in_material",
    "locate_formula_origins_in_units",
    "normalize_formula_latex",
    "validate_formula_ast",
    "verify_formula_with_sympy",
]


# The server can expose the wire schemas without installing the reader.
_READER_EXPORTS = {
    "locate_formula_origins_in_material": "cross_page_locator",
    "locate_formula_origins_in_units": "cross_page_locator",
    "analyze_formula_anatomy": "service",
    "clear_formula_anatomy_cache": "service",
}


def __getattr__(name: str):
    target = _READER_EXPORTS.get(name)
    if not target:
        raise AttributeError(name)
    value = getattr(import_module("." + target, __name__), name)
    globals()[name] = value
    return value
