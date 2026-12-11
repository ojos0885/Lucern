"""Tier 3 pairwise cross-feature E2E tests: Pedagogy, Tracks, Voice, Drills & Stop-Line."""

from __future__ import annotations

import json
from types import SimpleNamespace
from typing import Any

from tests.e2e_unified.helpers import ws_turn


def _install_openai_json_stub(monkeypatch: Any, responder: Any) -> None:
    """Stub only the external OpenAI transport for non-streaming JSON calls."""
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


def _install_openai_ws_stub(monkeypatch: Any, reply_text: str) -> list[list[dict[str, Any]]]:
    """Stub only the external OpenAI transport while exercising real deeptutor prompt/pipeline."""
    captured_messages: list[list[dict[str, Any]]] = []

    async def _fake_create(*_args: Any, **kwargs: Any) -> Any:
        msgs = kwargs.get("messages")
        if isinstance(msgs, list):
            captured_messages.append([dict(m) for m in msgs if isinstance(m, dict)])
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
            usage=SimpleNamespace(prompt_tokens=24, completion_tokens=16, total_tokens=40),
        )

    monkeypatch.setattr("openai.resources.chat.completions.AsyncCompletions.create", _fake_create)
    return captured_messages


def test_pair_research_pro_paper_direct_escape_and_trust_posture(
    isolated_workspace: dict[str, Any],
    monkeypatch: Any,
) -> None:
    """Pair research_pro + paper material + TurnRequest.pedagogy_turn direct escape + TrustPosture."""
    client = isolated_workspace["client"]
    headers = isolated_workspace["headers"]

    prof = client.put(
        "/api/settings/learning-profile",
        headers=headers,
        json={
            "scope": "account",
            "initialized": True,
            "cognitive_band": "research_pro",
            "ui_surface_preset": "research_studio",
            "pedagogy_rhythm": {"feynman_first": "gentle", "one_bite": "auto"},
        },
    )
    assert prof.status_code == 200, prof.text

    mat = isolated_workspace["seed_material"](
        title="Gradient Flow Paper",
        pages_text=[
            "Theorem 1 [p.1]: Stochastic gradient descent converges under PL condition.",
            "Section 2 [p.2]: Empirical ablation on ImageNet.",
        ],
        material_kind="paper",
    )

    _install_openai_ws_stub(
        monkeypatch,
        "By Theorem 1 [p.1], convergence holds directly without extra scaffolding.",
    )
    turn = ws_turn(
        client,
        "Summarize the convergence bound from Theorem 1.",
        capability="immersive_reading",
        reading_material_id=mat["material_id"],
        reading_workspace_id=mat["reading_workspace_id"],
        headers=headers,
        pedagogy_turn={"feynman_action": "skip_direct", "one_bite_action": "expand_all"},
    )
    done = turn["done"]
    assert done is not None and done.get("type") == "done", turn
    meta = done.get("metadata") or {}
    ped_meta = meta.get("turn_pedagogy_meta")
    trust_meta = meta.get("trust_posture_meta")
    assert isinstance(ped_meta, dict), meta
    assert ped_meta.get("effective_band") == "research_pro"
    assert ped_meta.get("feynman_skipped") is True
    assert ped_meta.get("suppress_micro_check_bar") is True
    assert ped_meta.get("stage") == "direct"
    assert isinstance(trust_meta, dict), meta
    assert trust_meta.get("posture") == "grounded"
    assert int(trust_meta.get("locator_count") or 0) >= 1


def test_pair_foundational_worldview_feynman_one_bite_kv_cache_prefix(
    isolated_workspace: dict[str, Any],
    monkeypatch: Any,
) -> None:
    """Pair foundational + learning_worldview + feynman_invite/one_bite_step + Zone A/B KV-Cache."""
    client = isolated_workspace["client"]
    headers = isolated_workspace["headers"]

    r1 = client.put(
        "/api/settings/learning-profile",
        headers=headers,
        json={
            "scope": "account",
            "initialized": True,
            "cognitive_band": "foundational",
            "sub_band": "junior_high",
            "ui_surface_preset": "focused_study",
            "learning_worldview": {"preset": "cafe_ops", "custom_domain": ""},
            "pedagogy_rhythm": {"feynman_first": "strict", "one_bite": "always"},
        },
    )
    assert r1.status_code == 200, r1.text

    captured = _install_openai_ws_stub(
        monkeypatch,
        "Imagine balancing coffee orders step by step.\n"
        '<<pace-meta {"estimated_total": 3, "next_bite_label": "Step 2"}>>',
    )
    t1 = ws_turn(
        client,
        "Explain linear equations with two unknowns.",
        capability="chat",
        headers=headers,
    )
    assert t1["done"] is not None and t1["done"].get("type") == "done", t1
    assert "<<pace-meta" not in t1["content_text"]
    ped1 = (t1["done"].get("metadata") or {}).get("turn_pedagogy_meta") or {}
    assert ped1.get("effective_band") == "foundational"
    assert ped1.get("effective_sub_band") == "junior_high"
    assert ped1.get("stage") in {"feynman_invite", "one_bite_step"}

    # Switch band + worldview and verify Zone A messages[0] byte-identical prefix
    r2 = client.put(
        "/api/settings/learning-profile",
        headers=headers,
        json={
            "scope": "account",
            "cognitive_band": "undergrad_exam",
            "ui_surface_preset": "exam_prep",
            "learning_worldview": {"preset": "custom", "custom_domain": "Bakery Inventory"},
        },
    )
    assert r2.status_code == 200, r2.text

    t2 = ws_turn(
        client,
        "Explain linear equations with two unknowns.",
        capability="chat",
        headers=headers,
    )
    assert t2["done"] is not None and t2["done"].get("type") == "done", t2
    assert len(captured) >= 2
    assert captured[0][0]["content"] == captured[-1][0]["content"]
    zone_b_turn1 = "\n".join(str(m.get("content") or "") for m in captured[0][1:])
    assert '<learning_worldview untrusted_data="true">' in zone_b_turn1
    assert "cafe_ops" in zone_b_turn1


def test_pair_voice_structurer_learning_profile_and_continue_learning(
    isolated_workspace: dict[str, Any],
) -> None:
    """Pair POST /api/voice/structure-question + learning-profile + continue-learning hydration."""
    client = isolated_workspace["client"]
    headers = isolated_workspace["headers"]

    upd = client.put(
        "/api/settings/learning-profile",
        headers=headers,
        json={
            "scope": "account",
            "initialized": True,
            "cognitive_band": "foundational",
            "sub_band": "senior_high",
            "ui_surface_preset": "focused_study",
        },
    )
    assert upd.status_code == 200, upd.text
    assert upd.json()["effective"]["cognitive_band"] == "foundational"

    structured = client.post(
        "/api/voice/structure-question",
        headers=headers,
        json={
            "transcript": (
                "我已经看懂了梯度下降的基本更新公式，但是不明白为什么学习率太大会导致震荡发散，希望能直观推导一下。"
            ),
            "language": "zh",
            "context_excerpt": "Gradient descent step size stability analysis",
        },
    )
    assert structured.status_code == 200, structured.text
    s_data = structured.json()
    for field in ("known", "stuck_point", "goal", "formatted_prompt", "used_llm"):
        assert field in s_data
    assert s_data["formatted_prompt"].strip()

    cont = client.get("/api/dashboard/continue-learning", headers=headers)
    assert cont.status_code == 200, cont.text
    c_data = cont.json()
    assert c_data["cognitive_profile"]["cognitive_band"] == "foundational"
    assert c_data["cognitive_profile"]["ui_surface_preset"] == "focused_study"
    assert c_data["sample_packs"][0] == "stem_math"


def test_pair_socratic_drill_trust_posture_and_paper_guard(
    isolated_workspace: dict[str, Any],
    monkeypatch: Any,
) -> None:
    """Pair SocraticDrill + TrustPosture + paper_guard (paper drill -> paper_note, 0 FSRS vs opt-in)."""
    from deeptutor.services.practice.storage import initialize_practice
    from deeptutor.services.session.sqlite_store import get_sqlite_session_store
    from deeptutor.services.storage.sqlite_conn import open_sqlite

    client = isolated_workspace["client"]
    headers = isolated_workspace["headers"]
    mat = isolated_workspace["seed_material"](
        title="Attention Mechanism Survey",
        pages_text=[
            "Page 1: Scaled dot-product attention divides by sqrt(d_k) to prevent softmax saturation.",
            "Page 2: Multi-head attention projects queries, keys, and values into h subspaces.",
        ],
        material_kind="paper",
    )
    mid = mat["material_id"]

    def _drill_responder(prompt_text: str) -> dict[str, Any]:
        if "expected_key_points" in prompt_text or "questions" in prompt_text.lower():
            return {
                "items": [
                    {
                        "question": "Why does scaled dot-product attention divide by sqrt(d_k)?",
                        "locator": 1,
                        "expected_key_points": ["Prevent softmax saturation as d_k grows"],
                        "evidence_quote": "Scaled dot-product attention divides by sqrt(d_k) to prevent softmax saturation.",
                        "common_misconception": "Assuming sqrt(d_k) is an arbitrary constant.",
                    },
                    {
                        "question": "What does multi-head attention project into h subspaces?",
                        "locator": 2,
                        "expected_key_points": ["Queries, keys, and values"],
                        "evidence_quote": "Multi-head attention projects queries, keys, and values into h subspaces.",
                        "common_misconception": "Projecting only values.",
                    },
                    {
                        "question": "What happens to dot-product variance without scaling?",
                        "locator": 1,
                        "expected_key_points": ["Variance grows linearly with d_k"],
                        "evidence_quote": "prevent softmax saturation.",
                        "common_misconception": "Variance stays constant.",
                    },
                ]
            }
        return {
            "verdict": "misconception",
            "what_is_solid": "Mentions the scaling factor.",
            "misalignment": "Treats sqrt(d_k) as arbitrary rather than stabilizing variance.",
            "missing_link": "Dot product variance scales with d_k, saturating softmax gradients.",
            "needs_followup": False,
            "followup_prompt": "",
            "blindspot_summary": "Needs variance scaling intuition for sqrt(d_k).",
        }

    _install_openai_json_stub(monkeypatch, _drill_responder)

    start = client.post(
        f"/api/reading/materials/{mid}/socratic-drills",
        headers=headers,
        json={"page_from": 1, "page_to": 2, "language": "en"},
    )
    assert start.status_code in {200, 201}, start.text
    drill = start.json()
    assert drill["track"] == "paper"
    assert len(drill["items"]) == 1
    item0 = drill["items"][0]
    assert "expected_key_points" not in item0
    assert item0.get("evidence_quote", "") == ""

    ans = client.post(
        f"/api/reading/socratic-drills/{drill['drill_id']}/answer",
        headers=headers,
        json={
            "item_id": item0["item_id"],
            "answer_text": "Dividing by sqrt(d_k) is just an arbitrary constant with no effect.",
            "input_mode": "text",
        },
    )
    assert ans.status_code == 200, ans.text
    a_data = ans.json()
    assert a_data["routed_destination"] == "paper_note"

    db_path = get_sqlite_session_store().db_path
    with open_sqlite(db_path) as conn:
        initialize_practice(conn)
        fsrs_before = conn.execute(
            "SELECT COUNT(*) FROM practice_review_state r "
            "JOIN notebook_entries n ON n.id = r.entry_id "
            "WHERE n.material_id = ?",
            (mid,),
        ).fetchone()[0]
    assert fsrs_before == 0

    opt_in = client.post(
        f"/api/reading/socratic-drills/{drill['drill_id']}/opt-in-memory",
        headers=headers,
        json={"item_ids": [item0["item_id"]]},
    )
    assert opt_in.status_code == 200, opt_in.text
    assert opt_in.json()["committed_count"] >= 1


def test_pair_learn_build_stop_line_side_quest_and_risky_commands(
    isolated_workspace: dict[str, Any],
    monkeypatch: Any,
) -> None:
    """Pair Learn+Build StopLine verify + Side-Quest zero-mutation WS turn + detect_risky_commands."""
    from deeptutor.learning.storage import LearningStore
    from deeptutor.services.session.turns.trust_posture import (
        compute_trust_posture,
        detect_risky_commands,
    )
    from deeptutor.services.workspace.context import workspace_context

    assert detect_risky_commands("```bash\nrm -rf /tmp/build\n```") is True
    assert detect_risky_commands("```bash\npytest -q tests/\n```") is False
    assert (
        compute_trust_posture(
            had_sources=True,
            locator_count=2,
            tutor_consistency="ok",
        ).posture
        == "grounded"
    )

    client = isolated_workspace["client"]
    headers = isolated_workspace["headers"]

    _install_openai_json_stub(
        monkeypatch,
        lambda _p: {
            "passed": True,
            "feedback": "Verified topological backprop ordering.",
            "missing_criterion": "",
            "suggest_advance": True,
        },
    )

    created = client.post(
        "/api/mastery-paths/topics",
        headers=headers,
        json={
            "name": "Build Toy Autograd",
            "goal": "Build a minimal scalar autograd engine.",
            "path_kind": "project_sprint",
            "sprint_deliverable": "Minimal scalar autograd engine",
            "modules": [
                {
                    "name": "Backward Pass",
                    "order": 0,
                    "stop_line": {
                        "summary": "Verify backward pass before adding optimizers",
                        "criteria": [
                            {
                                "criterion_id": "c1",
                                "text": "Chain rule test passes",
                                "checked": False,
                            }
                        ],
                        "anti_rabbit_hole_note": "Do not build CUDA kernels yet.",
                        "verification_prompt": "Explain why topo order avoids duplicate grads.",
                        "verification_mode": "open_check",
                    },
                    "knowledge_points": [
                        {"name": "Topological Sort", "type": "procedure"}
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
        json={"criterion_id": "c1", "checked": True},
    )
    assert toggled.status_code == 200, toggled.text
    assert toggled.json()["criteria"][0]["checked"] is True

    verified = client.post(
        f"/api/mastery-paths/{book_id}/modules/{module_id}/stop-line/verify",
        headers=headers,
        json={
            "answer_text": "Topological order guarantees all downstream gradients accumulate first.",
            "language": "en",
        },
    )
    assert verified.status_code == 200, verified.text
    assert "stop_line" in verified.json()
    with workspace_context(isolated_workspace["workspace_id"]):
        before_progress = LearningStore().load(book_id)

    _install_openai_ws_stub(
        monkeypatch,
        "Careful before running destructive cleanup:\n```bash\nsudo rm -rf /var/tmp/cache\n```",
    )
    sq = ws_turn(
        client,
        "Side-Quest: how would I reset my container cache safely?",
        capability="chat",
        headers=headers,
    )
    assert sq["done"] is not None and sq["done"].get("type") == "done", sq
    trust_meta = (sq["done"].get("metadata") or {}).get("trust_posture_meta") or {}
    assert trust_meta.get("command_safety_applied") is True
    with workspace_context(isolated_workspace["workspace_id"]):
        after_progress = LearningStore().load(book_id)
    assert after_progress == before_progress
