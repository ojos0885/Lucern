"""Tier 4 real-world E2E scenario 5: Learn+Build Project Sprint -> Stop-Line -> Side-Quest."""

from __future__ import annotations

import json
from types import SimpleNamespace
from typing import Any

from tests.e2e_unified.helpers import ws_turn


def _install_openai_json_stub(monkeypatch: Any, responder: Any) -> None:
    """Stub only external OpenAI transport for non-streaming JSON calls."""
    from openai.resources.chat.completions import AsyncCompletions

    async def _fake_create(self: Any, *args: Any, **kwargs: Any) -> Any:
        messages = kwargs.get("messages") or []
        prompt_text = "\n".join(str(m.get("content") or "") for m in messages if isinstance(m, dict))
        payload = responder(prompt_text)
        content = payload if isinstance(payload, str) else json.dumps(payload, ensure_ascii=False)
        return SimpleNamespace(
            choices=[
                SimpleNamespace(
                    message=SimpleNamespace(content=content, tool_calls=None),
                    finish_reason="stop",
                )
            ],
            usage=SimpleNamespace(prompt_tokens=64, completion_tokens=48, total_tokens=112),
        )

    monkeypatch.setattr(AsyncCompletions, "create", _fake_create)


def _install_openai_ws_stub(monkeypatch: Any, reply_text: str) -> None:
    async def _fake_create(*_args: Any, **kwargs: Any) -> Any:
        if kwargs.get("stream"):

            async def _stream():
                yield SimpleNamespace(
                    choices=[
                        SimpleNamespace(
                            delta=SimpleNamespace(
                                content=reply_text,
                                tool_calls=None,
                                reasoning_content=None,
                            ),
                            finish_reason="stop",
                        )
                    ],
                    usage=None,
                )

            return _stream()
        return SimpleNamespace(
            choices=[
                SimpleNamespace(
                    message=SimpleNamespace(content=reply_text, tool_calls=None),
                    finish_reason="stop",
                )
            ],
            usage=SimpleNamespace(prompt_tokens=16, completion_tokens=10, total_tokens=26),
        )

    monkeypatch.setattr("openai.resources.chat.completions.AsyncCompletions.create", _fake_create)


def test_scenario_05_learn_build_sprint_stop_line_and_side_quest(
    isolated_workspace: dict[str, Any],
    monkeypatch: Any,
) -> None:
    """Scenario 5: Learn+Build Project Sprint -> Stop-Line Toggle -> Verify -> Side-Quest No-Mutation."""
    from deeptutor.learning.storage import LearningStore
    from deeptutor.services.workspace.context import workspace_context

    client = isolated_workspace["client"]
    headers = isolated_workspace["headers"]

    _install_openai_json_stub(
        monkeypatch,
        lambda _p: {
            "passed": True,
            "feedback": "Verified deterministic merge rank order.",
            "missing_criterion": "",
            "suggest_advance": True,
        },
    )

    created = client.post(
        "/api/mastery-paths/topics",
        headers=headers,
        json={
            "name": "Build BPE Tokenizer",
            "goal": "Build a byte-pair encoding tokenizer in pure Python.",
            "path_kind": "project_sprint",
            "sprint_deliverable": "Byte-pair encoding tokenizer in pure Python",
            "modules": [
                {
                    "name": "Pair Counting & Merging",
                    "order": 0,
                    "stop_line": {
                        "summary": "Validate merge table on ASCII corpus before Unicode edge cases",
                        "criteria": [
                            {
                                "criterion_id": "crit_1",
                                "text": "Round-trip encode/decode passes",
                                "checked": False,
                            }
                        ],
                        "anti_rabbit_hole_note": "Skip regex pre-tokenization optimizations for now.",
                        "verification_prompt": "Why must merge order be preserved at decode/encode time?",
                        "verification_mode": "open_check",
                    },
                    "knowledge_points": [
                        {"name": "Most Frequent Pair", "type": "procedure"}
                    ],
                }
            ],
        },
    )
    assert created.status_code == 200, created.text
    topic = created.json()
    book_id = topic.get("book_id") or topic.get("path_id") or topic["id"]
    modules = topic.get("modules") or topic["map"]["modules"]
    module_id = modules[0]["id"]

    toggled = client.patch(
        f"/api/mastery-paths/{book_id}/modules/{module_id}/stop-line",
        headers=headers,
        json={"criterion_id": "crit_1", "checked": True},
    )
    assert toggled.status_code == 200, toggled.text
    assert toggled.json()["criteria"][0]["checked"] is True

    verified = client.post(
        f"/api/mastery-paths/{book_id}/modules/{module_id}/stop-line/verify",
        headers=headers,
        json={
            "answer_text": "Merge ranks encode priority so new pairs are merged in deterministic order.",
            "language": "en",
        },
    )
    assert verified.status_code == 200, verified.text
    with workspace_context(isolated_workspace["workspace_id"]):
        progress_before = LearningStore().load(book_id)

    _install_openai_ws_stub(
        monkeypatch,
        "UTF-8 encodes each scalar into 1-4 bytes cleanly.",
    )
    sq = ws_turn(
        client,
        "Side-Quest: briefly clarify UTF-8 continuation bits.",
        capability="chat",
        headers=headers,
    )
    assert sq["done"] is not None and sq["done"].get("type") == "done", sq
    with workspace_context(isolated_workspace["workspace_id"]):
        assert LearningStore().load(book_id) == progress_before
