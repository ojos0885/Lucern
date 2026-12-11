"""Tier 4 real-world E2E scenarios 1-4: Learner Onboarding, Cross-Domain, Paper Guard & Voice."""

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


def _socratic_misconception_responder(
    *,
    topic_label: str,
    quote: str,
    misalignment: str,
    missing_link: str,
) -> Any:
    def _responder(prompt_text: str) -> dict[str, Any]:
        if "expected_key_points" in prompt_text or "questions" in prompt_text.lower():
            return {
                "items": [
                    {
                        "question": f"Explain the core principle of {topic_label} (1).",
                        "locator": 1,
                        "expected_key_points": [quote],
                        "evidence_quote": quote,
                        "common_misconception": misalignment,
                    },
                    {
                        "question": f"Explain the core principle of {topic_label} (2).",
                        "locator": 2,
                        "expected_key_points": [missing_link],
                        "evidence_quote": quote,
                        "common_misconception": misalignment,
                    },
                    {
                        "question": f"Explain the boundary condition of {topic_label} (3).",
                        "locator": 1,
                        "expected_key_points": [quote],
                        "evidence_quote": quote,
                        "common_misconception": misalignment,
                    },
                ]
            }
        return {
            "verdict": "misconception",
            "what_is_solid": "Attempts to connect the terms.",
            "misalignment": misalignment,
            "missing_link": missing_link,
            "needs_followup": False,
            "followup_prompt": "",
            "blindspot_summary": misalignment,
        }

    return _responder


def _install_openai_ws_stub(monkeypatch: Any, reply_text: str) -> list[list[dict[str, Any]]]:
    captured: list[list[dict[str, Any]]] = []

    async def _fake_create(*_args: Any, **kwargs: Any) -> Any:
        msgs = kwargs.get("messages")
        if isinstance(msgs, list):
            captured.append([dict(m) for m in msgs if isinstance(m, dict)])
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
            usage=SimpleNamespace(prompt_tokens=20, completion_tokens=15, total_tokens=35),
        )

    monkeypatch.setattr("openai.resources.chat.completions.AsyncCompletions.create", _fake_create)
    return captured


def _count_fsrs_rows(material_id: str, workspace_id: str) -> int:
    from deeptutor.services.practice.storage import initialize_practice
    from deeptutor.services.session.sqlite_store import get_sqlite_session_store
    from deeptutor.services.storage.sqlite_conn import open_sqlite
    from deeptutor.services.workspace.context import workspace_context

    with workspace_context(workspace_id):
        db_path = get_sqlite_session_store().db_path
        with open_sqlite(db_path) as conn:
            initialize_practice(conn)
            row = conn.execute(
                "SELECT COUNT(*) FROM practice_review_state r "
                "JOIN notebook_entries n ON n.id = r.entry_id "
                "WHERE n.material_id = ?",
                (material_id,),
            ).fetchone()
    return int(row[0] if row else 0)


def test_scenario_01_foundational_onboarding_to_socratic_drill_and_fsrs(
    isolated_workspace: dict[str, Any],
    monkeypatch: Any,
) -> None:
    """Scenario 1: Onboarding -> Profile -> Textbook -> Feynman/One-Bite WS -> SocraticDrill -> FSRS."""
    client = isolated_workspace["client"]
    headers = isolated_workspace["headers"]

    readiness_0 = client.get("/api/settings/onboarding/readiness?probe_local=false", headers=headers)
    assert readiness_0.status_code == 200, readiness_0.text
    assert readiness_0.json()["cognitive_profile"]["cognitive_band"] == "undergrad_exam"

    prof = client.put(
        "/api/settings/learning-profile",
        headers=headers,
        json={
            "scope": "account",
            "initialized": True,
            "cognitive_band": "foundational",
            "sub_band": "junior_high",
            "ui_surface_preset": "focused_study",
            "pedagogy_rhythm": {"feynman_first": "strict", "one_bite": "always"},
        },
    )
    assert prof.status_code == 200, prof.text

    readiness_1 = client.get("/api/settings/onboarding/readiness?probe_local=false", headers=headers)
    assert readiness_1.status_code == 200, readiness_1.text
    assert readiness_1.json()["cognitive_profile"]["cognitive_band"] == "foundational"
    assert readiness_1.json()["sample_packs"][0] == "stem_math"

    mat = isolated_workspace["seed_material"](
        title="Foundational Algebra Textbook",
        pages_text=[
            "Chapter 1: A linear function f(x) = mx + b has slope m and y-intercept b.",
            "Chapter 2: Solving 2x + 3 = 11 yields x = 4.",
        ],
        material_kind="textbook",
    )
    mid = mat["material_id"]

    _install_openai_ws_stub(
        monkeypatch,
        "Try explaining what the slope m means in your own words first.\n"
        '<<pace-meta {"estimated_total": 3, "next_bite_label": "Intercept"}>>',
    )
    turn = ws_turn(
        client,
        "What does slope m mean in f(x) = mx + b?",
        capability="immersive_reading",
        reading_material_id=mid,
        reading_workspace_id=mat["reading_workspace_id"],
        headers=headers,
    )
    assert turn["done"] is not None and turn["done"].get("type") == "done", turn
    assert "<<pace-meta" not in turn["content_text"]
    ped_meta = (turn["done"].get("metadata") or {}).get("turn_pedagogy_meta") or {}
    assert ped_meta.get("effective_band") == "foundational"
    assert ped_meta.get("effective_sub_band") == "junior_high"

    _install_openai_json_stub(
        monkeypatch,
        _socratic_misconception_responder(
            topic_label="linear functions",
            quote="A linear function f(x) = mx + b has slope m and y-intercept b.",
            misalignment="Confuses slope m with the y-intercept b.",
            missing_link="m is the rate of change while b is the value at x = 0.",
        ),
    )

    drill_resp = client.post(
        f"/api/reading/materials/{mid}/socratic-drills",
        headers=headers,
        json={"page_from": 1, "page_to": 2, "language": "en"},
    )
    assert drill_resp.status_code in {200, 201}, drill_resp.text
    drill = drill_resp.json()
    assert drill["track"] == "textbook"
    item0 = drill["items"][0]

    ans = client.post(
        f"/api/reading/socratic-drills/{drill['drill_id']}/answer",
        headers=headers,
        json={
            "item_id": item0["item_id"],
            "answer_text": "Slope m is always the y-intercept where x equals zero.",
            "input_mode": "text",
        },
    )
    assert ans.status_code == 200, ans.text
    assert ans.json()["routed_destination"] == "fsrs_staged"
    assert _count_fsrs_rows(mid, isolated_workspace["workspace_id"]) >= 1


def test_scenario_02_research_pro_cross_domain_escalation_and_direct_escape(
    isolated_workspace: dict[str, Any],
    monkeypatch: Any,
) -> None:
    """Scenario 2: research_pro Cross-Domain Novice -> Escalation -> Analogy WARN -> Direct Escape."""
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
        },
    )
    assert prof.status_code == 200, prof.text

    mat = isolated_workspace["seed_material"](
        title="CPA Double-Entry Accounting Primer",
        pages_text=[
            "Page 1: Every ledger transaction balances debits against credits across asset and liability accounts.",
            "Page 2: Accrual accounting recognizes revenue when earned rather than when cash settles.",
        ],
        material_kind="textbook",
    )
    mid = mat["material_id"]

    _install_openai_ws_stub(
        monkeypatch,
        "Think of double-entry debits and credits like conservation of flow across pipes.\n"
        "> [!WARN] Analogy boundary: unlike physical fluid, accounting debits and credits enforce legal liability rules on accrual.",
    )
    analogy_turn = ws_turn(
        client,
        "I am new to accounting: explain double-entry debits and credits.",
        capability="immersive_reading",
        reading_material_id=mid,
        reading_workspace_id=mat["reading_workspace_id"],
        headers=headers,
        pedagogy_turn={
            "cognitive_lens": "analogy",
            "lens_selection_excerpt": "debits against credits across asset and liability accounts",
        },
    )
    assert analogy_turn["done"] is not None and analogy_turn["done"].get("type") == "done"
    assert "> [!WARN]" in analogy_turn["content_text"]
    a_meta = analogy_turn["done"].get("metadata") or {}
    assert (a_meta.get("trust_posture_meta") or {}).get("posture") == "exploration"

    _install_openai_ws_stub(
        monkeypatch,
        "Accrual revenue recognition binds performance obligation satisfaction directly [p.2].",
    )
    escape_turn = ws_turn(
        client,
        "Skip intuition check and state the accrual rule directly.",
        capability="immersive_reading",
        reading_material_id=mid,
        reading_workspace_id=mat["reading_workspace_id"],
        headers=headers,
        pedagogy_turn={"feynman_action": "skip_direct", "one_bite_action": "expand_all"},
    )
    assert escape_turn["done"] is not None and escape_turn["done"].get("type") == "done"
    e_ped = (escape_turn["done"].get("metadata") or {}).get("turn_pedagogy_meta") or {}
    assert e_ped.get("feynman_skipped") is True
    assert e_ped.get("suppress_micro_check_bar") is True
    assert e_ped.get("stage") == "direct"


def test_scenario_03_academic_paper_zero_fsrs_guard_and_explicit_opt_in(
    isolated_workspace: dict[str, Any],
    monkeypatch: Any,
) -> None:
    """Scenario 3: Paper Reading -> Zero-FSRS Guard + Study Target 422 + SocraticDrill Opt-In."""
    client = isolated_workspace["client"]
    headers = isolated_workspace["headers"]

    mat = isolated_workspace["seed_material"](
        title="Variational Diffusion Models",
        pages_text=[
            "Abstract: Continuous-time diffusion defines forward SDE and reverse score matching.",
            "Section 2: ELBO decomposition matches signal-to-noise ratio weights.",
        ],
        material_kind="paper",
    )
    mid = mat["material_id"]
    rev = mat["revision"]

    bad_tier = client.put(
        f"/api/practice/materials/{mid}/study-target",
        headers=headers,
        json={"tier": "L1_pass60", "exam_date": None},
    )
    assert bad_tier.status_code == 422

    bad_date = client.put(
        f"/api/practice/materials/{mid}/study-target",
        headers=headers,
        json={"tier": "L0_overview", "exam_date": "2026-12-31"},
    )
    assert bad_date.status_code == 422

    ok_target = client.put(
        f"/api/practice/materials/{mid}/study-target",
        headers=headers,
        json={"tier": "L0_overview", "exam_date": None},
    )
    assert ok_target.status_code == 200, ok_target.text

    outcome = client.post(
        "/api/reading/outcomes",
        headers=headers,
        json={
            "kind": "card",
            "title": "Score matching note",
            "body": "Reverse SDE uses learned score.",
            "prompt": "What drives the reverse SDE?",
            "sources": [{"material_id": mid, "locator": 1, "revision": rev}],
            "confirmed": True,
        },
    )
    assert outcome.status_code == 200, outcome.text
    assert outcome.json().get("fsrs_synced") is False
    assert _count_fsrs_rows(mid, isolated_workspace["workspace_id"]) == 0

    _install_openai_json_stub(
        monkeypatch,
        _socratic_misconception_responder(
            topic_label="diffusion score matching",
            quote="Continuous-time diffusion defines forward SDE and reverse score matching.",
            misalignment="Claims score matching ignores the noise schedule.",
            missing_link="ELBO decomposition matches signal-to-noise ratio weights.",
        ),
    )

    drill = client.post(
        f"/api/reading/materials/{mid}/socratic-drills",
        headers=headers,
        json={"page_from": 1, "page_to": 2, "language": "en"},
    )
    assert drill.status_code in {200, 201}, drill.text
    d_json = drill.json()
    item0 = d_json["items"][0]

    ans = client.post(
        f"/api/reading/socratic-drills/{d_json['drill_id']}/answer",
        headers=headers,
        json={
            "item_id": item0["item_id"],
            "answer_text": "Score matching ignores the noise schedule.",
            "input_mode": "text",
        },
    )
    assert ans.status_code == 200, ans.text
    assert ans.json()["routed_destination"] == "paper_note"
    assert _count_fsrs_rows(mid, isolated_workspace["workspace_id"]) == 0

    opt_in = client.post(
        f"/api/reading/socratic-drills/{d_json['drill_id']}/opt-in-memory",
        headers=headers,
        json={"item_ids": [item0["item_id"]]},
    )
    assert opt_in.status_code == 200, opt_in.text
    assert opt_in.json()["committed_count"] >= 1
    assert _count_fsrs_rows(mid, isolated_workspace["workspace_id"]) >= 1


def test_scenario_04_voice_first_structurer_local_stt_and_ws_turn(
    isolated_workspace: dict[str, Any],
    monkeypatch: Any,
) -> None:
    """Scenario 4: /api/voice/capabilities -> Local STT Quota Exemption -> Structurer -> WS Turn."""
    client = isolated_workspace["client"]
    headers = isolated_workspace["headers"]

    caps = client.get("/api/voice/capabilities", headers=headers)
    assert caps.status_code == 200, caps.text
    caps_json = caps.json()
    assert caps_json["stt_tier"] in {"cloud", "local_endpoint", "browser_fallback", "none"}
    assert isinstance(caps_json["stt_is_local"], bool)
    assert isinstance(caps_json["stt_provider_label"], str)

    structured = client.post(
        "/api/voice/structure-question",
        headers=headers,
        json={
            "transcript": (
                "I understand Bayes rule for discrete hypotheses, but I get stuck deriving the "
                "posterior predictive integral with a conjugate Gaussian prior."
            ),
            "language": "en",
            "context_excerpt": "Conjugate Gaussian posterior predictive distribution",
        },
    )
    assert structured.status_code == 200, structured.text
    s_json = structured.json()
    assert s_json["formatted_prompt"].strip()

    _install_openai_ws_stub(
        monkeypatch,
        "The posterior predictive integrates over the Gaussian parameter mean to give another Gaussian.",
    )
    turn = ws_turn(
        client,
        s_json["formatted_prompt"],
        capability="chat",
        headers=headers,
    )
    assert turn["done"] is not None and turn["done"].get("type") == "done", turn
    assert "Gaussian" in turn["content_text"]
