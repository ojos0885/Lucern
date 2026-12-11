"""Offline headless OCR services (local RapidLaTeXOCR ONNX + loopback Umi-OCR)."""

from __future__ import annotations

from deeptutor.services.ocr.formula_onnx import (
    balance_math_delimiters,
    is_local_formula_ocr_available,
    recognize_formula_png,
    unload_formula_onnx_engine,
)
from deeptutor.services.ocr.umi_ocr import (
    DEFAULT_UMI_OCR_URL,
    UMI_OCR_ENV_VAR,
    extract_ocr_markdown,
    get_ocr_capabilities,
    probe_umi_ocr,
    recognize_image_via_umi_ocr,
    validate_umi_ocr_url,
)

__all__ = [
    "DEFAULT_UMI_OCR_URL",
    "UMI_OCR_ENV_VAR",
    "balance_math_delimiters",
    "extract_ocr_markdown",
    "get_ocr_capabilities",
    "is_local_formula_ocr_available",
    "probe_umi_ocr",
    "recognize_formula_png",
    "recognize_image_via_umi_ocr",
    "unload_formula_onnx_engine",
    "validate_umi_ocr_url",
]
