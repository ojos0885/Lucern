"""Course review acceptance tests. All examples use disposable user data."""

from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta
from types import SimpleNamespace

import pytest

from deeptutor.services.course_study import access, attempt_record, attempts, progress, store
from tests.api.study_fixtures import isolated_study as isolated_study
from tests.api.test_course_study_attempts import GRAPH, VERTICES, begin, change, install, ok

DAY = 86400


def read(s, **kwargs):
    res = s.client.get(s.url + "/progress", params=kwargs)
    assert "no-store" in res.headers["cache-control"]
    return ok(res)


def update(s, base=0, key="p", **kw):
    return s.client.put(s.url + "/progress", json=dict(request_id=key, base_version=base, **kw))


def confirm(s, view, order=None, key="c"):
    return s.client.post(
        s.url + "/plan/confirm",
        json=dict(
            catalog_key=view["catalog_key"],
            base_version=view["plan"]["version"],
            request_id=key,
            order=order if order is not None else [x["source"] for x in view["tasks"]],
        ),
    )


def undo(s, view, key="undo"):
    return s.client.post(
        s.url + "/plan/withdraw",
        json=dict(
            plan_id=view["plan"]["plan_id"],
            base_version=view["plan"]["version"],
            request_id=key,
        ),
    )


def test_confirmed_order_survives_a_refresh_and_skips_oversized_questions(study_exam):
    s = study_exam
    s.confirm(0)
    source = install(s)
    ok(begin(s, source, "guided"))
    initial = read(s)
    resume, other = initial["tasks"][:2]
    assert resume["source"] == source and resume["reason"] == "resume"
    assert other["reason"] == "start"
    order = [other["source"], source]
    ok(update(s, budget={"minutes": 8}))
    ok(confirm(s, initial, order))
    current = read(s)
    assert [t["source"] for t in current["tasks"][:2]] == order
    assert [t["source"] for t in current["tasks"] if t["today"]] == order[:1]
    ok(update(s, base=1, key="short", budget={"minutes": 5}))
    shorter = read(s)
    assert [t["source"] for t in shorter["tasks"] if t["today"]] == [source]
    assert shorter["plan"] == current["plan"]
    assert ok(undo(s, shorter))["tasks"][0]["reason"] == "resume"


def test_preview_plan_and_undo_do_not_change_courses_or_history(study_exam):
    s = study_exam
    original = s.service.get(s.course.id).syllabus
    assert not read(s)["tasks"]
    s.confirm(0)
    s.confirm(2)
    source = install(s)
    view = read(s)
    assert (
        len({x["identity"] for x in view["tasks"]})
        == len(view["tasks"])
        == view["counts"]["available"]
    )
    assert view["counts"]["available"] >= 2 and view["history_count"] == 0
    assert not view["plan"]["plan_id"] and view["plan"]["version"] == 0
    assert not any(x["in_plan"] for x in view["tasks"])
    assert confirm(s, view, [source, source]).status_code == 422
    assert confirm(s, view, [dict(source, item_id="missing")]).status_code == 409
    selected = ok(confirm(s, view, [source], key="one"))
    assert selected["plan"]["order"] == [source]
    assert selected["today_minutes"] == 8
    assert all(not x["today"] for x in selected["tasks"][1:])
    assert ok(confirm(s, view, [source], key="one"))["plan"] == selected["plan"]
    assert confirm(s, view, key="conflict").status_code == 409
    assert confirm(s, view, key="one").status_code == 409
    expanded = ok(confirm(s, selected, key="all"))
    assert len(expanded["plan"]["order"]) > 1
    assert undo(s, selected).status_code == 409
    restored = ok(undo(s, expanded))
    assert restored["plan"]["plan_id"] == selected["plan"]["plan_id"]
    assert restored["plan"]["version"] == 3
    assert ok(undo(s, expanded))["plan"] == restored["plan"]
    empty = ok(undo(s, restored, "undo2"))
    assert not empty["plan"]["order"] and not empty["plan"]["plan_id"]
    assert empty["plan"]["version"] == 4 and empty["history"] == []
    assert s.service.get(s.course.id).syllabus == original


def test_budget_and_position_writes_are_independent_and_bounded(study_exam):
    s = study_exam
    install(s)
    original = read(s)
    point = dict(**s.sources[0], locator=2, zoom=1.5)
    a = ok(update(s, reading=point))
    assert a == ok(update(s, reading=point))
    assert set(a) == {"version", "saved_at"} and a["version"] == 1
    assert update(s, reading={**point, "locator": 1}).status_code == 409
    assert update(s, key="stale", reading={**point, "locator": 1}).status_code == 409
    assert update(s, 1, "stale", reading={**point, "revision": 9}).status_code == 409
    assert update(s, 1, "wrong", reading={**point, "locator": 998}).status_code == 422
    assert update(s, 1, "wrong", reading={**point, "lesson_id": "not-linked"}).status_code == 409
    assert update(s, 1, "wrong", reading={**point, "quote": "none"}).status_code == 422
    assert update(s, key="x", reading=point, budget={"minutes": 30}).status_code == 422
    assert update(s, key="x").status_code == 422
    assert update(s, key="x", budget={"minutes": True}).status_code == 422
    assert update(s, key="x", budget={"minutes": 721}).status_code == 422
    exam = (date.today() + timedelta(days=2)).isoformat()
    ok(update(s, key="budget", budget={"minutes": 0, "exam_on": exam}))
    later = read(s)
    assert later["plan"] == original["plan"] and not later["today_minutes"]
    assert later["budget_version"] == 1 and later["days_left"] == 2
    assert later["reading"] == dict(**point, lesson_id=None)
    assert later["reading_version"] == 1
    assert later["read_at"] is not None
    ok(update(s, 1, key="remove", budget={"minutes": 12}))
    assert read(s)["days_left"] is None
    assert read(s)["today_minutes"] == 8
    ok(update(s, 1, key="again", reading={**point, "locator": 1}))
    assert ok(update(s, reading=point)) == a
    assert read(s)["reading"]["locator"] == 1


def test_independent_work_and_strict_lock_hide_every_review_surface(study_exam, monkeypatch):
    s = study_exam
    source = install(s)
    selected = ok(confirm(s, read(s)))
    active = ok(begin(s, source))

    def blocked(code):
        replies = [
            s.client.get(s.url + "/progress"),
            update(s, budget={"minutes": 80}),
            confirm(s, selected),
            undo(s, selected),
        ]
        assert all(x.status_code == code for x in replies)
        for response in replies:
            assert "KEEP_" not in response.text and "history" not in response.text

    blocked(409)
    ok(change(s, active, "leave", work={"reasoning": "do not show me"}))
    report = read(s)
    assert report["counts"]["independent"] == 0 and report["counts"]["with_help"] == 1
    assert not report["history"][0]["can_carry"]
    assert "do not show me" not in str(report)
    monkeypatch.setattr(store, "get_guidance_policy", lambda: {"strict_lock_enabled": True})
    blocked(403)


def test_no_attempt_information_after_revocation_or_in_another_course(study_exam, monkeypatch):
    s = study_exam
    source = install(s)
    ok(confirm(s, read(s)))
    ok(begin(s, source, "example"))
    ok(update(s, reading=dict(**s.sources[6], locator=1)))
    other = s.service.create(name="Independent course")
    data = ok(s.client.get(s.url.replace(s.course.id, other.id) + "/progress"))
    assert data["history_count"] == 0 and data["budget_version"] == 0 and not data["reading"]

    def deny(_):
        raise PermissionError()

    monkeypatch.setattr(access, "assert_learning_material", deny)
    hidden = read(s)
    assert not hidden["history"] and not hidden["reading"] and not hidden["tasks"]
    assert hidden["plan"]["needs_review"] and not hidden["plan"]["order"]
    assert source["material_id"] not in str(hidden) and "METHOD_PRIVATE" not in str(hidden)


def test_confirm_rejects_changed_editions_and_keeps_old_work(study_exam):
    s = study_exam
    source = install(s)
    first = read(s)
    ok(confirm(s, first))
    old = ok(begin(s, source, "guided"))
    draft = s.prepare(3)
    draft.update(request_id="new-edition")
    draft["items"][0].update(prompt="Different question. Explain.", method="Changed")
    s.confirm(3, draft)
    current = read(s)
    assert current["history"][0]["attempt_id"] == old["attempt_id"]
    assert current["history"][0]["superseded"] and current["counts"]["opened"] == 0
    assert current["plan"]["needs_review"] and not current["today_minutes"]
    current["catalog_key"] = first["catalog_key"]
    assert confirm(s, current, key="stale").status_code == 409


def test_guidance_feedback_and_self_review_are_not_independent_credit(study_exam):
    s = study_exam
    source = install(s)
    ok(begin(s, source, "example", key="intro"))
    alone = read(s)
    assert alone["counts"]["examples"] == 1 and alone["tasks"][0]["reason"] == "try_alone"
    guide = ok(begin(s, source, "guided"))
    guided = ok(change(s, guide, "hint", step_id="peak"))
    drafted = ok(change(s, guided, "draft", work={"focus": 2, "responses": {"peak": "0"}}))
    point = read(s)["tasks"][0]
    assert point["reason"] == "resume" and point["attempt_id"] == guide["attempt_id"]
    assert point["latest"]["focus"] == 2 and point["latest"]["help_count"] == 1
    end = ok(change(s, drafted, "submit", work=drafted["work"]))
    assert end["result"]["status"] == "revise"
    now = read(s)
    assert now["counts"]["independent"] == now["counts"]["verified"] == 0
    assert now["tasks"][0]["reason"] == "review_error"
    assert now["history"][0]["first_difference"] == 3
    assert now["counts"]["with_help"] == 1
    assert not any(x in str(now) for x in ("expected_answer", "KEEP_", "explanation", "observed"))
    ok(change(s, end, "review", decision="understood", comment="PRIVATE THOUGHT"))
    after = read(s, offset=0, limit=1)
    assert after["history_count"] == 2 and len(after["history"]) == 1
    assert "PRIVATE THOUGHT" not in str(after)
    assert after["counts"] == now["counts"] and after["history"][0]["decision"] == "understood"
    assert read(s, offset=1, limit=1)["history"][0]["mode"] == "example"


def test_concurrent_receipt_replay_is_counted_once(study_exam):
    s = study_exam
    source = install(s)
    first = ok(begin(s, source))

    def submit(_):
        return ok(change(s, first, "submit", work={"reasoning": "u=1-2t", "final": VERTICES}))

    with ThreadPoolExecutor(max_workers=3) as pool:
        rows = list(pool.map(submit, range(3)))
    assert rows[0] == rows[1] == rows[2]
    view = read(s)
    assert view["history_count"] == view["counts"]["independent"] == 1
    assert view["counts"]["fresh"] == 1 and view["counts"]["verified"] == 0
    assert view["tasks"][0]["reason"] == "transfer"


@pytest.mark.parametrize("gap,fresh", [(0, False), (DAY - 1, False), (DAY, True), (3 * DAY, True)])
def test_delay_is_measured_at_open_not_submit(study_exam, monkeypatch, gap, fresh):
    s = study_exam
    source = install(s)
    now = 1780000000.0
    for mod in (attempt_record, attempts, progress, store):
        monkeypatch.setattr(mod, "time", SimpleNamespace(time=lambda: now))
    ex = ok(begin(s, source))
    ok(change(s, ex, "submit", work={"reasoning": "u=1-2t", "final": VERTICES}))
    now += 60
    reverse = ok(begin(s, source, variant="reverse", key="transfer"))
    ok(change(s, reverse, "submit", work={"reasoning": "9-3t=4", "final": "5/3,1/3"}))
    view = read(s)
    assert view["counts"]["transfer_verified"] == 1
    assert view["counts"]["verified"] == 1 and view["counts"]["delayed"] == 0
    task = view["tasks"][0]
    assert task["reason"] == "waiting" and not task["today"]
    assert now + DAY <= task["due_at"] <= now + 3 * DAY
    now += gap
    if gap >= 3 * DAY:
        assert read(s)["tasks"][0]["reason"] == "delayed"
    delayed = ok(begin(s, source, key="check", variant="delayed"))
    day = int(now // DAY)
    x = 2 + day % 7
    now += DAY
    work = {
        "reasoning": f"{x},{x+2}" if day % 2 else f"{x+2},{x}",
        "final": "A" if day % 2 else "B",
    }
    end = ok(change(s, delayed, "submit", work=work))
    assert end["result"]["status"] == "verified"
    data = read(s)
    assert data["history"][0]["delayed"] == fresh
    assert data["counts"]["delayed"] == data["counts"]["delayed_verified"] == int(fresh)
    assert data["counts"]["fresh_verified"] == 2 and data["counts"]["independent"] == 3
    assert data["counts"]["originals_submitted"] == 1
    assert data["counts"]["opened"] == 1
    repeat = ok(begin(s, source, key="repeat", variant="reverse"))
    ok(change(s, repeat, "submit", work={"reasoning": "9-3t=4", "final": "5/3,1/3"}))
    counts = read(s)["counts"]
    assert counts["verified"] == 3 and counts["fresh_verified"] == 2
    assert counts["transfer_verified"] == 1


def test_reopening_an_example_cannot_override_due_review_or_a_draft(study_exam):
    s = study_exam
    source = install(s)
    work = ok(begin(s, source, "guided"))
    ok(begin(s, source, "example", "read"))
    assert read(s)["tasks"][0]["attempt_id"] == work["attempt_id"]
    final = ok(change(s, work, "submit", work={"responses": {"peak": "0"}}))
    ok(begin(s, source, "example", "reread"))
    assert read(s)["tasks"][0]["latest"]["attempt_id"] == final["attempt_id"]
    ex = ok(begin(s, source, key="transfer", variant="reverse"))
    ok(change(s, ex, "submit", work={"reasoning": "9-3t=4", "final": "5/3,1/3"}))
    before = read(s)["tasks"][0]
    assert before["reason"] == "waiting"
    ok(begin(s, source, "example", "reread-after"))
    after = read(s)
    assert after["tasks"][0]["due_at"] == before["due_at"]
    assert after["counts"]["verified"] == 1
    assert after["counts"]["originals_verified"] == 0
    assert after["counts"]["used_hints"] == 0
    assert after["counts"]["examples"] == 3


def test_quick_exam_never_shortens_first_retention_day_or_replaces_the_path(study_exam):
    s = study_exam
    source = install(s)
    ex = ok(begin(s, source, variant="reverse"))
    ok(change(s, ex, "submit", work={"reasoning": "9-3t=4", "final": "5/3,1/3"}))
    first = read(s)
    ok(
        update(
            s,
            key="tomorrow",
            budget={"minutes": 30, "exam_on": (date.today() + timedelta(days=1)).isoformat()},
        )
    )
    near = read(s)
    assert DAY - 5 <= near["tasks"][0]["due_at"] - near["server_time"] <= DAY
    assert near["days_left"] == 1 and not near["tasks"][0]["today"]
    assert not near["path_schedule"] and s.service.get(s.course.id).resources == []
    ok(update(s, 1, key="past", budget={"minutes": 30, "exam_on": "2012-01-01"}))
    past = read(s)
    assert past["days_left"] < 0
    assert past["tasks"][0]["due_at"] == first["tasks"][0]["due_at"]


def test_only_rechecked_independent_originals_are_counted_once(study_exam):
    s = study_exam
    source = install(s, text="求 x[n] = sin(πn/4 + π/6) 的最小正周期。")
    for key in ["one", "two"]:
        ex = ok(begin(s, source, key=key))
        ok(change(s, ex, "submit", work={"reasoning": "ratio=1/8", "final": "8"}))
    counts = read(s)["counts"]
    assert counts["originals_verified"] == counts["fresh_verified"] == 1
    assert counts["verified"] == 2 and counts["independent"] == 2


def test_independent_submissions_and_distinct_originals_have_different_counts(study_exam):
    s = study_exam
    source = install(s)
    guided = ok(begin(s, source, "guided", key="guided_first"))
    assert guided and read(s)["counts"]["originals_submitted"] == 0
    for i in (1, 2):
        start = ok(begin(s, source, key=f"test_{i}"))
        ok(change(s, start, "submit", work={"reasoning": "u=1-2t", "final": VERTICES}))
        counts = read(s)["counts"]
        assert counts["independent"] == i and counts["originals_submitted"] == 1
        assert counts["originals_verified"] == 0
