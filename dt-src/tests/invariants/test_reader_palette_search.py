"""Desktop palette hits must point into the current copy of an allowed textbook."""

from __future__ import annotations

from urllib.parse import parse_qs, urlsplit

import pytest

from deeptutor.api.routers import reading
from deeptutor.reading import ReadingStore
from deeptutor.reading.catalog_store import ReadingCatalogStore
from deeptutor.reading.fts_index import FTS_DB_FILENAME, ReadingFtsIndex

MID = "4829e737eb6dc6c4"
OTHER = "abcdefabcded1234"


@pytest.fixture()
def library(tmp_path, monkeypatch):
    store = ReadingStore(tmp_path)
    catalog = ReadingCatalogStore(tmp_path)
    pages = [f"Exercise {i} on tangent lines" for i in range(1, 351)]
    pages[24] = "Cavalieri sections and a formula y=x+1"
    pages[339] = "A" * 290 + " 高斯散度定理和 Gauss-Ostrogradsky Divergence Theorem."
    for mid, text in [(MID, pages), (OTHER, ["private text Ostrogradsky 高斯散度定理"] * 32)]:
        manifest = store.ingest_units(mid, filename=mid + ".pdf", units=text, unit="page")
        catalog.register_manifest(manifest)
    folder = catalog.create_workspace("Calculus", [MID])
    monkeypatch.setattr(reading, "_store", lambda: store)
    monkeypatch.setattr(reading, "_catalog", lambda: catalog)
    monkeypatch.setattr(reading, "_material_allowed", lambda mid: mid == MID)
    return store, folder


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "term,page", [("Cavalieri", 25), ("Ostrogradsky", 340), ("高斯散度定理", 340)]
)
async def test_scope_before_ranking_and_open_the_matching_page(library, term, page):
    _, folder = library
    result = await reading.search_reading_content(term, limit=1)
    assert len(result["hits"]) == 1
    hit = result["hits"][0]
    assert hit["material_id"] == MID and hit["page"] == page
    assert term in hit["snippet"] and "private" not in hit["snippet"]
    link = urlsplit(hit["href"])
    assert link.path == "/learning/reading/" + folder.workspace_id
    assert parse_qs(link.query)["unit"] == [str(page)]
    assert parse_qs(link.query)["material"] == [MID]


@pytest.mark.asyncio
async def test_stale_or_partial_fts_hits_never_replace_the_source_text(library):
    store, _ = library
    index = ReadingFtsIndex(store.root / FTS_DB_FILENAME)
    index.index_material_units(
        material_id=MID, title="Old", revision="earlier", units=[(340, "ObsoletePage")]
    )
    assert not (await reading.search_reading_content("ObsoletePage", limit=2))["hits"]
    hits = (await reading.search_reading_content("y=x+1", limit=2))["hits"]
    assert len(hits) == 1 and hits[0]["page"] == 25
    assert not (await reading.search_reading_content("private text", limit=2))["hits"]


@pytest.mark.asyncio
async def test_no_visible_books_skip_search_and_do_not_expose_documents(library, monkeypatch):
    monkeypatch.setattr(reading, "_material_allowed", lambda _: False)
    assert (await reading.search_reading_content("private text", limit=3)) == {"hits": []}
