"""A saved clip reuses the normal note review on every read (kanban board stripped to side branch)."""

from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace
from urllib.parse import parse_qs, urlsplit

import pytest

from deeptutor.notes.doc_store import get_co_writer_storage
from deeptutor.notes.review import due_cards, grade_card
from deeptutor.reading import ReadingCatalogStore, ReadingStore, UnitReference
from deeptutor.reading.models import MaterialNotFound, ReadingError, ReadingUpgradeConflict
from deeptutor.reading.video_clips import clip_destinations
from deeptutor.services.path_service import PathService


@pytest.fixture
def source(tmp_path, monkeypatch):
    monkeypatch.setenv("DEEPTUTOR_HOME", str(tmp_path))
    PathService.reset_instance()
    store, catalog = ReadingStore(), ReadingCatalogStore()
    mid = "deaf" * 4
    manifest = store.ingest_units(
        mid,
        filename="lesson.vtt",
        title="条件概率",
        unit="segment",
        units=["Given A", "Blue marbles", "Four outcomes"],
        render_mode="video",
        extractor="youtube-captions",
        unit_refs=[
            UnitReference(locator=i, title=f"00:{sec:02d}", source_href=f"#t={sec}")
            for i, sec in enumerate((2, 11, 20), 1)
        ],
    )
    catalog.register_manifest(manifest)
    group = catalog.create_workspace("Week", [mid])
    yield SimpleNamespace(
        mid=mid,
        group=group.workspace_id,
        revision=manifest.revision,
        store=store,
        catalog=catalog,
    )
    PathService.reset_instance()


def select(source, start=1, end=1, target=None, group=None, revision=None):
    return clip_destinations(
        source.mid, revision or source.revision, start, end, group or source.group, target
    )


def test_review_shares_live_status_with_existing_modules(source):
    row = select(source)
    assert row.review is None and row.board is None
    assert row.source.end_source == "next_cue" and row.source.end_seconds == 11
    review = select(source, target="review").review
    assert review.status == "saved"
    storage = get_co_writer_storage()
    due = due_cards(storage)
    assert (
        len(due) == 1 and due[0]["back"] == "Given A" and due[0]["source_href"] == row.source.href
    )
    assert due[0]["card_id"] == review.card_id
    assert review.href == f"/co-writer/{review.page_id}?dt_workspace=#{due[0]['block_id']}"
    marked = grade_card(storage, review.page_id, review.card_id, True)
    current = select(source)
    assert current.board is None and current.review.status == "scheduled"
    assert current.review.due_at == marked["due_at"] and not due_cards(storage)
    storage.delete_document(review.page_id)
    current = select(source)
    assert current.review is None
    assert source.store.unit_text(source.mid, 1) == "Given A"


def test_same_clip_in_two_collections_and_concurrent_replays(source):
    other = source.catalog.create_workspace("Second", [source.mid]).workspace_id

    def save(group):
        return select(source, target="review", group=group).review

    with ThreadPoolExecutor(4) as pool:
        results = list(pool.map(save, [source.group, other, other, source.group]))
    assert len({(x.page_id, x.card_id) for x in results}) == 1
    assert len(due_cards(get_co_writer_storage())) == 1
    a = select(source, 2, 2, "review")
    b = select(source, 2, 3, "review")
    assert a.review.page_id == b.review.page_id == results[0].page_id
    assert len({a.review.card_id, b.review.card_id, results[0].card_id}) == 3
    assert b.source.end_seconds is None and b.source.end_source == "unknown"


def test_saved_links_follow_content_scope_across_reading_collections(source, monkeypatch):
    from deeptutor.services.workspace import context

    monkeypatch.setattr(context, "current_workspace_id", lambda: "study-group")
    other = source.catalog.create_workspace("Another collection", [source.mid]).workspace_id
    a = select(source, target="review")
    b = select(source, target="review", group=other)
    assert a.review.href == b.review.href
    assert urlsplit(b.source.href).path.endswith("/" + other)
    for url in (b.source.href, b.review.href):
        assert parse_qs(urlsplit(url).query)["dt_workspace"] == ["study-group"]
    doc = get_co_writer_storage().load_document(b.review.page_id)
    assert urlsplit(b.review.href).fragment == doc.blocks[0]["id"]


def test_scope_range_revision_and_real_timing(source):
    wrong = source.catalog.create_workspace("Unrelated", []).workspace_id
    for target in ("review", None):
        with pytest.raises(MaterialNotFound):
            select(source, target=target, group=wrong)
        with pytest.raises(ReadingUpgradeConflict):
            select(source, target=target, revision=9)
        with pytest.raises(ReadingError):
            select(source, 3, 2, target)
    assert not due_cards(get_co_writer_storage())
    from deeptutor.reading.media_jobs import MediaJobService

    changed = MediaJobService(source.store).apply(
        source.mid,
        [{"start": 5.3, "end": 8.4, "text": "new wording"}],
        source.revision,
        "imported-captions",
    )
    row = select(source, 1, 1, "review", revision=changed["revision"])
    assert (
        row.source.start_seconds == 5.3
        and row.source.end_seconds == 8.4
        and row.source.end_source == "caption"
    )
    assert f"rev={changed['revision']}" in row.source.href
    assert "&at=5.3&cue=1" in row.source.href
    assert due_cards(get_co_writer_storage())[0]["back"] == "new wording"
    with pytest.raises(ReadingUpgradeConflict):
        select(source)


def test_resave_preserves_a_block_converted_by_its_owner(source):
    review = select(source, target="review").review
    storage = get_co_writer_storage()
    doc = storage.load_document(review.page_id)
    edited = {"id": doc.blocks[0]["id"], "type": "paragraph", "content": "自己的笔记"}
    storage.update_document(doc.id, blocks=[edited], expected_revision=doc.revision)
    assert select(source).review is None
    with pytest.raises(ReadingUpgradeConflict):
        select(source, target="review")
    assert storage.load_document(doc.id).blocks[0]["type"] == "paragraph"
