"""Check the shipped PDF bytes, not only the precomputed reading units."""

from __future__ import annotations

from dataclasses import replace
import hashlib
import io
from pathlib import Path

from pypdf import PdfReader, PdfWriter
import pytest

from deeptutor.api.routers import reading
from deeptutor.reading import ReadingCatalogStore, ReadingStore
from deeptutor.reading.page_render import render_studio_region_png
from deeptutor.reading.region_patches import detect_and_list_page_patches
from deeptutor.services.pdf_backend import open_pdf_bytes, pypdf_ops
from deeptutor.services.practice import sample_packs as samples
from deeptutor.services.session.sqlite_store import SQLiteSessionStore


@pytest.mark.parametrize("pack_id", samples.OPEN_EXPERIENCE_CHAPTER_IDS)
@pytest.mark.parametrize("language", ["zh", "en"])
def test_rendered_chapter_matches_real_pages_and_localized_metadata(
    pack_id: str, language: str
) -> None:
    spec = samples.OPEN_EXPERIENCE_CHAPTERS[pack_id]
    data, prepared, digest = samples._render_experience_chapter_pdf(spec, zh=language == "zh")
    assert digest == prepared.sha256 == hashlib.sha256(data).hexdigest()
    copy = PdfReader(io.BytesIO(data))
    assert len(copy.pages) == len(prepared.extraction.units) == spec["page_count"]
    assert copy.metadata.title == spec[f"title_{language}"]
    assert copy.metadata.subject == f"lucern:{language}"
    src = Path(samples.__file__).parent / "assets" / "experience_chapters" / spec["asset_pdf"]
    original = PdfReader(io.BytesIO(src.read_bytes()))
    with open_pdf_bytes(data) as rendered:
        assert rendered.page_count == len(original.pages)
    for page, before in zip(copy.pages, original.pages, strict=True):
        assert page.mediabox == before.mediabox
        assert page.get_contents().get_data() == before.get_contents().get_data()


@pytest.mark.asyncio
@pytest.mark.parametrize("pack_id", samples.OPEN_EXPERIENCE_CHAPTER_IDS)
async def test_previously_installed_empty_chapter_opens_without_replacing_original_or_study_state(
    pack_id: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def old_export(_path: Path, metadata: dict[str, str]) -> bytes:
        with PdfWriter() as empty:
            empty.add_metadata(metadata)
            buf = io.BytesIO()
            empty.write(buf)
            return buf.getvalue()

    db = tmp_path / "sessions.db"
    SQLiteSessionStore(db)
    store = ReadingStore(tmp_path / "reading")
    catalog = ReadingCatalogStore(store.root)
    with monkeypatch.context() as context:
        context.setattr(pypdf_ops, "copy_with_metadata", old_export)
        pack = await samples.install_sample_pack(
            pack_id, db_path=db, reading_store=store, catalog=catalog, language="zh"
        )

    mid = pack["material_id"]
    annotations = store.annotations(mid)
    assert annotations
    saved = store.save_position(mid, replace(store.position(mid), locator=2))
    original = store.raw_path(mid)
    assert original is not None
    broken = original.read_bytes()
    assert not PdfReader(io.BytesIO(broken)).pages
    monkeypatch.setattr(reading, "_store", lambda: store)
    checked = []
    monkeypatch.setattr(reading, "assert_learning_material", checked.append)
    monkeypatch.setattr(reading, "_sync_account_material_if_needed", lambda *_: None)
    response = await reading.get_render(mid)
    assert response.media_type == "application/pdf"
    assert (
        len(PdfReader(str(response.path)).pages)
        == samples.OPEN_EXPERIENCE_CHAPTERS[pack_id]["page_count"]
    )
    assert Path((await reading.get_raw(mid)).path).read_bytes() == broken
    assert checked == [mid, mid]
    rendered = render_studio_region_png(mid, 2, clip_norm=(0.1, 0.2, 0.6, 0.7), dpi=96, store=store)
    assert rendered and rendered.startswith(b"\x89PNG")
    for locator in range(1, store.manifest(mid).unit_count + 1):
        result = detect_and_list_page_patches(store, mid, locator)
        assert result["locator"] == locator and result["material_id"] == mid
    assert original.read_bytes() == broken
    assert store.position(mid) == saved and store.annotations(mid) == annotations
    assert catalog.get_workspace(pack["workspace_id"]).tabs[0].material.material_id == mid

    # A small, even byte-identical upload without an installed chapter record is a user file.
    samples._write_manifest(store.root, {})
    assert Path((await reading.get_render(mid)).path) == original


def test_pdf_crop_supports_standalone_paths_and_respects_unavailable_render(tmp_path: Path) -> None:
    from types import SimpleNamespace

    from deeptutor.reading.image_occlusion import detect_pdf_crop_mask_boxes

    # The standalone diagram scorer only indexes real PDFs by path. It does
    # not install a reading workspace, nor can it resolve experience packs.
    spec = next(iter(samples.OPEN_EXPERIENCE_CHAPTERS.values()))
    pdf = Path(samples.__file__).parent / "assets" / "experience_chapters" / spec["asset_pdf"]
    adapter = SimpleNamespace(manifest=lambda _: SimpleNamespace(render_mode="pdf"))
    adapter.raw_path = lambda _: pdf
    crop = (0.0, 0.0, 1.0, 1.0)
    detected = detect_pdf_crop_mask_boxes(adapter, "diagram", 1, crop)
    assert detected["boxes"] and detected["tier"] == "vector_pdf"

    # A desktop render lookup remains authoritative even when the source
    # exists. Do not fall through to a real but unusable original.
    adapter.render_path = lambda _: None
    missing = detect_pdf_crop_mask_boxes(adapter, "diagram", 1, crop)
    assert missing["is_raster_fallback"] and not missing["boxes"]
    adapter.raw_path = lambda _: tmp_path / "bad.pdf"
    adapter.render_path = lambda _: pdf
    assert detect_pdf_crop_mask_boxes(adapter, "diagram", 1, crop) == detected
