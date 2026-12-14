"""HTTP-level disclosure, arithmetic, versioning, scope and idempotency checks."""

from concurrent.futures import ThreadPoolExecutor
import copy

import pytest

from deeptutor.services.course_study import access
from deeptutor.services.course_study.attempt_record import AttemptRecord
from tests.api.study_fixtures import isolated_study as isolated_study

GRAPH = "给定 g(t)=f(1-2t)，折点为 (0,0)、(1,2)、(3,0)，相邻点用直线连接，区间外为零。画出 f 的图。"
VERTICES = "(-5,0),(-1,2),(1,0)"


def ok(resp):
    assert resp.status_code == 200, resp.text[:400]
    return resp.json()


def install(s, text=GRAPH, **extra):
    payload = s.prepare(3)
    item = payload["items"][0]
    item.update(
        prompt=text,
        method="METHOD_PRIVATE",
        concepts=["SECRET_CONCEPT"],
        level="advanced",
        level_reason="PRIVATE_DIFFICULTY",
        solution={**s.sources[4], "locator": 1, "quote": "KEEP_ANSWER_HIDDEN"},
        rubric={**s.sources[5], "locator": 1, "quote": "KEEP_RUBRIC_HIDDEN"},
    )
    item.update(extra)
    paper = s.confirm(3, payload)
    return {**s.sources[3], "version": paper["version"], "item_id": item["item_id"]}


def begin(s, source, mode="independent", key="start", **kw):
    return s.client.post(
        s.url + "/attempts", json=dict(source=source, mode=mode, request_id=key, **kw)
    )


def url(s, record):
    return s.url + "/attempts/" + record["attempt_id"]


def change(s, record, action, key="action", **params):
    method = s.client.put if action == "draft" else s.client.post
    return method(
        url(s, record) + "/" + action,
        json=dict(request_id=key, base_version=record["version"], **params),
    )


def no_answers(resp):
    data = ok(resp)
    assert "no-store" in resp.headers["cache-control"]
    assert not ({"guide", "result", "session", "exercise", "method"} & data.keys())
    assert not ({"solution", "rubric", "diagram", "level", "marks"} & data["question"].keys())
    for hidden in (
        "KEEP_",
        "PRIVATE",
        "SECRET",
        "expected_answer",
        "worked_step",
        "hint_levels",
        "(-5, 0)",
        "f(-1)",
        "alternative",
    ):
        assert hidden not in resp.text
    return data


def test_isolation_across_refresh_and_submit(study_exam):
    s = study_exam
    source = install(s)
    example = ok(begin(s, source, "example", "demo"))
    assert example["guide"]["solution"]["quote"] == "KEEP_ANSWER_HIDDEN"
    assert "(-5, 0)" in example["guide"]["compact"]
    assert change(s, example, "submit", work={"final": VERTICES}).status_code == 409
    fresh = no_answers(begin(s, source))
    assert fresh == no_answers(begin(s, source))
    assert fresh == no_answers(s.client.get(url(s, fresh)))
    assert s.client.get(url(s, example)).status_code == 409
    assert s.client.get(s.url + "/papers").status_code == 409
    assert s.client.get(s.paper_url(3)).status_code == 409
    hidden = ok(s.client.get(s.url))
    assert hidden["active_attempt_id"] == fresh["attempt_id"]
    assert not any(hidden[k] for k in ["notes", "materials", "receipts"])
    assert begin(s, source, "guided", key="other").status_code == 409
    assert change(s, fresh, "review", decision="understood").status_code == 409
    assert change(s, fresh, "hint", step_id="peak").status_code == 409
    assert change(s, fresh, "draft", work={}, check_step="peak").status_code == 409
    assert change(s, fresh, "draft", work={"responses": {"peak": "3"}}).status_code == 409
    assert change(s, fresh, "submit", work={"final": "   "}).status_code == 422
    work = {"reasoning": "  f(u)=g((1-u)/2) \n", "final": VERTICES}
    saved = no_answers(change(s, fresh, "draft", work=work))
    assert saved == no_answers(s.client.get(url(s, fresh)))
    assert saved["work"]["reasoning"] == work["reasoning"]
    assert saved == no_answers(change(s, fresh, "draft", work=work))
    assert change(s, fresh, "draft", work={"final": "4"}).json()["detail"] == "request_conflict"
    assert change(s, fresh, "submit", work=work).json()["detail"] == "version_conflict"
    done = ok(change(s, saved, "submit", work=work))
    result = done["result"]
    assert result["independent"] and not result["first_exposure"]
    assert result["status"] == "result_only"
    assert result.get("first_difference") is None
    assert done["guide"]["rubric"]["quote"] == "KEEP_RUBRIC_HIDDEN"
    assert ok(change(s, saved, "submit", work=work)) == done
    assert change(s, done, "submit", key="another", work=work).status_code == 409
    assert change(s, done, "draft", key="another", work={}).status_code == 409
    assert not ok(s.client.get(s.url))["active_attempt_id"]
    review = ok(change(s, done, "review", decision="dispute", comment="Needs a human"))
    assert review["result"]["decision"] == "dispute"
    assert review["result"]["status"] == "result_only" and "score" not in review["result"]


def test_progressive_hints_target_only_one_step(study_exam):
    s = study_exam
    source = install(s)
    guide = ok(begin(s, source, "guided"))
    before = guide["guide"]
    assert not any(
        key in before for key in ("compact", "diagram", "rubric", "solution", "alternate")
    )
    assert all("basis" not in step for step in before["steps"])
    assert all(not step["hints"] and "explanation" not in step for step in before["steps"])
    assert len(before["steps"]) == 5
    assert change(s, guide, "hint", step_id="wrong").status_code == 422
    for i in range(3):
        saved = ok(change(s, guide, "hint", key=f"h{i}", step_id="peak"))
        assert saved == ok(change(s, guide, "hint", key=f"h{i}", step_id="peak"))
        guide = saved
        steps = guide["guide"]["steps"]
        assert [len(step["hints"]) for step in steps] == [0, 0, i + 1, 0, 0]
        assert all("basis" not in step for step in steps)
        assert ("f(-1)" in steps[2]["hints"][-1]) == (i == 2)
        assert "(-5, 0)" not in steps[2]["hints"][-1]
    assert change(s, guide, "hint", step_id="peak").status_code == 422
    work = {"focus": 2, "responses": {"relation": "f(u)=g((1-u)/2)", "peak": "0"}}
    next_view = ok(change(s, guide, "draft", work=work, check_step="peak"))
    assert next_view["guide"]["steps"][2]["latest_check"]["outcome"] == "mismatch"
    work["responses"]["peak"] = "-1"
    next_view = ok(change(s, next_view, "draft", key="correct", work=work))
    assert "latest_check" not in next_view["guide"]["steps"][2]
    work["responses"]["vertices"] = VERTICES
    end = ok(change(s, next_view, "submit", work=work))
    assert not end["result"]["independent"] and end["result"]["help_count"] == 3
    assert end["guide"]["steps"][2]["basis"] == steps[2]["hints"][1]
    assert len({row["basis"] for row in end["guide"]["steps"]}) > 1
    clean = no_answers(begin(s, source, key="fresh"))
    assert not any(clean["work"].values())


def test_exit_to_help_preserves_attempt_and_releases_only_own_lock(study_exam):
    s = study_exam
    source = install(s)
    first = no_answers(begin(s, source))
    work = {"final": "0"}
    exit_a = ok(change(s, first, "leave", work=work))
    assert exit_a == {"attempt_id": first["attempt_id"], "status": "left"}
    prior = ok(s.client.get(url(s, first)))
    assert prior["status"] == "left" and prior["work"]["final"] == "0" and prior["guide"]
    assert change(s, prior, "submit", work=work).status_code == 409
    fresh = no_answers(begin(s, source, key="retry"))
    assert ok(change(s, first, "leave", work=work)) == exit_a
    assert change(s, prior, "leave", key="different").status_code == 409
    assert ok(s.client.get(s.url))["active_attempt_id"] == fresh["attempt_id"]
    assert s.client.get(url(s, first)).status_code == 409


def test_revoked_paper_can_be_closed_without_disclosing_it(study_exam, monkeypatch):
    s = study_exam
    source = install(s)
    fresh = no_answers(begin(s, source))
    monkeypatch.setattr(
        access, "assert_learning_material", lambda _: (_ for _ in ()).throw(PermissionError())
    )
    assert s.client.get(url(s, fresh)).status_code == 403
    assert begin(s, source).status_code == 403
    assert change(s, fresh, "submit", work={"final": "0"}).status_code == 403
    assert ok(s.client.post(url(s, fresh) + "/leave", json={"request_id": "release"})) == {
        "attempt_id": fresh["attempt_id"],
        "status": "left",
    }
    assert not ok(s.client.get(s.url))["active_attempt_id"]


def test_solution_is_rechecked_on_every_replay_even_after_submit(study_exam, monkeypatch):
    s = study_exam
    source = install(s)
    fresh = no_answers(begin(s, source))
    done = ok(change(s, fresh, "submit", work={"final": "0"}))
    assert "solution" in done["guide"]

    def live(material_id):
        if material_id in (s.links[4]["material_id"], s.links[5]["material_id"]):
            raise PermissionError

    monkeypatch.setattr(access, "assert_learning_material", live)
    for response in [
        change(s, fresh, "submit", work={"final": "0"}),
        s.client.get(url(s, done)),
        begin(s, source),
    ]:
        assert "solution" not in ok(response)["guide"] and "KEEP_" not in response.text


@pytest.mark.parametrize("variant", ["sibling", "reverse", "delayed"])
def test_variant_does_not_inherit_the_original_key(study_exam, variant):
    s = study_exam
    source = install(s)
    entry = no_answers(begin(s, source, variant=variant))
    assert entry["question"]["vertices"] and len(entry["question"]["vertices"]) == 3
    assert entry["question"]["prompt"] != GRAPH and not entry["question"]["areas"]
    end = ok(change(s, entry, "submit", work={"final": "5/3,1/3", "reasoning": "9-3t=4"}))
    assert "solution" not in end["guide"] and "rubric" not in end["guide"]
    assert (end["result"]["status"] == "verified") == (variant == "reverse")
    if variant == "reverse":
        assert "宽度比" in end["guide"]["method"]
    assert end["result"]["first_exposure"]
    again = no_answers(begin(s, source, variant=variant, key="again", language="en"))
    assert not ok(change(s, again, "submit", work={"final": "0"}))["result"]["first_exposure"]
    assert ok(s.client.get(s.url + "/papers"))["paper_count"] == 0


def test_strict_lock_scope_visibility_and_owner(study_exam, monkeypatch):
    s = study_exam
    source = install(s)
    scope = s.service.create(name="Other course")
    a = no_answers(begin(s, source))
    assert s.client.get(url(s, a).replace(s.course.id, scope.id)).status_code == 404
    with monkeypatch.context() as other:
        other.setattr(
            "deeptutor.services.course_study.store.scope_keys", lambda *_: ("other", "other")
        )
        assert s.client.get(url(s, a)).status_code == 404
        assert change(s, a, "leave").status_code == 404
        assert not ok(s.client.get(s.url))["active_attempt_id"]
    assert s.client.get(url(s, a)).status_code == 200
    monkeypatch.setattr(
        "deeptutor.services.course_study.store.get_guidance_policy",
        lambda: {"strict_lock_enabled": True},
    )
    assert s.client.get(url(s, a)).status_code == 403
    assert change(s, a, "submit", work={"final": "0"}).status_code == 403
    assert change(s, a, "leave").status_code == 200
    assert begin(s, source, key="new").status_code == 403


@pytest.mark.parametrize(
    "args,code",
    [
        ({"checked": False}, "question_on_hold"),
        ({"needs_figure": True}, "question_on_hold"),
        ({"conditions": "答案：42"}, "check_question_only"),
        ({"conditions": "Answer key: 42"}, "check_question_only"),
        ({"conditions": "Solution: KEEP_ANSWER_HIDDEN"}, "check_question_only"),
    ],
)
def test_hold_out_unreviewed_or_annotated_prompts(study_exam, args, code):
    s = study_exam
    source = install(s, **args)
    assert begin(s, source).json()["detail"] == code
    assert not ok(s.client.get(s.url))["active_attempt_id"]


def test_concurrent_retries_and_revisions_preserve_history(study_exam):
    s = study_exam
    src = install(s)
    with ThreadPoolExecutor(max_workers=3) as pool:
        starts = list(pool.map(lambda _: no_answers(begin(s, src)), range(3)))
    assert len({a["attempt_id"] for a in starts}) == 1
    first = starts[0]
    with ThreadPoolExecutor(max_workers=3) as pool:
        receipts = list(
            pool.map(lambda _: ok(change(s, first, "submit", work={"final": VERTICES})), range(3))
        )
    assert all(r == receipts[0] for r in receipts)
    with s.store.transaction() as records:
        assert len(list(records.items("attempt", AttemptRecord))) == 1
    changed = s.prepare(3)
    changed.update(request_id="edit", base_version=1)
    changed["items"][0].update(prompt="Revised and different", method="New method")
    s.confirm(3, changed)
    prior = ok(s.client.get(url(s, first)))
    assert prior["superseded"] and prior["source"]["version"] == 1
    assert prior["question"]["prompt"] == GRAPH
    assert prior["work"]["final"] == VERTICES and prior["guide"]["method"] == "METHOD_PRIVATE"
    assert begin(s, src, key="stale").status_code == 409
    second = ok(begin(s, {**src, "version": 2}, key="new"))
    assert second["question"]["prompt"] == "Revised and different"


def test_explicit_prerequisites_are_not_hidden_automatic_carryover(study_exam):
    s = study_exam
    body = s.prepare(3)
    item = body["items"][0]
    item.update(prompt="a[-1]=2，a[0]=-1，a[2]=3，其余为零。画出 b[n]=a[1-n]。")
    dep = {
        **copy.deepcopy(item),
        "item_id": "dependent",
        "number": "2",
        "prompt": "令 z[n]=a[n]+δ[n]，求 z[n] 的能量。",
        "dependencies": [dict(use="given", item_id=item["item_id"])],
    }
    child = {
        **copy.deepcopy(dep),
        "item_id": "prior",
        "number": "3",
        "prompt": "Use the result of the first question.",
        "dependencies": [dict(use="result", item_id=item["item_id"])],
    }
    body["items"] += [dep, child]
    s.confirm(3, body)
    summary = ok(s.client.get(s.url + "/papers"))
    origins = {row["item_id"]: row for p in summary["papers"] for row in p["origins"]}
    assert origins["prior"]["result_items"] == [item["item_id"]]
    assert not origins["dependent"]["result_items"]
    assert "prompt" not in origins["prior"] and "answer" not in origins["prior"]
    origin = {**s.sources[3], "version": 1, "item_id": item["item_id"]}
    one = no_answers(begin(s, origin))
    ok(change(s, one, "submit", work={"final": "(0,77)"}))
    given = {**origin, "item_id": "dependent"}
    assert begin(s, given, key="bad", prior_result_id=one["attempt_id"]).status_code == 422
    two = no_answers(begin(s, given, key="given"))
    assert "carried" not in two["question"]["given"][0]
    result = ok(change(s, two, "submit", work={"final": "13", "reasoning": "z[0]=0"}))
    assert result["result"]["status"] == "verified"
    carry = {**origin, "item_id": "prior"}
    three = ok(begin(s, carry, key="prior", prior_result_id=one["attempt_id"]))
    assert three["question"]["given"][0]["carried"] == "(0,77)"
    assert ok(change(s, three, "submit", work={"final": "77"}))["result"]["status"] == "review"
    four = ok(begin(s, carry, key="recompute"))
    assert "carried" not in four["question"]["given"][0]


def test_independent_area_returns_only_a_fixed_crop_and_no_other_content(study_exam, monkeypatch):
    from base64 import b64decode
    from io import BytesIO

    from PIL import Image

    from tests._pdf_fixtures import PdfFixture

    s = study_exam
    with PdfFixture() as doc:
        page = doc.add_page(width=360, height=360)
        page.text((80, 80), "1. Graph")
        page.text((128, 166), "Inside the graph")
        page.text((100, 310), "Solution: 4")
        raw = doc.to_bytes()
    record = s.reader.ingest_units(
        "ab111222",
        filename="Graph.pdf",
        unit="page",
        units=["1. Graph"],
        render_mode="pdf",
        mime="application/pdf",
        raw_data=raw,
    )
    source = dict(material_id=record.material_id, revision=record.revision)
    ok(
        s.client.put(
            s.url,
            json=dict(
                request_id="add", base_version=1, materials=[*s.links, {**source, "role": "paper"}]
            ),
        )
    )
    preview = ok(s.client.post(s.url + "/papers/preview", json=source))
    item = dict(
        item_id="question",
        number="1",
        prompt=GRAPH,
        method="mapping",
        checked=True,
        needs_figure=True,
        regions=[
            {"page": 1, "kind": "question", "box": [0, 0, 1, 1]},
            {"page": 1, "kind": "figure", "box": [0.25, 0.25, 0.75, 0.75]},
        ],
    )
    ok(
        s.client.put(
            s.url + "/papers/" + source["material_id"],
            json=dict(
                request_id="pdf",
                base_version=0,
                revision=record.revision,
                fingerprint=preview["fingerprint"],
                items=[item],
            ),
        )
    )
    a = no_answers(begin(s, {**source, "version": 1, "item_id": "question"}))
    [area] = a["question"]["areas"]
    assert "box" not in area and "regions" not in a["question"]
    prefix = url(s, a) + "/areas/"
    assert s.client.get(prefix + "unknown").status_code == 404
    path = prefix + area["area_id"]
    crop = ok(s.client.get(path))
    assert crop == ok(s.client.get(path + "?page=2&box=0,0,1,1"))
    with Image.open(BytesIO(b64decode(crop["png"]))) as img:
        assert 336 <= img.width <= 340 and 336 <= img.height <= 340
    monkeypatch.setattr(
        access, "assert_learning_material", lambda _: (_ for _ in ()).throw(PermissionError())
    )
    assert s.client.get(path).status_code == 403


def test_nested_shared_premises_follow_the_question_on_shelf_and_in_independent_work(study_exam):
    s = study_exam
    body = s.prepare()
    root, a, b, single = body["items"]
    root.update(prompt="Use independent draws", marks=None)
    b.update(prompt="Sample with replacement", marks=None, needs_figure=False, dependencies=[])
    for region in b["regions"]:
        region["kind"] = "question"
    children = [
        dict(
            b,
            item_id=f"child_{label}",
            parent_id=b["item_id"],
            number=label,
            marks=marks,
            prompt="Find the conditional probability",
            method="PRIVATE_METHOD",
        )
        for label, marks in [("i", 2), ("ii", 3)]
    ]
    body["items"] = [root, a, b, *children, single]
    paper = s.confirm(body=body)
    assert paper["ready_count"] == 4
    count = ok(s.client.get(s.url + "/papers"))["papers"][0]
    assert count["total_marks"] == 12 and count["complete_marks"]
    assert [x["number"] for x in count["origins"]] == ["1 (a)", "1 (b) (i)", "1 (b) (ii)", "2"]
    source = {**s.sources[0], "version": paper["version"], "item_id": children[1]["item_id"]}
    response = ok(begin(s, source))
    assert "guide" not in response and "PRIVATE_METHOD" not in str(response)
    question = response["question"]
    assert question["number"] == "1 (b) (ii)"
    assert [g["prompt"] for g in question["given"]] == [root["prompt"], b["prompt"]]
    assert all(g["use"] == "shared" for g in question["given"])
