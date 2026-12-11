import hashlib
from pathlib import Path

import pytest

from deeptutor.reading import ReadingStore
from deeptutor.reading.models import ReadingError
from deeptutor.services.practice import sample_packs
from deeptutor.services.practice.sample_pack_assets import prepared_workbook


@pytest.mark.parametrize("key", sorted(sample_packs.SAMPLE_PACK_SPECS))
@pytest.mark.parametrize("language", ("en", "zh"))
def test_bundled_pdf_reuses_exact_pages_and_verifies_source(tmp_path, monkeypatch, key, language):
    original = Path(sample_packs.__file__).with_name("assets") / f"{key}-{language}.pdf"
    prepared = prepared_workbook(original)
    store = ReadingStore(tmp_path / "reading")
    monkeypatch.setattr(
        "deeptutor.reading.store.extract_material",
        lambda *args, **kwargs: pytest.fail("Reparsed bundled PDF."),
    )
    stored = store.ingest(original, prepared_pdf=prepared)
    assert stored.material_id == hashlib.sha256(original.read_bytes()).hexdigest()[:16]
    assert (
        tuple(store.unit_text(stored.material_id, n) for n in (1, 2, 3))
        == prepared.extraction.units
    )
    assert (
        sample_packs.SAMPLE_PACK_SPECS[key][f"starter_highlight_{language}"][0]
        in prepared.extraction.units[0]
    )
    other = original.with_name(f"{key}-{'zh' if language == 'en' else 'en'}.pdf")
    with pytest.raises(ReadingError, match="does not match"):
        store.ingest(other, prepared_pdf=prepared)
