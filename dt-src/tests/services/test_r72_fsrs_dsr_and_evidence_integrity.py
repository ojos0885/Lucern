"""Round 72 Batch 1 tests: true py-fsrs DSR memory state, post-attempt check/flip integrity,
and harvested bank New-Pool quota hygiene."""

from __future__ import annotations

import asyncio
import sqlite3
import time

from fastapi import FastAPI
from fastapi.testclient import TestClient
import pytest

from deeptutor.api.routers import practice
from deeptutor.services.practice.question_harvester import (
    commit_harvested_questions,
    harvest_questions_preview,
)
from deeptutor.services.practice.scheduler import (
    DAY,
    compute_card_retrievability,
    schedule,
)
from deeptutor.services.practice.storage import PracticeStore
from deeptutor.services.session.sqlite_store import SQLiteSessionStore


def test_r72_fsrs_mature_lapse_preserves_post_lapse_stability_on_graduation():
    """Forgetting a mature 60d card must compute & preserve S'_f instead of resetting to new-card w[2]."""
    now = 1_700_000_000.0
    mature_state = {
        "interval_days": 60.0,
        "stability": 60.0,
        "difficulty": 5.0,
        "card_state": "review",
        "ease": 2.5,
        "streak": 5,
        "lapses": 0,
        "review_count": 6,
        "last_review_at": now - 60.0 * DAY,
        "version": 6,
        "is_mistake": 0,
    }

    lapsed = schedule(mature_state, "again", now)
    assert lapsed["card_state"] == "relearning"
    assert lapsed["lapses"] == 1
    # 10-minute relearning step for display queue
    assert lapsed["interval_days"] == pytest.approx(0.007, abs=0.002)
    # Underlying FSRS-6 post-lapse stability S'_f (~2.99d for S=60d, R=0.90) is preserved
    # strictly above new-card w[2] (~2.31d) instead of wiping history back to a brand-new card
    assert 2.6 <= lapsed["stability"] < 40.0

    # 10 minutes later in the same session, learner recalls it correctly (`good`)
    graduated = schedule(lapsed, "good", now + 600.0)
    assert graduated["card_state"] == "review"
    assert graduated["stability"] == pytest.approx(lapsed["stability"], rel=1e-3)
    assert graduated["interval_days"] >= 2.6


def test_r72_fsrs_new_card_again_then_good_graduates_to_one_day():
    """A brand-new card missed on first contact enters `learning` and graduates to a solid 1-day check."""
    now = 1_700_000_000.0
    new_state = {
        "interval_days": 1.0,
        "stability": None,
        "difficulty": None,
        "card_state": "new",
        "ease": 2.5,
        "streak": 0,
        "lapses": 0,
        "review_count": 0,
        "last_review_at": None,
        "version": 0,
        "is_mistake": 0,
    }

    first_miss = schedule(new_state, "again", now)
    assert first_miss["card_state"] == "learning"
    assert first_miss["interval_days"] == pytest.approx(0.007, abs=0.002)

    graduated = schedule(first_miss, "good", now + 600.0)
    assert graduated["card_state"] == "review"
    assert graduated["interval_days"] == pytest.approx(1.0, abs=0.01)


def test_r72_fsrs_exam_cap_and_high_retention_never_amputate_stability():
    """Pre-exam cap & high desired_retention scale display interval ONLY; true stability S stays intact."""
    now = 1_700_000_000.0
    mature = {
        "interval_days": 40.0,
        "stability": 40.0,
        "difficulty": 4.5,
        "card_state": "review",
        "ease": 2.6,
        "streak": 4,
        "lapses": 0,
        "review_count": 5,
        "last_review_at": now - 35.0 * DAY,
        "version": 5,
        "is_mistake": 1,
    }

    pre_exam = schedule(mature, "good", now, days_to_exam=5, desired_retention=0.95)
    assert pre_exam["exam_capped"] is True
    assert pre_exam["interval_days"] <= 4.0
    # True stability grew above 40d instead of being crushed to 4d!
    assert pre_exam["stability"] > 40.0
    # Retrievability 4 days later reflects true stability (> 0.96), NOT interval=4d!
    r_4d = compute_card_retrievability(pre_exam, now + 4.0 * DAY)
    assert r_4d > 0.96

    # Post-exam review 4 days later starts from preserved stability (> 40d), not 4d
    post_exam = schedule(pre_exam, "good", now + 4.0 * DAY, days_to_exam=None, desired_retention=0.90)
    assert post_exam["stability"] > pre_exam["stability"]
    assert post_exam["interval_days"] > 40.0


def test_r72_post_submit_check_and_flip_do_not_poison_independent_evidence(tmp_path, monkeypatch):
    """Submitting via /check or flipping via /reference(post_attempt_flip) must NOT mark answer_revealed=1."""
    store = SQLiteSessionStore(tmp_path / "practice_r72.db")
    monkeypatch.setattr(practice, "get_sqlite_session_store", lambda: store)
    app = FastAPI()
    app.include_router(practice.router, prefix="/practice")

    async def seed():
        await store.ensure_notebook_session("r72_s", "R72")
        await store.upsert_notebook_entries(
            "r72_s",
            [
                {
                    "question_id": "r72_mcq",
                    "question": "求 $f(x)=\\sin(3x)$ 的导数",
                    "question_type": "single_choice",
                    "options": {"A": "cos(3x)", "B": "3cos(3x)"},
                    "correct_answer": "B",
                    "explanation": "按链式法则外层求导乘内层导数 3。",
                    "is_correct": False,
                },
                {
                    "question_id": "r72_open",
                    "question": "简述中心极限定理的直观意义",
                    "question_type": "short_answer",
                    "options": {},
                    "correct_answer": "独立同分布随机变量均值近似服从正态分布",
                    "explanation": "样本量足够大时标准化均值趋近标准正态。",
                    "is_correct": False,
                },
            ],
        )
        e1 = await store.find_notebook_entry("r72_s", "r72_mcq")
        e2 = await store.find_notebook_entry("r72_s", "r72_open")
        return e1, e2

    mcq, open_q = asyncio.run(seed())
    assert mcq is not None and open_q is not None

    with TestClient(app) as client:
        # 1) Blank check on objective MCQ must NOT leak answer
        blank_resp = client.post(f"/practice/questions/{mcq['id']}/check", json={"answer": ""})
        assert blank_resp.status_code == 200
        assert "correct_answer" not in blank_resp.json()

        # 2) Wrong check on objective MCQ returns inline explanation + deterministic misconception, clean hint_state
        wrong_resp = client.post(f"/practice/questions/{mcq['id']}/check", json={"answer": "A"})
        assert wrong_resp.status_code == 200
        wdata = wrong_resp.json()
        assert wdata["correct"] is False
        assert wdata["correct_answer"] == "B"
        assert "链式法则" in wdata["explanation"]
        assert wdata["misconception"]["code"] == "chain_rule_missing_inner"
        assert client.get(f"/practice/questions/{mcq['id']}/hint-state").json()["answer_revealed"] is False

        # 3) Correct check + review stays `independent`!
        ok_resp = client.post(f"/practice/questions/{mcq['id']}/check", json={"answer": "B"})
        assert ok_resp.status_code == 200
        assert ok_resp.json()["correct"] is True
        assert ok_resp.json()["correct_answer"] == "B"
        ver = client.get(f"/practice/questions/{mcq['id']}").json()["state"]["version"]
        rev = client.post(
            f"/practice/questions/{mcq['id']}/review",
            json={"request_id": "r72_clean_mcq_pass_01", "version": ver, "rating": "good", "answer": "B"},
        )
        assert rev.status_code == 200
        assert client.get(f"/practice/questions/{mcq['id']}/evidence").json()["state"] == "independent"
        # SQLite persisted true DSR columns
        state_after = PracticeStore(store.db_path).state(mcq["id"])
        assert state_after["stability"] is not None and state_after["stability"] > 0
        assert state_after["difficulty"] is not None
        assert state_after["card_state"] == "review"

        # 4) Undo restores exact DSR state cleanly
        undo = client.post(
            f"/practice/questions/{mcq['id']}/undo",
            json={"request_id": "r72_clean_mcq_pass_01"},
        )
        assert undo.status_code == 200
        assert PracticeStore(store.db_path).state(mcq["id"])["review_count"] == 0

        # 5) Open flashcard flip via /check AND /reference(post_attempt_flip) never poisons answer_revealed
        flip = client.post(f"/practice/questions/{open_q['id']}/check", json={"answer": ""})
        assert flip.status_code == 200
        assert flip.json()["correct"] is None
        assert "正态分布" in flip.json()["correct_answer"]
        ref_flip = client.post(
            f"/practice/questions/{open_q['id']}/reference",
            json={"phase": "post_attempt_flip"},
        )
        assert ref_flip.status_code == 200
        assert client.get(f"/practice/questions/{open_q['id']}/hint-state").json()["answer_revealed"] is False


def test_r72_harvested_bank_questions_enter_new_pool_not_due_backlog(tmp_path, monkeypatch):
    """Harvesting `target='bank'` must keep unseen items in the Anki V3 New Pool (not review_count=1)."""
    store = SQLiteSessionStore(tmp_path / "harvest_r72.db")
    monkeypatch.setenv("DEEPTUTOR_DATA_DIR", str(tmp_path / "data_r72"))
    # Force deterministic offline parser without external LLM calls
    from deeptutor.services.practice import question_harvester as qh

    async def _no_llm(**_kwargs):
        return []

    monkeypatch.setattr(qh, "_extract_via_llm", _no_llm)

    sample_paper = (
        "1. 1 + 1 等于多少？\nA. 1\nB. 2\nC. 3\nD. 4\n答案：B\n\n"
        "2. 2 + 3 等于多少？\nA. 4\nB. 5\nC. 6\nD. 7\n答案：B\n"
    )
    preview = asyncio.run(
        harvest_questions_preview(
            store.db_path,
            target="bank",
            raw_text=sample_paper,
            language="zh",
        )
    )
    assert preview["total"] == 2
    committed = asyncio.run(commit_harvested_questions(store, token=preview["token"]))
    assert committed["imported_count"] == 2

    repo = PracticeStore(store.db_path)
    ov = repo.overview("UTC", now=time.time() + 2 * DAY)
    assert ov["unseen_bank_total"] == 2
    assert ov["due"] == 0
    with sqlite3.connect(store.db_path) as conn:
        cnt = conn.execute("SELECT COUNT(*) FROM practice_review_state").fetchone()[0]
    assert cnt == 0
