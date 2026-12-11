"""Load the verified first-run workbooks shipped with the application."""

import json
from pathlib import Path

from deeptutor.reading.extract import Extraction, PreparedPdf
from deeptutor.reading.models import OutlineEntry, UnitReference


def prepared_workbook(asset: Path) -> PreparedPdf:
    data = json.loads(asset.with_suffix(".pages.json").read_text(encoding="utf8"))
    return PreparedPdf(
        data["sha256"],
        Extraction(
            units=tuple(data["units"]),
            unit="page",
            extractor=data["extractor"],
            has_raw_view=True,
            render_mode="pdf",
            title=data["title"],
            outline=tuple(OutlineEntry.from_dict(row) for row in data["outline"]),
            unit_refs=tuple(UnitReference.from_dict(row) for row in data["unit_refs"]),
            scan_empty_pages=tuple(data["scan_empty_pages"]),
            garbled_text_pages=tuple(data["garbled_text_pages"]),
            formula_review_pages=tuple(data["formula_review_pages"]),
        ),
    )
