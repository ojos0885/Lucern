from __future__ import annotations

import copy
import threading

import pytest

from deeptutor.services.course_study.paper_parser import Row, segment_rows
from deeptutor.services.exam_heatmap.worker import ExamParseWorker
from tests.api.study_fixtures import isolated_study as isolated_study


def test_shared_question_across_pages_and_no_persistence_before_confirmation(study_exam):
    s = study_exam
    draft = s.preview()
    shared, a, b, single = draft["items"]
    assert [shared["number"], a["number"], b["number"], single["number"]] == ["1", "a", "b", "2"]
    assert a["parent_id"] == b["parent_id"] == shared["item_id"]
    assert [r["page"] for r in b["regions"]] == [4, 5]
    assert [r["page"] for r in shared["regions"]] == [2]
    assert draft["ready_count"] == 0 and draft["unattached_pages"] == [1]
    assert s.client.get(s.paper_url()).status_code == 404
    assert not s.client.get(s.url + "/papers").json()["paper_count"]
    assert not s.service.get(s.course.id).syllabus
    body = s.prepare(figures=False)
    reviewed = s.confirm(body=body)
    assert reviewed["ready_count"] == 2
    assert reviewed["issues"] == {b["item_id"]: ["missing_figure"]}
    assert [item["marks"] for item in reviewed["items"]] == [8, 3, 5, 4]
    row = s.client.get(s.url + "/papers").json()["papers"][0]
    assert row["total_marks"] == 12 and row["complete_marks"]
    assert [r["number"] for r in row["origins"]] == ["1 (a)", "1 (b)", "2"]
    assert not any(r["item_id"] == shared["item_id"] for r in row["origins"])


def test_same_filename_same_file_unknown_year_and_homework_have_different_denominators(study_exam):
    s = study_exam
    for index in range(4):
        s.confirm(index)
    summary = s.client.get(s.url + "/papers").json()
    a, b, copy_a, hw = summary["papers"]
    assert a["title"] == b["title"] == "Signals"
    assert b["year"] is None and copy_a["duplicate_of"] == a["material_id"]
    assert summary["paper_count"] == 2 and summary["dated_count"] == 1
    assert summary["years"] == [2011] and hw["role"] == "assignment"
    assert summary["ready_count"] == 5 and summary["unique_count"] == 4
    assert a["origins"][-1]["identity"] == b["origins"][-1]["identity"]
    assert b["origins"][0]["identity"] != a["origins"][0]["identity"]


def test_repeat_confirm_edits_and_older_source_links_remain_versioned(study_exam):
    s = study_exam
    body = s.prepare()
    first = s.confirm(body=body)
    assert s.confirm(body=body) == first
    before = first["items"][1]
    changed = copy.deepcopy(body)
    changed["items"][1].update(
        number="III", method="Alternate", level="advanced", level_reason="Needs two results"
    )
    assert s.client.put(s.paper_url(), json=changed).status_code == 409
    changed["request_id"] = "second"
    assert s.client.put(s.paper_url(), json=changed).status_code == 409
    changed["base_version"] = 1
    after = s.confirm(body=changed)
    assert after["version"] == 2 and after["items"][1]["item_id"] == before["item_id"]
    assert s.client.get(s.paper_url() + "?version=1").json() == first
    assert s.client.get(s.paper_url()).json() == after
    assert s.confirm(body=body) == first
    assert s.client.get(s.paper_url() + "?version=22").status_code == 404


def test_orphan_cycle_wrong_role_stale_source_and_invalid_boxes_do_not_publish(study_exam):
    s = study_exam
    body = s.prepare()
    assert s.client.put(s.paper_url(), json={**body, "fingerprint": "tampered"}).status_code == 409
    for field, value in [
        ("parent_id", "missing"),
        ("dependencies", [{"item_id": body["items"][-1]["item_id"], "use": "result"}]),
        ("regions", [{"page": 1, "box": [0.8, 0, 0.5, 1]}]),
        ("regions", [{"page": 7, "box": [0, 0, 1, 1]}]),
        ("regions", [{"page": 1, "box": [0, -1, 1, 1]}]),
        ("number", "b"),
        ("level", "advanced"),
        ("solution", {**s.sources[5], "locator": 1}),
    ]:
        bad = copy.deepcopy(body)
        bad["items"][1][field] = value
        assert s.client.put(s.paper_url(), json=bad).status_code == 422, field
    assert s.client.get(s.paper_url()).status_code == 404
    for i in [4, 5, 6]:
        assert s.client.post(s.url + "/papers/preview", json=s.sources[i]).status_code == 422


def test_missing_prerequisite_blocks_only_related_items_and_marks_are_not_double_counted(
    study_exam,
):
    s = study_exam
    body = s.prepare()
    head, a, b, last = body["items"]
    a["checked"] = False
    b["dependencies"] = [{"item_id": a["item_id"], "use": "given"}]
    first = s.confirm(body=body)
    assert first["issues"] == {a["item_id"]: ["unchecked"], b["item_id"]: ["prerequisite"]}
    body.update(request_id="change", base_version=1)
    head["marks"] = 6
    second = s.confirm(body=body)
    assert "marks" in second["issues"][head["item_id"]]
    assert "shared" in second["issues"][a["item_id"]]
    assert last["item_id"] not in second["issues"]
    count = s.client.get(s.url + "/papers").json()["papers"][0]
    assert count["total_marks"] == 4 and not count["complete_marks"]


def test_revoke_answer_then_paper_does_not_replay_hidden_excerpts(study_exam, monkeypatch):
    s = study_exam
    body = s.prepare()
    body["items"][1]["solution"] = {**s.sources[4], "quote": "KEEP_ANSWER_HIDDEN", "locator": 1}
    first = s.confirm(body=body)
    assert first["items"][1]["solution"]
    revoked = {s.links[4]["material_id"]}

    def check(item):
        if item in revoked:
            raise PermissionError

    monkeypatch.setattr("deeptutor.services.course_study.access.assert_learning_material", check)
    current = s.client.get(s.paper_url())
    assert current.json()["unlinked_references"] == 1 and "KEEP_ANSWER_HIDDEN" not in current.text
    assert s.confirm(body=body)["items"][1]["solution"] is None
    revoked.add(s.links[0]["material_id"])
    assert s.client.get(s.paper_url()).status_code == 403
    assert s.client.put(s.paper_url(), json=body).status_code == 403
    hidden = s.client.get(s.url + "/papers").json()["papers"][0]
    assert not hidden["available"] and not hidden["title"] and not hidden["origins"]


@pytest.mark.parametrize(
    "prefixes",
    [
        ["i)", "ii)", "iii)", "iv)"],
        ["Ⅰ.", "Ⅱ.", "Ⅲ.", "Ⅳ."],
        ["（1）", "（2）", "（3）", "（4）"],
    ],
)
def test_four_methods_one_parent_distinguish_question_markers_from_decimal_plot_labels(prefixes):
    lines = ["Question 1 [16 points]", "0.25", "0.5", "0.75"]
    lines.extend(
        a + " " + b
        for a, b in zip(prefixes, ["最小周期", "翻转", "由图反求原图", "求能量"], strict=True)
    )
    doc = [(1, [Row(line, (i + 1) / 12) for i, line in enumerate(lines)])]
    root, *parts = segment_rows(doc, "s", "zh")
    assert root.marks == 16 and all(row.marks is None for row in parts)
    assert len(parts) == 4 and all(part.parent_id == root.item_id for part in parts)
    assert "周期" in parts[0].method and "能量" in parts[-1].method


def test_undated_legacy_set_never_invents_a_year():
    assert (
        ExamParseWorker()._persist_questions(
            None,
            set_row={},
            member={"exam_year": None},
            filename="unknown",
            questions=[object()],
            allow_llm_disambig=False,
            cancel_ev=threading.Event(),
        )
        == 0
    )


def test_same_page_solutions_are_cut_out_before_review():
    doc = [
        (
            1,
            [
                Row("1. One", 0.1),
                Row("2. Two", 0.2),
                Row("Answer key", 0.4),
                Row("Do not attach", 0.6),
            ],
        ),
        (2, [Row("3. Three", 0.2)]),
    ]
    one, two = segment_rows(doc, "s", "en")
    assert [one.number, two.number] == ["1", "2"]
    assert two.prompt == "2. Two" and two.regions[0].box[3] < 0.4


def test_explicit_reference_to_givens_is_not_an_answer_dependency():
    doc = [
        (
            1,
            [
                Row("1. One", 0.1),
                Row("ii) Plot the signal.", 0.2),
                Row("iii) Use the result from part ii.", 0.3),
                Row("iv) Sum the energy using a[n] from part ii.", 0.4),
            ],
        )
    ]
    _, source, result, given = segment_rows(doc, "s", "en")
    assert given.dependencies[0].item_id == source.item_id
    assert result.dependencies[0].use == "result" and given.dependencies[0].use == "given"


def test_undecoded_operator_is_not_ready_and_page_references_need_an_explicit_crop(study_exam):
    body = study_exam.prepare()
    body["items"][1]["prompt"] = "x[n] \ufffd 3"
    reviewed = study_exam.confirm(body=body)
    assert reviewed["issues"][body["items"][1]["item_id"]] == ["unclear_text"]
    prompt = "1. Match each entry in the left column with one waveform on the following page."
    assert segment_rows([(1, [Row(prompt, 0.2)])], "s", "en")[0].needs_figure


@pytest.mark.parametrize(
    ("head", "repeat"),
    [
        ("6. 区分两类响应", "6. 区分两类响应（续）"),
        ("第六题 题目", "第六题（续上页）"),
        ("Question 6. Sketch", "Question 6 (continued)"),
        ("Problem 6", "Problem 6 — cont’d"),
    ],
)
def test_explicit_continuations_keep_parent_and_do_not_append_an_answer_sheet(head, repeat):
    doc = [
        (1, [Row(head, 0.1), Row("零输入响应", 0.2)]),
        (2, [Row(repeat, 0.12), Row("Initial conditions table", 0.2)]),
        (3, [Row("仅供教师核对 / instructor", 0.1), Row("Key", 0.4)]),
    ]
    (one,) = segment_rows(doc, "s", "zh")
    assert [r.page for r in one.regions] == [1, 2]
    assert one.prompt == head + "\n零输入响应\nInitial conditions table"
    assert not one.checked and one.method == "零状态与零输入"


def test_continued_parent_keeps_children_but_does_not_invent_a_new_child():
    doc = [
        (1, [Row("Question 5", 0.1), Row("(a) Determine x", 0.5)]),
        (2, [Row("Question 5 (continued)", 0.1), Row("(b) Determine y", 0.2)]),
    ]
    group, first, second = segment_rows(doc, "s", "en")
    assert first.parent_id == second.parent_id == group.item_id
    assert [r.page for r in first.regions] == [1]
    assert [r.page for r in second.regions] == [2]


@pytest.mark.parametrize(
    ("page", "title", "position"),
    [
        (2, "6. A new part（续）", 0.1),
        (2, "6. More", 0.1),
        (2, "6. More（续）", 0.57),
        (2, "7. More（续）", 0.1),
        (4, "6. More（续）", 0.1),
        (2, "6. Continued fractions", 0.1),
    ],
)
def test_ambiguous_continuations_stay_separate_for_review(page, title, position):
    left, right = segment_rows(
        [(1, [Row("6. More", 0.1)]), (page, [Row(title, position)])], "s", "en"
    )
    assert left.prompt == "6. More" and right.prompt == title


def test_nested_roman_parts_retain_the_local_and_global_premises_then_return_to_letters():
    pages = [
        (
            1,
            [
                Row("Question 8. Draw a sample with replacement.", 0.1),
                Row("(a) Find the size of the sample space.", 0.2),
                Row("(b) Suppose the following events are independent.", 0.4),
                Row("(i) Find P(A ∪ B).", 0.5),
            ],
        ),
        (2, [Row("(ii) Find P(A | B).", 0.24), Row("(c) Give a counterexample.", 0.48)]),
    ]
    root, a, b, one, two, c = segment_rows(pages, "multi", "en")
    assert (a.parent_id, b.parent_id, c.parent_id) == (root.item_id,) * 3
    assert one.parent_id == two.parent_id == b.item_id
    assert one.regions[0].page == 1 and two.regions[0].page == 2
    assert len({i.item_id for i in (root, a, b, one, two, c)}) == 6


def test_ambiguous_letter_i_is_not_forced_under_h():
    rows = [Row("Question 2:", 0.05)]
    rows.extend(
        Row(f"({c}) Discuss the case {c}.", (j + 1) / 12) for j, c in enumerate("abcdefghi")
    )
    root, *children = segment_rows([(1, rows)], "alpha", "en")
    assert len(children) == 9 and all(c.parent_id == root.item_id for c in children)
