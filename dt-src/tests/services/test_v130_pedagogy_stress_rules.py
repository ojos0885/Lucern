"""Unit tests for v1.3.0 Turn 1–3/5 Pedagogy Stress-Resilience Rules."""

from __future__ import annotations

import pytest

from deeptutor.services.cognition.pedagogy_policy import (
    ContextOverrideSignal,
    compile_interaction_policy,
    detect_fake_understanding_signal,
    detect_incomplete_derivation_signal,
    detect_sycophancy_risk_signal,
)
from deeptutor.services.cognition.topic_mastery import TopicMasterySignal
from deeptutor.services.settings.cognitive_profile import UnifiedLearningProfile


@pytest.mark.parametrize(
    "text",
    [
        "懂了",
        "嗯，明白了",
        "好的，我完全理解了，下一题",
        "好简单！继续吧",
        "Got it",
        "ok, makes sense, next one",
        "I understand now!",
    ],
)
def test_fake_understanding_detector_catches_unsubstantiated_claims(text: str) -> None:
    assert detect_fake_understanding_signal(text) is True


@pytest.mark.parametrize(
    "text",
    [
        "懂了，因为 f'(x)=0 只是必要条件，比如 x^3 在 0 点不是极值",
        "Got it, because the Hessian is indefinite at a saddle point",
        "我明白了，不过这个地方为什么要求连续？",
        "请问拉格朗日乘数法怎么用？",
        "",
    ],
)
def test_fake_understanding_detector_ignores_real_reasoning_or_questions(text: str) -> None:
    assert detect_fake_understanding_signal(text) is False


@pytest.mark.parametrize(
    "text",
    [
        "我只算到这一步，中间步骤卡住了，帮我看看",
        "步骤2：待计算，后面没算完",
        "Here is my partial derivation, I skipped the middle steps and got stuck on step 3",
        "这道积分我没算出来，帮我补全步骤",
    ],
)
def test_incomplete_derivation_detector_catches_skipped_work(text: str) -> None:
    assert detect_incomplete_derivation_signal(text) is True


@pytest.mark.parametrize(
    "text",
    [
        "我猜是收敛的，对不对呀？",
        "我是不是好聪明，夸夸我",
        "Am I right? Did I nail it?",
    ],
)
def test_sycophancy_risk_detector_catches_flattery_baits(text: str) -> None:
    assert detect_sycophancy_risk_signal(text) is True


def test_compile_interaction_policy_wires_all_three_stress_rules_into_zone_c_only() -> None:
    profile = UnifiedLearningProfile(cognitive_band="undergrad_exam")

    base_policy = compile_interaction_policy(
        profile=profile,
        topic_mastery=TopicMasterySignal(level="novice"),
        context=ContextOverrideSignal(user_text="什么是拉格朗日乘数法？"),
        language="zh",
    )
    assert base_policy.fake_understanding_probe_active is False
    assert base_policy.pending_calc_table_active is False
    assert base_policy.anti_sycophancy_guard_active is False

    # Turn 1-3 fake understanding -> emits warm conversational micro-check + sincere anti-sycophancy
    fake_policy = compile_interaction_policy(
        profile=profile,
        topic_mastery=TopicMasterySignal(level="novice"),
        context=ContextOverrideSignal(user_text="嗯，懂了，下一题"),
        language="zh",
    )
    assert fake_policy.fake_understanding_probe_active is True
    assert fake_policy.anti_sycophancy_guard_active is True
    assert "[DELTA: fake_understanding_probe]" in fake_policy.prompt_block.turn_delta
    assert "小场景" in fake_policy.prompt_block.turn_delta
    assert "10 秒边界反例" not in fake_policy.prompt_block.turn_delta
    assert "[DELTA: anti_sycophancy]" in fake_policy.prompt_block.turn_delta
    # Zone A/B snapshot_base stays byte-for-byte cache invariant!
    assert fake_policy.prompt_block.snapshot_base == base_policy.prompt_block.snapshot_base

    # Incomplete multi-step derivation -> forbids fabricating missing steps without forcing routine blank table
    pending_policy = compile_interaction_policy(
        profile=profile,
        topic_mastery=TopicMasterySignal(level="intermediate"),
        context=ContextOverrideSignal(user_text="我只算到这一步，中间还没算完"),
        language="zh",
    )
    assert pending_policy.pending_calc_table_active is True
    assert pending_policy.anti_sycophancy_guard_active is True
    assert "[DELTA: pending_calc_table]" in pending_policy.prompt_block.turn_delta
    assert "严禁替用户编造未算出的中间值" in pending_policy.prompt_block.turn_delta
    assert "步骤｜状态｜结果" not in pending_policy.prompt_block.turn_delta

    # Research pro / page_lookup / paper stay strictly clean
    silent_policy = compile_interaction_policy(
        profile=profile,
        topic_mastery=TopicMasterySignal(level="novice"),
        context=ContextOverrideSignal(is_page_lookup=True, user_text="懂了"),
        language="zh",
    )
    assert silent_policy.fake_understanding_probe_active is False
    assert "[DELTA: fake_understanding_probe]" not in silent_policy.prompt_block.turn_delta
