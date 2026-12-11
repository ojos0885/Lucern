from __future__ import annotations

import sys
from types import ModuleType, SimpleNamespace

import pytest

from deeptutor.services.parsing.engines.docling import local_worker
from deeptutor.services.parsing.engines.docling.config import DoclingConfig


class _StubConverter:
    def __init__(self, format_options=None):
        self.format_options = format_options or {}


def _install_docling_stubs(monkeypatch: pytest.MonkeyPatch, pipeline_options_factory=None) -> None:
    docling_mod = ModuleType("docling")
    conv_mod = ModuleType("docling.document_converter")
    dm_mod = ModuleType("docling.datamodel")
    base_mod = ModuleType("docling.datamodel.base_models")
    opt_mod = ModuleType("docling.datamodel.pipeline_options")

    conv_mod.DocumentConverter = _StubConverter
    conv_mod.PdfFormatOption = lambda *, pipeline_options: SimpleNamespace(
        pipeline_options=pipeline_options
    )
    base_mod.InputFormat = SimpleNamespace(PDF="pdf")
    opt_mod.PdfPipelineOptions = pipeline_options_factory or (lambda: SimpleNamespace())

    monkeypatch.setitem(sys.modules, "docling", docling_mod)
    monkeypatch.setitem(sys.modules, "docling.document_converter", conv_mod)
    monkeypatch.setitem(sys.modules, "docling.datamodel", dm_mod)
    monkeypatch.setitem(sys.modules, "docling.datamodel.base_models", base_mod)
    monkeypatch.setitem(sys.modules, "docling.datamodel.pipeline_options", opt_mod)


def test_docling_defaults_keep_heavy_enrichments_disabled() -> None:
    cfg = DoclingConfig()
    assert cfg.do_formula_enrichment is False
    assert cfg.do_picture_classification is False
    assert cfg.do_picture_description is False


def test_missing_pipeline_options_require_a_compatible_docling_install(monkeypatch) -> None:
    _install_docling_stubs(monkeypatch)
    monkeypatch.setitem(sys.modules, "docling.datamodel.pipeline_options", None)
    with pytest.raises(ImportError):
        local_worker._build_converter(do_ocr=False, do_table_structure=False)


def test_requested_enrichments_reach_the_converter(monkeypatch) -> None:
    _install_docling_stubs(monkeypatch)
    converter = local_worker._build_converter(
        do_ocr=False,
        do_table_structure=True,
        do_formula_enrichment=True,
        do_picture_classification=True,
        do_picture_description=True,
    )
    options = converter.format_options["pdf"].pipeline_options
    assert (
        options.do_formula_enrichment
        and options.do_picture_classification
        and options.do_picture_description
    )


def test_enrichment_setup_failure_never_silently_changes_requested_output(monkeypatch) -> None:
    def broken():
        raise ValueError("unsupported option API")

    _install_docling_stubs(monkeypatch, pipeline_options_factory=broken)
    with pytest.raises(local_worker.ParserError, match="requested enrichments"):
        local_worker._build_converter(
            do_ocr=False, do_table_structure=True, do_formula_enrichment=True
        )
