from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
import json
from types import SimpleNamespace

from fastapi import FastAPI
from fastapi.testclient import TestClient
import pytest

from deeptutor.api.routers import course_study, courses
from deeptutor.reading.store import ReadingStore
from deeptutor.services.course_study import access
from deeptutor.services.course_study.store import StudyStore
from deeptutor.services.courses import CourseService
from deeptutor.services.storage.sqlite_conn import checkpoint_and_close_sqlite_pool


@pytest.fixture
def study(tmp_path, monkeypatch):
    service = CourseService(tmp_path / "courses")
    course = service.create(name="Signals and systems")
    other = service.create(name="A second course")
    reader = ReadingStore(tmp_path / "reading")
    links = []
    for index, (name, units) in enumerate(
        [
            (
                "Lecture",
                ["Impulse trains and units", "Aliasing is a frequency ambiguity.\nOnly selection."],
            ),
            ("Textbook", ["Aliasing has a second explanation in chapter two."]),
            ("Not chosen", ["Aliasing SECRET_UNSELECTED"]),
        ]
    ):
        manifest = reader.ingest_units(
            f"abcdef0{index}",
            filename="same-name.md",
            title=name,
            units=units,
        )
        links.append(
            {
                "material_id": manifest.material_id,
                "revision": manifest.revision,
                "role": "lecture" if index == 0 else "textbook",
            }
        )
    app = FastAPI()
    app.include_router(courses.router, prefix="/api/courses")
    monkeypatch.setattr(
        course_study, "StudyStore", lambda cid: StudyStore(cid, courses=service, reader=reader)
    )
    endpoint = f"/api/courses/{course.id}/study"
    with TestClient(app) as client:
        put = {"request_id": "attach", "base_version": 0, "materials": links}
        response = client.put(endpoint, json=put)
        assert response.status_code == 200, response.text
        yield SimpleNamespace(
            client=client,
            url=endpoint,
            links=links,
            put=put,
            reader=reader,
            service=service,
            course=course,
            other=other,
            sources=[{k: v for k, v in row.items() if k != "role"} for row in links],
        )
    checkpoint_and_close_sqlite_pool(tmp_path)


def test_only_selected_sources_are_used_and_receipts_are_revalidated(study, monkeypatch):
    s = study
    called = []

    async def local(prompt, **kwargs):
        called.append(prompt)
        return '{"explanation":"Compare the two definitions.","evidence":[{"number":2,"quote":"a second explanation in chapter two."}]}'

    monkeypatch.setattr("deeptutor.services.llm.complete", local)
    body = {"request_id": "look", "question": "Aliasing", "sources": s.sources[:2], "explain": True}
    url = s.url + "/consult"
    result = s.client.post(url, json=body)
    assert result.status_code == 200, result.text
    assert "SECRET_UNSELECTED" not in result.text and "SECRET_UNSELECTED" not in called[0]
    assert len(result.json()["matches"]) == 2
    assert [c["locator"] for c in result.json()["matches"]] == [2, 1]
    assert [c["title"] for c in result.json()["citations"]] == ["Textbook"]
    cited = result.json()["citations"][0]
    assert cited["quote"] == "a second explanation in chapter two."
    assert cited["offset"] == len("Aliasing has ")
    assert not result.json()["metering_complete"]
    assert s.client.post(url, json=body).json() == result.json()
    assert len(called) == 1
    assert s.client.post(url, json={**body, "question": "other"}).status_code == 409
    note_body = {
        "request_id": "n1",
        "lookup_id": "look",
        "text": "My example",
        "include_explanation": True,
    }
    note = s.client.post(s.url + "/notes", json=note_body).json()
    assert note["text"] == "My example" and note["explanation"] == "Compare the two definitions."
    assert s.client.post(s.url + "/notes", json={**note_body, "request_id": "n2"}).json() == note
    assert len(s.client.get(s.url).json()["notes"]) == 1
    overview = s.client.get(s.url, params={"overview": True})
    assert overview.status_code == 200 and "no-store" in overview.headers["cache-control"]
    projection = overview.json()
    assert projection["materials"] and not projection["notes"] and not projection["receipts"]
    assert not projection["outline"]["lessons"]
    assert "My example" not in overview.text
    # Selecting a different set for a new query does not rewrite the snapshot.
    response = s.client.post(
        url, json={**body, "request_id": "second", "sources": s.sources[:1], "explain": False}
    )
    assert len(response.json()["matches"]) == 1 and not response.json()["citations"]
    assert s.client.get(s.url).json()["notes"] == [note]
    assert len(called) == 1

    def deny(mid):
        if mid == s.links[1]["material_id"]:
            raise PermissionError

    monkeypatch.setattr(access, "assert_learning_material", deny)
    assert s.client.post(url, json=body).status_code == 403
    assert "My example" not in s.client.post(s.url + "/notes", json=note_body).text
    view = s.client.get(s.url)
    assert all(value not in view.text for value in ("Textbook", "My example", "Compare the two"))
    assert view.json()["notes"][0]["unavailable"]
    assert view.json()["materials"][1]["status"] == "unavailable"


def test_passage_scope_never_expands_to_neighbors_or_invalid_model_references(study, monkeypatch):
    s = study
    seen = []

    async def local(prompt, **kwargs):
        seen.append(prompt)
        return '{"explanation":"Unsupported answer","evidence":[{"number":9,"quote":"Only selection."}]}'

    monkeypatch.setattr("deeptutor.services.llm.complete", local)
    source = {**s.sources[0], "locator": 2, "quote": "Only selection."}
    body = {"request_id": "selected", "sources": [source], "question": "Explain", "explain": True}
    result = s.client.post(s.url + "/consult", json=body).json()
    assert result["matches"][0]["quote"] == source["quote"]
    assert (
        result["status"] == "unverified" and not result["explanation"] and not result["citations"]
    )
    assert "frequency ambiguity" not in seen[0] and "Impulse" not in seen[0]
    invalid = [
        ({"locator": 0}, 422),
        ({"locator": 100}, 422),
        ({"revision": 99}, 409),
        ({"quote": "Invented"}, 409),
        ({"material_id": "abcdef99"}, 403),
    ]
    for change, status in invalid:
        bad = s.client.post(s.url + "/consult", json={**body, "sources": [{**source, **change}]})
        assert bad.status_code == status, bad.text
    missing = s.client.post(
        s.url + "/consult",
        json={
            **body,
            "sources": [s.sources[0]],
            "request_id": "missing",
            "question": "ZebraUnseen",
        },
    )
    assert missing.json()["status"] == "no_match"
    assert len(seen) == 1


def test_course_ownership_version_conflicts_and_strict_lock(study, monkeypatch):
    s = study
    assert s.client.put(s.url, json=s.put).json()["version"] == 1
    assert s.client.put(s.url, json={**s.put, "request_id": "stale"}).status_code == 409
    assert s.client.put(s.url, json={**s.put, "owner": "someone"}).status_code == 422
    assert (
        s.client.put(
            s.url, json={**s.put, "request_id": "dup", "base_version": 1, "materials": s.links * 2}
        ).status_code
        == 422
    )
    assert (
        s.client.put(
            s.url, json={**s.put, "request_id": "path", "base_version": 1, "path_id": s.course.id}
        ).status_code
        == 403
    )
    assert s.client.get(s.url.replace(s.course.id, "not_a_course")).status_code == 404
    assert not s.client.get(s.url.replace(s.course.id, s.other.id)).json()["materials"]
    with monkeypatch.context() as scoped:
        scoped.setattr(
            "deeptutor.services.course_study.store.scope_keys", lambda *_: ("alice", "elsewhere")
        )
        assert not s.client.get(s.url).json()["materials"]
    monkeypatch.setattr(
        "deeptutor.services.course_study.store.get_guidance_policy",
        lambda: {"strict_lock_enabled": True},
    )
    assert s.client.get(s.url).json()["strict"] is True
    assert (
        s.client.post(
            s.url + "/consult",
            json={
                "question": "Aliasing",
                "sources": s.sources,
                "request_id": "locked",
            },
        ).status_code
        == 403
    )


def test_outline_preview_cancel_confirm_and_legacy_edits(study):
    s = study
    url = s.url + "/outline"
    goal = s.client.post(url + "/preview", json={"goal": "Judge sampling aliasing"}).json()
    assert len(goal["lessons"]) == 3 and all(row["source"] is None for row in goal["lessons"])
    assert not s.service.get(s.course.id).syllabus
    draft = s.client.post(
        url + "/preview", json={"sources": [{**s.sources[0], "locator": 2}]}
    ).json()
    assert not s.client.get(s.url).json()["outline"]["lessons"]
    lesson = {**draft["lessons"][0], "title": "Edited title", "covered": True}
    request = {
        "request_id": "approve",
        "base_version": 0,
        "syllabus_version": draft["syllabus_version"],
        "lessons": [lesson],
    }
    saved = s.client.post(url + "/confirm", json=request)
    assert saved.status_code == 200, saved.text
    assert saved.json()["lessons"][0]["source"]["locator"] == 2
    assert saved.json()["lessons"][0]["covered"] is False
    assert s.client.post(url + "/confirm", json=request).json() == saved.json()
    assert s.service.get(s.course.id).syllabus[0].title == "Edited title"
    s.service.set_syllabus(s.course.id, [{"title": "Another edit"}])
    response = s.client.post(
        url + "/confirm",
        json={
            **request,
            "base_version": 1,
            "request_id": "outdated",
            "syllabus_version": saved.json()["syllabus_version"],
        },
    )
    assert response.status_code == 409
    assert s.service.get(s.course.id).syllabus[0].title == "Another edit"


def test_concurrent_duplicate_writes_do_not_increment_versions(study):
    s = study
    patch = {**s.put, "base_version": 1, "request_id": "save-twice", "materials": s.links[:2]}
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(lambda _: s.client.put(s.url, json=patch), range(2)))
    assert [r.json()["version"] for r in results] == [2, 2]
    assert len(s.client.get(s.url).json()["materials"]) == 2
    assert s.reader.manifest(s.links[-1]["material_id"]).title == "Not chosen"


def test_usage_survives_late_revocation_without_disclosing_evidence(study, monkeypatch):
    s = study
    called = []

    def deny(_):
        raise PermissionError

    async def revoke(prompt, **kwargs):
        called.append(prompt)
        monkeypatch.setattr(access, "assert_learning_material", deny)
        return '{"explanation":"Hidden result","evidence":[{"number":1,"quote":"Aliasing is a frequency ambiguity."}]}'

    monkeypatch.setattr("deeptutor.services.llm.complete", revoke)
    body = {"request_id": "late", "question": "Aliasing", "sources": s.sources[:1], "explain": True}
    with monkeypatch.context() as scoped:
        scoped.setattr("deeptutor.services.course_study.lookup.apply_learning_policy", deny)
        assert s.client.post(s.url + "/consult", json=body).status_code == 403
        assert not called
    assert s.client.post(s.url + "/consult", json=body).status_code == 403
    response = s.client.get(s.url)
    assert "Hidden result" not in response.text and "Aliasing" not in response.text
    assert len(response.json()["receipts"]) == 1
    assert not response.json()["receipts"][0]["metering_complete"]
    assert s.client.post(s.url + "/consult", json=body).status_code == 403
    assert len(called) == 1


def test_interrupted_call_does_not_retry_or_report_a_charge_as_zero(study, monkeypatch):
    s = study
    calls = []

    async def offline(prompt, **kwargs):
        calls.append(prompt)
        raise TimeoutError

    monkeypatch.setattr("deeptutor.services.llm.complete", offline)
    body = {
        "request_id": "pending",
        "question": "Aliasing",
        "sources": s.sources[:1],
        "explain": True,
    }
    for _ in range(2):
        response = s.client.post(s.url + "/consult", json=body)
        assert response.json()["status"] == "unavailable"
        assert response.json()["matches"] and not response.json()["citations"]
    receipts = s.client.get(s.url).json()["receipts"]
    assert len(calls) == len(receipts) == 1
    assert not receipts[0]["metering_complete"] and not receipts[0]["usage"]
    monkeypatch.setattr(
        "deeptutor.services.course_study.store.get_guidance_policy",
        lambda: {"strict_lock_enabled": True},
    )
    result = s.client.get(s.url).json()
    assert not result["receipts"] and not result["materials"]


def test_legacy_course_lessons_round_trip_localized_keys_and_all_topics(study):
    s = study
    units = [
        {"id": f"讲义 第 {i} 页", "title": str(i), "topics": [str(t) for t in range(20)]}
        for i in range(101)
    ]
    s.service.set_syllabus(s.course.id, units)
    result = s.client.get(s.url)
    assert result.status_code == 200, result.text
    lessons = result.json()["outline"]["lessons"]
    assert len(lessons) == 101 and len(lessons[0]["topics"]) == 20
    assert lessons[0]["id"] == "讲义 第 0 页"


@pytest.mark.parametrize(
    "evidence",
    [
        [2],
        [{"number": 1, "quote": "a second explanation in chapter two."}],
        [{"number": 1, "quote": "Aliasing is not a frequency ambiguity."}],
        [{"number": 1, "quote": "Only selection."}, {"number": 2, "quote": "Not in the book"}],
        [{"number": 1, "quote": "  "}],
        [{"number": 1, "quote": "i"}],
        [{"number": True, "quote": "Only selection."}],
    ],
)
def test_missing_ambiguous_or_crossed_evidence_never_becomes_a_citation(
    study, monkeypatch, evidence
):
    s = study

    async def unsupported(prompt, **kwargs):
        return json.dumps({"explanation": "NOT_EVIDENCED", "evidence": evidence})

    monkeypatch.setattr("deeptutor.services.llm.complete", unsupported)
    result = s.client.post(
        s.url + "/consult",
        json={
            "request_id": "evidence",
            "question": "Aliasing",
            "sources": s.sources[:2],
            "explain": True,
        },
    )
    assert result.status_code == 200
    reply = result.json()
    assert reply["status"] == "unverified" and len(reply["matches"]) == 2
    assert not reply["citations"] and "NOT_EVIDENCED" not in result.text
    refused = s.client.post(
        s.url + "/notes",
        json={
            "request_id": "bad",
            "lookup_id": "evidence",
            "text": "My comment",
            "include_explanation": True,
        },
    )
    assert refused.status_code >= 400
    assert s.client.get(s.url).json()["notes"] == []


def test_citing_detached_axes_or_a_page_label_does_not_substantiate_a_reading():
    from deeptutor.services.course_study.lookup import SupportedReply, _locate_evidence
    from deeptutor.services.course_study.models import StudyCitation

    source = StudyCitation(
        material_id="slide",
        revision=2,
        locator=3,
        role="lecture",
        title="Graph",
        offset=50,
        quote="Page 33\nInput frequency\nω\n1\nT\n−\nω\n2\n3\nOnly this sentence describes the trend.",
    )
    for quoted in ("Page 33", "33", "Input frequency\nω\n1\nT\n−\nω\n2\n3"):
        bad = SupportedReply.model_validate(
            {"explanation": "Not supported", "evidence": [dict(number=1, quote=quoted)]}
        )
        with pytest.raises(ValueError):
            _locate_evidence([source], bad)
    good = SupportedReply.model_validate(
        {
            "explanation": "Inspect",
            "evidence": [dict(number=1, quote="Only this sentence describes the trend.")],
        }
    )
    assert _locate_evidence([source], good)[0].offset == 50 + source.quote.index("Only")


def test_page_lessons_are_addressable_repeatable_and_preview_only(study):
    s = study
    url = s.url + "/outline/preview"
    request = {"language": "en", "sources": [s.sources[0]], "page_range": {"first": 1, "last": 2}}
    for _ in range(2):
        res = s.client.post(url, json=request)
        assert res.status_code == 200, res.text
        rows = res.json()["lessons"]
        assert [row["source"]["locator"] for row in rows] == [1, 2]
        assert "Impulse" in rows[0]["title"]
        assert "Aliasing" in rows[1]["title"]
        assert all(not row["covered"] for row in rows)
    assert s.service.get(s.course.id).syllabus == []
    assert not s.client.get(s.url).json()["outline"]["lessons"]
    second = s.client.post(url, json={**request, "page_range": {"first": 2, "last": 2}})
    assert [row["source"]["locator"] for row in second.json()["lessons"]] == [2]


def test_page_outline_cannot_widen_a_selection_or_change_its_source(study):
    s = study
    url = s.url + "/outline/preview"
    request = {"sources": [s.sources[0]], "page_range": {"first": 1, "last": 2}}
    for patch in [
        {"sources": []},
        {"sources": s.sources[:2]},
        {"sources": [{**s.sources[0], "locator": 1}]},
        {"sources": [{**s.sources[0], "locator": 2, "quote": "Only selection."}]},
        {"page_range": {"first": 2, "last": 1}},
        {"page_range": {"first": 1, "last": 3}},
        {"page_range": {"first": 0, "last": 2}},
        {"page_range": {"first": 1, "last": 101}},
        {"page_range": {"first": True, "last": 2}},
    ]:
        assert s.client.post(url, json={**request, **patch}).status_code == 422
    stale = s.client.post(url, json={**request, "sources": [{**s.sources[0], "revision": 42}]})
    assert stale.status_code == 409
    foreign = s.client.post(
        url, json={**request, "sources": [{**s.sources[0], "material_id": "foreign"}]}
    )
    assert foreign.status_code == 403


def test_page_title_skips_repeated_running_heads_but_keeps_empty_pages():
    from deeptutor.services.course_study.outline import page_titles

    rows = [
        "Course handout\nPage 8\nRow operations\nA detail",
        "Course handout\nPage 9\nDeterminants\nAnother detail",
        "",
        "  \n ",
    ]
    assert page_titles(rows, first=8, unit="page", language="en") == [
        "Row operations",
        "Determinants",
        "Page 10",
        "Page 11",
    ]
    assert page_titles(["", ""], first=9, unit="slide", language="zh") == ["第 9 张", "第 10 张"]
    assert page_titles(["", ""], first=9, unit="section", language="zh") == ["第 9 节", "第 10 节"]


def test_revoking_a_source_during_outline_preview_hides_the_draft(study, monkeypatch):
    from deeptutor.services.course_study import outline

    s = study
    original = outline.page_titles

    def revoke(texts, **kwargs):
        body = {**s.put, "request_id": "remove-link", "base_version": 1, "materials": s.links[1:]}
        response = s.client.put(s.url, json=body)
        assert response.status_code == 200
        return original(texts, **kwargs)

    monkeypatch.setattr(outline, "page_titles", revoke)
    res = s.client.post(
        s.url + "/outline/preview",
        json={"sources": [s.sources[0]], "page_range": {"first": 1, "last": 2}},
    )
    assert res.status_code == 403
    assert "Aliasing" not in res.text and "Impulse" not in res.text
    assert not s.client.get(s.url).json()["outline"]["lessons"]


@pytest.mark.asyncio
async def test_client_departure_cancels_generation_and_replay_never_bills_it_again(
    study, monkeypatch
):
    import asyncio

    from fastapi import HTTPException, Request

    from deeptutor.services.course_study.models import StudyConsultation

    s = study
    start = asyncio.Event()
    stopped = asyncio.Event()
    attempts = []

    async def held(prompt, **kwargs):
        attempts.append("called")
        start.set()
        try:
            await asyncio.Event().wait()
        finally:
            stopped.set()

    async def receive():
        await start.wait()
        return {"type": "http.disconnect"}

    monkeypatch.setattr("deeptutor.services.llm.complete", held)
    body = StudyConsultation(
        request_id="left", sources=s.sources[:1], question="Aliasing", explain=True
    )
    http = Request(
        {"type": "http", "method": "POST", "path": s.url + "/consult", "headers": []}, receive
    )
    with pytest.raises(HTTPException) as exc:
        await asyncio.wait_for(
            course_study.consult_course_materials(s.course.id, body, http), timeout=4
        )
    assert exc.value.status_code == 499
    assert stopped.is_set()
    receipts = s.client.get(s.url).json()["receipts"]
    assert len(receipts) == 1
    assert receipts[0]["status"] == "interrupted" and not receipts[0]["metering_complete"]
    retry = s.client.post(s.url + "/consult", json=body.model_dump())
    assert retry.status_code == 409 and "lookup_interrupted" in retry.text
    assert attempts == ["called"]


def test_recovering_a_missing_response_never_starts_a_new_model_request(study, monkeypatch):
    s = study
    calls = []

    async def local(prompt, **kwargs):
        calls.append(prompt)
        return '{"explanation":"From the lecture.","evidence":[{"number":1,"quote":"Aliasing is a frequency ambiguity."}]}'

    monkeypatch.setattr("deeptutor.services.llm.complete", local)
    body = {
        "request_id": "missing",
        "sources": s.sources[:1],
        "question": "Aliasing",
        "explain": True,
    }
    path = s.url + "/consult"
    res = s.client.post(path + "?recover_only=true", json=body)
    assert res.status_code == 409 and "lookup_not_started" in res.text
    assert not calls and not s.client.get(s.url).json()["receipts"]
    first = s.client.post(path, json=body)
    assert first.status_code == 200
    again = s.client.post(path + "?recover_only=true", json=body)
    assert again.json() == first.json() and len(calls) == 1
    assert len(s.client.get(s.url).json()["receipts"]) == 1


def _review_source(
    s, text="连通分量是无向图的极大连通子图。极大表示不能再加入其他顶点而保持连通。", role="lecture"
):
    source = s.reader.ingest_units(
        "88776655", filename="lesson.md", title="Lecture nine", units=[text]
    )
    link = dict(material_id=source.material_id, revision=source.revision)
    put = s.client.put(
        s.url, json=dict(base_version=1, request_id="link_note", materials=[{**link, "role": role}])
    )
    assert put.status_code == 200, put.text
    res = s.client.post(
        s.url + "/consult",
        json=dict(
            request_id="local_note",
            question="核对这个定义",
            sources=[dict(**link, locator=1, quote=text)],
        ),
    )
    assert res.status_code == 200 and res.json()["status"] == "excerpt", res.text

    def save(key, content):
        reply = s.client.post(
            s.url + "/notes", json=dict(request_id=key, text=content, lookup_id="local_note")
        )
        assert reply.status_code == 200, reply.text
        return reply.json()

    return save


def _recall_payload(note, key, version=0, **values):
    return dict(
        base_version=version,
        request_id=key,
        recall=dict(note_id=note["note_id"], card_id=note["recall"]["card_id"], **values),
    )


def test_note_self_rating_survives_a_wrong_quote_choice_and_later_retries(study):
    s = study
    save = _review_source(s)
    note = save("once", "不要把极大看成最大。")
    assert note == save("twice", note["text"])
    assert len(s.client.get(s.url).json()["notes"]) == 1
    cue = note["recall"]["question"]
    assert cue["before"] == "连通分量是无向图的" and cue["after"] == "连通子图。"
    assert set(cue["options"]) == {"极大", "最大", "极小", "最小"}
    progress = s.url + "/progress"
    before = s.client.get(progress).json()
    confident = _recall_payload(note, "rating", rating="remembered")
    rated = s.client.put(progress, json=confident).json()["recall"]
    assert rated["rating"] == "remembered" and rated["version"] == 1 and rated["attempts"] == 0
    wrong = _recall_payload(note, "choice", 1, selection="最大")
    rsp = s.client.put(progress, json=wrong)
    assert rsp.status_code == 200, rsp.text
    outcome = rsp.json()["recall"]
    assert outcome["attempts"] == 1 and outcome["rating"] == "remembered"
    assert outcome["recent"][0]["selection"] == "最大" and not outcome["recent"][0]["matches"]
    assert s.client.put(progress, json=wrong).json() == rsp.json()
    assert s.client.get(s.url).json()["notes"][0]["recall"] == outcome
    again = _recall_payload(note, "correct", 2, selection="极大")
    final = s.client.put(progress, json=again).json()["recall"]
    assert final["version"] == 3 and [a["matches"] for a in final["recent"]] == [True, False]
    assert s.client.put(progress, json=wrong).json()["recall"] == final
    assert s.client.put(progress, json={**wrong, "request_id": "stale"}).status_code == 409
    assert s.client.put(progress, json={**again, "request_id": "choice"}).status_code == 409
    after = s.client.get(progress).json()
    assert before["counts"] == after["counts"] and not after["history"]
    assert "极大" not in json.dumps(after, ensure_ascii=False)


def test_revision_keeps_prose_stops_but_does_not_fold_negation_or_math(study):
    s = study
    save = _review_source(s, text="把某行加上另一行的倍数不会改变行列式的值。")
    old = save("old", "行列式改变")
    assert set(old["recall"]["question"]["options"]) == {"会改变", "不会改变"}
    saved = s.client.put(
        s.url + "/progress", json=_recall_payload(old, "remember", rating="again")
    ).json()["recall"]
    minor = save("minor", "行列式改变。")
    assert old["note_id"] != minor["note_id"] and minor["recall"] == saved
    changed = save("changed", "行列式不改变。")
    assert changed["recall"]["rating"] is None and changed["recall"]["card_id"] != saved["card_id"]
    assert save("reopen", old["text"])["recall"] == saved
    assert (
        len(
            {
                save("x" + str(i), value)["recall"]["card_id"]
                for i, value in enumerate(["3", "3!", "3.0", "-3", "x+y", "x-y"])
            }
        )
        == 6
    )


def test_note_review_revalidates_replay_under_lock_different_scope_or_loss_of_source(
    study, monkeypatch
):
    s = study
    note = _review_source(s)("new", "personal reflection")
    payload = _recall_payload(note, "quiz", selection="极大")
    progress = s.url + "/progress"
    assert s.client.put(progress, json=payload).status_code == 200
    assert s.client.put(progress.replace(s.course.id, s.other.id), json=payload).status_code == 404
    with monkeypatch.context() as m:
        m.setattr(
            "deeptutor.services.course_study.store.scope_keys", lambda *_: ("other", "elsewhere")
        )
        assert s.client.put(progress, json=payload).status_code == 404
    with monkeypatch.context() as m:
        m.setattr(
            "deeptutor.services.course_study.store.get_guidance_policy",
            lambda: {"strict_lock_enabled": True},
        )
        assert s.client.put(progress, json=payload).status_code == 403
        assert not s.client.get(s.url).json()["notes"]
    assert not s.client.get(s.url, params={"overview": True}).json()["notes"]
    removed = s.client.put(s.url, json=dict(base_version=2, request_id="remove", materials=[]))
    assert removed.status_code == 200 and removed.json()["notes"][0]["unavailable"]
    assert "极大" not in removed.text and "personal reflection" not in removed.text
    assert s.client.put(progress, json=payload).status_code == 403


def test_no_guess_for_non_expository_or_unusable_text(study):
    s = study
    note = _review_source(s, text="Only one sample in a set of examples.")(
        "new", "Own maximal statement"
    )
    assert note["recall"]["question"] is None
    bad = _recall_payload(note, "bad", selection="maximal")
    assert s.client.put(s.url + "/progress", json=bad).status_code == 422
    assert (
        s.client.put(s.url + "/progress", json={**bad, "budget": {"minutes": 1}}).status_code == 422
    )
    bad["recall"]["rating"] = "remembered"
    assert s.client.put(s.url + "/progress", json=bad).status_code == 422


def test_word_boundaries_preserve_spaces_in_english(study):
    s = study
    sent = "A connected component is a maximal connected subgraph."
    note = _review_source(s, text=sent)("new", "Wording")
    cue = note["recall"]["question"]
    assert cue["before"] + "maximal" + cue["after"] == sent
    payload = _recall_payload(note, "choose", selection="not in choices")
    assert s.client.put(s.url + "/progress", json=payload).status_code == 422


def test_pre_recall_progress_request_has_the_same_replay_digest():
    from deeptutor.services.course_study.progress_models import UpdateCourseProgress
    from deeptutor.services.course_study.store import digest

    before = dict(
        request_id="n", base_version=0, reading=None, budget=dict(minutes=30, exam_on=None)
    )
    assert digest(UpdateCourseProgress(**before)) == digest(before)


def test_archiving_preserves_the_reading_place_and_other_course_links(study):
    s = study
    other_url = f"/api/courses/{s.other.id}/study"
    assert s.client.put(other_url, json=s.put).status_code == 200
    point = dict(**s.sources[0], locator=2, zoom=1.25)
    assert (
        s.client.put(
            s.url + "/progress", json=dict(request_id="place", base_version=0, reading=point)
        ).status_code
        == 200
    )
    shared = s.client.get(other_url).json()
    for status in ("archived", "active"):
        s.service.set_status(s.course.id, status)
        overview = s.client.get(s.url, params={"overview": True}).json()
        assert overview["archived"] == (status == "archived")
        assert s.client.get(other_url).json() == shared
        assert not shared["archived"] and shared["materials"][0]["status"] == "ready"
        assert s.client.get(s.url + "/progress").json()["reading"] == {**point, "lesson_id": None}
        assert not overview["notes"] and not overview["receipts"]


@pytest.mark.parametrize(
    ("code", "display"),
    [
        ("monthly_budget_exceeded", "monthly_limit"),
        ("operation_budget_exceeded", "operation_limit"),
        ("budget_price_unknown", "need_rate"),
        ("budget_currency_mismatch", "check_budget"),
        ("hidden_internal_reason", "check_budget"),
        ("quota", "provider_quota"),
        ("rate", "rate_limited"),
    ],
)
def test_budget_or_provider_stop_does_not_forge_a_zero_cost(study, monkeypatch, code, display):
    from deeptutor.services.llm.exceptions import LLMRateLimitError, ProviderQuotaExceededError
    from deeptutor.services.model_router.budget import BudgetExceeded

    calls = []

    async def stopped(*_, **__):
        calls.append(code)
        if code == "quota":
            raise ProviderQuotaExceededError("private-provider")
        if code == "rate":
            raise LLMRateLimitError("private-provider")
        raise BudgetExceeded(code)

    monkeypatch.setattr("deeptutor.services.llm.complete", stopped)
    body = dict(request_id="capped", question="Aliasing", sources=study.sources[:2], explain=True)
    url = study.url + "/consult"
    reply = study.client.post(url, json=body)
    assert reply.status_code == 200
    first = reply.json()
    assert first["matches"] and not first["citations"] and first["status"] == "unavailable"
    assert first["stopped_by"] == display and not first["usage"] and not first["metering_complete"]
    assert study.client.post(url, json=body).json() == first and len(calls) == 1
    history = study.client.get(study.url).json()["receipts"]
    assert len(history) == 1 and history[0]["stopped_by"] == display and not history[0]["usage"]
    assert "private-provider" not in str(history) + reply.text
    assert "hidden_internal_reason" not in str(history) + reply.text


def test_meter_shows_local_zero_unpriced_and_priced_without_exposing_billing_identity(
    study, monkeypatch
):
    from deeptutor.services.llm.metrics import current_operation

    rows = [
        ("local", {"currency": "CNY", "lower": "0", "upper": "0"}),
        ("custom", None),
        ("custom", {"currency": "USD", "lower": "0.000053", "upper": "0.000082"}),
    ]
    calls = []

    async def metered(*_, **__):
        op = current_operation.get()
        channel, cost = rows[len(calls)]
        calls.append(channel)
        op._finish_call(
            {
                "call_id": str(len(calls)),
                "estimated": False,
                "prompt_tokens": 100,
                "completion_tokens": 23,
                "total_tokens": 123,
                "status": "ok",
                "billing": {
                    "identity": {"channel": channel, "provider_id": "SENSITIVE_PROVIDER"},
                    "cost": cost,
                    "price": {} if cost is None else {"price_id": "PRIVATE_PRICE"},
                },
            }
        )
        return '{"explanation":"Compare the two definitions.","evidence":[{"number":2,"quote":"a second explanation in chapter two."}]}'

    monkeypatch.setattr("deeptutor.services.llm.complete", metered)
    url = study.url + "/consult"
    for i, (channel, cost) in enumerate(rows):
        body = dict(
            request_id=f"price_{i}", question="Aliasing", sources=study.sources[:2], explain=True
        )
        response = study.client.post(url, json=body)
        assert response.status_code == 200, response.text
        data = response.json()
        assert data["metering_complete"] and not data["stopped_by"]
        assert study.client.post(url, json=body, params={"recover_only": True}).json() == data
        assert len(calls) == i + 1
        (charge,) = data["usage"]
        assert charge["tokens"] == 123 and charge["local"] == (channel == "local")
        assert charge["has_price"] == bool(cost)
        assert charge["cost_low"] == (float(cost["lower"]) if cost else None)
        assert charge["cost_high"] == (float(cost["upper"]) if cost else None)
    history = study.client.get(study.url).json()["receipts"]
    assert len(history) == 3 and len(calls) == 3
    assert "SENSITIVE_PROVIDER" not in str(history) and "PRIVATE_PRICE" not in str(history)


def test_consultation_replay_does_not_reserve_or_settle_twice(study, tmp_path, monkeypatch):
    """Exercise the real budget reservation, settlement and disk ledger without outbound calls."""
    from contextlib import closing
    import sqlite3

    from deeptutor.services.llm import billing_prices, usage_ledger
    from deeptutor.services.llm.metrics import CallMeasurement
    from deeptutor.services.settings import billing_policy

    ledger = tmp_path / "metered.sqlite3"
    monkeypatch.setattr(usage_ledger, "ledger_path", lambda: ledger)
    rate = billing_prices.BUILTIN
    budget = None
    sent = []
    identity = {
        "transport_revision": "a" * 64,
        "credential_revision": "b" * 64,
        "provider_id": "connection:test",
        "connection_revision": "c" * 64,
        "channel": "siliconflow",
    }
    monkeypatch.setattr(billing_prices, "select_price", lambda *_: (rate, None))
    monkeypatch.setattr(billing_policy, "read_policy", lambda: {"budget": budget})

    async def measured(*_, **__):
        meter = CallMeasurement(
            model=billing_prices.BUILTIN["model"],
            provider="test",
            transport=identity,
            messages=[{"role": "user", "content": "Aliasing"}],
            max_tokens=2400,
        )
        sent.append(meter.call_id)
        meter.finish(
            SimpleNamespace(
                usage={
                    "prompt_tokens": 10000,
                    "completion_tokens": 2000,
                    "total_tokens": 12000,
                    "prompt_tokens_details": {"cached_tokens": 8000},
                }
            )
        )
        return '{"explanation":"See the definition.","evidence":[{"number":2,"quote":"a second explanation in chapter two."}]}'

    monkeypatch.setattr("deeptutor.services.llm.complete", measured)
    url = study.url + "/consult"

    def ask(op):
        body = dict(request_id=op, question="Aliasing", sources=study.sources[:2], explain=True)
        first = study.client.post(url, json=body)
        assert first.status_code == 200, first.text
        result = first.json()
        assert study.client.post(url, json=body, params={"recover_only": True}).json() == result
        assert study.client.post(url, json=body).json() == result
        return result

    priced = ask("with_rate")
    assert priced["metering_complete"] and len(sent) == 1
    (cost,) = priced["usage"]
    assert cost["tokens"] == 12000 and cost["currency"] == "CNY"
    assert (cost["cost_low"], cost["cost_high"]) == (0.01016, 0.02032)
    rate = None
    (charge,) = ask("unpriced")["usage"]
    assert charge["tokens"] == 12000 and not charge["has_price"] and charge["cost_low"] is None
    budget = dict(amount="10", currency="CNY", timezone="UTC", hard_stop=True)
    assert ask("unknown_with_cap")["stopped_by"] == "need_rate"
    rate = billing_prices.BUILTIN
    budget["amount"] = "0.01"
    assert ask("exhausted")["stopped_by"] == "monthly_limit"
    assert len(sent) == 2
    history = study.client.get(study.url).json()["receipts"]
    assert len(history) == 4 and "connection:test" not in str(history)
    with closing(sqlite3.connect(ledger)) as conn:
        assert conn.execute("SELECT COUNT(*) FROM llm_calls").fetchone() == (2,)
        assert conn.execute("SELECT COUNT(*) FROM usage_reservations").fetchone() == (0,)
        assert conn.execute("SELECT COUNT(*) FROM llm_call_starts").fetchone() == (0,)


def test_a_course_file_with_no_headings_does_not_assert_page_one(study, monkeypatch):
    s = study
    monkeypatch.setattr(s.reader, "outline", lambda *_: [])
    draft = s.client.post(s.url + "/outline/preview", json={"sources": s.sources[:1]}).json()
    (lesson,) = draft["lessons"]
    assert lesson["source"]["material_id"] == s.sources[0]["material_id"]
    assert lesson["source"]["locator"] is None
    specific = s.client.post(
        s.url + "/outline/preview", json={"sources": [{**s.sources[0], "locator": 1}]}
    ).json()
    assert specific["lessons"][0]["source"]["locator"] == 1
    assert s.client.get(s.url).json()["outline"]["lessons"] == []
