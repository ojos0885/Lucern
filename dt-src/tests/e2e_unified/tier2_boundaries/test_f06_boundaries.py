"""Tier 2 boundary, negative, and security tests for F6 (Deep Reading Loops: SocraticDrill, Paper Guard, StopLine)."""

from __future__ import annotations

import json
import sqlite3
from types import SimpleNamespace
from typing import Any

import pytest

from deeptutor.learning.models import (
    KnowledgePoint,
    KnowledgeType,
    LearningModule,
    LearningProgress,
    TopicMetadata,
)
from deeptutor.learning.storage import LearningStore
from deeptutor.services.session.sqlite_store import get_sqlite_session_store


def _stub_openai_json(monkeypatch: pytest.MonkeyPatch, responder: Any) -> None:
    """Stub external OpenAI SDK transport only (never deeptutor.* domain logic)."""
    from openai.resources.chat.completions import AsyncCompletions

    async def _fake_create(self: Any, *args: Any, **kwargs: Any) -> Any:
        messages = kwargs.get("messages") or []
        prompt_text = "\n".join(str(m.get("content") or "") for m in messages if isinstance(m, dict))
        payload = responder(prompt_text)
        content = payload if isinstance(payload, str) else json.dumps(payload, ensure_ascii=False)
        return SimpleNamespace(
            choices=[SimpleNamespace(message=SimpleNamespace(content=content))],
            usage=SimpleNamespace(prompt_tokens=100, completion_tokens=60, total_tokens=160),
        )

    monkeypatch.setattr(AsyncCompletions, "create", _fake_create)


def test_f06_socratic_drill_hidden_rubric_zero_leakage_and_max_followups_1(
    isolated_workspace: dict,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """E5: SocraticDrill hides rubric/evidence until resolved==True and caps followups at 1."""
    client = isolated_workspace["client"]
    headers = isolated_workspace["headers"]
    mat = isolated_workspace["seed_material"](
        title="Linear Algebra Textbook",
        pages_text=[
            "Chapter 1: Eigenvalues\nDefinition: Av = lambda v for nonzero v.\n"
            "Theorem 1.1: Symmetric matrices have real eigenvalues."
        ],
        material_kind="textbook",
    )

    def _responder(prompt_text: str) -> dict[str, Any]:
        if "expected_key_points" in prompt_text or "questions" in prompt_text.lower():
            return {
                "items": [
                    {
                        "question": "What condition defines an eigenvector v?",
                        "locator": 1,
                        "expected_key_points": ["Av = lambda v for nonzero v"],
                        "evidence_quote": "Definition: Av = lambda v for nonzero v.",
                        "common_misconception": "Allowing v = 0 as an eigenvector.",
                    },
                    {
                        "question": "What holds for eigenvalues of symmetric matrices?",
                        "locator": 1,
                        "expected_key_points": ["Real eigenvalues"],
                        "evidence_quote": "Theorem 1.1: Symmetric matrices have real eigenvalues.",
                        "common_misconception": "Expecting complex eigenvalues.",
                    },
                    {
                        "question": "Can an eigenvector be the zero vector?",
                        "locator": 1,
                        "expected_key_points": ["No, v must be nonzero"],
                        "evidence_quote": "for nonzero v.",
                        "common_misconception": "Including the zero vector.",
                    },
                ]
            }
        if "Something about vectors" in prompt_text:
            return {
                "verdict": "partial",
                "what_is_solid": "Mentions vectors.",
                "misalignment": "",
                "missing_link": "Missing Av = lambda v and nonzero condition.",
                "needs_followup": True,
                "followup_prompt": "Write the exact eigenvalue relation for nonzero v.",
                "blindspot_summary": "",
            }
        return {
            "verdict": "solid",
            "what_is_solid": "Exact eigenvalue definition with nonzero constraint.",
            "misalignment": "",
            "missing_link": "",
            "needs_followup": False,
            "followup_prompt": "",
            "blindspot_summary": "",
        }

    _stub_openai_json(monkeypatch, _responder)

    start_resp = client.post(
        f"/api/reading/materials/{mat['material_id']}/socratic-drills",
        headers=headers,
        json={"page_from": 1, "page_to": 1, "language": "en"},
    )
    assert start_resp.status_code in {200, 201}, start_resp.text
    drill = start_resp.json()
    assert drill["current_index"] == 0
    assert len(drill["items"]) == 1
    item0 = drill["items"][0]
    assert "expected_key_points" not in item0
    assert "common_misconception" not in item0
    assert item0.get("evidence_quote", "") == ""

    get_resp = client.get(
        f"/api/reading/socratic-drills/{drill['drill_id']}",
        headers=headers,
    )
    assert get_resp.status_code == 200, get_resp.text
    fetched = get_resp.json()
    assert len(fetched["items"]) == 1
    assert "expected_key_points" not in fetched["items"][0]
    assert fetched["items"][0].get("evidence_quote", "") == ""

    # First partial attempt triggers 1 followup; second attempt resolves and reveals evidence_quote
    ans1 = client.post(
        f"/api/reading/socratic-drills/{drill['drill_id']}/answer",
        headers=headers,
        json={"item_id": item0["item_id"], "answer_text": "Something about vectors", "input_mode": "text"},
    )
    assert ans1.status_code == 200, ans1.text
    body1 = ans1.json()
    assert body1["needs_followup"] is True
    assert body1["unlocked_next"] is False
    assert body1["session"]["items"][0].get("evidence_quote", "") == ""

    ans2 = client.post(
        f"/api/reading/socratic-drills/{drill['drill_id']}/answer",
        headers=headers,
        json={"item_id": item0["item_id"], "answer_text": "Av equals lambda v for nonzero eigenvector v", "input_mode": "text"},
    )
    assert ans2.status_code == 200, ans2.text
    body2 = ans2.json()
    assert body2["needs_followup"] is False
    assert body2["session"]["items"][0]["resolved"] is True
    assert body2["session"]["items"][0]["evidence_quote"] != ""


def test_f06_socratic_drill_paper_misconception_and_slip_zero_fsrs(
    isolated_workspace: dict,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Paper SocraticDrill misconception routes to paper_note (0 FSRS) and slip routes to none."""
    client = isolated_workspace["client"]
    headers = isolated_workspace["headers"]
    paper = isolated_workspace["seed_material"](
        title="Attention Is All You Need",
        pages_text=[
            "arXiv:1706.03762\nAbstract\nWe propose the Transformer based solely on attention mechanisms.\n"
            "Scaled dot-product attention divides by sqrt(d_k) to prevent softmax saturation."
        ],
        material_kind="paper",
    )

    def _responder(prompt_text: str) -> dict[str, Any]:
        if "expected_key_points" in prompt_text or "questions" in prompt_text.lower():
            return {
                "items": [
                    {
                        "question": "Why does scaled dot-product attention divide by sqrt(d_k)?",
                        "locator": 1,
                        "expected_key_points": ["Prevent softmax saturation for large dot products"],
                        "evidence_quote": "Scaled dot-product attention divides by sqrt(d_k) to prevent softmax saturation.",
                        "common_misconception": "Thinking sqrt(d_k) reduces parameter count.",
                    },
                    {
                        "question": "What mechanism does the Transformer rely on exclusively?",
                        "locator": 1,
                        "expected_key_points": ["Attention mechanisms without recurrence"],
                        "evidence_quote": "We propose the Transformer based solely on attention mechanisms.",
                        "common_misconception": "Claiming it uses LSTM recurrence.",
                    },
                    {
                        "question": "What happens to softmax gradients when dot products grow large?",
                        "locator": 1,
                        "expected_key_points": ["Extremely small gradients from saturation"],
                        "evidence_quote": "to prevent softmax saturation.",
                        "common_misconception": "Assuming gradients explode instead of vanish.",
                    },
                ]
            }
        if "typo" in prompt_text.lower():
            return {
                "verdict": "slip",
                "what_is_solid": "Understands pure attention architecture.",
                "misalignment": "Minor naming slip.",
                "missing_link": "",
                "needs_followup": False,
                "followup_prompt": "",
                "blindspot_summary": "",
            }
        return {
            "verdict": "misconception",
            "what_is_solid": "",
            "misalignment": "Explicit skip or misconception on attention scaling.",
            "missing_link": "Dividing by sqrt(d_k) keeps dot-product variance near 1.",
            "needs_followup": False,
            "followup_prompt": "",
            "blindspot_summary": "Review role of 1/sqrt(d_k) against softmax saturation.",
        }

    _stub_openai_json(monkeypatch, _responder)

    start_resp = client.post(
        f"/api/reading/materials/{paper['material_id']}/socratic-drills",
        headers=headers,
        json={"page_from": 1, "page_to": 1, "language": "en"},
    )
    assert start_resp.status_code in {200, 201}, start_resp.text
    drill = start_resp.json()
    assert drill["track"] == "paper"
    item0 = drill["items"][0]

    # Skipping is not evidence of a misconception, including in the paper track.
    ans_skip = client.post(
        f"/api/reading/socratic-drills/{drill['drill_id']}/answer",
        headers=headers,
        json={"item_id": item0["item_id"], "answer_text": "I don't know, skip this question.", "input_mode": "text"},
    )
    assert ans_skip.status_code == 200, ans_skip.text
    res0 = ans_skip.json()
    assert res0["needs_followup"] is False
    assert res0["verdict"] == "unclear"
    assert res0["routed_destination"] == "none"
    assert res0["routed_ref_id"] == ""
    assert res0["session"]["items"][0]["blindspot_summary"] == ""
    assert res0["unlocked_next"] is True
    skipped_memory = client.post(
        f"/api/reading/socratic-drills/{drill['drill_id']}/opt-in-memory",
        headers=headers,
        json={"item_ids": [item0["item_id"]]},
    )
    assert skipped_memory.status_code == 400

    # Trigger careless slip on item 1 -> routes strictly to none (0 FSRS)
    item1 = res0["session"]["items"][1]
    ans_slip = client.post(
        f"/api/reading/socratic-drills/{drill['drill_id']}/answer",
        headers=headers,
        json={"item_id": item1["item_id"], "answer_text": "Minor typo: self-attention layers only.", "input_mode": "text"},
    )
    assert ans_slip.status_code == 200, ans_slip.text
    res1 = ans_slip.json()
    assert res1["routed_destination"] == "none"

    # A confirmed misconception still goes to the paper note without a review row.
    item2 = res1["session"]["items"][2]
    confirmed = client.post(
        f"/api/reading/socratic-drills/{drill['drill_id']}/answer",
        headers=headers,
        json={"item_id": item2["item_id"], "answer_text": "The gradients explode.", "input_mode": "text"},
    )
    assert confirmed.status_code == 200, confirmed.text
    assert confirmed.json()["verdict"] == "misconception"
    assert confirmed.json()["routed_destination"] == "paper_note"

    db_path = get_sqlite_session_store().db_path
    assert db_path.is_file()
    with sqlite3.connect(db_path) as conn:
        has_tbl = conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='practice_review_state'"
        ).fetchone()
        assert has_tbl is not None
        assert conn.execute("SELECT COUNT(*) FROM practice_review_state").fetchone()[0] == 0


def test_f06_study_target_put_rejects_paper_non_l0_and_exam_date_422(
    isolated_workspace: dict,
) -> None:
    """E6: PUT /api/practice/materials/{id}/study-target returns 422 for paper non-L0 or exam_date."""
    client = isolated_workspace["client"]
    headers = isolated_workspace["headers"]
    paper = isolated_workspace["seed_material"](
        title="Denoising Diffusion Probabilistic Models",
        pages_text=["arXiv:2006.11239\nAbstract\nWe present high quality image synthesis using diffusion."],
        material_kind="paper",
    )

    bad_tier = client.put(
        f"/api/practice/materials/{paper['material_id']}/study-target",
        headers=headers,
        json={"tier": "L2_solid80"},
    )
    assert bad_tier.status_code == 422, bad_tier.text

    bad_date = client.put(
        f"/api/practice/materials/{paper['material_id']}/study-target",
        headers=headers,
        json={"tier": "L0_overview", "exam_date": "2026-12-01"},
    )
    assert bad_date.status_code == 422, bad_date.text

    ok_l0 = client.put(
        f"/api/practice/materials/{paper['material_id']}/study-target",
        headers=headers,
        json={"tier": "L0_overview"},
    )
    assert ok_l0.status_code == 200, ok_l0.text
    assert ok_l0.json()["tier"] == "L0_overview"


def test_f06_reading_outcomes_paper_enqueue_fsrs_defaults_false(
    isolated_workspace: dict,
) -> None:
    """POST /api/reading/outcomes defaults enqueue_fsrs=False for academic papers (0 auto-FSRS)."""
    client = isolated_workspace["client"]
    headers = isolated_workspace["headers"]
    paper = isolated_workspace["seed_material"](
        title="LoRA Low-Rank Adaptation",
        pages_text=["arXiv:2106.09685\nAbstract\nLoRA freezes pretrained weights and injects rank decomposition."],
        material_kind="paper",
    )

    save_resp = client.post(
        "/api/reading/outcomes",
        headers=headers,
        json={
            "kind": "card",
            "title": "LoRA Rank Decomposition",
            "prompt": "How does LoRA reduce trainable parameters?",
            "body": "It constrains weight updates with low-rank matrices BA.",
            "sources": [{"material_id": paper["material_id"], "locator": 1, "revision": paper["revision"]}],
            "confirmed": True,
        },
    )
    assert save_resp.status_code == 200, save_resp.text
    data = save_resp.json()
    assert data.get("fsrs_synced", False) is False


def test_f06_stop_line_invalid_book_id_400_unassigned_403_and_active_lease_409(
    e2e_auth_app,
) -> None:
    """StopLine routes return 400 on invalid book_id, 403 on unassigned path, and 409 on active lease."""
    e2e_auth_app.seed_user("owner_u", role="user")
    e2e_auth_app.seed_user("other_learner", role="learner")
    owner_hdrs = e2e_auth_app.make_headers("owner_u")
    other_hdrs = e2e_auth_app.make_headers("other_learner")

    bad_id = e2e_auth_app.client.patch(
        "/api/mastery-paths/bad:book/modules/m1/stop-line",
        headers=owner_hdrs,
        json={"criterion_id": "c1", "checked": True},
    )
    assert bad_id.status_code == 400

    # Create a real MasteryTopic under owner_u's scope
    from deeptutor.multi_user.identity import get_user
    from deeptutor.multi_user.models import CurrentUser
    from deeptutor.multi_user.paths import scope_for_user, user_context

    owner_rec = get_user("owner_u")
    assert owner_rec is not None
    owner_user = CurrentUser(
        id=str(owner_rec["id"]),
        username="owner_u",
        role="user",
        scope=scope_for_user(str(owner_rec["id"]), is_admin=False),
    )
    book_id = "sprint_stop_line_01"
    with user_context(owner_user):
        store = LearningStore()
        progress = LearningProgress(
            book_id=book_id,
            name="Sprint Path",
            modules=[
                LearningModule(
                    id="m1",
                    name="Module 1",
                    order=0,
                    knowledge_points=[
                        KnowledgePoint(
                            id="kp1",
                            name="Procedure KP",
                            type=KnowledgeType.PROCEDURE,
                            module_id="m1",
                        )
                    ],
                    stop_line={
                        "summary": "Ship sprint deliverable",
                        "criteria": [
                            {"criterion_id": "c1", "text": "Pass unit test", "checked": False}
                        ],
                        "anti_rabbit_hole_note": "Stay scoped",
                        "verification_prompt": "Explain the deliverable",
                        "verification_mode": "open_check",
                    },
                )
            ],
        )
        store.save(progress)
        store.put_topic(TopicMetadata(path_id=book_id, goal="Ship sprint"), [])

    # Unassigned learner receives 403
    unassigned = e2e_auth_app.client.patch(
        f"/api/mastery-paths/{book_id}/modules/m1/stop-line",
        headers=other_hdrs,
        json={"criterion_id": "c1", "checked": True},
    )
    assert unassigned.status_code == 403

    # Active lease held by another API mutation yields 409
    with user_context(owner_user):
        store = LearningStore()
        store.acquire_path_lease(book_id, "__path_api__", "busy-op", bind_session=False)
    try:
        conflict = e2e_auth_app.client.patch(
            f"/api/mastery-paths/{book_id}/modules/m1/stop-line",
            headers=owner_hdrs,
            json={"criterion_id": "c1", "checked": True},
        )
        assert conflict.status_code == 409
    finally:
        with user_context(owner_user):
            LearningStore().release_path_lease(book_id, turn_id="busy-op")
