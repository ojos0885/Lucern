"""Temporary, disposable course data. The same label deliberately occurs twice."""

from __future__ import annotations

from types import SimpleNamespace

from fastapi import FastAPI
from fastapi.testclient import TestClient
import pytest

from deeptutor.api.routers import course_study, courses
from deeptutor.reading.store import ReadingStore
from deeptutor.services.course_study.store import StudyStore
from deeptutor.services.courses import CourseService
from deeptutor.services.storage.sqlite_conn import checkpoint_and_close_sqlite_pool

PAPER_A = [
    "Cover",
    "1. Signals [8 points]\nGiven g(t) = f(1 - 2t).",
    "Part a. Determine its fundamental period. (3 marks)",
    "Part b. Reconstruct the graph shown below. (5 marks)",
    "Graphic and axes on the continuation page.",
    "2. Energy [4 points]\nFind its energy.",
]
PAPER_B = ["1. Signals [8 points]\nWhich filter?", "2. Energy [4 points]\nFind its energy."]


@pytest.fixture(name="study_exam")
def isolated_study(tmp_path, monkeypatch):
    service = CourseService(tmp_path / "courses")
    course = service.create(name="Signal processing")
    reader = ReadingStore(tmp_path / "reading")
    links = []
    for i, (role, year, pages) in enumerate(
        [
            ("paper", 2011, PAPER_A),
            ("paper", None, PAPER_B),
            ("paper", 2011, PAPER_A),
            ("assignment", None, ["1. Stability. Is this stable?"]),
            ("solution", None, ["Teaching key. KEEP_ANSWER_HIDDEN"]),
            ("rubric", None, ["Check the signs. KEEP_RUBRIC_HIDDEN"]),
            ("lecture", None, ["Sampling and aliasing"]),
        ]
    ):
        record = reader.ingest_units(
            f"aaaabc{i:02d}",
            filename="Signals.md",
            title="Signals",
            units=pages,
            unit="page",
        )
        links.append(
            dict(material_id=record.material_id, revision=record.revision, role=role, year=year)
        )
    app = FastAPI()
    app.include_router(courses.router, prefix="/api/courses")
    monkeypatch.setattr(
        course_study, "StudyStore", lambda cid: StudyStore(cid, courses=service, reader=reader)
    )
    endpoint = f"/api/courses/{course.id}/study"
    sources = [dict(material_id=item["material_id"], revision=item["revision"]) for item in links]
    with TestClient(app) as client:
        response = client.put(
            endpoint, json=dict(request_id="create", base_version=0, materials=links)
        )
        assert response.status_code == 200, response.text

        def preview(i=0):
            response = client.post(endpoint + "/papers/preview", json=sources[i])
            assert response.status_code == 200, response.text
            return response.json()

        def prepare(i=0, *, figures=True):
            draft = preview(i)
            for q in draft["items"]:
                q["checked"] = True
                q["method"] = q["method"] or "Test method"
                if figures and q["needs_figure"]:
                    q["regions"][-1]["kind"] = "figure"
            return dict(
                request_id=f"verify{i}",
                base_version=draft["version"],
                revision=draft["revision"],
                fingerprint=draft["fingerprint"],
                items=draft["items"],
                change="Checked against the original",
            )

        def url(i=0):
            return endpoint + "/papers/" + links[i]["material_id"]

        def confirm(i=0, body=None):
            resp = client.put(url(i), json=body or prepare(i))
            assert resp.status_code == 200, resp.text
            return resp.json()

        yield SimpleNamespace(
            client=client,
            url=endpoint,
            reader=reader,
            service=service,
            course=course,
            links=links,
            sources=sources,
            preview=preview,
            prepare=prepare,
            confirm=confirm,
            paper_url=url,
            store=StudyStore(course.id, courses=service, reader=reader),
        )
    checkpoint_and_close_sqlite_pool(tmp_path)
