"""Unit & performance tests for v1.3.0 Top 50 Golden Cognitive Analogy Skeletons."""

from __future__ import annotations

import time

import pytest

from deeptutor.services.cognition.analogy_bridge import (
    build_analogy_bridge_directive,
    resolve_analogy_gate,
)
from deeptutor.services.cognition.analogy_golden_skeletons import (
    GOLDEN_ANALOGY_SKELETONS,
    format_golden_skeleton_hint,
    get_golden_skeleton,
    match_golden_skeleton,
)
from deeptutor.services.settings.cognitive_profile import LearningWorldviewPrefs


def test_exactly_50_unique_verified_skeletons_with_balanced_categories() -> None:
    assert len(GOLDEN_ANALOGY_SKELETONS) == 50
    ids = [sk.concept_id for sk in GOLDEN_ANALOGY_SKELETONS]
    assert len(set(ids)) == 50

    category_counts: dict[str, int] = {}
    for sk in GOLDEN_ANALOGY_SKELETONS:
        category_counts[sk.category] = category_counts.get(sk.category, 0) + 1
        assert sk.title_zh.strip()
        assert sk.title_en.strip()
        assert sk.relational_core_zh.strip()
        assert sk.relational_core_en.strip()
        assert sk.breakdown_boundary_zh.strip()
        assert sk.breakdown_boundary_en.strip()
        assert "default" in sk.domain_anchors_zh and sk.domain_anchors_zh["default"].strip()
        assert "default" in sk.domain_anchors_en and sk.domain_anchors_en["default"].strip()
        assert get_golden_skeleton(sk.concept_id) is sk

    assert category_counts == {
        "calculus": 12,
        "linear_algebra": 10,
        "probability": 10,
        "physics": 10,
        "cs_ml": 8,
    }


@pytest.mark.parametrize(
    ("query", "expected_id"),
    [
        ("方向导数和梯度点积的关系是什么？", "directional_derivative"),
        ("拉格朗日乘数法为什么要求梯度平行？", "lagrange_multipliers"),
        ("请讲一下奇异值分解 SVD 的直观理解", "svd"),
        ("贝叶斯定理怎么从先验更新到后验？", "bayes_theorem"),
        ("Why does the Central Limit Theorem produce a bell curve?", "central_limit_theorem"),
        ("马尔可夫链的平稳分布是什么意思？", "markov_chain"),
        ("PID 反馈控制里的积分项有什么用？", "feedback_pid"),
        ("请讲一下反向传播怎么利用链式法则？", "backpropagation"),
        ("什么是队列背压和死锁？", "queue_backpressure_deadlock"),
        ("什么是电势与电场梯度的关系？", "electric_potential_field"),
    ],
)
def test_golden_skeleton_matching_accuracy_and_precedence(
    query: str, expected_id: str
) -> None:
    matched = match_golden_skeleton(query)
    assert matched is not None
    assert matched.concept_id == expected_id


def test_golden_skeleton_lookup_is_sub_millisecond() -> None:
    queries = [
        "拉格朗日乘数法为什么要求梯度平行？",
        "What is the intuition behind KL divergence?",
        "特征值与特征向量的本质",
        "一段毫无匹配关键词的普通闲聊文本",
    ] * 25
    start = time.perf_counter()
    for q in queries:
        match_golden_skeleton(q)
    elapsed_ms = (time.perf_counter() - start) * 1000.0
    # 100 lookups should comfortably finish well under 50ms (<0.5ms avg)
    assert elapsed_ms < 50.0, f"Lookup too slow: {elapsed_ms:.2f}ms for 100 queries"


def test_analogy_bridge_directive_injects_skeleton_when_active_and_stays_silent_when_gated() -> None:
    worldview = LearningWorldviewPrefs(
        presets=["game_systems", "music_acoustics"],
        analogy_strength="auto",
    )

    gate_active = resolve_analogy_gate(
        worldview=worldview,
        user_text="为什么拉格朗日乘数法要求梯度共线？",
        effective_band="undergrad_exam",
        mastery_level="novice",
    )
    assert gate_active.enabled is True
    assert gate_active.matched_skeleton_id == "lagrange_multipliers"

    directive_zh = build_analogy_bridge_directive(gate=gate_active, language="zh")
    assert "SKELETON[lagrange_multipliers]:" in directive_zh
    assert "BOUNDARY: 失效边界=" in directive_zh
    # Game systems domain anchor should be prioritized
    assert "配装" in directive_zh or "预算" in directive_zh

    directive_en = build_analogy_bridge_directive(gate=gate_active, language="en")
    assert "SKELETON[lagrange_multipliers]:" in directive_en
    assert "BOUNDARY: breakdown=" in directive_en
    assert "budget" in directive_en.lower()

    # Pure-math / page-lookup / proficient fade-out MUST remain 0-char silent
    gate_silent = resolve_analogy_gate(
        worldview=worldview,
        user_text="纯数学推导拉格朗日乘数法，别用类比",
        effective_band="undergrad_exam",
        mastery_level="novice",
    )
    assert gate_silent.enabled is False
    assert gate_silent.matched_skeleton_id == ""
    assert build_analogy_bridge_directive(gate=gate_silent, language="zh") == ""


def test_domain_specific_anchor_selection_and_fallback() -> None:
    sk = get_golden_skeleton("fourier_transform")
    assert sk is not None

    music_hint = format_golden_skeleton_hint(
        sk, selected_domains=["music_acoustics"], language="zh"
    )
    assert "和弦" in music_hint

    photo_hint = format_golden_skeleton_hint(
        sk, selected_domains=["photography_visual"], language="zh"
    )
    assert "低频" in photo_hint

    fallback_hint = format_golden_skeleton_hint(
        sk, selected_domains=["cooking_everyday"], language="zh"
    )
    assert "正交内积" in fallback_hint
