"""Inspect installed document parsers without importing an optional reading module."""

from __future__ import annotations

import importlib.metadata
import importlib.util
from typing import Any

_OPTIONAL_PARSER_SPECS: tuple[dict[str, Any], ...] = (
    {
        "id": "pdf_backend",
        "name": "Built-in PDF reader",
        "module_names": ("pypdfium2", "pypdf"),
        "estimated_size_mb": 10,
        "best_for": "Reads PDF text and bookmarks and renders pages.",
        "required": True,
    },
    {
        "id": "rapidocr",
        "name": "RapidOCR (ONNX Offline CN/EN OCR)",
        "module_names": ("rapidocr_onnxruntime", "rapidocr"),
        "distribution": "rapidocr-onnxruntime",
        "estimated_size_mb": 45,
        "best_for": "Zero-API offline OCR on 400-page Chinese/English scanned textbooks",
        "required": False,
    },
    {
        "id": "docling",
        "name": "Docling (High-Precision Layout & Table Parser)",
        "module_names": ("docling",),
        "distribution": "docling",
        "estimated_size_mb": 650,
        "best_for": "Multi-column academic papers, complex tables & structured section trees",
        "required": False,
    },
    {
        "id": "mineru",
        "name": "MinerU (STEM LaTeX Formula & Textbook Parser)",
        "module_names": ("magic_pdf", "mineru"),
        "distribution": "mineru",
        "estimated_size_mb": 1200,
        "best_for": "Hardcore scanned math/physics textbooks with dense display equations",
        "required": False,
    },
    {
        "id": "colqwen25",
        "name": "ColQwen2.5 Visual Page Retriever (Optional)",
        "module_names": ("colpali_engine",),
        "distribution": "colpali-engine",
        "estimated_size_mb": 2400,
        "best_for": "End-to-end visual page late-interaction MaxSim recall without OCR bottlenecks",
        "required": False,
    },
)


def _has_module(name: str) -> bool:
    try:
        return importlib.util.find_spec(name) is not None
    except (ImportError, ValueError):
        return False


def _detect_parser(spec: dict[str, Any]) -> tuple[str, str]:
    names = spec["module_names"]
    if spec["id"] == "pdf_backend":
        # Both libraries are required. Read their package metadata without loading PDFium.
        if not all(_has_module(name) for name in names):
            return "", ""
        try:
            versions = [f"{name} {importlib.metadata.version(name)}" for name in names]
        except importlib.metadata.PackageNotFoundError:
            return "", ""
        return ", ".join(names), ", ".join(versions)

    module = next((name for name in names if _has_module(name)), "")
    if module:
        try:
            return module, importlib.metadata.version(spec["distribution"])
        except importlib.metadata.PackageNotFoundError:
            # An optional parser can still be importable from a source installation.
            return module, ""
    return "", ""


def detect_optional_parser_plugins() -> dict[str, Any]:
    """Report installed PDF tools and the available fallback chain without loading them."""
    plugins: list[dict[str, Any]] = []
    installed_ids: list[str] = []
    for spec in _OPTIONAL_PARSER_SPECS:
        found_mod, version = _detect_parser(spec)
        if found_mod:
            installed_ids.append(spec["id"])
        plugins.append(
            {
                "id": spec["id"],
                "name": spec["name"],
                "installed": bool(found_mod),
                "detected_module": found_mod,
                "version": version,
                "estimated_size_mb": spec["estimated_size_mb"],
                "best_for": spec["best_for"],
                "required": spec["required"],
            }
        )

    has_high_precision = any(
        p["installed"] for p in plugins if p["id"] in {"docling", "mineru", "rapidocr"}
    )
    has_colqwen = "colqwen25" in installed_ids
    fallback_chain = []
    if has_colqwen:
        fallback_chain.append("colqwen25_maxsim")
    elif "pdf_backend" in installed_ids:
        fallback_chain.append("pdfbackend_toc_and_layout_fingerprint")
    if any(i in installed_ids for i in ("mineru", "docling")):
        fallback_chain.append("mineru_or_docling")
    elif "pdf_backend" in installed_ids:
        fallback_chain.append("pdfbackend_vector_text")
    fallback_chain.append(
        "rapidocr_local" if "rapidocr" in installed_ids else "on_demand_targeted_vision_ocr"
    )
    return {
        "synergy_id": "SYN-33",
        "plugins": plugins,
        "installed_ids": installed_ids,
        "high_precision_ocr_ready": has_high_precision,
        "colqwen_visual_ready": has_colqwen,
        "active_fallback_chain": fallback_chain,
    }
