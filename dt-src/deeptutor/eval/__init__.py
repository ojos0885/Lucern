"""Real-world, zero-synthetic-lies evaluation harness (WP-15 · RealEval)."""

from .real_eval import (
    RealEvalCase,
    RealEvalReport,
    format_real_eval_markdown,
    run_real_eval,
)

__all__ = [
    "RealEvalCase",
    "RealEvalReport",
    "format_real_eval_markdown",
    "run_real_eval",
]
