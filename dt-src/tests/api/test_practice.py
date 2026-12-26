"""Practice must preserve source evidence while imports/reviews are retry safe."""

import asyncio
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import io
import json
import sqlite3

from fastapi import FastAPI
from fastapi.testclient import TestClient
from openpyxl import Workbook
import pytest

from deeptutor.api.routers import practice, question_notebook
from deeptutor.core.assessment import ASSESSMENT_SOURCES
from deeptutor.services.practice.importing import normalize_question, preview
from deeptutor.services.practice.scheduler import DAY, day_bounds, schedule
from deeptutor.services.practice.storage import PracticeStore, ReviewConflict
from deeptutor.services.session.sqlite_store import SQLiteSessionStore


@pytest.fixture
def bank(tmp_path, monkeypatch):
    store = SQLiteSessionStore(tmp_path / "practice.db")
    for module in (practice, question_notebook):
        monkeypatch.setattr(module, "get_sqlite_session_store", lambda: store)
    app = FastAPI()
    app.include_router(question_notebook.router, prefix="/bank")
    app.include_router(practice.router, prefix="/practice")
    with TestClient(app) as client:
        yield store, PracticeStore(store.db_path), client


def seed(store, **changes):
    async def run():
        await store.ensure_notebook_session("lesson", "Lesson")
        item = {
            "question_id": "q1",
            "question": "2 + 2?",
            "question_type": "single_choice",
            "options": {"A": "3", "B": "4"},
            "correct_answer": "B",
            "user_answer": "A",
            "is_correct": False,
            **changes,
        }
        await store.upsert_notebook_entries("lesson", [item])
        return await store.find_notebook_entry("lesson", item["question_id"])

    return asyncio.run(run())


def test_single_user_review_and_undo_share_the_sample_queue_owner(bank, monkeypatch):
    from deeptutor.services import auth

    monkeypatch.setattr(auth, "AUTH_ENABLED", False)
    store, _, client = bank
    entry = seed(
        store,
        source="sample_pack",
        result="ungraded",
        user_answer="",
        knowledge_point_id="sample.geometry.area",
    )
    queued = client.get("/practice/queue").json()
    card = next(item for item in queued if item["entry"]["id"] == entry["id"])
    question = f"/practice/questions/{entry['id']}"
    request_id = "sample_queue_owner_review"
    attempt = {
        "request_id": request_id,
        "version": card["state"]["version"],
        "rating": "again",
        "answer": "A",
    }
    response = client.post(question + "/review", json=attempt)
    assert response.status_code == 200, response.text
    retried = client.post(question + "/review", json=attempt)
    assert retried.status_code == 200
    assert client.get(question).json()["state"]["review_count"] == 1
    assert client.post(question + "/undo", json={"request_id": request_id}).status_code == 200
    restored = client.get(question).json()["state"]
    assert restored["version"] == card["state"]["version"]


def test_draft_save_requires_the_loaded_revision_when_supplied(bank):
    _, _, client = bank
    payload = {'scope': 'quiz', 'key': 'q:lesson:turn:q1', 'payload': {'typed': 'first'}, 'expected_updated_at': 0}
    first = client.put('/practice/drafts', json=payload)
    assert first.status_code == 200
    revision = first.json()['updated_at']
    payload.update(payload={'typed': 'new answer'}, expected_updated_at=revision)
    second = client.put('/practice/drafts', json=payload)
    assert second.status_code == 200 and second.json()['updated_at'] > revision
    late = client.put('/practice/drafts', json={**payload, 'payload': {'typed': 'late old answer'}})
    assert late.status_code == 409
    assert late.json()['detail']['code'] == 'draft_conflict'
    restored = client.get('/practice/drafts/quiz', params={'key': payload['key']})
    assert restored.json()['item']['payload'] == {'typed': 'new answer'}


@pytest.mark.parametrize("source", sorted(ASSESSMENT_SOURCES))
def test_every_producer_enrolls_mistakes_once(bank, source):
    store, repo, _ = bank
    entry = seed(store, source=source)
    first = repo.state(entry["id"])
    assert first["due_at"] == entry["created_at"] + DAY
    repo.review(entry["id"], "first_review", first["version"], "good", "B")
    reviewed = repo.state(entry["id"])
    seed(store, source=source)  # idempotent source re-save cannot reset the schedule
    assert repo.state(entry["id"]) == reviewed


def test_ungraded_imports_are_not_mistakes_and_review_preserves_original(bank):
    store, repo, client = bank
    entry = seed(store, result="ungraded")
    assert repo.overview("UTC")["mistakes"] == 0
    payload = {"request_id": "submission_00000001", "version": 0, "rating": "again", "answer": "A"}
    assert client.post(f"/practice/questions/{entry['id']}/review", json=payload).status_code == 200
    assert repo.overview("UTC")["mistakes"] == 1
    original = asyncio.run(store.get_notebook_entry(entry["id"]))
    for field in ("user_answer", "result", "is_correct", "correct_answer", "created_at"):
        assert original[field] == entry[field]
    assert client.get("/bank/entries?mistakes_only=true").json()["total"] == 1


def test_duplicate_review_and_two_tabs_cannot_advance_twice(bank):
    store, repo, _ = bank
    entry = seed(store)
    args = (entry["id"], "same_request", 0, "good", "B")
    with ThreadPoolExecutor(max_workers=2) as executor:
        results = list(executor.map(lambda _: repo.review(*args), range(2)))
    assert results[0] == results[1]
    assert repo.state(entry["id"])["review_count"] == 1
    with pytest.raises(ReviewConflict):
        repo.review(entry["id"], "other_request", 0, "easy", "B")
    with pytest.raises(ReviewConflict):
        repo.review(entry["id"], "same_request", 0, "again", "A")


@pytest.mark.parametrize("result", ["ungraded", "incorrect"])
def test_lost_undo_response_retry_restores_saved_momentum(bank, result):
    store, repo, client = bank
    entry = seed(store, result=result)
    base = f"/practice/questions/{entry['id']}"
    payload = {
        "request_id": "lost_undo_response_0001", "version": 0, "rating": "good", "answer": "B",
    }
    initial = client.get("/practice/momentum").json()
    assert client.post(base + "/review", json=payload).status_code == 200
    undo = {"request_id": payload["request_id"]}
    first = client.post(base + "/undo", json=undo)
    assert first.status_code == 200
    assert first.json()["momentum_state"] == initial
    # Treat the first response as lost. Reopen the database and retry the
    # same command, as the UI does while it still shows the reward pulse.
    reopened = PracticeStore(store.db_path)
    before = reopened.state(entry["id"])
    retry = client.post(base + "/undo", json=undo)
    assert retry.status_code == 200
    assert retry.json() == {**first.json(), "already_undone": True}
    assert reopened.state(entry["id"]) == before


def test_undone_review_cannot_replay_a_success_or_reward(bank):
    store, repo, client = bank
    entry = seed(store)
    base = f"/practice/questions/{entry['id']}"
    payload = {"request_id": "undone_review_0001", "version": 0, "rating": "good", "answer": "B"}
    first = client.post(base + "/review", json=payload)
    assert first.status_code == 200
    assert client.post(base + "/review", json=payload).json() == first.json()
    assert client.post(base + "/undo", json={"request_id": payload["request_id"]}).status_code == 200
    before = repo.state(entry["id"])
    retry = client.post(base + "/review", json=payload)
    assert retry.status_code == 409
    assert repo.state(entry["id"]) == before
    assert client.get("/practice/momentum").json()["momentumTotal"] == 0
    assert client.get("/practice/momentum").json()["reviewCount"] == 0
    fresh = client.post(base + "/review", json={**payload, "request_id": "fresh_review_0002"})
    assert fresh.status_code == 200
    assert repo.state(entry["id"])["review_count"] == 1
    mom_after = client.get("/practice/momentum").json()
    assert mom_after["reviewCount"] == 1
    assert mom_after["momentumTotal"] == 0
    assert mom_after["shieldAvailable"] is False
    assert fresh.json()["reward_pulse"]["momentumDelta"] == 0


def test_old_undo_retry_returns_current_state_without_reverting_new_work(bank):
    store, repo, client = bank
    entry = seed(store)
    base = f"/practice/questions/{entry['id']}"
    payload = {"request_id": "old_undo_retry_0001", "version": 0, "rating": "good", "answer": "B"}
    assert client.post(base + "/review", json=payload).status_code == 200
    undo = {"request_id": payload["request_id"]}
    assert client.post(base + "/undo", json=undo).status_code == 200
    fresh = client.post(base + "/review", json={**payload, "request_id": "new_work_00000002"})
    assert fresh.status_code == 200
    current = repo.state(entry["id"])
    momentum = client.get("/practice/momentum").json()
    retry = client.post(base + "/undo", json=undo)
    assert retry.status_code == 200
    assert retry.json()["already_undone"] is True
    assert retry.json()["momentum_state"] == momentum
    assert retry.json()["review_count"] == current["review_count"]
    assert retry.json()["due_at"] == current["due_at"]
    assert repo.state(entry["id"]) == current


def test_concurrent_undo_retries_both_return_committed_momentum(bank):
    store, repo, _ = bank
    entry = seed(store)
    saved = repo.review(entry["id"], "concurrent_undo_0001", 0, "good", "B")
    assert saved["reward_pulse"]["momentumDelta"] == 0
    assert saved["reward_pulse"]["reviewCount"] == 1
    with ThreadPoolExecutor(max_workers=2) as executor:
        results = list(executor.map(
            lambda _: PracticeStore(store.db_path).undo(entry["id"], "concurrent_undo_0001"),
            range(2),
        ))
    assert sorted(row["already_undone"] for row in results) == [False, True]
    for row in results:
        assert row["momentum_state"] == repo.momentum_state()
        assert row["momentum_state"]["momentumTotal"] == 0
        assert row["momentum_state"]["reviewCount"] == 0
    assert repo.state(entry["id"])["review_count"] == 0


@pytest.mark.parametrize("later_time", [100, 99])
def test_undo_uses_committed_attempt_order_when_wall_clock_ties_or_moves_back(bank, later_time):
    store, repo, _ = bank
    entry = seed(store)
    first = repo.review(entry["id"], "clock_first_00001", 0, "good", "B", now=100)
    repo.review(entry["id"], "clock_second_0002", first["version"], "good", "B", now=later_time)
    with pytest.raises(ReviewConflict):
        repo.undo(entry["id"], "clock_first_00001")
    undone = repo.undo(entry["id"], "clock_second_0002")
    assert undone["review_count"] == 1
    assert repo.state(entry["id"])["version"] == first["version"]


def test_reloaded_momentum_matches_saved_feedback_after_clock_moves_back(bank):
    store, repo, _ = bank
    entries = [seed(store, question_id=f"clock-feedback-{index}") for index in range(3)]
    scope = {"owner_id": "alice", "workspace_id": "probability"}
    repo.review(entries[0]["id"], "clock_feedback_0001", 0, "good", "B", now=100, **scope)
    repo.review(entries[1]["id"], "clock_feedback_0002", 0, "good", "B", now=101, **scope)
    miss = repo.review(entries[2]["id"], "clock_feedback_0003", 0, "again", "A", now=99, **scope)
    assert miss["reward_pulse"]["comboCount"] == 0
    reloaded = PracticeStore(store.db_path).momentum_state(**scope)
    assert reloaded["comboCount"] == miss["reward_pulse"]["comboCount"]
    assert reloaded["shieldAvailable"] == miss["reward_pulse"]["shieldAvailable"]


def test_momentum_replay_does_not_sort_same_time_events_by_random_id(bank, monkeypatch):
    from types import SimpleNamespace

    from deeptutor.services.practice import feedback_engine

    store, repo, _ = bank
    entries = [seed(store, question_id=f"tied-feedback-{index}") for index in range(3)]
    identifiers = iter(["c" * 32, "b" * 32, "a" * 32])
    monkeypatch.setattr(feedback_engine, "uuid4", lambda: SimpleNamespace(hex=next(identifiers)))
    repo.review(entries[0]["id"], "tied_feedback_001", 0, "good", "B", now=100)
    repo.review(entries[1]["id"], "tied_feedback_002", 0, "good", "B", now=100)
    miss = repo.review(entries[2]["id"], "tied_feedback_003", 0, "again", "A", now=100)
    assert miss["reward_pulse"]["comboCount"] == 0
    assert PracticeStore(store.db_path).momentum_state()["comboCount"] == 0


def test_undo_marker_is_checked_for_presence_not_truthiness(bank):
    store, repo, _ = bank
    entry = seed(store)
    repo.review(entry["id"], "epoch_undo_000001", 0, "good", "B", now=1)
    original = repo.undo(entry["id"], "epoch_undo_000001", now=0)
    repeated = repo.undo(entry["id"], "epoch_undo_000001", now=2)
    assert repeated == {**original, "already_undone": True}


@pytest.mark.parametrize("has_prior_miss", [False, True])
def test_withdrawn_answer_is_not_mastery_evidence(bank, has_prior_miss):
    store, repo, client = bank
    entry = seed(store)
    version = 0
    if has_prior_miss:
        version = repo.review(entry["id"], "prior_miss_000001", 0, "again", "A")["version"]
    repo.review(entry["id"], "withdraw_evidence_01", version, "good", "B")
    assert repo.evidence(entry["id"])["state"] == "independent"
    repo.undo(entry["id"], "withdraw_evidence_01")
    single = client.get(f"/practice/questions/{entry['id']}/evidence")
    batch = client.get("/practice/evidence/batch", params={"entry_ids": str(entry["id"])})
    assert single.status_code == batch.status_code == 200
    assert single.json() == batch.json()["items"][0]
    assert single.json()["state"] == ("unmastered" if has_prior_miss else "unattempted")
    # Withdrawing a verdict keeps its historical attempt record for audit.
    assert single.json()["attempts"] == (2 if has_prior_miss else 1)
    for path in ("/practice/evidence/summary", "/practice/evidence/summary/grouped"):
        summary = client.get(path)
        assert summary.status_code == 200
        assert summary.json()["counts"]["independent"] == 0
        assert summary.json()["denominator"] == int(has_prior_miss)


def test_mastery_evidence_uses_last_committed_verdict_after_clock_moves_back(bank):
    store, repo, _ = bank
    entry = seed(store)
    first = repo.review(entry["id"], "evidence_first_01", 0, "good", "B", now=100)
    repo.review(entry["id"], "evidence_second_2", first["version"], "again", "A", now=99)
    current = repo.evidence(entry["id"])
    assert current["correct"] is False
    assert current["state"] == "unmastered"
    assert repo.evidence_batch([entry["id"]])["items"] == [current]
    assert repo.evidence_summary()["counts"]["independent"] == 0
    repo.undo(entry["id"], "evidence_second_2", now=101)
    assert repo.evidence(entry["id"])["state"] == "independent"


def test_server_rejects_incorrect_answer_with_success_rating(bank):
    store, repo, client = bank
    entry = seed(store)
    response = client.post(
        f"/practice/questions/{entry['id']}/review",
        json={"request_id": "submission_00000001", "version": 0, "rating": "good", "answer": "A"},
    )
    assert response.status_code == 422
    assert repo.state(entry["id"])["review_count"] == 0


def test_source_key_change_invalidates_open_question(bank):
    store, repo, _ = bank
    entry = seed(store)
    seed(store, correct_answer="A")
    with pytest.raises(ReviewConflict):
        repo.review(entry["id"], "stale", 0, "good", "A")


def test_timezone_due_order_and_resolved_entries(bank):
    store, repo, client = bank
    old = seed(store)
    new = seed(store, question_id="q2")
    with repo.connect() as conn:
        conn.execute("UPDATE practice_review_state SET due_at=100 WHERE entry_id=?", (old["id"],))
        conn.execute("UPDATE practice_review_state SET due_at=200 WHERE entry_id=?", (new["id"],))
    assert repo.queue("Asia/Shanghai", now=DAY) == [old["id"], new["id"]]
    asyncio.run(store.update_notebook_entry(old["id"], {"resolved": True}))
    assert repo.queue("UTC", now=DAY) == [new["id"]]
    assert repo.overview("UTC", now=DAY)["mistakes"] == 2
    with repo.connect() as conn:
        conn.execute("UPDATE sessions SET deleted_at=1 WHERE id='lesson'")
    assert repo.overview("UTC", now=DAY)["total"] == 0
    assert repo.queue("UTC", now=DAY) == []
    assert client.get(f"/practice/questions/{old['id']}").status_code == 404
    assert (
        client.post(f"/practice/questions/{old['id']}/check", json={"answer": "B"}).status_code
        == 404
    )


def test_first_mistake_timestamp_follows_first_failed_practice(bank):
    store, repo, _ = bank
    entry = seed(store, result="ungraded")
    repo.review(entry["id"], "correct_first", 0, "good", "B", now=100)
    repo.review(entry["id"], "wrong_later", 1, "again", "A", now=200)
    assert repo.state(entry["id"])["first_wrong_at"] == 200


def test_source_mistake_after_success_uses_the_actual_wrong_date(bank):
    store, repo, _ = bank
    entry = seed(store, result="ungraded")
    repo.review(entry["id"], "initial-success", 0, "good", "B", now=100)
    with repo.connect() as conn:
        conn.execute(
            "UPDATE notebook_entries SET result='incorrect', is_correct=0, updated_at=200 WHERE id=?",
            (entry["id"],),
        )
    assert repo.state(entry["id"])["first_wrong_at"] == 200


def test_oversized_spreadsheet_dimensions_and_csv_cells_are_rejected(bank):
    _, _, client = bank
    book = Workbook()
    book.active.cell(row=1, column=1000, value="question")
    output = io.BytesIO()
    book.save(output)
    book.close()
    for name, data in [
        ("wide.xlsx", output.getvalue()),
        ("large.csv", b"question,answer\n" + b"a" * 200000 + b",yes\n"),
    ]:
        response = client.post("/practice/import/preview", files={"file": (name, data)})
        assert response.status_code == 422


def test_import_preview_commit_retries_dedup_tags_and_no_source_overwrite(bank):
    store, repo, client = bank
    data = "题目,题型,A,B,答案,标签\n2+2=?,单选题,3,4,B,数学\n".encode()
    result = client.post(
        "/practice/import/preview", files={"file": ("questions.csv", data)}, data={"target": "bank"}
    ).json()
    assert result["valid"] == 1 and result["token"]
    assert repo.overview("UTC")["total"] == 0  # preview does not alter the bank
    commit = client.post("/practice/import/commit", json={"token": result["token"]})
    assert commit.json() == {"created": 1, "duplicates": 0, "total": 1}
    assert (
        client.post("/practice/import/commit", json={"token": result["token"]}).json()
        == commit.json()
    )
    questions = [
        normalize_question({"question": "2+2=?", "A": "3", "B": "4", "answer": "B", "tags": "复习"})
    ]
    again = repo.commit_import(repo.stage_import("again.json", "mistakes", questions))
    assert again["duplicates"] == 1
    listing = asyncio.run(store.list_notebook_entries())
    assert listing["total"] == 1
    entry = listing["items"][0]
    assert entry["result"] == "ungraded"
    assert {category["name"] for category in entry["categories"]} == {"数学", "复习"}
    assert repo.overview("UTC")["mistakes"] == 1


def test_adding_a_reviewed_duplicate_to_mistakes_preserves_the_verdict(bank):
    _, repo, _ = bank
    question = normalize_question({"question": "2+2=?", "A": "3", "B": "4", "answer": "B"})
    result = repo.commit_import(
        repo.stage_import("set.json", "bank", [question]), include_entry_ids=True
    )
    entry_id = result["entry_ids"][0]
    repo.review(entry_id, "import_review_001", 0, "good", "B")
    before = repo.state(entry_id)
    duplicate = repo.commit_import(repo.stage_import("again.json", "mistakes", [question]))
    assert duplicate["duplicates"] == 1
    assert repo.state(entry_id) == before
    assert repo.evidence(entry_id)["state"] == "independent"


def test_invalid_row_blocks_entire_import_and_reports_line(bank):
    _, repo, client = bank
    result = client.post(
        "/practice/import/preview",
        files={"file": ("file.csv", b"question,answer\ngood,yes\nbad,\n")},
    ).json()
    assert result["token"] is None
    assert result["errors"][0]["row"] == 3
    assert result["valid"] == 1
    assert repo.overview("UTC")["total"] == 0


def test_template_round_trips_and_formulas_are_rejected(bank):
    _, _, client = bank
    for format in ("csv", "xlsx"):
        data = client.get(f"/practice/import/template?format={format}").content
        assert len(preview(data, f"template.{format}")["questions"]) == 4
    book = Workbook()
    book.active.append(["question", "answer"])
    book.active.append(["=1+1", "2"])
    file = io.BytesIO()
    book.save(file)
    with pytest.raises(ValueError, match="formulas"):
        preview(file.getvalue(), "formulas.xlsx")


def test_multi_select_text_and_json_validation():
    row = normalize_question(
        {"题干": "Primes?", "题型": "多选题", "options": ["2", "3", "4"], "答案": "AB"}
    )
    assert row["correct_answer"] == "A,B"
    assert preview(json.dumps([row]).encode(), "q.json")["questions"][0]["question"] == "Primes?"
    with pytest.raises(ValueError, match="500"):
        preview(json.dumps([row] * 501).encode(), "many.json")


def test_additive_migration_is_idempotent(bank):
    store, repo, _ = bank
    entry = seed(store)
    with repo.connect() as conn:
        for trigger in (
            "practice_capture_insert",
            "practice_capture_update",
            "practice_invalidate_question",
        ):
            conn.execute(f"DROP TRIGGER {trigger}")
        conn.execute("DROP TABLE practice_review_state")
    upgraded = SQLiteSessionStore(store.db_path)
    state = repo.state(entry["id"])
    assert state["first_wrong_at"] == entry["created_at"]
    restored = asyncio.run(upgraded.get_notebook_entry(entry["id"]))
    assert {k: v for k, v in restored.items() if k not in {"practice", "categories"}} == entry
    SQLiteSessionStore(store.db_path)
    assert repo.state(entry["id"]) == state
    asyncio.run(upgraded.delete_notebook_entry(entry["id"]))
    with repo.connect() as conn:
        assert conn.execute("SELECT COUNT(*) FROM practice_review_state").fetchone()[0] == 0


def test_import_transaction_rolls_back(bank):
    _, repo, _ = bank
    token = repo.stage_import(
        "q.json", "bank", [normalize_question({"question": "Q", "answer": "A"})]
    )
    with repo.connect() as conn:
        conn.execute(
            "CREATE TRIGGER reject_import BEFORE INSERT ON notebook_entries BEGIN SELECT RAISE(ABORT, 'unavailable'); END"
        )
    with pytest.raises(sqlite3.IntegrityError):
        repo.commit_import(token)
    assert repo.overview("UTC")["total"] == 0
    with repo.connect() as conn:
        conn.execute("DROP TRIGGER reject_import")
    assert repo.commit_import(token)["created"] == 1


def test_daily_scheduler_and_dst():
    now = datetime(2026, 3, 8, 12, tzinfo=timezone.utc).timestamp()
    start, end = day_bounds("America/New_York", now)
    assert end - start == 23 * 3600
    with pytest.raises(ValueError):
        day_bounds("not/a-zone", now)
    good = schedule({}, "good", now)
    better = schedule(good, "good", good["due_at"])
    again = schedule(better, "again", better["due_at"])
    assert good["interval_days"] < better["interval_days"]
    assert 0 < again["interval_days"] < 1
    assert again["lapses"] == 1 and again["review_count"] == 3
    assert schedule({}, "easy", now)["due_at"] > good["due_at"]
    hard = schedule(better, "hard", now)
    assert (
        schedule(hard, "good", now)["interval_days"] >= schedule(hard, "hard", now)["interval_days"]
    )


def test_malformed_files_are_validation_errors(bank):
    _, _, client = bank
    for filename, data in [
        ("broken.xlsx", b"not a workbook"),
        ("broken.json", b"{"),
        ("old.xls", b"old format"),
    ]:
        response = client.post("/practice/import/preview", files={"file": (filename, data)})
        assert response.status_code == 422


def test_import_receipts_and_questions_are_isolated_between_stores(bank, tmp_path):
    _, repo, _ = bank
    token = repo.stage_import(
        "q.json", "bank", [normalize_question({"question": "Q", "answer": "A"})]
    )
    other = SQLiteSessionStore(tmp_path / "other-user.db")
    other_repo = PracticeStore(other.db_path)
    with pytest.raises(LookupError):
        other_repo.commit_import(token)
    repo.commit_import(token)
    assert other_repo.overview("UTC")["total"] == 0
    with pytest.raises(LookupError):
        other_repo.review(1, "other-user-attempt", 0, "again", "")


def test_imports_keep_file_provenance_without_creating_sessions(bank):
    store, repo, client = bank
    question = normalize_question({"question": "Q", "answer": "A"})
    repo.commit_import(repo.stage_import("lesson.csv", "mistakes", [question]))
    listing = asyncio.run(store.list_notebook_entries())
    assert listing["total"] == 1
    item = listing["items"][0]
    assert item["session_id"] == ""
    assert item["origin_type"] == "external_import"
    assert item["origin_ref"] == "practice-import"
    assert item["material_id"].startswith("import:")
    assert repo.overview("UTC")["mistakes"] == 1
    assert asyncio.run(store.list_sessions()) == []
    assert client.get("/bank/entries").json()["total"] == 1
    assert client.get("/practice/summary").json()["mistakes"] == 1


def test_analytics_separates_creation_first_mistake_and_repeat_reviews(bank):
    store, repo, client = bank
    now = datetime(2026, 9, 19, 12, tzinfo=timezone.utc).timestamp()
    entry = seed(store, source="mastery_path", result="ungraded")
    with repo.connect() as conn:
        conn.execute(
            "UPDATE notebook_entries SET created_at=? WHERE id=?", (now - 3 * DAY, entry["id"])
        )
    repo.review(entry["id"], "first-wrong", 0, "again", "A", now=now - DAY)
    repo.review(entry["id"], "second-wrong", 1, "again", "A", now=now)
    repo.review(entry["id"], "second-wrong", 1, "again", "A", now=now)
    report = repo.analytics("Asia/Shanghai", 7, now=now)
    assert report["totals"] == {
        "questions": 1, "mistakes": 1, "reviews": 2,
        "graded": 2, "correct": 0, "revealed": 0,
    }
    assert len(report["daily"]) == 7
    assert report["daily"][-4] == {
        "date": "2026-09-16",
        "questions": 1,
        "mistakes": 0,
        "reviews": 0,
        "graded": 0,
        "correct": 0,
        "revealed": 0,
    }
    assert report["daily"][-2]["mistakes"] == 1
    assert report["daily"][-1]["mistakes"] == 0
    assert report["daily"][-2]["graded"] == report["daily"][-1]["graded"] == 1
    # Source buckets describe activity; accuracy belongs to totals/day buckets.
    assert report["sources"] == [
        {"source": "mastery_path", "questions": 1, "mistakes": 1, "reviews": 2}
    ]
    asyncio.run(store.update_notebook_entry(entry["id"], {"resolved": True}))
    assert repo.analytics("Asia/Shanghai", 7, now=now)["totals"] == report["totals"]
    assert client.get("/practice/analytics?days=8").status_code == 422
    assert client.get("/practice/analytics?timezone=not-a-zone").status_code == 422


def test_analytics_local_midnight_dst_zero_days_and_deleted_sources(bank):
    store, repo, _ = bank
    now = datetime(2026, 3, 10, 12, tzinfo=timezone.utc).timestamp()
    # These straddle local midnight during the daylight-saving transition.
    entries = [seed(store, question_id=f"dst-{i}", source="book") for i in range(2)]
    timestamps = [
        datetime(2026, 3, 8, 4, 59, tzinfo=timezone.utc).timestamp(),
        datetime(2026, 3, 8, 5, 1, tzinfo=timezone.utc).timestamp(),
    ]
    with repo.connect() as conn:
        for entry, ts in zip(entries, timestamps, strict=True):
            conn.execute("UPDATE notebook_entries SET created_at=? WHERE id=?", (ts, entry["id"]))
            conn.execute(
                "UPDATE practice_review_state SET first_wrong_at=? WHERE entry_id=?",
                (ts, entry["id"]),
            )
    data = repo.analytics("America/New_York", 7, now=now)
    by_day = {row["date"]: row for row in data["daily"]}
    assert by_day["2026-03-07"]["questions"] == by_day["2026-03-08"]["questions"] == 1
    assert by_day["2026-03-09"]["questions"] == 0
    with repo.connect() as conn:
        conn.execute("UPDATE sessions SET deleted_at=? WHERE id='lesson'", (now,))
    assert repo.analytics("America/New_York", 7, now=now)["sources"] == []

def test_r26_hint_resume_is_read_only_and_does_not_leak_unused_cached_levels(bank):
    store, repo, client = bank
    entry = seed(store)
    for level in (1, 2, 3):
        repo.save_hint(entry["id"], level, f"hint-{level}", "model", "test")
    url = f"/practice/questions/{entry['id']}/hint-state"
    assert client.get(url).json()["hints"] == {}
    repo.record_hint(entry["id"], 1, revealed=False)
    first = client.get(url).json()
    assert first["hints"] == {"1": "hint-1"}
    assert client.get(url).json() == first
    assert first["requests"] == 1 and first["answer_revealed"] is False
    repo.record_hint(entry["id"], 2, revealed=False)
    assert client.get(url).json()["hints"] == {"1": "hint-1", "2": "hint-2"}
    repo.record_hint(entry["id"], 3, revealed=True)
    assert client.get(url).json()["hints"]["3"] == "hint-3"

def test_r26_hint_resume_after_reference_uses_saved_answer_without_generation(bank):
    store, repo, client = bank
    entry = seed(store)
    base = f"/practice/questions/{entry['id']}"
    assert client.get(base + "/hint-state").json()["hints"] == {}
    assert client.post(base + "/reference").json()["correct_answer"] == "B"
    result = client.get(base + "/hint-state").json()
    assert result["hints"]["3"] == "B" and result["answer_revealed"] is True
    assert result["requests"] == 1

@pytest.mark.parametrize("assistance,expected", [(0,"independent"),(1,"hinted"),(3,"revealed")])
def test_r26_check_review_distinguishes_assistance_and_starts_next_attempt_clean(bank, assistance, expected):
    store, repo, client = bank
    entry = seed(store)
    base = f"/practice/questions/{entry['id']}"
    if assistance == 1:
        repo.save_hint(entry["id"], 1, "direction", "model", "test")
        repo.record_hint(entry["id"], 1, revealed=False)
    elif assistance == 3:
        assert client.post(base + "/reference").status_code == 200
    before = client.get(base + "/hint-state").json()
    assert client.post(base + "/check", json={"answer":"B"}).json()["correct"] is True
    assert client.get(base + "/hint-state").json() == before
    version = client.get(base).json()["state"]["version"]
    saved = client.post(base + "/review", json={"request_id":"r26-check-review-0001", "version":version, "answer":"B", "rating":"good"})
    assert saved.status_code == 200, saved.text
    assert client.get(base + "/evidence").json()["state"] == expected
    after = client.get(base + "/hint-state").json()
    assert after["hints"] == {} and after["hint_level_used"] == 0


def test_summary_serializes_only_the_due_recall_supported_by_history(bank):
    import time

    store, repo, client = bank
    empty = client.get("/practice/summary").json()
    assert empty["reviewed_due_count"] == 0
    assert empty["reviewed_due_retrievability"] is None
    item = seed(store)
    now = time.time()
    with repo.connect() as conn:
        conn.execute(
            "UPDATE practice_review_state SET due_at=? WHERE entry_id=?", (now - 5, item["id"])
        )
    fresh = client.get("/practice/summary").json()
    assert fresh["due"] == 1
    assert fresh["reviewed_due_count"] == 0
    assert fresh["reviewed_due_retrievability"] is None
    with repo.connect() as conn:
        conn.execute(
            """UPDATE practice_review_state SET review_count=1,
            last_review_at=?, effective_anchor_at=?, stability=1.0 WHERE entry_id=?""",
            (now - DAY, now - DAY, item["id"]),
        )
    rated = client.get("/practice/summary").json()
    assert rated["reviewed_due_count"] == 1
    assert rated["reviewed_due_retrievability"] == pytest.approx(0.90, abs=0.001)
