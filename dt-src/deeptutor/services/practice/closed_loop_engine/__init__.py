"""TARN Core Closed-Loop Learning Engine package (decomposed in R74 P1.4).

Submodules:
- ``pedagogy``: pedagogy mode, intent classification, prompt blocks & schema.
- ``llm_helpers``: LLM JSON calling, blind-solver verification & excerpt loaders.
- ``diagnostics``: blindspot radar, prerequisite root-cause, FIRe credit & mastery sync.
- ``micro_checks``: turn micro-checks, transfer challenges, step diagnosis & placement.
- ``capture_and_remediation``: annotation-to-card, sprint recall, micro-remediation & ledger.
- ``course_bootstrap``: full-PDF TOC spine & one-stop course bootstrap.
- ``rubric_and_staging``: subjective rubric grading, turn capture, briefs & auto-staged cards.
"""

from __future__ import annotations

from deeptutor.tarn_core._facade import export_submodule_symbols, install_facade_module

from . import (
    capture_and_remediation,
    course_bootstrap,
    diagnostics,
    llm_helpers,
    mastery_placement,
    micro_checks,
    pedagogy,
    rubric_and_staging,
    staging_ops,
    subjective_grading,
)

_SUBMODULES = (
    pedagogy,
    llm_helpers,
    diagnostics,
    micro_checks,
    mastery_placement,
    capture_and_remediation,
    course_bootstrap,
    rubric_and_staging,
    subjective_grading,
    staging_ops,
)
__all__ = export_submodule_symbols(globals(), _SUBMODULES)
install_facade_module(__name__, _SUBMODULES)
