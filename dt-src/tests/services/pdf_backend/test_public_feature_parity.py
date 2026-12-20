"""Separate native text/layout parity from the versioned OCR classifier snapshots."""

import hashlib
import json
from pathlib import Path

import pytest

from deeptutor.reading.formula_repair import classify_page_visual_need
from deeptutor.reading.ocr_bucket_calibrator import (
    extract_ocr_page_features_14d,
    extract_ocr_page_features_22d,
    predict_ocr_bucket,
)
from deeptutor.services.pdf_backend import open_pdf

_ROOT = Path(__file__).resolve().parents[3]
# Seven unchanged PDF fixtures, 19 pages. The native page hashes were read
# independently with the old backend. The classifier now uses the v2 22D
# artifact (2026.12.v7.s2d) and a corrected legacy isolated-CJK feature.
_REFERENCES = json.loads(Path(__file__).with_name("public_pages_v2.json").read_text("utf-8"))


def _digest(records):
    canonical = json.dumps(
        records, sort_keys=True, separators=(",", ":"), ensure_ascii=False
    ).encode("utf-8")
    return hashlib.sha256(canonical).hexdigest()


@pytest.mark.parametrize(
    ("reference", "expected"), _REFERENCES.items(), ids=[Path(k).stem for k in _REFERENCES]
)
def test_public_native_page_records(reference, expected):
    path = _ROOT / reference
    assert hashlib.sha256(path.read_bytes()).hexdigest() == expected["source_sha256"]
    pages, records, calibrated = [], [], []
    with open_pdf(path) as document:
        for index, page in enumerate(document, 1):
            text = page.extract_text()
            drawings = page.drawing_count()
            has_images = bool(page.image_count())
            raw = {
                "path": reference,
                "page": index,
                "text": text,
                "drawings": drawings,
                "has_images": has_images,
            }
            legacy_text = text
            if reference == "tests/fixtures/lightrag_bridge/original.pdf":
                # PDFium joins same-row table cells. Require the exact pairings,
                # then reconstruct just these two legacy cell separators.
                table = "Engine Path\nLightRAG Native"
                assert text.count(table) == 1
                legacy_text = text.replace(table, "Engine\nPath\nLightRAG\nNative")
            pages.append({**raw, "text": legacy_text})
            options = {"image_area_ratio": 0.15 if has_images else 0.0, "drawings_count": drawings}
            features = extract_ocr_page_features_14d(text, **options)
            full = extract_ocr_page_features_22d(text, **options)
            assert len(features) == 14 and len(full) == 22
            prediction = predict_ocr_bucket(full)
            assert prediction is not None
            assert sum(prediction[1].values()) == pytest.approx(1, abs=0.00001)
            calibrated.append((full, prediction))
            records.append(
                {
                    **raw,
                    "features": features,
                    "probabilities": predict_ocr_bucket(features),
                    "bucket": classify_page_visual_need(
                        text, has_images=has_images, drawings_count=drawings
                    ),
                }
            )
    assert _digest(pages) == expected["legacy_pages_sha256"]
    assert [row["bucket"] for row in records] == expected["buckets"]
    assert _digest(records) == expected["features14_sha256"]
    assert _digest(calibrated) == expected["features22_sha256"]
