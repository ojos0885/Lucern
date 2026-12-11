"""Tier 1 F6: Deep Reading Loops (SocraticDrill, Paper FSRS Guard, Study Target, Learn+Build Stop-Line)."""

from __future__ import annotations

from contextlib import nullcontext
import json
from types import SimpleNamespace
from typing import Any

import pytest

from deeptutor.reading.paper_guard import enforce_paper_fsrs_guard, resolve_material_kind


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
            usage=SimpleNamespace(prompt_tokens=120, completion_tokens=80, total_tokens=200),
        )

    monkeypatch.setattr(AsyncCompletions, "create", _fake_create)


def test_paper_guard_enforce_paper_fsrs_guard_tracks(isolated_workspace: dict[str, Any]) -> None:
    """F6-01: enforce_paper_fsrs_guard blocks auto FSRS on papers unless explicit_opt_in=True."""
    from deeptutor.reading.store import ReadingStore
    from deeptutor.services.workspace.context import workspace_context

    paper = isolated_workspace["seed_material"](
        title="Attention Is All You Need",
        pages_text=["Page 1: Scaled dot-product attention uses 1/sqrt(d_k)."],
        material_kind="paper",
    )
    textbook = isolated_workspace["seed_material"](
        title="Linear Algebra Textbook",
        pages_text=["Chapter 1: Vector spaces and linear independence."],
        material_kind="textbook",
    )

    with workspace_context(isolated_workspace["workspace_id"]):
        store = ReadingStore()
        assert resolve_material_kind(paper["material_id"], reading_store=store) == "paper"
        assert resolve_material_kind(textbook["material_id"], reading_store=store) == "general"

        blocked = enforce_paper_fsrs_guard(
            paper["material_id"],
            reading_store=store,
            source="unit_probe",
        )
        assert blocked.allowed is False
        assert bool(blocked) is False
        assert blocked.material_kind == "paper"
        assert "paper_track_fsrs_suppressed" in blocked.suppressed_reason

        opted_in = enforce_paper_fsrs_guard(
            paper["material_id"],
            explicit_opt_in=True,
            reading_store=store,
            source="unit_probe",
        )
        assert opted_in.allowed is True
        assert bool(opted_in) is True

        allowed_book = enforce_paper_fsrs_guard(
            textbook["material_id"],
            reading_store=store,
            source="unit_probe",
        )
        assert allowed_book.allowed is True
        assert allowed_book.material_kind == "general"


def test_study_target_l0_paper_vs_l2_textbook(isolated_workspace: dict[str, Any]) -> None:
    """F6-02: PUT /api/practice/materials/{id}/study-target allows L0 on paper & L2+exam_date on textbook."""
    client = isolated_workspace["client"]
    headers = isolated_workspace["headers"]

    paper = isolated_workspace["seed_material"](
        title="FlashAttention-2 Paper",
        pages_text=["Page 1: Work partitioning across thread blocks and warps."],
        material_kind="paper",
    )
    textbook = isolated_workspace["seed_material"](
        title="Probability Textbook",
        pages_text=["Chapter 2: Conditional expectation and Bayes rule."],
        material_kind="textbook",
    )

    resp_paper = client.put(
        f"/api/practice/materials/{paper['material_id']}/study-target",
        headers=headers,
        json={"tier": "L0_overview", "exam_date": None},
    )
    assert resp_paper.status_code == 200, resp_paper.text
    assert resp_paper.json() == {"tier": "L0_overview", "exam_date": None}

    get_paper = client.get(
        f"/api/practice/materials/{paper['material_id']}/study-target",
        headers=headers,
    )
    assert get_paper.status_code == 200
    assert get_paper.json()["tier"] == "L0_overview"

    resp_book = client.put(
        f"/api/practice/materials/{textbook['material_id']}/study-target",
        headers=headers,
        json={"tier": "L2_solid80", "exam_date": "2026-12-20"},
    )
    assert resp_book.status_code == 200, resp_book.text
    assert resp_book.json() == {"tier": "L2_solid80", "exam_date": "2026-12-20"}

    get_book = client.get(
        f"/api/practice/materials/{textbook['material_id']}/study-target",
        headers=headers,
    )
    assert get_book.status_code == 200
    assert get_book.json() == {"tier": "L2_solid80", "exam_date": "2026-12-20"}


def test_reading_outcomes_track_defaults_and_explicit_to_fsrs(
    isolated_workspace: dict[str, Any],
) -> None:
    """F6-03: POST /api/reading/outcomes auto-syncs FSRS for textbook only; paper requires explicit opt-in."""
    client = isolated_workspace["client"]
    headers = isolated_workspace["headers"]

    paper = isolated_workspace["seed_material"](
        title="Sparse Transformers Paper",
        pages_text=["Page 1: Strided factorized attention lowers complexity to O(n sqrt(n))."],
        material_kind="paper",
    )
    textbook = isolated_workspace["seed_material"](
        title="Algorithms Textbook",
        pages_text=["Page 1: Merge sort runs in O(n log n) worst-case time."],
        material_kind="textbook",
    )

    book_save = client.post(
        "/api/reading/outcomes",
        headers=headers,
        json={
            "kind": "card",
            "title": "Merge sort complexity",
            "prompt": "What is the worst-case time complexity of merge sort?",
            "body": "O(n log n) due to log n halving levels with linear merge.",
            "sources": [
                {
                    "material_id": textbook["material_id"],
                    "locator": 1,
                    "revision": textbook["revision"],
                }
            ],
            "confirmed": True,
        },
    )
    assert book_save.status_code == 200, book_save.text
    assert book_save.json()["fsrs_synced"] is True

    paper_save = client.post(
        "/api/reading/outcomes",
        headers=headers,
        json={
            "kind": "card",
            "title": "Factorized attention",
            "prompt": "How do sparse transformers reduce attention complexity?",
            "body": "Strided and fixed attention patterns reduce complexity to O(n sqrt(n)).",
            "sources": [
                {
                    "material_id": paper["material_id"],
                    "locator": 1,
                    "revision": paper["revision"],
                }
            ],
            "confirmed": True,
        },
    )
    assert paper_save.status_code == 200, paper_save.text
    paper_body = paper_save.json()
    assert paper_body["fsrs_synced"] is False

    opt_in = client.post(
        f"/api/reading/outcomes/{paper_body['id']}/to-fsrs",
        headers=headers,
    )
    assert opt_in.status_code == 200, opt_in.text
    assert opt_in.json()["ok"] is True


def test_reading_outcomes_explicit_enqueue_fsrs_flag(
    isolated_workspace: dict[str, Any],
) -> None:
    """F6-04: POST /api/reading/outcomes honors explicit enqueue_fsrs flag on paper and textbook."""
    client = isolated_workspace["client"]
    headers = isolated_workspace["headers"]

    paper = isolated_workspace["seed_material"](
        title="LoRA Adaptation Paper",
        pages_text=["Page 1: Low-rank matrices BA freeze pretrained weights W0."],
        material_kind="paper",
    )

    resp = client.post(
        "/api/reading/outcomes",
        headers=headers,
        json={
            "kind": "card",
            "title": "LoRA rank update",
            "prompt": "How does LoRA parameterize weight updates?",
            "body": "W = W0 + BA where rank r << min(d, k).",
            "sources": [
                {
                    "material_id": paper["material_id"],
                    "locator": 1,
                    "revision": paper["revision"],
                }
            ],
            "confirmed": True,
            "enqueue_fsrs": True,
        },
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()["fsrs_synced"] is True


def test_socratic_drill_textbook_lifecycle_and_rubric_projection(
    isolated_workspace: dict[str, Any],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """F6-05: SocraticDrill start/get/answer hides rubric until resolved and auto-completes after item 2."""
    client = isolated_workspace["client"]
    headers = isolated_workspace["headers"]

    textbook = isolated_workspace["seed_material"](
        title="Convex Optimization",
        pages_text=[
            "Page 1: A set C is convex if tx + (1-t)y belongs to C for t in [0, 1].",
            "Page 2: Jensen's inequality states f(E[X]) <= E[f(X)] for convex f.",
        ],
        material_kind="textbook",
    )

    def _responder(prompt_text: str) -> dict[str, Any]:
        if "expected_key_points" in prompt_text or "questions" in prompt_text.lower():
            return {
                "items": [
                    {
                        "question": "What defines a convex set geometrically?",
                        "locator": 1,
                        "expected_key_points": ["Line segment between any two points stays inside C"],
                        "evidence_quote": "A set C is convex if tx + (1-t)y belongs to C for t in [0, 1].",
                        "common_misconception": "Confusing convex set with convex function.",
                    },
                    {
                        "question": "State Jensen's inequality for a convex function f.",
                        "locator": 2,
                        "expected_key_points": ["f(E[X]) <= E[f(X)]"],
                        "evidence_quote": "Jensen's inequality states f(E[X]) <= E[f(X)] for convex f.",
                        "common_misconception": "Reversing the inequality direction.",
                    },
                    {
                        "question": "What range must t satisfy in a convex combination?",
                        "locator": 1,
                        "expected_key_points": ["t in [0, 1]"],
                        "evidence_quote": "for t in [0, 1].",
                        "common_misconception": "Allowing negative weights t < 0.",
                    },
                ]
            }
        return {
            "verdict": "solid",
            "what_is_solid": "Accurately captures the definition and boundary condition.",
            "misalignment": "",
            "missing_link": "",
            "needs_followup": False,
            "followup_prompt": "",
            "blindspot_summary": "",
        }

    _stub_openai_json(monkeypatch, _responder)

    start = client.post(
        f"/api/reading/materials/{textbook['material_id']}/socratic-drills",
        headers=headers,
        json={"page_from": 1, "page_to": 2, "language": "en"},
    )
    assert start.status_code in {200, 201}, start.text
    drill = start.json()
    drill_id = drill["drill_id"]
    assert drill["track"] == "textbook"
    assert drill["status"] == "active"
    assert drill["current_index"] == 0
    assert drill["total_items"] == 3
    assert len(drill["items"]) == 1
    first_item = drill["items"][0]
    assert "expected_key_points" not in first_item
    assert "common_misconception" not in first_item
    assert first_item["evidence_quote"] == ""

    fetched = client.get(f"/api/reading/socratic-drills/{drill_id}", headers=headers)
    assert fetched.status_code == 200, fetched.text
    assert len(fetched.json()["items"]) == 1

    current_session = fetched.json()
    for idx in range(3):
        item = current_session["items"][idx]
        ans = client.post(
            f"/api/reading/socratic-drills/{drill_id}/answer",
            headers=headers,
            json={
                "item_id": item["item_id"],
                "answer_text": "Every convex combination tx + (1-t)y stays inside C for t in [0, 1].",
                "input_mode": "text",
            },
        )
        assert ans.status_code == 200, ans.text
        ans_body = ans.json()
        assert ans_body["verdict"] == "solid"
        assert ans_body["unlocked_next"] is True
        current_session = ans_body["session"]
        assert current_session["items"][idx]["resolved"] is True
        assert current_session["items"][idx]["evidence_quote"] != ""

    assert current_session["status"] == "completed"


def test_socratic_drill_paper_opt_in_memory(
    isolated_workspace: dict[str, Any],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """F6-06: Paper SocraticDrill routes blindspots to paper_note (0 auto FSRS) and allows opt-in-memory."""
    client = isolated_workspace["client"]
    headers = isolated_workspace["headers"]

    paper = isolated_workspace["seed_material"](
        title="FlashDecoding Paper",
        pages_text=[
            "Page 1: FlashDecoding splits KV-cache along sequence length for parallel reductions.",
        ],
        material_kind="paper",
    )

    def _responder(prompt_text: str) -> dict[str, Any]:
        if "expected_key_points" in prompt_text or "questions" in prompt_text.lower():
            return {
                "items": [
                    {
                        "question": "Why does FlashDecoding parallelize over the KV sequence dimension?",
                        "locator": 1,
                        "expected_key_points": ["Small batch decode under-utilizes SMs"],
                        "evidence_quote": "FlashDecoding splits KV-cache along sequence length for parallel reductions.",
                        "common_misconception": "Assuming batch size alone saturates GPU SMs.",
                    },
                    {
                        "question": "How are partial softmax outputs combined?",
                        "locator": 1,
                        "expected_key_points": ["Log-sum-exp rescaling reduction"],
                        "evidence_quote": "parallel reductions.",
                        "common_misconception": "Averaging unnormalized softmax scores.",
                    },
                    {
                        "question": "Which phase benefits most from FlashDecoding?",
                        "locator": 1,
                        "expected_key_points": ["Autoregressive token decoding"],
                        "evidence_quote": "FlashDecoding splits KV-cache along sequence length",
                        "common_misconception": "Prefill phase only.",
                    },
                ]
            }
        return {
            "verdict": "misconception",
            "what_is_solid": "Mentions parallel GPU execution.",
            "misalignment": "Confuses prefill compute saturation with decode memory bandwidth.",
            "missing_link": "Small-batch decoding leaves SMs idle without KV-sequence splitting.",
            "needs_followup": False,
            "followup_prompt": "",
            "blindspot_summary": "Needs distinction between prefill and KV-split decode.",
        }

    _stub_openai_json(monkeypatch, _responder)

    start = client.post(
        f"/api/reading/materials/{paper['material_id']}/socratic-drills",
        headers=headers,
        json={"page_from": 1, "page_to": 1, "language": "en"},
    )
    assert start.status_code in {200, 201}, start.text
    drill = start.json()
    assert drill["track"] == "paper"
    item_id = drill["items"][0]["item_id"]

    ans = client.post(
        f"/api/reading/socratic-drills/{drill['drill_id']}/answer",
        headers=headers,
        json={
            "item_id": item_id,
            "answer_text": "It only speeds up the initial prefill pass.",
            "input_mode": "text",
        },
    )
    assert ans.status_code == 200, ans.text
    ans_body = ans.json()
    assert ans_body["routed_destination"] == "paper_note"

    opt_in = client.post(
        f"/api/reading/socratic-drills/{drill['drill_id']}/opt-in-memory",
        headers=headers,
        json={"item_ids": [item_id]},
    )
    assert opt_in.status_code == 200, opt_in.text
    opt_body = opt_in.json()
    assert opt_body["committed_count"] >= 1
    assert len(opt_body["entry_ids"]) >= 1


def test_mastery_path_stop_line_toggle_and_verify(
    isolated_workspace: dict[str, Any],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """F6-07: Learn+Build stop-line PATCH toggles criteria and POST /verify marks stop_line verified."""
    client = isolated_workspace["client"]
    headers = isolated_workspace["headers"]

    _stub_openai_json(
        monkeypatch,
        lambda _p: {
            "passed": True,
            "feedback": "Verified deliverable meets the stop-line criteria.",
            "missing_criterion": "",
            "suggest_advance": True,
        },
    )

    create_resp = client.post(
        "/api/mastery-paths/topics",
        headers=headers,
        json={
            "name": "Build Async Worker Sprint",
            "goal": "Ship a bounded async queue prototype in one evening.",
            "path_kind": "project_sprint",
            "sprint_deliverable": "Working bounded asyncio queue CLI",
            "modules": [
                {
                    "name": "Milestone 1: Queue Core",
                    "order": 0,
                    "stop_line": {
                        "summary": "Implement bounded queue with backpressure test",
                        "criteria": [
                            {
                                "criterion_id": "crit_1",
                                "text": "Queue blocks producer when maxsize is reached",
                                "checked": False,
                            }
                        ],
                        "anti_rabbit_hole_note": "Do not implement distributed Redis brokers yet.",
                        "verification_prompt": "Explain how your queue bounds memory.",
                        "verification_mode": "open_check",
                    },
                    "knowledge_points": [
                        {"name": "Bounded asyncio.Queue backpressure", "type": "procedure"}
                    ],
                }
            ],
        },
    )
    assert create_resp.status_code == 200, create_resp.text
    topic = create_resp.json()
    book_id = topic.get("book_id") or topic.get("path_id") or topic["id"]
    modules = topic.get("modules") or topic["map"]["modules"]
    module_id = modules[0]["id"]

    toggle_resp = client.patch(
        f"/api/mastery-paths/{book_id}/modules/{module_id}/stop-line",
        headers=headers,
        json={"criterion_id": "crit_1", "checked": True},
    )
    assert toggle_resp.status_code == 200, toggle_resp.text
    toggled = toggle_resp.json()
    assert toggled["criteria"][0]["checked"] is True
    assert toggled["status"] in {"self_checked", "verified"}

    verify_resp = client.post(
        f"/api/mastery-paths/{book_id}/modules/{module_id}/stop-line/verify",
        headers=headers,
        json={
            "answer_text": "I used asyncio.Queue(maxsize=16) so put() suspends producers under load.",
            "language": "en",
        },
    )
    assert verify_resp.status_code == 200, verify_resp.text
    verified = verify_resp.json()
    assert verified["module_id"] == module_id
    assert verified["passed"] is True
    assert verified["stop_line"]["status"] == "verified"
    assert verified["suggest_advance"] is True


# Keep nullcontext import referenced in case callers expect clean namespace
_UNUSED = nullcontext
