from __future__ import annotations

import json
from pathlib import Path
import re
from types import SimpleNamespace
from unittest.mock import AsyncMock

from fastapi import FastAPI
from fastapi.testclient import TestClient
import pytest

from deeptutor.api.routers import mastery_path
from deeptutor.api.routers.settings_domains import preferences
from deeptutor.learning.models import (
    KnowledgePoint,
    KnowledgeType,
    LearningModule,
    LearningProgress,
    ProblemStepSpec,
    RepetitionState,
    StepHintLevel,
    StepScaffoldProblemSpec,
)
from deeptutor.learning.storage import LearningStore
from deeptutor.services.practice.step_scaffold_runtime import (
    StepScaffoldRuntime,
    StrictLockActiveError,
    reveal_step_scaffold_worked_example,
    submit_learner_intake_for_path,
)
from deeptutor.services.practice.tutor_guard import (
    StreamingSpoilerGate,
    finalize_turn_tutor_guard,
)
from deeptutor.services.session import btw_service
from deeptutor.services.settings import interface_settings


def _isolated_path_service(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    from deeptutor.api.routers.settings_domains import common as settings_common

    settings_dir = tmp_path / "settings"
    settings_dir.mkdir(parents=True, exist_ok=True)
    interface_file = settings_dir / "interface.json"
    fake_paths = SimpleNamespace(
        get_settings_file=lambda name: settings_dir / f"{name}.json"
    )
    monkeypatch.setattr(interface_settings, "get_path_service", lambda: fake_paths)
    monkeypatch.setattr(settings_common, "get_path_service", lambda: fake_paths)
    return interface_file


def _build_settings_client() -> TestClient:
    app = FastAPI()
    app.include_router(preferences.router, prefix="/api/settings")
    return TestClient(app)


def _sample_spec(kc_id: str = "kc.math.quad") -> StepScaffoldProblemSpec:
    return StepScaffoldProblemSpec(
        problem_id="prob.test.1",
        atlas_kc_id=kc_id,
        subject_id="h_math",
        stem_zh="求解方程 $x^2 - 5x + 6 = 0$ 的正根。",
        stem_en="Solve $x^2 - 5x + 6 = 0$.",
        steps=[
            ProblemStepSpec(
                step_id="step_1",
                step_index=1,
                kc_id=kc_id,
                prompt_zh="先对左边因式分解。",
                action_zh="将 $x^2 - 5x + 6$ 分解为 $(x - 2)(x - 3)$。",
                why_zh="寻找乘积为 6 且和为 -5 的两个整数。",
                answer_type="choice",
                expected_answer="A",
                options={"A": "$(x-2)(x-3)=0$", "B": "$(x+2)(x+3)=0$"},
                hints=[StepHintLevel(level=1, kind="text_hint", prompt_zh="试着找积为6的两数")],
            ),
            ProblemStepSpec(
                step_id="step_2",
                step_index=2,
                kc_id=kc_id,
                prompt_zh="写出方程较大的根。",
                action_zh="由 $x - 3 = 0$ 得较大根 $x = 3$。",
                why_zh="零乘积性质。",
                answer_type="numeric",
                expected_answer="3",
                hints=[StepHintLevel(level=1, kind="text_hint", prompt_zh="令每个因式分别为0")],
            ),
        ],
        final_answer="3",
    )


def _seed_progress(path_id: str = "path_test", kc_id: str = "kc.math.quad") -> LearningProgress:
    kp = KnowledgePoint(
        id=kc_id,
        atlas_kc_id=kc_id,
        name="一元二次方程因式分解",
        type=KnowledgeType.PROCEDURE,
        module_id="mod_1",
    )
    mod = LearningModule(
        id="mod_1",
        name="代数基础",
        order=1,
        knowledge_points=[kp],
    )
    return LearningProgress(
        book_id=path_id,
        name="二次方程专题",
        modules=[mod],
        mastery_levels={kc_id: 0.35},
        delayed_recall_verified_kps=[],
        repetition_states={
            kc_id: RepetitionState(
                next_review_at=1_700_086_400.0,
                stability=2.0,
                difficulty=0.4,
                review_count=1,
                last_review_at=1_700_000_000.0,
            )
        },
    )


def _assert_pin_storage(raw: str, pin: str) -> None:
    # The same four digits may occur by chance in a timestamp or hex field.
    # Validate those fields independently, then check the rest for plaintext.
    settings = json.loads(raw)
    policy = settings["guidance_policy"]
    assert re.fullmatch(r"[0-9a-f]{64}", policy.pop("pin_hash"))
    assert re.fullmatch(r"[0-9a-f]{32}", policy.pop("pin_salt"))
    timestamp = policy.pop("updated_at")
    assert isinstance(timestamp, (float, int)) and timestamp > 1_000_000_000
    assert pin not in json.dumps(settings)


def test_pin_storage_distinguishes_hex_digits_from_plaintext() -> None:
    policy = {
        "pin_hash": "af" * 15 + "2468" + "03" * 15,
        "pin_salt": "b" * 28 + "2468",
        "updated_at": 1_700_002_468.25,
    }
    settings = {"guidance_policy": policy}
    _assert_pin_storage(json.dumps(settings), "2468")
    for field, leaked in (
        ("pin_hash", "2468"),
        ("pin_salt", "2468"),
        ("pin", 2468),
        ("debug", "PIN=2468"),
    ):
        with pytest.raises(AssertionError):
            _assert_pin_storage(json.dumps({"guidance_policy": {**policy, field: leaked}}), "2468")


def test_guidance_policy_pin_hashing_validation_and_cooldown(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    interface_file = _isolated_path_service(tmp_path, monkeypatch)
    client = _build_settings_client()

    r0 = client.get("/api/settings/guidance-policy")
    assert r0.status_code == 200
    body0 = r0.json()
    assert body0["chat_default_mode"] == "direct_walkthrough"
    assert body0["practice_default_mode"] == "guided_flexible"
    assert body0["strict_lock_enabled"] is False
    assert body0["strict_lock_has_pin"] is False
    assert body0["pin_locked_until"] is None
    assert "pin_hash" not in body0
    assert "pin_salt" not in body0

    # Invalid 4-digit PIN format -> 400
    bad_pin = client.post("/api/settings/guidance-policy", json={"new_pin": "12a4"})
    assert bad_pin.status_code == 400
    assert bad_pin.json()["detail"]["error_code"] == "GUIDANCE_PIN_INVALID_FORMAT"

    bad_short = client.post("/api/settings/guidance-policy", json={"new_pin": "123"})
    assert bad_short.status_code == 400
    assert bad_short.json()["detail"]["error_code"] == "GUIDANCE_PIN_INVALID_FORMAT"

    # Set valid PIN + enable strict lock
    ok = client.post(
        "/api/settings/guidance-policy",
        json={
            "new_pin": "2468",
            "strict_lock_enabled": True,
            "chat_default_mode": "guided_flexible",
            "practice_default_mode": "strict_lock",
        },
    )
    assert ok.status_code == 200
    body_ok = ok.json()
    policy_ok = body_ok["policy"]
    assert policy_ok["strict_lock_has_pin"] is True
    assert policy_ok["strict_lock_enabled"] is True
    assert body_ok["active_guardrails"]["spoiler_firewall_v2"] is True
    assert body_ok["active_guardrails"]["worked_example_button_visible"] is False
    assert "pin_hash" not in policy_ok
    assert "pin_salt" not in policy_ok

    _assert_pin_storage(interface_file.read_text(encoding="utf-8"), "2468")

    # GET /api/settings and get_ui_settings must redact pin_hash / pin_salt
    settings_resp = client.get("/api/settings")
    assert settings_resp.status_code == 200
    gp_resp = settings_resp.json()["ui"]["guidance_policy"]
    assert gp_resp["strict_lock_has_pin"] is True
    assert "pin_hash" not in gp_resp
    assert "pin_salt" not in gp_resp

    # Missing current_pin -> 403 GUIDANCE_PIN_REQUIRED
    missing_pin = client.post(
        "/api/settings/guidance-policy",
        json={"strict_lock_enabled": False},
    )
    assert missing_pin.status_code == 403
    assert missing_pin.json()["detail"]["error_code"] == "GUIDANCE_PIN_REQUIRED"

    # Freeze time via monkeypatch to test exact 5-attempt cooldown deterministically
    fake_now = [1_700_000_000.0]
    monkeypatch.setattr(interface_settings.time, "time", lambda: fake_now[0])

    for _attempt in range(1, 5):
        wrong = client.post(
            "/api/settings/guidance-policy",
            json={"current_pin": "9999", "strict_lock_enabled": False},
        )
        assert wrong.status_code == 403
        assert wrong.json()["detail"]["error_code"] == "GUIDANCE_PIN_INVALID"
        assert wrong.json()["detail"]["retry_after_seconds"] == 0

    # 5th wrong attempt triggers 60s lockout
    locked = client.post(
        "/api/settings/guidance-policy",
        json={"current_pin": "9999", "strict_lock_enabled": False},
    )
    assert locked.status_code == 403
    detail_locked = locked.json()["detail"]
    assert detail_locked["error_code"] == "GUIDANCE_PIN_LOCKED_COOLDOWN"
    assert detail_locked["retry_after_seconds"] >= 59

    # Even correct PIN is rejected during active cooldown
    blocked_even_right = client.post(
        "/api/settings/guidance-policy",
        json={"current_pin": "2468", "strict_lock_enabled": False},
    )
    assert blocked_even_right.status_code == 403
    assert blocked_even_right.json()["detail"]["error_code"] == "GUIDANCE_PIN_LOCKED_COOLDOWN"
    assert blocked_even_right.json()["detail"]["retry_after_seconds"] > 0

    # Advance past cooldown -> valid PIN succeeds and unlocks
    fake_now[0] += 61.0
    unlocked = client.post(
        "/api/settings/guidance-policy",
        json={
            "current_pin": "2468",
            "strict_lock_enabled": False,
            "chat_default_mode": "direct_walkthrough",
        },
    )
    assert unlocked.status_code == 200
    assert unlocked.json()["policy"]["strict_lock_enabled"] is False
    assert unlocked.json()["policy"]["pin_locked_until"] is None


def test_reveal_worked_example_strict_lock_and_zero_pedagogy_pollution(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _isolated_path_service(tmp_path, monkeypatch)
    kc_id = "j_math.m1.k1"
    path_id = "path_we_test"
    learning_store = LearningStore(tmp_path / "data")
    progress = _seed_progress(path_id=path_id, kc_id=kc_id)
    learning_store.save(progress)

    runtime = StepScaffoldRuntime(learning_store=learning_store)
    spec = _sample_spec(kc_id)
    created = runtime.start_session(
        path_id=path_id,
        atlas_kc_id=kc_id,
        mode="L1",
        seed=7,
        progress=progress,
        problem_spec=spec,
    )
    session_id = created["session_id"]
    learning_store.save(progress)

    # Snapshot pedagogy invariants BEFORE reveal
    verified_before = list(progress.delayed_recall_verified_kps)
    mastery_before = dict(progress.mastery_levels)
    rep_before = {k: v.model_dump() for k, v in progress.repetition_states.items()}
    evidence_before = len(progress.learning_evidence)

    # 1. Enable strict_lock -> domain raises StrictLockActiveError & router returns 403
    interface_settings.update_guidance_policy(
        {"strict_lock_enabled": True, "new_pin": "1357"}
    )
    assert interface_settings.resolve_effective_guidance_mode("chat") == "strict_lock"
    assert interface_settings.resolve_effective_guidance_mode("practice") == "strict_lock"

    with pytest.raises(StrictLockActiveError) as exc_info:
        reveal_step_scaffold_worked_example(
            session_id,
            reason="stuck",
            path_id=path_id,
            progress=progress,
            runtime=runtime,
        )
    assert exc_info.value.error_code == "STRICT_LOCK_ACTIVE"
    assert exc_info.value.requires_pin is True

    app = FastAPI()
    app.include_router(mastery_path.router, prefix="/api/mastery-paths")
    monkeypatch.setattr(mastery_path, "_get_step_scaffold_runtime", lambda: runtime)
    monkeypatch.setattr(mastery_path, "LearningStore", lambda: learning_store)
    client = TestClient(app)

    r_locked = client.post(
        f"/api/mastery-paths/step-scaffold/{session_id}/reveal-worked-example",
        json={"reason": "stuck", "language": "zh"},
    )
    assert r_locked.status_code == 403
    assert r_locked.json()["detail"]["error_code"] == "STRICT_LOCK_ACTIVE"
    assert r_locked.json()["detail"]["requires_pin"] is True

    # 2. Unlock to guided_flexible -> reveal succeeds with zero pedagogy mutation
    interface_settings.update_guidance_policy(
        {"current_pin": "1357", "strict_lock_enabled": False}
    )
    r_ok = client.post(
        f"/api/mastery-paths/step-scaffold/{session_id}/reveal-worked-example",
        json={"reason": "compare_method", "language": "zh"},
    )
    assert r_ok.status_code == 200
    payload = r_ok.json()
    assert payload["session_id"] == session_id
    assert payload["independent_pass"] is False
    assert payload["mutates_verified_mastered"] is False
    assert payload["mutates_fsrs"] is False
    assert payload["remix_available"] is True
    assert isinstance(payload["recommended_remix_seed"], int)
    assert payload["recommended_remix_seed"] == 8  # (7 + 1) % 50
    assert len(payload["worked_example_steps"]) == 2
    assert payload["worked_example_steps"][0]["derivation_markdown"]

    reloaded = learning_store.load(path_id)
    assert reloaded is not None
    assert reloaded.delayed_recall_verified_kps == verified_before
    assert reloaded.mastery_levels == mastery_before
    assert {k: v.model_dump() for k, v in reloaded.repetition_states.items()} == rep_before
    assert len(reloaded.learning_evidence) == evidence_before
    assert reloaded.worked_example_viewed.get(kc_id, {}).get("reason") == "compare_method"
    assert reloaded.step_scaffold_sessions[session_id].worked_example_revealed is True


def test_learner_intake_writes_only_provisional_overrides_and_never_mutates_fsrs(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _isolated_path_service(tmp_path, monkeypatch)
    path_id = "path_intake"
    kc_known = "kc.math.linear"
    kc_verified = "kc.math.verified"
    learning_store = LearningStore(tmp_path / "data")
    progress = LearningProgress(
        book_id=path_id,
        name="代数专题",
        modules=[
            LearningModule(
                id="m1",
                name="线性与二次",
                order=1,
                knowledge_points=[
                    KnowledgePoint(
                        id=kc_known,
                        atlas_kc_id=kc_known,
                        name="一次方程",
                        type=KnowledgeType.PROCEDURE,
                        module_id="m1",
                    ),
                    KnowledgePoint(
                        id=kc_verified,
                        atlas_kc_id=kc_verified,
                        name="已验证知识点",
                        type=KnowledgeType.CONCEPT,
                        module_id="m1",
                    ),
                ],
            )
        ],
        mastery_levels={kc_known: 0.2, kc_verified: 0.92},
        delayed_recall_verified_kps=[kc_verified],
        repetition_states={
            kc_verified: RepetitionState(
                next_review_at=1_700_600_000.0,
                stability=9.0,
                difficulty=0.3,
                review_count=4,
                last_review_at=1_700_000_000.0,
            )
        },
    )
    learning_store.save(progress)

    # Empty / skipped call
    res_skip = submit_learner_intake_for_path(
        path_id=path_id,
        claimed_known_kc_ids=[kc_known],
        study_pace_mode="exam_sprint",
        weekly_minutes_budget=240,
        skipped=True,
        learning_store=learning_store,
    )
    assert res_skip["applied_override_count"] == 0
    assert res_skip["mutates_verified_mastered"] is False
    assert res_skip["mutates_fsrs"] is False

    # Claim both an unverified KC and an already verified KC
    app = FastAPI()
    app.include_router(mastery_path.router, prefix="/api/mastery-paths")
    monkeypatch.setattr(mastery_path, "LearningStore", lambda: learning_store)
    monkeypatch.setattr(
        mastery_path,
        "_get_step_scaffold_runtime",
        lambda: StepScaffoldRuntime(learning_store=learning_store),
    )
    client = TestClient(app)

    r_intake = client.post(
        f"/api/mastery-paths/topics/{path_id}/learner-intake",
        json={
            "claimed_known_kc_ids": [kc_known, kc_verified],
            "study_pace_mode": "systematic",
            "target_exam_date": "2026-06-07",
            "weekly_minutes_budget": 300,
            "skipped": False,
        },
    )
    assert r_intake.status_code == 200
    body = r_intake.json()
    assert body["applied_override_count"] == 1
    assert body["mastery_source"] == "learner_self_report"
    assert body["mutates_verified_mastered"] is False
    assert body["mutates_fsrs"] is False

    saved = learning_store.load(path_id)
    assert saved is not None
    # Only learner_mastery_overrides gets provisional write
    assert set(saved.learner_mastery_overrides.keys()) == {kc_known}
    assert saved.learner_mastery_overrides[kc_known].knowledge_point_id == kc_known
    assert kc_verified not in saved.learner_mastery_overrides
    # Zero FSRS / verified / BKT mutation
    assert saved.delayed_recall_verified_kps == [kc_verified]
    assert saved.mastery_levels == {kc_known: 0.2, kc_verified: 0.92}
    assert list(saved.repetition_states.keys()) == [kc_verified]
    assert saved.repetition_states[kc_verified].review_count == 4
    assert len(saved.learning_evidence) == 0


@pytest.mark.asyncio
async def test_tutor_guard_and_btw_service_respect_guidance_policy(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _isolated_path_service(tmp_path, monkeypatch)

    worked_text = (
        "### 第 1 步\n将方程变形为 $(x-2)(x-3)=0$。\n\n"
        "### 第 2 步\n所以最终答案是 3。\n"
    )

    # StreamingSpoilerGate under direct_walkthrough lets complete solution stream unhindered
    gate_direct = StreamingSpoilerGate(
        language="zh",
        guidance_policy="direct_walkthrough",
    )
    out_direct = gate_direct.feed(worked_text, expected_answer="3") + gate_direct.flush(
        expected_answer="3"
    )
    assert "3" in out_direct
    assert gate_direct.tripped is False

    # StreamingSpoilerGate under strict_lock protects final answer / solution leak
    gate_strict = StreamingSpoilerGate(
        language="zh",
        guidance_policy="strict_lock",
    )
    out_strict = gate_strict.feed(worked_text, expected_answer="3") + gate_strict.flush(
        expected_answer="3"
    )
    assert gate_strict.tripped is True
    assert out_strict != out_direct

    # finalize_turn_tutor_guard: direct_walkthrough never folds worked solutions;
    # strict_lock enforces spoiler guard even if pedagogy_mode="worked_example" & is_first_turn=False.
    db_file = tmp_path / "guard.db"
    res_direct = await finalize_turn_tutor_guard(
        db_file,
        turn_id="turn_direct",
        session_id="sess_direct",
        assistant_message_id=None,
        user_prompt="求 $x^2 - 5x + 6 = 0$ 的正根",
        assistant_answer=worked_text,
        pedagogy_mode="try_first",
        is_first_turn=True,
        ref_sol={"final_answer": "3", "canonical_question": "求正根"},
        language="zh",
        allow_llm_judge=False,
        guidance_policy="direct_walkthrough",
    )
    assert res_direct["leaked"] is False
    assert res_direct["leak_fold_char_offset"] is None

    res_strict = await finalize_turn_tutor_guard(
        db_file,
        turn_id="turn_strict",
        session_id="sess_strict",
        assistant_message_id=None,
        user_prompt="求 $x^2 - 5x + 6 = 0$ 的正根",
        assistant_answer=worked_text,
        pedagogy_mode="worked_example",
        is_first_turn=False,
        ref_sol={"final_answer": "3", "canonical_question": "求正根"},
        language="zh",
        allow_llm_judge=False,
        guidance_policy="strict_lock",
    )
    assert res_strict["leaked"] is True
    assert res_strict["leak_fold_char_offset"] is not None

    # btw_service: bypasses spoiler firewall under direct_walkthrough, keeps it under strict_lock
    btw_store = LearningStore(tmp_path / "btw_data")
    btw_prog = _seed_progress(path_id="path_btw", kc_id="j_math.m1.k1")
    btw_rt = StepScaffoldRuntime(learning_store=btw_store)
    btw_sess = btw_rt.start_session(
        path_id="path_btw",
        atlas_kc_id="j_math.m1.k1",
        mode="L1",
        progress=btw_prog,
        problem_spec=_sample_spec("j_math.m1.k1"),
    )
    btw_rt.submit_step(
        session_id=btw_sess["session_id"],
        step_id="step_1",
        answer="A",
        path_id="path_btw",
        progress=btw_prog,
    )
    btw_store.save(btw_prog)

    monkeypatch.setattr(btw_service, "_has_configured_llm", lambda: True)
    monkeypatch.setattr(
        btw_service,
        "_call_btw_llm",
        AsyncMock(return_value="由 $x - 3 = 0$ 得，所以最终答案是 3。"),
    )

    interface_settings.update_guidance_policy(
        {
            "chat_default_mode": "direct_walkthrough",
            "practice_default_mode": "direct_walkthrough",
            "strict_lock_enabled": False,
        }
    )
    btw_direct = await btw_service.answer_btw_question(
        question="这一步怎么看？",
        step_scaffold_session_id=btw_sess["session_id"],
        scaffold_runtime=btw_rt,
        language="zh",
    )
    assert btw_direct["spoiler_guarded"] is False
    assert "3" in btw_direct["answer"]

    interface_settings.update_guidance_policy({"strict_lock_enabled": True})
    btw_strict = await btw_service.answer_btw_question(
        question="这一步怎么看？",
        step_scaffold_session_id=btw_sess["session_id"],
        scaffold_runtime=btw_rt,
        language="zh",
    )
    assert btw_strict["spoiler_guarded"] is True
    assert btw_strict["answer"] != btw_direct["answer"]


@pytest.mark.asyncio
async def test_strict_lock_enforces_guard_on_direct_escape_and_direct_or_research_pro(
    tmp_path: Path,
) -> None:
    from deeptutor.services.cognition.pedagogy_policy import ContextOverrideSignal
    from deeptutor.services.cognition.topic_mastery import TopicMasterySignal
    from deeptutor.services.practice.closed_loop_engine.pedagogy import (
        classify_learning_intent,
    )
    from deeptutor.services.session.turns.executor import (
        _resolve_turn_pedagogy_and_guard_controls,
    )
    from deeptutor.services.settings.cognitive_profile import (
        UnifiedLearningProfile,
        resolve_effective_learning_profile,
    )

    escape_prompt = "直接告诉我答案：求解 x^2 - 5x + 6 = 0"
    assert classify_learning_intent(escape_prompt) == "direct_escape"

    research_profile = resolve_effective_learning_profile(
        account=UnifiedLearningProfile(cognitive_band="research_pro")
    )

    # 1. strict_lock + direct_escape + explicit_pedagogy_mode="direct" + research_pro
    strict_escape = _resolve_turn_pedagogy_and_guard_controls(
        effective_guidance_policy="strict_lock",
        is_mastery_cap=False,
        mm_mode="none",
        turn_intent="direct_escape",
        has_prior_attempt=False,
        effective_pedagogy="direct",
        configured_pedagogy_mode="direct",
        context_override_sig=ContextOverrideSignal(
            track="general",
            explicit_pedagogy_mode="direct",
        ),
        effective_profile=research_profile,
        topic_mastery_signal=TopicMasterySignal(level="intermediate"),
        turn_lang="zh",
        raw_user_content=escape_prompt,
        cognitive_lens=None,
        prior_overflow=False,
        consecutive_pace_clicks=0,
        needs_tail_anchor=False,
        explanation_move=None,
        feynman_action="auto",
        one_bite_action="auto",
        one_bite_step_index_req=0,
        material_kind="general",
        is_page_lookup_stage1=False,
        recent_pedagogy_metas=(),
    )
    assert strict_escape["strict_lock_problem_guard"] is True
    assert strict_escape["effective_pedagogy"] == "try_first"
    assert strict_escape["interaction_policy"].effective_pedagogy == "try_first"
    assert strict_escape["interaction_policy"].enable_spoiler_gate is True
    assert strict_escape["fsm_decision"].stage == "try_first"
    assert strict_escape["effective_pedagogy_for_guard"] == "try_first"
    assert strict_escape["should_run_reference"] is True
    assert strict_escape["is_problem_turn"] is True

    # 2. strict_lock + problem_solving + configured_pedagogy_mode="direct" + research_pro
    strict_problem = _resolve_turn_pedagogy_and_guard_controls(
        effective_guidance_policy="strict_lock",
        is_mastery_cap=False,
        mm_mode="none",
        turn_intent="problem_solving",
        has_prior_attempt=False,
        effective_pedagogy="direct",
        configured_pedagogy_mode="direct",
        context_override_sig=ContextOverrideSignal(
            track="paper",
            material_kind="paper",
            explicit_pedagogy_mode="direct",
        ),
        effective_profile=research_profile,
        topic_mastery_signal=TopicMasterySignal(level="proficient"),
        turn_lang="zh",
        raw_user_content="求解方程 x^2 - 5x + 6 = 0",
        cognitive_lens=None,
        prior_overflow=False,
        consecutive_pace_clicks=0,
        needs_tail_anchor=False,
        explanation_move=None,
        feynman_action="auto",
        one_bite_action="auto",
        one_bite_step_index_req=0,
        material_kind="paper",
        is_page_lookup_stage1=False,
        recent_pedagogy_metas=(),
    )
    assert strict_problem["strict_lock_problem_guard"] is True
    assert strict_problem["interaction_policy"].enable_spoiler_gate is True
    assert strict_problem["fsm_decision"].stage != "direct"
    assert strict_problem["should_run_reference"] is True
    assert strict_problem["is_problem_turn"] is True

    # End-to-end spoiler gate + finalize_turn_tutor_guard with the resolved mode
    worked_text = "### 第 1 步\n因式分解为 $(x-2)(x-3)=0$。\n\n### 第 2 步\n所以最终答案是 3。\n"
    gate = StreamingSpoilerGate(language="zh", guidance_policy="strict_lock")
    _ = gate.feed(worked_text, expected_answer="3") + gate.flush(expected_answer="3")
    assert gate.tripped is True

    finalized = await finalize_turn_tutor_guard(
        tmp_path / "strict_escape.db",
        turn_id="turn_escape_strict",
        session_id="sess_escape_strict",
        assistant_message_id=None,
        user_prompt=escape_prompt,
        assistant_answer=worked_text,
        pedagogy_mode=str(strict_escape["effective_pedagogy_for_guard"]),
        is_first_turn=True,
        ref_sol={"final_answer": "3", "canonical_question": escape_prompt},
        language="zh",
        allow_llm_judge=False,
        guidance_policy="strict_lock",
    )
    assert finalized["leaked"] is True
    assert finalized["leak_fold_char_offset"] is not None

    # 3. Non-strict_lock (guided_flexible) + direct_escape still skips reference guard (WP-11 budget)
    flexible_escape = _resolve_turn_pedagogy_and_guard_controls(
        effective_guidance_policy="guided_flexible",
        is_mastery_cap=False,
        mm_mode="none",
        turn_intent="direct_escape",
        has_prior_attempt=False,
        effective_pedagogy="worked_example",
        configured_pedagogy_mode="auto",
        context_override_sig=ContextOverrideSignal(track="general"),
        effective_profile=resolve_effective_learning_profile(account=UnifiedLearningProfile()),
        topic_mastery_signal=TopicMasterySignal(level="intermediate"),
        turn_lang="zh",
        raw_user_content=escape_prompt,
        cognitive_lens=None,
        prior_overflow=False,
        consecutive_pace_clicks=0,
        needs_tail_anchor=False,
        explanation_move=None,
        feynman_action="auto",
        one_bite_action="auto",
        one_bite_step_index_req=0,
        material_kind="general",
        is_page_lookup_stage1=False,
        recent_pedagogy_metas=(),
    )
    assert flexible_escape["strict_lock_problem_guard"] is False
    assert flexible_escape["should_run_reference"] is False
    assert flexible_escape["is_problem_turn"] is False
