"""Home resume uses the persisted medium and location for the current account."""

import json
from pathlib import Path

import pytest

from deeptutor import reading
from deeptutor.api.contracts.continue_learning import ContinueLearningResponse, ReadingResume
from deeptutor.api.routers.dashboard import _continue_reading
from deeptutor.multi_user import learning_access
from deeptutor.reading import ReadingCatalogStore, ReadingPosition, ReadingStore


@pytest.fixture
def library(tmp_path, monkeypatch):
    catalog, store = ReadingCatalogStore(tmp_path), ReadingStore(tmp_path)
    monkeypatch.setattr(reading, "ReadingCatalogStore", lambda: catalog)
    monkeypatch.setattr(reading, "ReadingStore", lambda: store)
    monkeypatch.setattr(learning_access, "current_learning_policy", lambda: None)
    return catalog, store


def add(library, key, mode, unit, *, duration=0, count=5):
    catalog, store = library
    data = store.ingest_units(
        key,
        filename=key,
        units=["Sample"] * count,
        unit=unit,
        render_mode=mode,
        raw_data=b"source fixture",
    )
    catalog.upsert_material(
        material_id=key,
        content_id=key,
        filename=key,
        title=key,
        source_kind="youtube" if mode == "video" else "file",
        render_mode=mode,
        duration_seconds=duration,
        status="ready",
    )
    return catalog.create_workspace(key, [data.material_id]).workspace_id


@pytest.mark.parametrize(
    ("anchor", "duration", "expected"),
    [
        ("#t=64", 748, 64),
        ("#t=0", 0, 0),
        ("#t=64.75", 0, 64.75),
        ("#t=748", 748, 748),
        ("#t=749", 748, None),
        ("#t=-1", 0, None),
        ("#t=nan", 0, None),
        ("", 0, None),
        ("#page=3", 0, None),
        ("#t=" + "9" * 310, 0, None),
    ],
)
def test_media_anchor_is_the_only_source_of_seconds(library, anchor, duration, expected):
    group = add(library, "aaaaaaaa", "video", "segment", duration=duration)
    library[1].save_position(
        "aaaaaaaa", ReadingPosition(locator=3, percentage=0.42, source_anchor=anchor)
    )
    card = ReadingResume.model_validate(_continue_reading())
    assert card.workspace_id == group and card.material.render_mode == "video"
    assert card.material.page == 3 and card.material.total_pages == 5 and card.saved_at
    if expected is None:
        assert card.progress is None
    else:
        assert card.progress.model_dump() == {
            "kind": "time",
            "seconds": expected,
            "duration_seconds": duration or None,
            "source": "saved_playback",
        }


def test_library_import_is_distinct_from_a_saved_page(library, monkeypatch):
    catalog, store = library
    assert _continue_reading() is None
    group = add(library, "aaaaaaaa", "pdf", "page")
    unread = _continue_reading()
    assert unread["saved_at"] is unread["progress"] is None
    store.save_position("aaaaaaaa", ReadingPosition(locator=3))
    add(library, "bbbbbbbb", "video", "segment")
    catalog.upsert_material(
        content_id="cccccccc",
        material_id="cccccccc",
        filename="failed.pdf",
        title="Failed",
        source_kind="file",
        status="failed",
    )
    card = ReadingResume.model_validate(_continue_reading())
    assert card.workspace_id == group and card.material.render_mode == "pdf"
    assert card.progress.model_dump() == {
        "kind": "page",
        "page": 3,
        "total_pages": 5,
        "source": "saved_reader",
    }
    monkeypatch.setattr(
        learning_access,
        "current_learning_policy",
        lambda: {"reading": {"material_ids": ["bbbbbbbb"]}},
    )
    assert _continue_reading()["material"]["material_id"] == "bbbbbbbb"
    monkeypatch.setattr(
        learning_access, "current_learning_policy", lambda: {"reading": {"material_ids": []}}
    )
    assert _continue_reading() is None


def test_legacy_position_belongs_only_to_original_material(library, tmp_path):
    catalog, store = library
    add(library, "aaaaaaaa", "audio", "segment")
    (tmp_path / "aaaaaaaa" / "position.json").write_text(
        json.dumps({"locator": 2, "source_anchor": "#t=20", "updated_at": 123})
    )
    catalog.upsert_material(
        material_id="rm_abcdef123456",
        content_id="aaaaaaaa",
        filename="other",
        title="Other",
        source_kind="audio",
        render_mode="audio",
        status="ready",
    )
    assert store.saved_position("rm_abcdef123456") is None
    card = _continue_reading()
    assert card["material"]["material_id"] == "aaaaaaaa" and card["saved_at"] == 123
    assert card["progress"]["seconds"] == 20
    store.save_position("aaaaaaaa", ReadingPosition(locator=3, source_anchor="#t=45"))
    assert _continue_reading()["progress"]["seconds"] == 45


def test_non_page_material_retains_its_own_units(library):
    add(library, "aaaaaaaa", "text", "slide")
    library[1].save_position("aaaaaaaa", ReadingPosition(locator=2))
    progress = ReadingResume.model_validate(_continue_reading()).progress
    assert progress.model_dump() == {
        "kind": "unit",
        "unit": "slide",
        "locator": 2,
        "total_units": 5,
        "source": "saved_reader",
    }


def test_chat_only_account_has_no_reading_card(library, monkeypatch):
    add(library, "aaaaaaaa", "pdf", "page")
    monkeypatch.setattr(
        learning_access,
        "current_learning_policy",
        lambda: {"allowed_surfaces": ["chat"], "reading": {"material_ids": ["*"]}},
    )
    assert _continue_reading() is None


def test_published_v01_examples_match_the_response_schema():
    fixture = Path(__file__).resolve().parents[2] / "web/contracts/examples/continue-learning.json"
    examples = json.loads(fixture.read_text(encoding="utf8"))
    for example in examples.values():
        response = ContinueLearningResponse.model_validate(example)
        assert response.model_dump() == example


def test_unreadable_catalog_entry_does_not_hide_a_valid_resume(library, tmp_path):
    catalog, store = library
    add(library, "aaaaaaaa", "pdf", "page")
    store.save_position("aaaaaaaa", ReadingPosition(locator=3))
    for broken in ("legacy_placeholder", "bbbbbbbb"):
        catalog.upsert_material(
            material_id=broken,
            content_id=broken,
            filename="old",
            title="Old",
            source_kind="file",
            status="ready",
        )
    directory = tmp_path / "bbbbbbbb"
    directory.mkdir(exist_ok=True)
    (directory / "position.json").write_bytes(b"\xff")
    assert _continue_reading()["material"]["material_id"] == "aaaaaaaa"
    (directory / "position.json").write_text(json.dumps({"locator": 1, "updated_at": 4000000000}))
    assert _continue_reading()["progress"]["page"] == 3
