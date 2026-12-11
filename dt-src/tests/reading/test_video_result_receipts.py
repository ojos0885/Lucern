from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace

import pytest

from deeptutor.capabilities.reading.tools import ReadMaterialTool
from deeptutor.notes.doc_store import CoWriterStorage
from deeptutor.reading import ReadingCatalogStore, ReadingStore, UnitReference, render_units
from deeptutor.reading.models import MaterialNotFound, ReadingError, ReadingUpgradeConflict
from deeptutor.reading.video_citations import cited_times, link_article, source_path
from deeptutor.reading.video_results import _request_snapshot, project_result
from deeptutor.reading.video_study import prepare_source
from deeptutor.services.path_service import PathService


@pytest.fixture
def library(tmp_path, monkeypatch):
    monkeypatch.setenv("DEEPTUTOR_HOME", str(tmp_path))
    PathService.reset_instance()
    store, catalog = ReadingStore(), ReadingCatalogStore()

    def create(key="abcd" * 4, extractor="youtube-captions", stamps=("00:02", "00:09")):
        refs = [
            UnitReference(locator=i, title=stamp, source_href=f"#t={int(stamp[-2:])}")
            for i, stamp in enumerate(stamps, 1)
        ]
        material = store.ingest_units(
            key,
            filename="lesson.vtt",
            units=["Alpha passage.", "Beta passage."],
            unit="segment",
            render_mode="video",
            extractor=extractor,
            unit_refs=refs,
        )
        catalog.register_manifest(material)
        group = catalog.create_workspace("Lesson", [key])
        return key, group.workspace_id, material.revision

    yield create
    PathService.reset_instance()


def bound(mid, wid, rev, kind="article"):
    binding = {"material_id": mid, "video_task": kind, "video_revision": rev, "video_turn_id": "t"}
    return {
        "_material_id": mid,
        "_reading_workspace_id": wid,
        "_reading_binding": binding,
        "_video_session_id": "s",
    }


@pytest.mark.asyncio
async def test_selected_revision_and_no_subtitles(library):
    mid, wid, rev = library()
    other, other_w, _ = library("b" * 16, extractor="youtube-no-captions")
    assert prepare_source(mid, wid, None) == rev
    with pytest.raises(ReadingUpgradeConflict):
        prepare_source(mid, wid, rev + 1)
    with pytest.raises(ReadingError):
        prepare_source(other, other_w, None)
    with pytest.raises(ReadingError):
        prepare_source(mid, other_w, rev)
    failed = await ReadMaterialTool().execute(locators="all", **bound(mid, wid, rev + 1))
    assert not failed.success and not failed.metadata


@pytest.mark.asyncio
async def test_single_citation_article_replay_and_race(library):
    mid, wid, rev = library()
    args = bound(mid, wid, rev)
    read = await ReadMaterialTool().execute(locators="1", **args)
    assert read.success and read.metadata["video_times"] == {"2": 1}
    storage = CoWriterStorage()
    first = storage.create_document(
        title="Note", content="Claim [00:02].", creation_key="video-article:t"
    )
    note_id = first.id
    storage.update_document(note_id, content="Learner edit")
    with ThreadPoolExecutor(2) as pool:
        ids = list(
            pool.map(
                lambda _: storage.create_document(
                    title="Duplicate", content="Overwrite", creation_key="video-article:t"
                ).id,
                range(2),
            )
        )
    assert ids == [note_id, note_id] and storage.load_document(note_id).content == "Learner edit"
    assert len(storage.list_documents()) == 1


@pytest.mark.asyncio
async def test_same_second_and_truncated_cue(library):
    mid, wid, rev = library(stamps=("00:02", "00:02"))
    read = await ReadMaterialTool().execute(locators="all", **bound(mid, wid, rev))
    assert read.success and not read.metadata["video_times"]
    result = render_units(ReadingStore(), mid, "all", max_chars=15)
    assert result.truncated and result.partial_locator == 2


p = source_path("group", "sid", "video", 2, "")
snap = {
    "readingMaterialId": "video",
    "readingMaterialRevision": 2,
    "readingWorkspaceId": "group",
    "config": {"video_study_task": "points"},
}


def evidence(locators=(1, 2), partial=None, revision=2, count=3):
    return {
        "type": "tool_result",
        "metadata": {
            "tool": "read_material",
            "tool_metadata": {
                "material_id": "video",
                "material_revision": revision,
                "video_path": p,
                "video_times": {"2": 1, "9": 2},
                "video_total_segments": count,
                "locators": list(locators),
                "partial_locator": partial,
            },
        },
    }


def project(events, status="completed", snapshot=snap, load=lambda _: None):
    return project_result(
        events,
        turn={"status": status, "id": "t", "session_id": "sid"},
        snapshot=snapshot,
        current_revision=3,
        scope="",
        load_article=load,
    )


def test_only_public_answer_and_evidence_from_exact_source():
    data = project(
        [
            {"type": "thinking", "content": "secret"},
            {"type": "content", "content": "I will read it."},
            evidence(partial=2),
            evidence((3,), revision=1),
            {
                "type": "content",
                "content": "internal",
                "metadata": {"call_id": "internal", "call_kind": "prepass"},
            },
            {
                "type": "content",
                "content": "<think>hidden</think>Conditional probability [00:02]. Unknown [00:59].",
            },
        ]
    )
    assert data.coverage.status == "partial" and data.coverage.complete_segments == 1
    assert (
        data.coverage.partial_segments == [2] and data.revision == 2 and data.current_revision == 3
    )
    assert data.answer.startswith("Conditional probability") and [
        c.locator for c in data.citations
    ] == [1]
    assert data.citations[0].href.endswith("&at=2&cue=1")
    full = project([evidence(partial=2), evidence((2, 3))])
    assert full.coverage.status == "complete" and not full.coverage.partial_segments
    with pytest.raises(MaterialNotFound):
        project([], snapshot={**snap, "readingMaterialRevision": None})


@pytest.mark.parametrize("status", ["queued", "running", "cancelled", "failed"])
def test_nonfinal_result_never_exposes_partial_generation(status):
    data = project([evidence(), {"type": "content", "content": "Partial response."}], status)
    assert data.answer == "" and data.article_id is None and not data.citations


def test_saved_article_is_read_through_the_current_user_store():
    note_id = "a" * 32
    content = "A saved explanation [00:02]."
    events = [
        evidence(),
        {
            "type": "tool_result",
            "metadata": {"tool": "write_note", "tool_metadata": {"video_article_id": note_id}},
        },
        {"type": "content", "content": "Saved."},
    ]
    snapshot = {**snap, "config": {"video_study_task": "article"}}
    data = project(
        events, snapshot=snapshot, load=lambda _: SimpleNamespace(content=content, id=note_id)
    )
    assert (
        data.article_id == note_id
        and data.answer.startswith("A saved explanation")
        and len(data.citations) == 1
    )
    assert project(events, snapshot=snapshot).article_id is None


def test_forged_and_code_links_do_not_count_as_evidence():
    proof = {"path": p, "times": {"2": 1}}
    text = f"Inline code `[00:02]({p}&at=2&cue=1)`, wrong [00:02]({p}&at=2&cue=2)."
    assert not cited_times(link_article(text, proof), proof)
    assert "cue=2" not in link_article(text, proof)


@pytest.mark.asyncio
async def test_legacy_receipts_do_not_borrow_another_request():
    class Store:
        async def get_messages(self, session):
            return [{"role": "user", "metadata": {"turn_id": "old", "requestSnapshot": snap}}]

    assert await _request_snapshot(Store(), "sid", "old") == snap
    assert await _request_snapshot(Store(), "sid", "new") is None


def test_article_binding_uses_the_admitted_turn_identity():
    from deeptutor.capabilities.reading.capability import ReadingCapability
    from deeptutor.core.context import TurnRuntimeContext, UnifiedContext

    context = UnifiedContext(
        session_id="s",
        user_message="Save",
        runtime=TurnRuntimeContext(turn_id="real-turn"),
        config_overrides={"video_study_task": "article"},
        metadata={"reading_material_id": "a" * 16, "reading_material_revision": 4},
    )
    binding = ReadingCapability().augment_kwargs("read_material", {}, context)["_reading_binding"]
    assert binding["video_turn_id"] == "real-turn" and binding["video_revision"] == 4


@pytest.mark.asyncio
async def test_stopped_before_user_message_has_durable_source(tmp_path, library, monkeypatch):
    from deeptutor.reading.video_results import get_video_result
    from deeptutor.services import session
    from deeptutor.services.session.sqlite_store import SQLiteSessionStore

    mid, wid, revision = library()
    store = SQLiteSessionStore(tmp_path / "early.sqlite3")
    session_id = await store.reserve_submission("once", "hash", None)
    turn = await store.create_turn(session_id, "immersive_reading", submission_id="once")
    source = {
        "readingMaterialId": mid,
        "readingMaterialRevision": revision,
        "readingWorkspaceId": wid,
        "config": {"video_study_task": "points"},
    }
    await store.append_turn_event(
        turn["id"],
        {"type": "session", "source": "turn_runtime", "metadata": {"video_study_source": source}},
    )
    await store.update_turn_status(turn["id"], "cancelled")
    assert await store.get_turn_request_snapshot(session_id, turn["id"]) is None
    retry = await store.begin_turn(
        session_id, "immersive_reading", submission_id="once", retry_terminal=False
    )
    assert retry["id"] == turn["id"] and retry["status"] == "cancelled"
    monkeypatch.setattr(session, "get_session_store", lambda: store)
    result = await get_video_result(mid, turn["id"])
    assert result.status == "cancelled" and result.answer == ""
    with pytest.raises(MaterialNotFound):
        await get_video_result("c" * 16, turn["id"])
