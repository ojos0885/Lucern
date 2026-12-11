from types import SimpleNamespace

from fastapi import FastAPI
from fastapi.testclient import TestClient
import pytest

from deeptutor.api.routers import video_learning, voice
from deeptutor.api.routers.auth import _learning_surface_for_path
from deeptutor.multi_user import learning_access, paths
from deeptutor.notes.doc_store import CoWriterStorage
from deeptutor.reading.material_scope import assigned_reading_catalog
from deeptutor.services.path_service import PathService


@pytest.fixture
def selection(monkeypatch):
    selected = {"assigned"}
    monkeypatch.setattr(
        learning_access,
        "current_learning_policy",
        lambda: {"allowed_surfaces": ["reading"], "reading": {"material_ids": list(selected)}},
    )
    return selected


def test_assigned_video_is_available_and_other_video_is_declined(selection, monkeypatch):
    async def local_video(mid):
        return {"material_id": mid, "title": "Lecture"}

    monkeypatch.setattr(video_learning, "material_with_playback", local_video)
    app = FastAPI()
    app.include_router(video_learning.router, prefix="/api/video-learning")
    client = TestClient(app)
    assert client.get("/api/video-learning/materials/assigned").json()["title"] == "Lecture"
    assert client.get("/api/video-learning/materials/unassigned").status_code == 403
    assert client.get("/api/video-learning/materials/unassigned/notes").status_code == 403
    assert client.head("/api/video-learning/materials/unassigned/stream/1").status_code == 403


def test_citations_and_previously_saved_notes_follow_assignments_and_workspace(selection, tmp_path):
    a, b = (SimpleNamespace(material_id=mid) for mid in ("assigned", "unassigned"))
    catalog = assigned_reading_catalog(SimpleNamespace(list_materials=lambda: [a, b]))
    assert [m.material_id for m in catalog.list_materials()] == ["assigned"]
    selection.update(["unassigned"])
    notebooks = [CoWriterStorage(PathService(tmp_path / folder)) for folder in ("course", "other")]
    page = notebooks[0].create_document(content="[Reading](/learning/reading/unassigned?p=3)")
    personal = notebooks[0].create_document(content="My independent note")
    assert notebooks[0].load_document(page.id).id == page.id
    assert notebooks[1].load_document(page.id) is None
    selection.remove("unassigned")
    assert notebooks[0].load_document(page.id) is None
    assert [row.id for row in notebooks[0].list_documents()] == [personal.id]
    assert not notebooks[0].doc_exists(page.id)


def test_voice_daily_bound_is_shared_by_concurrent_calls_and_account_local(
    selection, monkeypatch, tmp_path
):
    from concurrent.futures import ThreadPoolExecutor

    from fastapi import HTTPException

    account_dir = [tmp_path / "first"]
    monkeypatch.setenv("DEEPTUTOR_LEARNER_DAILY_VOICE_CALLS", "2")
    monkeypatch.setattr(
        paths,
        "get_account_path_service",
        lambda: SimpleNamespace(get_settings_dir=lambda: account_dir[0]),
    )

    def call(_):
        try:
            voice._reserve_learner_voice_call()
            return 200
        except HTTPException as exc:
            return exc.status_code

    with ThreadPoolExecutor(max_workers=4) as pool:
        assert sorted(pool.map(call, range(4))) == [200, 200, 429, 429]
    account_dir[0] = tmp_path / "second"
    assert call(0) == 200
    for path in ("/api/voice/tts", "/api/reading/materials"):
        assert _learning_surface_for_path(path) == "reading"
    assert _learning_surface_for_path("/api/settings/video-learning") == ""
