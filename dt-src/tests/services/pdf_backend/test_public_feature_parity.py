"""Compare seven public PDFs against the complete, pre-migration page records."""

import hashlib
import json
from pathlib import Path

import pytest

from deeptutor.reading.formula_repair import classify_page_visual_need
from deeptutor.reading.ocr_bucket_calibrator import (
    extract_ocr_page_features_14d,
    predict_ocr_bucket,
)
from deeptutor.services.pdf_backend import open_pdf

_ROOT = Path(__file__).resolve().parents[3]
_PRACTICE = "deeptutor/services/practice/assets/"
# SHA-256 of each document's canonical, ordered af5d718 records, including actual text,
# classifier inputs, bucket and probability values. The reference covers all 19 pages.
_REFERENCES = {
    _PRACTICE
    + "exam_cert-en.pdf": "ecf62ebfa664653cc88e9cd7b24b5f1debe7010ff5ae900089c04f88ea1b2b7f",
    _PRACTICE
    + "exam_cert-zh.pdf": "ed962d9d3918b5f96367ecec51c7dad6d1f1562a11d31d521d519e90e416e9c7",
    _PRACTICE
    + "humanities_reading-en.pdf": "dd56bd3a9e43091392c0f4277aa1d05ecd654099ead8ff9a68e0feff4c02d721",
    _PRACTICE
    + "humanities_reading-zh.pdf": "9b6373894d63a394df65d68584981ece40e78b85641a0bbbdf3d731ff1825ff0",
    _PRACTICE
    + "stem_math-en.pdf": "f2fe535d45f84bc385972fe11687561844454a0bf943a9c2efa4a9eaf2901bc9",
    _PRACTICE
    + "stem_math-zh.pdf": "ea5aa28dfdeb993281497f615fddecea375f61a937df1a395cafe9ad41575490",
    "tests/fixtures/lightrag_bridge/original.pdf": "40a298f437dddfa3b19019392c8da3c169c576f1f0cf05be82be5975098ec6ea",
}


@pytest.mark.parametrize(
    ("reference", "digest"), _REFERENCES.items(), ids=map(lambda p: Path(p).stem, _REFERENCES)
)
def test_public_native_page_records(reference, digest):
    records = []
    with open_pdf(_ROOT / reference) as document:
        for index, page in enumerate(document, 1):
            text = page.extract_text()
            drawings = page.drawing_count()
            has_images = bool(page.image_count())
            features = extract_ocr_page_features_14d(
                text, image_area_ratio=0.15 if has_images else 0.0, drawings_count=drawings
            )
            records.append(
                {
                    "path": reference,
                    "page": index,
                    "text": text,
                    "drawings": drawings,
                    "has_images": has_images,
                    "features": features,
                    "probabilities": predict_ocr_bucket(features),
                    "bucket": classify_page_visual_need(
                        text, has_images=has_images, drawings_count=drawings
                    ),
                }
            )
    canonical = json.dumps(
        records, sort_keys=True, separators=(",", ":"), ensure_ascii=False
    ).encode("utf-8")
    assert hashlib.sha256(canonical).hexdigest() == digest
