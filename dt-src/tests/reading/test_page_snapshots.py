from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
import hashlib
import json
from pathlib import Path
from types import SimpleNamespace
from uuid import uuid4

import pytest

from deeptutor.reading import page_snapshots as snapshots
from deeptutor.reading.models import (
    Annotation,
    ReadingError,
    ReadingUpgradeConflict,
    TextQuoteSelector,
)
from deeptutor.reading.store import ReadingStore
from tests._pdf_fixtures import PdfFixture


def make_book(tmp_path):
    source = tmp_path / "book.pdf"
    with PdfFixture() as doc:
        for text in ("First unique fact. Repeated fact.", "", "Last unique fact. Repeated fact."):
            page = doc.add_page()
            if text:
                page.text((60, 60), text)
        doc.save(source)
    store = ReadingStore(tmp_path / "reading")
    manifest = store.ingest(source)
    assert manifest.unit_count == 3
    return store, manifest.material_id


@pytest.fixture
def book(tmp_path):
    return make_book(tmp_path)


def apply(book, text="Corrected first fact.", revision=1, **kw):
    store, mid = book
    return snapshots.apply_page_text(
        store,
        mid,
        locator=1,
        text=text,
        expected_revision=revision,
        repair_id=kw.pop("repair_id", uuid4().hex),
        **kw,
    )


def test_page_revision_keeps_original_blank_page_and_old_citations(book):
    store, mid = book
    raw = store.raw_path(mid)
    original = hashlib.sha256(raw.read_bytes()).hexdigest()
    units = [store.unit_text(mid, p) for p in (1, 2, 3)]
    with raw.open("rb") as concurrent_reader:
        result = apply(book)
        assert concurrent_reader.read(4) == b"%PDF"
    assert result["revision"] == 2
    assert store.unit_text(mid, 1) == "Corrected first fact."
    assert [store.unit_text(mid, p) for p in (2, 3)] == units[1:]
    assert store.manifest(mid).unit_count == 3
    assert store.revision_unit_text(mid, 1, 1) == units[0]
    assert [row.revision for row in store.revisions(mid)] == [1]
    assert raw == store.raw_path(mid)
    assert hashlib.sha256(raw.read_bytes()).hexdigest() == original
    # Restore content by publishing a new revision, never by rewinding state.
    apply(book, units[0], revision=2)
    assert store.manifest(mid).revision == 3
    assert store.revision_unit_text(mid, 2, 1) == "Corrected first fact."
    assert store.unit_text(mid, 1) == units[0]


def test_publication_rejects_stale_candidates_and_is_idempotent(book):
    identity = uuid4().hex
    apply(book, repair_id=identity)
    assert apply(book, repair_id=identity)["already_applied"]
    with pytest.raises(ReadingUpgradeConflict):
        apply(book, "stale")
    assert book[0].unit_text(book[1], 1) == "Corrected first fact."


@pytest.mark.parametrize("point", ["start", "before_commit", "after_finalize"])
def test_cancel_does_not_change_the_live_page(book, point):
    store, mid = book
    old = store.unit_text(mid, 1)
    calls = 0

    def cancel():
        nonlocal calls
        calls += 1
        return calls >= {"start": 1, "before_commit": 2, "after_finalize": 3}[point]

    with pytest.raises(snapshots.PageRepairCancelled):
        apply(book, cancelled=cancel)
    assert store.manifest(mid).revision == 1
    assert store.unit_text(mid, 1) == old
    assert store.revisions(mid) == []


def test_failed_manifest_commit_can_resume_without_partial_live_state(book, monkeypatch):
    store, mid = book
    identity = uuid4().hex
    original = snapshots.atomic_write_json

    def failed(path, value):
        if Path(path) == store._dir(mid) / "manifest.json":
            raise OSError("simulated interrupted publication")
        return original(path, value)

    monkeypatch.setattr(snapshots, "atomic_write_json", failed)
    with pytest.raises(OSError):
        apply(book, repair_id=identity)
    assert store.manifest(mid).revision == 1
    monkeypatch.setattr(snapshots, "atomic_write_json", original)
    # A new instance after restart can publish the same complete candidate.
    apply((ReadingStore(store.root), mid), repair_id=identity)
    assert store.manifest(mid).revision == 2


def test_insufficient_space_keeps_live_material(book, monkeypatch):
    monkeypatch.setattr(snapshots.shutil, "disk_usage", lambda _: SimpleNamespace(free=1024))
    with pytest.raises(ReadingError, match="disk space"):
        apply(book)
    assert book[0].manifest(book[1]).revision == 1


def test_cross_instance_writer_cas_has_one_winner(book):
    store, mid = book

    def work(text):
        try:
            apply((ReadingStore(store.root), mid), text)
            return "applied"
        except ReadingUpgradeConflict:
            return "conflict"

    with ThreadPoolExecutor(2) as pool:
        results = list(pool.map(work, ["A", "B"]))
    assert sorted(results) == ["applied", "conflict"]
    assert store.manifest(mid).revision == 2


def test_annotations_are_reanchored_only_when_unambiguous_and_never_resurrected(book):
    store, mid = book
    for name, text in (
        ("unique", "Last unique fact."),
        ("ambiguous", "Repeated fact."),
        ("gone", "First unique fact."),
    ):
        store.save_annotation(
            mid,
            Annotation(
                annotation_id=name,
                locator=3 if name == "unique" else 1,
                quote=text,
                selectors=(TextQuoteSelector(exact=text),),
                note="Keep my note",
            ),
        )
    apply(book, "New content. Repeated fact.")
    rows = {r.annotation_id: r for r in store.annotations(mid)}
    assert (rows["unique"].resolution, rows["unique"].material_revision) == ("resolved", 2)
    assert rows["ambiguous"].resolution == "ambiguous"
    assert rows["gone"].resolution == "unresolved"
    assert all(r.note == "Keep my note" for r in rows.values())
    store.save_annotation(mid, replace(rows["unique"], note="An edit after publication"))
    assert (
        next(r for r in store.annotations(mid) if r.annotation_id == "unique").note
        == "An edit after publication"
    )
    store._state_path(mid, "annotations").unlink()
    assert ReadingStore(store.root).annotations(mid) == []
    apply(book, "Another correction", revision=2)
    assert store.annotations(mid) == []


def test_read_units_pins_revision_during_publication(book, monkeypatch):
    store, mid = book
    original = store.revision_unit_text
    called = False

    def interleaved(material, revision, locator):
        nonlocal called
        if not called:
            called = True
            apply(book)
        return original(material, revision, locator)

    monkeypatch.setattr(store, "revision_unit_text", interleaved)
    units, _ = store.read_units(mid, [1, 2, 3])
    assert "First unique fact." in units[0][1]
    assert store.unit_text(mid, 1) == "Corrected first fact."


def test_unrelated_full_refresh_cannot_discard_page_versions(book):
    apply(book)
    with pytest.raises(ReadingUpgradeConflict):
        book[0].ingest_units(book[1], filename="book.pdf", units=["overwrite"])
