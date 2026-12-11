"""Targeted integration tests for Wave 3 Phase 3.2 closed cross-track seams."""

from __future__ import annotations

import json
import os
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import pytest

from deeptutor.api.routers.audio_overview import _ABBREV_BEFORE_DOT_RE
from deeptutor.api.routers.practice.ecosystem_routes import SamplePackInstallRequest
from deeptutor.reading import formula_repair, ocr_bucket_calibrator
from deeptutor.services.diagnostics.sqlite_preflight import SUPPORTED_STORE_VERSIONS
from deeptutor.services.rag.document_primitives import RetrievalBundle


def test_ocr_bucket_calibrator_cache_invalidates_on_mtime_and_thresholds_present(
    tmp_path: Path,
) -> None:
    cal_file = tmp_path / "ocr_cal.json"
    payload_v1 = {"status": "calibrated", "schema_version": 1, "buckets": {"math_dense": {"scale": 1.0}}}
    cal_file.write_text(json.dumps(payload_v1), encoding="utf-8")

    ocr_bucket_calibrator.clear_ocr_calibrator_cache()
    loaded_1 = ocr_bucket_calibrator.load_ocr_calibrator(cal_file)
    assert loaded_1 is not None

    payload_v2 = {"status": "calibrated", "schema_version": 1, "buckets": {"math_dense": {"scale": 1.25}}}
    cal_file.write_text(json.dumps(payload_v2), encoding="utf-8")
    stat = cal_file.stat()
    os.utime(cal_file, ns=(stat.st_atime_ns, stat.st_mtime_ns + 5_000_000))
    loaded_2 = ocr_bucket_calibrator.load_ocr_calibrator(cal_file)
    assert loaded_2 is not None
    assert loaded_2["buckets"]["math_dense"]["scale"] == pytest.approx(1.25)

    thresholds = ocr_bucket_calibrator.get_region_review_thresholds()
    assert isinstance(thresholds, dict)
    assert len(thresholds) > 0


def test_formula_repair_supports_v2_gbdt_and_tall_region_hook() -> None:
    artifact = {
        "status": "calibrated",
        "model_generation": "v2_gbdt",
        "models": {
            "page_22d": {
                "model_type": "ovr_shallow_gbdt_v2",
                "feature_names": ["total_chars"],
                "classes": ["clean", "scan_empty", "garbled_text", "formula_review"],
                "base_scores": [0.0, 0.0, 0.0, 4.0],
                "class_trees": {"clean": [], "scan_empty": [], "garbled_text": [], "formula_review": []},
            }
        },
    }
    assert hasattr(formula_repair, "detect_anomalous_formula_regions")
    with patch.object(ocr_bucket_calibrator, "load_ocr_calibrator", return_value=artifact):
        result = formula_repair.classify_page_visual_need(text="Let $x = 1$.")
        assert result == "formula_review"


def test_ecosystem_sample_pack_request_accepts_sync2_packs() -> None:
    req1 = SamplePackInstallRequest(pack_id="kuttler-linalg-ch1-3")
    req2 = SamplePackInstallRequest(pack_id="orcca-algebra-quadratics-ch7-9")
    assert req1.pack_id == "kuttler-linalg-ch1-3"
    assert req2.pack_id == "orcca-algebra-quadratics-ch7-9"


def test_sqlite_preflight_registers_wave3_store_versions() -> None:
    assert SUPPORTED_STORE_VERSIONS["pdf_region_patches"] == 1
    assert SUPPORTED_STORE_VERSIONS["zotero_sync"] == 1
    assert SUPPORTED_STORE_VERSIONS["citation_stance"] == 1


def test_audio_abbrev_regex_and_retrieval_bundle_fallback_reason() -> None:
    assert _ABBREV_BEFORE_DOT_RE.search("e.") is not None
    assert _ABBREV_BEFORE_DOT_RE.search("i.") is not None
    bundle = RetrievalBundle(stage="vector_fallback", fallback_reason="vector_soft_timeout")
    assert bundle.fallback_reason == "vector_soft_timeout"
