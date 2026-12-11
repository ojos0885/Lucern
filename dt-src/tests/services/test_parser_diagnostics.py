"""Parser availability is a metadata probe and must match the doctor's reported health."""

import importlib.metadata

import pytest

from deeptutor.services.diagnostics import local_doctor, parser_diagnostics


@pytest.mark.parametrize("missing", [None, "module:pypdf", "module:pypdfium2", "version:pypdf", "version:pypdfium2"])
def test_pdf_backend_requires_both_distributions_and_module_specs(monkeypatch, tmp_path, missing):
    versions = {"pypdfium2": "5.10.1", "pypdf": "6.0.0"}

    def find_spec(name):
        return object() if name in versions and missing != f"module:{name}" else None

    def version(name):
        if missing == f"version:{name}":
            raise importlib.metadata.PackageNotFoundError(name)
        return versions[name]

    monkeypatch.setattr(parser_diagnostics.importlib.util, "find_spec", find_spec)
    monkeypatch.setattr(parser_diagnostics.importlib.metadata, "version", version)
    result = parser_diagnostics.detect_optional_parser_plugins()
    core = next(row for row in result["plugins"] if row["required"])
    assert core["id"] == "pdf_backend"
    assert all("install_command" not in row for row in result["plugins"])
    assert core["installed"] is (missing is None)
    assert result["installed_ids"] == (["pdf_backend"] if missing is None else [])
    assert core["version"] == ("pypdfium2 5.10.1, pypdf 6.0.0" if missing is None else "")
    native_chain = ["pdfbackend_toc_and_layout_fingerprint", "pdfbackend_vector_text"] if missing is None else []
    assert result["active_fallback_chain"] == [*native_chain, "on_demand_targeted_vision_ocr"]

    snapshot = local_doctor.run_local_doctor_self_heal_and_snapshot(
        tmp_path / "doctor.sqlite", apply_safe_heal=False, rerank_health={"state": "unconfigured"}
    )
    assert snapshot["sqlite"]["healthy"]
    assert snapshot["parser_plugins_installed"] == result["installed_ids"]
    assert snapshot["overall_status"] == ("healthy" if missing is None else "attention_needed")
